import csv
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import torch
from django.conf import settings
from PIL import Image
from torchvision import transforms

_DETECTOR_CACHE: dict[tuple[str, str], dict] = {}


def get_bundle_dir() -> Path:
    return Path(getattr(settings, "VIOLENCE_BUNDLE_DIR", r"C:\violence_detector_bundle"))


def load_model_config() -> dict:
    cfg_path = get_bundle_dir() / "model_config.json"
    if cfg_path.exists():
        return json.loads(cfg_path.read_text(encoding="utf-8"))
    return {}


def load_label_map(bundle_dir: Path) -> dict[int, str]:
    csv_path = bundle_dir / "weights" / "anomalyclip_labels.csv"
    label_map = {0: "fighting", 1: "normal"}
    if not csv_path.exists():
        return label_map

    parsed = {}
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row and "id" in row and "name" in row:
                parsed[int(row["id"].strip())] = row["name"].strip()
    return parsed or label_map


def _infer_concat_features(config: dict, ckpt_state: dict, num_classes: int, emb_dim: int = 512) -> bool:
    concat_features = bool(config.get("concat_features", False))
    if "temporal_model.projection.weight" in ckpt_state:
        proj_in = int(ckpt_state["temporal_model.projection.weight"].shape[1])
        n_extra = max(1, num_classes - 1)
        if proj_in > emb_dim and (proj_in - emb_dim) % n_extra == 0:
            concat_features = ((proj_in - emb_dim) // n_extra) > 0
    return concat_features


def _build_anomaly_clip(config: dict, labels_csv_path: Path, ckpt_state: dict, device: str):
    from models.components.anomaly_clip import AnomalyCLIP

    arch = config.get("arch", "ViT-B/16")
    emb_size = int(config.get("emb_size", 256))
    depth = int(config.get("depth", 2))
    heads = int(config.get("heads", 8))
    num_segments = int(config.get("num_segments", 8))
    seg_length = int(config.get("seg_length", 16))
    dim_heads = int(config.get("dim_heads", max(32, emb_size // max(1, heads))))

    labels_df_map = load_label_map(get_bundle_dir())
    normal_id = 1
    for idx, name in labels_df_map.items():
        if name.strip().lower() == "normal":
            normal_id = int(idx)
            break

    n_ctx = int(config.get("n_ctx", 8))
    shared_context = bool(config.get("shared_context", False))
    if "prompt_learner.ctx" in ckpt_state:
        ctx_tensor = ckpt_state["prompt_learner.ctx"]
        if ctx_tensor.ndim == 2:
            shared_context = True
            n_ctx = int(ctx_tensor.shape[0])
        elif ctx_tensor.ndim == 3:
            shared_context = False
            n_ctx = int(ctx_tensor.shape[1])

    concat_features = _infer_concat_features(
        config=config,
        ckpt_state=ckpt_state,
        num_classes=len(labels_df_map),
        emb_dim=512,
    )

    model = AnomalyCLIP(
        arch=arch,
        labels_file=str(labels_csv_path),
        emb_size=emb_size,
        depth=depth,
        heads=heads,
        dim_heads=dim_heads,
        num_segments=num_segments,
        seg_length=seg_length,
        concat_features=concat_features,
        normal_id=normal_id,
        stride=int(config.get("stride", 1)),
        load_from_features=False,
        select_idx_dropout_topk=float(config.get("select_idx_dropout_topk", 0.0)),
        select_idx_dropout_bottomk=float(config.get("select_idx_dropout_bottomk", 0.0)),
        ncrops=1,
        num_topk=int(config.get("num_topk", 3)),
        num_bottomk=int(config.get("num_bottomk", 3)),
        n_ctx=n_ctx,
        ctx_init=config.get("ctx_init", ""),
        shared_context=shared_context,
    )
    model.load_state_dict(ckpt_state, strict=False)
    model.to(device)
    model.eval()
    return model


def get_detector(ckpt_name: str | None = None):
    bundle_dir = get_bundle_dir()
    src_dir = bundle_dir / "src"
    if str(bundle_dir) not in sys.path:
        sys.path.insert(0, str(bundle_dir))
    if str(src_dir) not in sys.path:
        sys.path.insert(0, str(src_dir))

    config = load_model_config()
    ckpts = config.get("ckpts") or ["fold0.pt"]
    selected_ckpt = ckpt_name or getattr(settings, "VIOLENCE_DEFAULT_CKPT", ckpts[0])
    device = "cuda" if torch.cuda.is_available() else "cpu"
    cache_key = (selected_ckpt, device)

    if cache_key in _DETECTOR_CACHE:
        return _DETECTOR_CACHE[cache_key]

    weight_path = bundle_dir / "weights" / selected_ckpt
    labels_csv_path = bundle_dir / "weights" / "anomalyclip_labels.csv"

    ckpt = torch.load(weight_path, map_location=device, weights_only=False)
    if isinstance(ckpt, dict) and "state" in ckpt:
        ckpt_state = ckpt["state"]
        centroid = ckpt.get("centroid")
    elif isinstance(ckpt, dict) and "state_dict" in ckpt:
        ckpt_state = ckpt["state_dict"]
        centroid = ckpt.get("centroid")
    else:
        ckpt_state = ckpt
        centroid = None

    model = _build_anomaly_clip(config, labels_csv_path, ckpt_state, device=device)

    if centroid is None:
        feat_dim = getattr(model, "embedding_dim", 512)
        centroid = torch.zeros(feat_dim, device=device, dtype=torch.float32)
    else:
        centroid = torch.as_tensor(centroid, device=device, dtype=torch.float32)

    ctx = {
        "device": device,
        "config": config,
        "weight_path": weight_path,
        "labels": load_label_map(bundle_dir),
        "model": model,
        "centroid": centroid,
    }
    _DETECTOR_CACHE[cache_key] = ctx
    return ctx


def _apply_crop_box(img: Image.Image, crop_box: list | tuple | None, preproc: str = "crop") -> Image.Image:
    if preproc == "crop" and crop_box and len(crop_box) == 4:
        w, h = img.size
        y0_r, y1_r, x0_r, x1_r = [float(v) for v in crop_box]
        x0 = max(0, min(w - 1, int(x0_r * w)))
        x1 = max(x0 + 1, min(w, int(x1_r * w)))
        y0 = max(0, min(h - 1, int(y0_r * h)))
        y1 = max(y0 + 1, min(h, int(y1_r * h)))
        img = img.crop((x0, y0, x1, y1))
    return img


def _sample_video_frames(local_video_path: str, target_fps: float, total_needed: int, offset: int = 0) -> list[Image.Image]:
    cap = cv2.VideoCapture(local_video_path)
    if not cap.isOpened():
        raise ValueError(f"Không thể mở file video: {local_video_path}")

    try:
        src_fps = cap.get(cv2.CAP_PROP_FPS)
        if not src_fps or src_fps <= 0:
            src_fps = 25.0

        step = max(1.0, float(src_fps) / max(0.5, float(target_fps)))
        sampled_frames: list[Image.Image] = []
        frame_idx = 0
        next_sample_pos = float(offset)

        while len(sampled_frames) < total_needed:
            ok, frame_bgr = cap.read()
            if not ok:
                break
            if frame_idx + 1e-6 >= next_sample_pos:
                frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
                sampled_frames.append(Image.fromarray(frame_rgb))
                next_sample_pos += step
            frame_idx += 1

        if not sampled_frames:
            raise ValueError(f"Video không có khung hình hợp lệ: {local_video_path}")

        while len(sampled_frames) < total_needed:
            sampled_frames.append(sampled_frames[len(sampled_frames) % len(sampled_frames)])

        return sampled_frames[:total_needed]
    finally:
        cap.release()


def _frames_to_tensor(frames: list[Image.Image], crop_box, preproc: str, device: str) -> torch.Tensor:
    clip_transform = transforms.Compose([
        transforms.Resize((224, 224), interpolation=transforms.InterpolationMode.BICUBIC),
        transforms.ToTensor(),
        transforms.Normalize(
            mean=(0.48145466, 0.4578275, 0.40821073),
            std=(0.26862954, 0.26130258, 0.27577711),
        ),
    ])
    processed = [clip_transform(_apply_crop_box(img, crop_box, preproc=preproc)) for img in frames]
    return torch.stack(processed, dim=0).unsqueeze(0).to(device)


def format_result(fighting_score: float, threshold: float) -> tuple[bool, str]:
    is_detected = float(fighting_score) >= float(threshold)
    if is_detected:
        summary = f"Phát hiện hành vi bạo lực (fighting: {fighting_score:.3f}, ngưỡng: {threshold:.2f})"
    else:
        summary = f"Bình thường (fighting: {fighting_score:.3f}, ngưỡng: {threshold:.2f})"
    return is_detected, summary


def analyze_video_file(local_video_path: str, ckpt_name: str | None = None) -> tuple[bool, str]:
    ctx = get_detector(ckpt_name=ckpt_name)
    config = ctx["config"]
    model = ctx["model"]
    centroid = ctx["centroid"]
    device = ctx["device"]

    threshold = float(config.get("threshold", 0.5))
    num_segments = int(config.get("num_segments", 8))
    seg_length = int(config.get("seg_length", 16))
    total_frames = num_segments * seg_length
    feature_fps = float(config.get("feature_fps", 4.0))
    preproc = str(config.get("preproc", "crop"))
    crop_box = config.get("crop_box")
    tta_offsets = config.get("tta_offsets") or [0]
    score_k = max(1, int(config.get("video_score_k", 1)))
    score_win = max(1, int(config.get("video_score_win", 8)))

    dummy_labels = torch.zeros((1, 1), dtype=torch.long, device=device)
    tta_scores: list[float] = []

    with torch.no_grad():
        for offset in tta_offsets:
            frames = _sample_video_frames(
                local_video_path=local_video_path,
                target_fps=feature_fps,
                total_needed=total_frames,
                offset=int(offset),
            )
            video_tensor = _frames_to_tensor(frames, crop_box=crop_box, preproc=preproc, device=device)
            _, scores = model(
                video_tensor,
                dummy_labels,
                centroid,
                segment_size=1,
                test_mode=True,
            )
            probs = torch.sigmoid(scores.view(-1)).detach().cpu()

            if probs.numel() >= score_win:
                win_means = probs.unfold(0, score_win, 1).mean(dim=1)
            else:
                win_means = probs.mean().unsqueeze(0)

            k_eff = min(score_k, win_means.numel())
            clip_score = float(torch.topk(win_means, k=k_eff, largest=True).values.mean().item())
            tta_scores.append(clip_score)

    fighting_score = float(np.mean(tta_scores)) if tta_scores else 0.0
    return format_result(fighting_score, threshold)
def analyze_video_file_detailed(local_video_path: str, ckpt_name: str | None = None) -> dict:
    ctx = get_detector(ckpt_name=ckpt_name)
    config = ctx["config"]
    model = ctx["model"]
    centroid = ctx["centroid"]
    device = ctx["device"]

    threshold = float(config.get("threshold", 0.5))
    num_segments = int(config.get("num_segments", 8))
    seg_length = int(config.get("seg_length", 16))
    total_frames = num_segments * seg_length
    feature_fps = float(config.get("feature_fps", 4.0))
    preproc = str(config.get("preproc", "crop"))
    crop_box = config.get("crop_box")
    tta_offsets = config.get("tta_offsets") or [0]
    score_k = max(1, int(config.get("video_score_k", 1)))
    score_win = max(1, int(config.get("video_score_win", 8)))

    dummy_labels = torch.zeros((1, 1), dtype=torch.long, device=device)
    tta_scores: list[float] = []

    with torch.no_grad():
        for offset in tta_offsets:
            frames = _sample_video_frames(
                local_video_path=local_video_path,
                target_fps=feature_fps,
                total_needed=total_frames,
                offset=int(offset),
            )
            video_tensor = _frames_to_tensor(frames, crop_box=crop_box, preproc=preproc, device=device)
            _, scores = model(
                video_tensor,
                dummy_labels,
                centroid,
                segment_size=1,
                test_mode=True,
            )
            probs = torch.sigmoid(scores.view(-1)).detach().cpu()

            if probs.numel() >= score_win:
                win_means = probs.unfold(0, score_win, 1).mean(dim=1)
            else:
                win_means = probs.mean().unsqueeze(0)

            k_eff = min(score_k, win_means.numel())
            clip_score = float(torch.topk(win_means, k=k_eff, largest=True).values.mean().item())
            tta_scores.append(clip_score)

    fighting_score = float(np.mean(tta_scores)) if tta_scores else 0.0
    is_detected, summary = format_result(fighting_score, threshold)
    return {
        "is_detected": is_detected,
        "fighting_score": fighting_score,
        "threshold": threshold,
        "summary": summary,
    }


def analyze_video_file(local_video_path: str, ckpt_name: str | None = None) -> tuple[bool, str]:
    res = analyze_video_file_detailed(local_video_path=local_video_path, ckpt_name=ckpt_name)
    return res["is_detected"], res["summary"]