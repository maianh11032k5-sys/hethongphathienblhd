import os
from pathlib import Path
import cloudinary
import cloudinary.uploader

BASE_DIR = Path(__file__).resolve().parent.parent

# Bảo mật & môi trường
SECRET_KEY = os.environ.get(
    "SECRET_KEY",
    "django-insecure-nie2!1u_2#)@fqxk!sj1mmmr4wonep7aa682k_$_0pus=y4#f$",
)
DEBUG = os.environ.get("DEBUG", "True").lower() == "true"

allowed_hosts_env = os.environ.get("ALLOWED_HOSTS", "")
ALLOWED_HOSTS = [h.strip() for h in allowed_hosts_env.split(",") if h.strip()] or ["*"]

csrf_origins_env = os.environ.get("CSRF_TRUSTED_ORIGINS", "")
CSRF_TRUSTED_ORIGINS = [
    o.strip() for o in csrf_origins_env.split(",") if o.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "cloudinary_storage",
    "cloudinary",
    "WebBLHD.apps.WebblhdConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "myproject.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "myproject.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
        "OPTIONS": {
            "timeout": 20,
        },
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

LANGUAGE_CODE = "vi"
TIME_ZONE = os.environ.get("TIME_ZONE", "Asia/Ho_Chi_Minh")
USE_I18N = True
USE_TZ = True

# Static files
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# Cloudinary config (đồng bộ cloud_name)
CLOUD_NAME = os.environ.get("CLOUDINARY_CLOUD_NAME", "vmjd8rn")
CLOUD_API_KEY = os.environ.get("CLOUDINARY_API_KEY", "766485686914575")
CLOUD_API_SECRET = os.environ.get(
    "CLOUDINARY_API_SECRET", "Q84BYxodEkvgduM4ZL9Y9CqBKlY"
)

os.environ.setdefault(
    "CLOUDINARY_URL",
    f"cloudinary://{CLOUD_API_KEY}:{CLOUD_API_SECRET}@{CLOUD_NAME}",
)

cloudinary.config(
    cloud_name=CLOUD_NAME,
    api_key=CLOUD_API_KEY,
    api_secret=CLOUD_API_SECRET,
    secure=True,
)

CLOUDINARY_STORAGE = {
    "CLOUD_NAME": CLOUD_NAME,
    "API_KEY": CLOUD_API_KEY,
    "API_SECRET": CLOUD_API_SECRET,
}

STORAGES = {
    "default": {
        "BACKEND": "cloudinary_storage.storage.MediaCloudinaryStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# Cảnh báo Telegram & cấu hình AI
TELEGRAM_ALERT_ENABLED = (
    os.environ.get("TELEGRAM_ALERT_ENABLED", "True").lower() == "true"
)
TELEGRAM_BOT_TOKEN = os.environ.get(
    "TELEGRAM_BOT_TOKEN", "9109677630:AAHZAtCs7OqjzMDYX3soCPNTcBNT9JbhVIs"
)
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "8989282442")
SITE_BASE_URL = os.environ.get("SITE_BASE_URL", "http://127.0.0.1:8000")
VIOLENCE_BUNDLE_DIR = os.environ.get(
    "VIOLENCE_BUNDLE_DIR", r"C:\violence_detector_bundle"
)
VIOLENCE_DEFAULT_CKPT = os.environ.get("VIOLENCE_DEFAULT_CKPT", "fold0.pt")