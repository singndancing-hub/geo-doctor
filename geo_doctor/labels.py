"""화면에 쓰는 한국어 라벨과 공통 포맷 함수."""
from __future__ import annotations

from datetime import date

SOURCE_LINE = "출처: GenRank.com"
DISCLAIMER = "AI가 추천한 브랜드 순위입니다 (품질·판매 순위 아님)"
DISCLAIMER_LONG = "AI가 추천한 순위이며 품질·판매 순위가 아님 · 진료·계약 전 직접 확인하세요"
DEMO_BANNER = "데모 스냅샷 모드 (2026-52주) · GENRANK_API_KEY 설정 시 실데이터 자동 전환"

TYPE_LABELS = {
    "directory": "리뷰·중개 플랫폼",
    "specialty": "지역 전문 사이트",
    "official": "자사 홈페이지",
    "portal": "포털",
    "media": "언론·매거진",
    "community": "커뮤니티",
    "public": "공공",
    "reference": "참고·백과",
    "shopping": "쇼핑",
    "social": "소셜",
    "other": "기타",
}

# 공개 질문 페이지 기준 설명 문구에 쓰는 유형별 한 줄 안내
TYPE_HINTS = {
    "directory": "네이버 지도·플레이스, 모두닥, 마이닥터 등",
    "specialty": "지역·업종 전문 매체·가이드",
    "official": "브랜드 공식 홈페이지",
    "portal": "네이버 블로그 등 포털 콘텐츠",
    "media": "언론·매거진 기사",
    "community": "커뮤니티·지식iN",
    "public": "공공기관·협회",
    "reference": "참고 자료",
    "shopping": "쇼핑",
    "social": "소셜 미디어",
    "other": "기타 사이트",
}

TYPE_COLORS = {
    "directory": "#0F766E",
    "specialty": "#1D4ED8",
    "official": "#7C3AED",
    "portal": "#64748B",
    "media": "#D97706",
    "community": "#0EA5E9",
    "public": "#059669",
    "reference": "#475569",
    "shopping": "#DB2777",
    "social": "#E11D48",
    "other": "#94A3B8",
}

MODEL_SHORT = {
    "naver-ai-briefing": "AI 브리핑",
    # GenRank API v2 /models?scope=regional 실제 model_id (B5)
    "serpapi/naver-ai-overview": "AI 브리핑",
    "serpapi/naver-ai-mode": "AI 탭",
    "serpapi/google-ai-overview": "AI 개요",
    "openai/gpt-6-luna": "ChatGPT",
    "anthropic/claude-haiku-5.5": "Claude",
    "google/gemini-3.5-flash-lite": "Gemini",
    "google/ai-overview": "AI 개요",
    "naver-ai-tab": "AI 탭",
}


def type_label(t: str) -> str:
    return TYPE_LABELS.get(t, t)


def model_short_name(model_id: str, name: str = "") -> str:
    if model_id in MODEL_SHORT:
        return MODEL_SHORT[model_id]
    n = name or model_id or ""
    if "AI" in n and "브리핑" in n:
        return "AI 브리핑"
    if "AI" in n and "탭" in n:
        return "AI 탭"
    if "개요" in n:
        return "AI 개요"
    if "ChatGPT" in n or "GPT" in n:
        return "ChatGPT"
    if "Claude" in n:
        return "Claude"
    if "Gemini" in n:
        return "Gemini"
    if "Briefing" in n:
        return "AI 브리핑"
    if "AI Tab" in n or "AI Mode" in n:
        return "AI 탭"
    if "Overview" in n:
        return "AI 개요"
    return n


def format_pct(ratio: float | None, digits: int = 1) -> str:
    if ratio is None:
        return "—"
    return f"{ratio * 100:.{digits}f}%"


def format_score(v: float | None) -> str:
    if v is None:
        return "—"
    return f"{v:.1f}"


def week_display(week_start: str, week_label: str) -> str:
    """'2026-52 (2026-12-20)'"""
    return f"{week_label} ({week_start})"


def iso_week_label(d: str) -> str:
    """GenRank 한국어 주차 표기(‘YYYY-WW’) 계산.

    한국어 지수는 일요일 00:00 KST에 시작하며, 2026-12-20 주가 ‘2026-52’로 공개된다.
    이 기준 주(2026-12-20 = 2026-52)에서 7일씩 거슬러/앞으로 세어 라벨을 만든다.
    """
    anchor = date(2026, 12, 20)
    dt = date.fromisoformat(d)
    weeks = 52 - ((anchor - dt).days // 7)
    year = 2026
    while weeks <= 0:
        weeks += 52
        year -= 1
    while weeks > 52:
        weeks -= 52
        year += 1
    return f"{year}-{weeks:02d}"


def format_rank_delta(prev: int | None, cur: int | None) -> str:
    if cur is None:
        return "순위권 밖"
    if prev is None:
        return "전주 비교 정보 없음"
    d = prev - cur  # 양수 = 상승
    if d > 0:
        return f"전주 {prev}위 → {cur}위 ▲{d}"
    if d < 0:
        return f"전주 {prev}위 → {cur}위 ▼{abs(d)}"
    return f"전주 {prev}위 → {cur}위 (변동 없음)"


def format_week_date_kr(week_start: str, week_label: str) -> str:
    return f"{week_label} ({week_start})"
