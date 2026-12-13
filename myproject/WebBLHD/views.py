import json
import os
import re
import tempfile
import urllib.request

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.db.models import Count, Q
from django.db.models.functions import Coalesce, TruncDay, TruncMonth
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .ai_detector import analyze_video_file
from .forms import VideoUploadForm
from .models import VideoAnalysisLog, VideoUpload

CAMERA_ALIASES = {
    "san_truong": ["san_truong", "sân trường", "san truong"],
    "san_bong": ["san_bong", "sân bóng", "san bong"],
    "lop_a": ["lop_a", "lớp học a", "lớp a", "lop a"],
    "lop_b": ["lop_b", "lớp học b", "lớp b", "lop b"],
    "hanh_lang": ["hanh_lang", "hành lang", "hanh lang"],
    "cang_tin": ["cang_tin", "căng tin", "cang tin"],
}


def _is_video_violent(video: VideoUpload) -> bool:
    return bool(
        getattr(video, "is_detected", False) or getattr(video, "is_violent", False)
    )


def _next_incremental_video_id() -> str:
    """Sinh mã ID số tăng dần 1, 2, 3... dựa trên các giá trị hiện có."""
    max_num = 0
    for raw_id in VideoUpload.objects.values_list("video_id", flat=True):
        if not raw_id:
            continue
        match = re.search(r"(\d+)$", str(raw_id).strip())
        if match:
            max_num = max(max_num, int(match.group(1)))
    return str(max_num + 1)


def _format_time_slot(dt) -> str:
    local_dt = timezone.localtime(dt or timezone.now())
    start_hour = local_dt.hour
    end_hour = (start_hour + 1) % 24
    return f"{start_hour:02d}:00-{end_hour:02d}:00"


def _record_video_analysis_log(video: VideoUpload) -> VideoAnalysisLog:
    now = timezone.now()
    video_time = (
        getattr(video, "recording_time", None)
        or getattr(video, "uploaded_at", None)
        or now
    )
    camera_loc = (video.camera_location or "").strip()

    fighting = _is_video_violent(video)
    label = "fighting" if fighting else "normal"

    all_videos = list(VideoUpload.objects.all())
    total_videos = len(all_videos)
    fighting_cases = sum(1 for v in all_videos if _is_video_violent(v))

    return VideoAnalysisLog.objects.create(
        video=video,
        video_time=video_time,
        time_slot=_format_time_slot(video_time),
        camera_location=camera_loc,
        video_label=label,
        is_fighting=fighting,
        detection_result=video.detection_result or "",
        total_videos_count=total_videos,
        fighting_cases_count=fighting_cases,
        logged_at=now,
    )


