from os import environ

from django.core.exceptions import ImproperlyConfigured

from .settings import *  # noqa: F403


if environ.get("DJANGO_DEBUG") != "0":
    raise ImproperlyConfigured("ECS deployment requires DJANGO_DEBUG=0.")
if (
    not environ.get("DJANGO_ALLOWED_HOSTS")
    or not ALLOWED_HOSTS  # noqa: F405
    or any(host == "*" or host.startswith(".") for host in ALLOWED_HOSTS)  # noqa: F405
):
    raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS must name the test site's hosts or IPs.")

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.mysql",
        "NAME": environ["DJANGO_MYSQL_DATABASE"],
        "USER": environ["DJANGO_MYSQL_USER"],
        "PASSWORD": environ["DJANGO_MYSQL_PASSWORD"],
        "HOST": environ.get("DJANGO_MYSQL_HOST", "/run/mysqld/mysqld.sock"),
        "PORT": environ.get("DJANGO_MYSQL_PORT", ""),
        "OPTIONS": {"charset": "utf8mb4"},
    }
}

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR.parent / "staticfiles"  # noqa: F405
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage",
    },
}

# Nginx overwrites this header on the private WSGI socket.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 31_536_000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True

# The other site on the ECS may use Django's default cookie names.
SESSION_COOKIE_NAME = "campus_laundry_sessionid"
CSRF_COOKIE_NAME = "campus_laundry_csrftoken"
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
