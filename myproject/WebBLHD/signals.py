from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver
from .models import VideoUpload
from .warningMessage import is_violent_video, send_violence_telegram_alert


@receiver(pre_save, sender=VideoUpload)
def store_previous_violence_state(sender, instance: VideoUpload, **kwargs):
    if instance.pk:
        try:
            old_instance = VideoUpload.objects.get(pk=instance.pk)
            instance._was_violent = is_violent_video(old_instance)
        except VideoUpload.DoesNotExist:
            instance._was_violent = False
    else:
        instance._was_violent = False


@receiver(post_save, sender=VideoUpload)
def notify_telegram_on_violence(sender, instance: VideoUpload, created: bool, **kwargs):
    now_violent = is_violent_video(instance)
    was_violent = getattr(instance, "_was_violent", False)

    if now_violent and not was_violent:
        send_violence_telegram_alert(instance)