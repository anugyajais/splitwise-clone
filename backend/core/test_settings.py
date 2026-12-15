"""Settings for the test suite: production-like (DEBUG off) with a throwaway key.

Environment values are set before importing the real settings, and they take
priority over any local backend/.env file.
"""
import os

os.environ['DJANGO_DEBUG'] = '0'
os.environ.setdefault('SECRET_KEY', 'test-only-secret-key-long-enough-for-hs256-signing')
# High enough that the suite never trips it; throttling has its own test.
os.environ['AUTH_THROTTLE_RATE'] = '10000/min'
from .settings import *  # noqa: E402,F401,F403

# Always an in-memory database, whatever DATABASE_URL or .env says.
DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}

PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']  # fast user creation
