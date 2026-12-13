import uuid

from cloudinary_storage.storage import VideoMediaCloudinaryStorage
from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone

VIOLENCE_KEYWORDS = ("bạo lực", "đánh nhau", "violence", "fighting", "fight")


def _build_time_slot(dt) -> str:
    """Tạo nhãn khung giờ theo giờ địa phương, ví dụ: 08:00-09:00."""
    local_dt = timezone.localtime(dt or timezone.now())
    start_hour = local_dt.hour
    end_hour = (start_hour + 1) % 24
    return f"{start_hour:02d}:00-{end_hour:02d}:00"


class VideoUpload(models.Model):
    # Mã định danh video (ví dụ: 1, 2, 3... hoặc BLHD-7F3A9C)
    video_id = models.CharField(
        max_length=50,
        unique=True,
        blank=True,
        verbose_name="Mã Video",
    )

    title = models.CharField(
        max_length=255,
        blank=True,
        default="",
        verbose_name="Tiêu đề video",
    )
    camera_location = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        verbose_name="Vị trí / Khu vực Camera",
    )
    recording_time = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name="Thời gian ghi hình",
    )

    # Tệp video lưu trên Cloudinary
    video_file = models.FileField(
        upload_to="videos/",
        storage=VideoMediaCloudinaryStorage(),
        verbose_name="File Video",
    )

    uploaded_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name="Người tải lên",
    )
    uploaded_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Thời gian tải lên hệ thống",
    )
    description = models.TextField(
        blank=True,
        null=True,
        verbose_name="Mô tả / Ghi chú",
    )

    is_detected = models.BooleanField(
        default=False,
        verbose_name="Phát hiện bạo lực",
    )
    detection_result = models.TextField(
        blank=True,
        null=True,
        verbose_name="Kết quả phân tích chi tiết",
    )

    class Meta:
        ordering = ["-recording_time", "-uploaded_at"]
        verbose_name = "Video giám sát"
        verbose_name_plural = "Video giám sát"

    @property
    def is_violent(self) -> bool:
        """Kiểm tra video có hành vi bạo lực dựa trên cờ is_detected hoặc từ khóa kết quả."""
        result_text = (self.detection_result or "").lower()
        return bool(self.is_detected) or any(
            keyword in result_text for keyword in VIOLENCE_KEYWORDS
        )

    @property
    def status_display(self) -> str:
        """Nhãn trạng thái chuẩn để hiển thị trên giao diện."""
        return "Có hành vi bạo lực" if self.is_violent else "Bình thường"

    def save(self, *args, **kwargs):
        if isinstance(self.camera_location, str):
            self.camera_location = self.camera_location.strip()

        if not (self.video_id or "").strip():
            unique_code = uuid.uuid4().hex[:6].upper()
            self.video_id = f"BLHD-{unique_code}"

        super().save(*args, **kwargs)

    def __str__(self):
        title_text = self.title or f"Video #{self.video_id}"
        return f"[{self.video_id}] {title_text}"


class VideoAnalysisLog(models.Model):
    video = models.ForeignKey(
        VideoUpload,
        on_delete=models.CASCADE,
        related_name="analysis_logs",
        null=True,
        blank=True,
        verbose_name="Video",
    )
    video_time = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
        verbose_name="Thời gian của video",
    )
    time_slot = models.CharField(
        max_length=32,
        blank=True,
        default="",
        db_index=True,
        verbose_name="Khung giờ",
    )
    camera_location = models.CharField(
        max_length=255,
        blank=True,
        default="",
        verbose_name="Địa điểm của video",
    )
    video_label = models.CharField(
        max_length=50,
        blank=True,
        default="normal",
        db_index=True,
        verbose_name="Nhãn video",
    )
    is_fighting = models.BooleanField(
        default=False,
        db_index=True,
        verbose_name="Trường hợp đánh nhau",
    )
    detection_result = models.TextField(
        blank=True,
        default="",
        verbose_name="Chi tiết phân tích AI",
    )
    total_videos_count = models.PositiveIntegerField(
        default=0,
        verbose_name="Thống kê số video",
    )
    fighting_cases_count = models.PositiveIntegerField(
        default=0,
        verbose_name="Thống kê trường hợp đánh nhau",
    )
    logged_at = models.DateTimeField(
        default=timezone.now,
        db_index=True,
        verbose_name="Thời điểm ghi log",
    )

    class Meta:
        ordering = ["-logged_at"]
        verbose_name = "Log phân tích video"
        verbose_name_plural = "Log phân tích video"

    def save(self, *args, **kwargs):
        now = self.logged_at or timezone.now()
        self.logged_at = now

        if isinstance(self.camera_location, str):
            self.camera_location = self.camera_location.strip()

        if self.video is not None:
            if not self.camera_location:
                self.camera_location = (self.video.camera_location or "").strip()
            if not self.video_time:
                self.video_time = (
                    self.video.recording_time
                    or self.video.uploaded_at
                    or now
                )

        if not self.video_time:
            self.video_time = now

        if not (self.time_slot or "").strip():
            self.time_slot = _build_time_slot(self.video_time)

        self.is_fighting = bool(self.is_fighting)
        if not (self.video_label or "").strip():
            self.video_label = "fighting" if self.is_fighting else "normal"

        super().save(*args, **kwargs)

    def __str__(self):
        loc = self.camera_location or "Chưa rõ địa điểm"
        dt_ref = self.video_time or self.logged_at
        t_str = (
            timezone.localtime(dt_ref).strftime("%d/%m/%Y %H:%M")
            if dt_ref
            else (self.time_slot or "--:--")
        )
        return f"[{t_str}] {loc} | {self.video_label}"