from django.apps import AppConfig


class ExpensesConfig(AppConfig):
    name = 'expenses'

    def ready(self):
        # Connects the signal that gives every new user a Profile.
        from . import accounts  # noqa: F401