def _get_log_chart_context() -> dict:
    effective_time = Coalesce("video_time", "logged_at")

    # 1. Thống kê số vụ đánh nhau & tổng lượt log theo ngày
    day_rows = list(
        VideoAnalysisLog.objects.annotate(day=TruncDay(effective_time))
        .values("day")
        .annotate(
            total_logs=Count("id"),
            fighting_count=Count("id", filter=Q(is_fighting=True)),
        )
        .order_by("day")
    )

    day_labels = []
    day_totals = []
    day_fighting = []
    daily_stats = []

    for row in day_rows:
        d_dt = row["day"]
        label = timezone.localtime(d_dt).strftime("%d/%m/%Y") if d_dt else "Không rõ"
        f_cnt = row["fighting_count"]
        t_cnt = row["total_logs"]
        day_labels.append(label)
        day_totals.append(t_cnt)
        day_fighting.append(f_cnt)
        daily_stats.append({
            "day": label,
            "fighting_count": f_cnt,
            "total_logs": t_cnt,
        })

    # 2. Thống kê số vụ đánh nhau & tổng lượt log theo tháng
    month_rows = list(
        VideoAnalysisLog.objects.annotate(month=TruncMonth(effective_time))
        .values("month")
        .annotate(
            total_logs=Count("id"),
            fighting_count=Count("id", filter=Q(is_fighting=True)),
        )
        .order_by("month")
    )

    month_labels = []
    month_totals = []
    month_fighting = []
    monthly_stats = []

    for row in month_rows:
        m_dt = row["month"]
        label = timezone.localtime(m_dt).strftime("%m/%Y") if m_dt else "Không rõ"
        f_cnt = row["fighting_count"]
        t_cnt = row["total_logs"]
        month_labels.append(label)
        month_totals.append(t_cnt)
        month_fighting.append(f_cnt)
        monthly_stats.append({
            "month": label,
            "fighting_count": f_cnt,
            "total_logs": t_cnt,
        })

    # 3. Thống kê theo địa điểm / khu vực camera
    area_rows = list(
        VideoAnalysisLog.objects.values("camera_location")
        .annotate(
            total_logs=Count("id"),
            fighting_count=Count("id", filter=Q(is_fighting=True)),
        )
        .order_by("camera_location")
    )

    area_labels = [r["camera_location"] or "Chưa rõ địa điểm" for r in area_rows]
    area_totals = [r["total_logs"] for r in area_rows]
    area_fighting = [r["fighting_count"] for r in area_rows]

    # 4. Tổng số lượt đánh nhau vs bình thường
    total_fighting = VideoAnalysisLog.objects.filter(is_fighting=True).count()
    total_normal = VideoAnalysisLog.objects.filter(is_fighting=False).count()

    return {
        "day_labels_json": json.dumps(day_labels, ensure_ascii=False),
        "day_totals_json": json.dumps(day_totals),
        "day_fighting_json": json.dumps(day_fighting),
        "daily_stats": daily_stats,
        "month_labels_json": json.dumps(month_labels, ensure_ascii=False),
        "month_totals_json": json.dumps(month_totals),
        "month_fighting_json": json.dumps(month_fighting),
        "monthly_stats": monthly_stats,
        "area_labels_json": json.dumps(area_labels, ensure_ascii=False),
        "area_totals_json": json.dumps(area_totals),
        "area_fighting_json": json.dumps(area_fighting),
        "total_fighting": total_fighting,
        "total_normal": total_normal,
        "recent_logs": VideoAnalysisLog.objects.select_related("video")[:15],
    }


def _filter_videos(request):
    order_field = "-recording_time" if hasattr(VideoUpload, "recording_time") else "-uploaded_at"
    videos = VideoUpload.objects.all().order_by(order_field)

    query = request.GET.get("q", "").strip()
    camera = request.GET.get("camera", "").strip()
    status = request.GET.get("status", "").strip()
    date_str = request.GET.get("date", "").strip()

    if query:
        videos = videos.filter(
            Q(title__icontains=query)
            | Q(video_id__icontains=query)
            | Q(camera_location__icontains=query)
            | Q(detection_result__icontains=query)
        )
    if camera:
        cam_key = camera.lower()
        candidates = CAMERA_ALIASES.get(cam_key, [camera])
        cam_q = Q()
        for token in candidates:
            cam_q |= Q(camera_location__icontains=token)
        videos = videos.filter(cam_q)
    if status:
        upper_status = status.upper()
        if upper_status in ("WARNING", "VIOLENT", "DETECTED", "TRUE", "1"):
            videos = videos.filter(is_detected=True)
        elif upper_status in ("SAFE", "NORMAL", "FALSE", "0"):
            videos = videos.filter(is_detected=False)
    if date_str:
        videos = videos.filter(recording_time__date=date_str)

    filter_ctx = {
        "videos": videos,
        "query": query,
        "selected_camera": camera,
        "selected_status": status,
        "selected_date": date_str,
    }
    return videos, filter_ctx


def _run_ai_on_video(video: VideoUpload) -> tuple[bool, str]:
    if not video.video_file:
        raise ValueError("Video chưa có file để phân tích.")

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".mp4") as tmp:
            tmp_path = tmp.name

        file_url = getattr(video.video_file, "url", "") or ""
        if file_url.startswith("http"):
            urllib.request.urlretrieve(file_url, tmp_path)
        else:
            with video.video_file.open("rb") as src_f, open(tmp_path, "wb") as dst_f:
                dst_f.write(src_f.read())

        is_detected, result_text = analyze_video_file(tmp_path)
        video.is_detected = bool(is_detected)
        video.detection_result = result_text
        video.save()
        _record_video_analysis_log(video)
        return video.is_detected, result_text
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.remove(tmp_path)


