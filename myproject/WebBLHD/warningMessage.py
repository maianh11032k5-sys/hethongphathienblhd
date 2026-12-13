import logging
import requests
from django.conf import settings
from django.utils import timezone
from django.urls import reverse

logger = logging.getLogger(__name__)

VIOLENCE_KEYWORDS = ("bạo lực", "đánh nhau", "violence", "fighting", "fight")


def is_violent_video(video) -> bool:
    """Kiểm tra video đã được phân tích là có hành vi bạo lực hay chưa."""
    if getattr(video, "is_detected", False):
        return True
    result_text = (getattr(video, "detection_result", "") or "").lower()
    return any(keyword in result_text for keyword in VIOLENCE_KEYWORDS)


def get_video_links(video) -> dict:
    """Trả về link xem trên hệ thống web và link trực tiếp file video trên Cloudinary."""
    base_url = getattr(settings, "SITE_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
    detail_url = f"{base_url}/video/{video.pk}/"

    cloud_url = ""
    video_file = getattr(video, "video_file", None)
    if video_file and getattr(video_file, "url", None):
        cloud_url = video_file.url

    return {
        "detail_url": detail_url,
        "cloud_url": cloud_url,
    }


def build_warning_text(video) -> str:
    """Soạn nội dung cảnh báo bạo lực kèm link xem video."""
    links = get_video_links(video)
    recording_str = (
        timezone.localtime(video.recording_time).strftime("%d/%m/%Y %H:%M:%S")
        if getattr(video, "recording_time", None)
        else "Chưa cập nhật"
    )
    location_str = getattr(video, "camera_location", None) or "Chưa xác định"
    result_str = getattr(video, "detection_result", None) or "Phát hiện hành vi bạo lực"

    lines = [
        "🚨 CẢNH BÁO! PHÁT HIỆN HÀNH VI BẠO LỰC",
        f"- Mã video: {video.video_id}",
        f"- Tiêu đề: {video.title}",
        f"- Khu vực camera: {location_str}",
        f"- Thời gian ghi hình: {recording_str}",
        f"- Kết quả phân tích: {result_str}",
        f"- Link xem video (Hệ thống): {links['detail_url']}",
    ]

    if links["cloud_url"]:
        lines.append(f"- Link xem video (Cloudinary): {links['cloud_url']}")

    return "\n".join(lines)


def send_violence_telegram_alert(video) -> bool:
    """Gửi cảnh báo Telegram nếu video có hành vi bạo lực."""
    if not getattr(settings, "TELEGRAM_ALERT_ENABLED", True):
        return False

    if not is_violent_video(video):
        return False

    token = getattr(settings, "TELEGRAM_BOT_TOKEN", "9109677630:AAHZAtCs7OqjzMDYX3soCPNTcBNT9JbhVIs")
    chat_id = getattr(settings, "TELEGRAM_CHAT_ID", "8989282442")

    if not token or not chat_id:
        logger.warning("Thiếu TELEGRAM_BOT_TOKEN hoặc TELEGRAM_CHAT_ID.")
        return False

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": build_warning_text(video),
    }

    try:
        response = requests.post(url, data=payload, timeout=10)
        response.raise_for_status()
        data = response.json()
        if not data.get("ok"):
            logger.error("Telegram API phản hồi lỗi: %s", data)
            return False
        logger.info("Đã gửi cảnh báo Telegram cho video %s", video.video_id)
        return True
    except requests.RequestException as exc:
        logger.error("Lỗi kết nối Telegram khi gửi cảnh báo video %s: %s", video.video_id, exc)
        return False