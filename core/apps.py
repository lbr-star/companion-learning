from django.apps import AppConfig
from django.conf import settings


class CoreConfig(AppConfig):
    name = 'core'

    def ready(self):
        # django-simpleui removes this middleware during app initialization so its
        # embedded admin can use frames. Keep the middleware and pair it with
        # X_FRAME_OPTIONS='SAMEORIGIN' so SimpleUI works without allowing
        # third-party sites to frame the admin.
        middleware = 'django.middleware.clickjacking.XFrameOptionsMiddleware'
        if middleware not in settings.MIDDLEWARE:
            settings.MIDDLEWARE.append(middleware)