def _handle_video_upload(request):
    form = VideoUploadForm(request.POST, request.FILES)
    if "title" in form.fields:
        form.fields["title"].required = False
    if "recording_time" in form.fields:
        form.fields["recording_time"].required = False
    if "video_id" in form.fields:
        form.fields["video_id"].required = False

    if not form.is_valid():
        return None, form

    now = timezone.now()
    video = form.save(commit=False)

    if not (video.video_id or "").strip():
        video.video_id = _next_incremental_video_id()

    if hasattr(video, "recording_time"):
        video.recording_time = now

    if not (video.title or "").strip():
        local_dt = timezone.localtime(now).strftime("%d/%m/%Y %H:%M")
        video.title = f"Video #{video.video_id} - {local_dt}"

    if request.user.is_authenticated and video.uploaded_by is None:
        video.uploaded_by = request.user

    video.save()

    try:
        _, result_text = _run_ai_on_video(video)
        messages.success(request, f"Đã tải video lên và phân tích AI: {result_text}")
    except NotImplementedError:
        messages.info(request, "Đã tải video lên (chưa nối xong logic suy luận trong ai_detector.py).")
    except Exception as exc:
        messages.warning(request, f"Đã tải video lên nhưng phân tích AI gặp lỗi: {exc}")
    return video, form


def login_view(request):
    """Trang đăng nhập hệ thống, tự động bắt sự kiện chưa đăng nhập"""
    if request.user.is_authenticated:
        return redirect("index")

    if request.method == "POST":
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            next_url = request.POST.get("next") or request.GET.get("next") or "index"
            if "admin" in next_url:
                next_url = "index"
            return redirect(next_url)
    else:
        form = AuthenticationForm()

    show_auth_message = "next" in request.GET or "next" in request.POST
    return render(
        request,
        "WebBLHD/login.html",
        {"form": form, "show_auth_message": show_auth_message},
    )


def logout_view(request):
    """Đăng xuất khỏi hệ thống"""
    logout(request)
    return redirect("login")


@login_required(login_url="login")
def index(request):
    """Trang chủ / Quản lý danh sách video (Bắt buộc đăng nhập)"""
    if request.method == "POST":
        video, form = _handle_video_upload(request)
        if video is not None:
            return redirect("giam_sat")
    else:
        form = VideoUploadForm()

    _, context = _filter_videos(request)
    context["form"] = form
    return render(request, "WebBLHD/index.html", context)


@login_required(login_url="login")
def giam_sat_view(request):
    """Trang giám sát camera trực quan (Bắt buộc đăng nhập)"""
    _, context = _filter_videos(request)
    context.update(_get_log_chart_context())
    return render(request, "WebBLHD/giam_sat.html", context)


@login_required(login_url="login")
def upload_video_view(request):
    """Trang tải lên video mới và tự động chạy phân tích AI"""
    if request.method == "POST":
        video, form = _handle_video_upload(request)
        if video is not None:
            return redirect("giam_sat")
    else:
        form = VideoUploadForm()

    return render(request, "WebBLHD/upload.html", {"form": form})


@login_required(login_url="login")
def video_detail(request, pk: int):
    """Trang xem chi tiết video AI"""
    video = get_object_or_404(VideoUpload, pk=pk)
    return render(request, "WebBLHD/videoDetails.html", {"video": video})


@login_required(login_url="login")
@require_POST
def analyze_video_ai(request, pk: int):
    video = get_object_or_404(VideoUpload, pk=pk)
    try:
        _, result_text = _run_ai_on_video(video)
        messages.success(request, f"Hoàn tất phân tích {video.video_id}: {result_text}")
    except Exception as exc:
        messages.error(request, f"Lỗi phân tích AI: {exc}")
    return redirect("video_detail", pk=video.pk)
    