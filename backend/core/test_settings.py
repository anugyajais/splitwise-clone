"""Settings for the test suite: production-like (DEBUG off) with a throwaway key.

Environment values are set before importing the real settings, and they take
priority over any local backend/.env file.
"""
import os

os.environ['DJANGO_DEBUG'] = '0'
os.environ.setdefault('SECRET_KEY', 'test-only-secret-key')
from .settings import *  # noqa: E402,F401,F403

# Always an in-memory database, whatever DATABASE_URL or .env says.
DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}

PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']  # fast user creation
