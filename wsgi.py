"""WSGI 진입점 (gunicorn app:app 과 동일하게 wsgi:app 도 사용 가능)."""
from app import app  # noqa: F401
