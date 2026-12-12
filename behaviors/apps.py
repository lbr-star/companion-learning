from django.apps import AppConfig


class BehaviorsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'behaviors'
    verbose_name = '学习行为关联'

    def ready(self):
        from . import signals  # noqa: F401

