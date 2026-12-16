from importlib import import_module

from django.apps import AppConfig
from django.db.models.signals import post_migrate


class GuardianConfig(AppConfig):
    name = "guardian"
    default_auto_field = "django.db.models.AutoField"

    def ready(self):
        post_migrate.connect(import_module("guardian.shortcuts").clear_ct_cache)
