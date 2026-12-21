"""서버 설정. GENRANK_API_KEY는 서버 환경변수에서만 읽는다."""
from __future__ import annotations

import os

from .labels import DEMO_BANNER


def get_api_key() -> str:
    return (os.environ.get("GENRANK_API_KEY") or "").strip()


def live_enabled() -> bool:
    """키가 비어 있지 않으면 실데이터 모드로 동작한다."""
    return bool(get_api_key())


def mode() -> str:
    return "live" if live_enabled() else "demo"


def banner_text() -> str:
    if live_enabled():
        return "실데이터 모드 · GenRank.com API v2 (서버 측 호출) · 측정 주 2026-52 (2026-12-20)"
    return DEMO_BANNER
