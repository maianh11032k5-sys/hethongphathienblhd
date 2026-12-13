from django.apps import AppConfig

class WebblhdConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'WebBLHD'
    def ready(self):
        import WebBLHD.signals