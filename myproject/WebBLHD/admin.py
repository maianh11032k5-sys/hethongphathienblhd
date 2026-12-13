from django.contrib import admin

from .models import VideoAnalysisLog, VideoUpload


@admin.register(VideoUpload)
class VideoUploadAdmin(admin.ModelAdmin):
    list_display = ("id", "video_id", "title", "camera_location", "is_detected", "recording_time")
    list_filter = ("is_detected", "camera_location", "recording_time")
    search_fields = ("video_id", "title", "camera_location", "detection_result")


@admin.register(VideoAnalysisLog)
class VideoAnalysisLogAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "video",
        "video_time",
        "camera_location",
        "video_label",
        "is_fighting",
        "total_videos_count",
        "fighting_cases_count",
        "logged_at",
    )
    list_filter = ("is_fighting", "video_label", "camera_location", "video_time", "logged_at")
    search_fields = ("camera_location", "video_label", "detection_result", "video__video_id", "video__title")