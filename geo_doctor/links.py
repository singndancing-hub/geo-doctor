"""GenRank.com 원본 페이지로 가는 딥링크 생성.

GenRank.com 의 공개 페이지 URL 규칙(2026-12 확인):
  질문           https://www.genrank.com/ko-kr/q/{question_slug}
  카테고리        https://www.genrank.com/ko-kr/c/{category_key}
  카테고리·지역    https://www.genrank.com/ko-kr/c/{category_key}/r/{region_slug}
  브랜드(엔티티)   https://www.genrank.com/ko-kr/e/{name slug}-{region_slug}
  인용 출처        https://www.genrank.com/ko-kr/sources
  지역 지수        https://www.genrank.com/ko-kr/r
  방법론          https://www.genrank.com/methodology

브랜드 페이지의 name slug 는 공백을 '-' 로 바꾸고 라틴 문자를 소문자로 내린다
(예: "BLS의원 본점" → "bls의원-본점", "코페아 신드롬" → "코페아-신드롬").
"""
from __future__ import annotations

from urllib.parse import quote

GENRANK_BASE = "https://www.genrank.com"
GENRANK_KO = GENRANK_BASE + "/ko-kr"


def question_url(slug: str | None) -> str | None:
    if not slug:
        return None
    return f"{GENRANK_KO}/q/{slug}"


def category_url(category_key: str | None) -> str | None:
    if not category_key:
        return None
    return f"{GENRANK_KO}/c/{category_key}"


def region_category_url(category_key: str | None, region_slug: str | None) -> str | None:
    if not category_key or not region_slug:
        return None
    return f"{GENRANK_KO}/c/{category_key}/r/{region_slug}"


def entity_slug(name: str | None) -> str:
    """GenRank.com 브랜드 페이지 slug: 공백 → '-', 라틴 문자 소문자."""
    s = " ".join(str(name or "").split())
    out = "".join(ch.lower() if "A" <= ch <= "Z" else ch for ch in s)
    return out.replace(" ", "-")


def entity_url(name: str | None, region_slug: str | None) -> str | None:
    if not name or not region_slug:
        return None
    slug = entity_slug(name)
    if not slug:
        return None
    return f"{GENRANK_KO}/e/{quote(slug, safe='')}-{region_slug}"


def sources_url() -> str:
    return f"{GENRANK_KO}/sources"


def regions_url() -> str:
    return f"{GENRANK_KO}/r"


def methodology_url() -> str:
    return f"{GENRANK_BASE}/methodology"


def home_url() -> str:
    return GENRANK_KO


def build_links(d: dict) -> dict:
    """진단 모델(dict)에서 화면에 붙일 GenRank.com 딥링크 묶음을 만든다."""
    region = d.get("region") or {}
    category = d.get("category") or {}
    question = d.get("question") or {}
    brand = d.get("brand") or {}
    target = d.get("target") or {}
    rank1 = d.get("rank1") or {}

    region_slug = region.get("slug") or region.get("id")
    cat_key = category.get("key")
    q_slug = question.get("slug")

    brand_url = None
    if brand.get("name") and not brand.get("isDemoBrand"):
        brand_url = entity_url(brand.get("name"), region_slug)

    return {
        "base": GENRANK_BASE,
        "home": home_url(),
        "question": question_url(q_slug),
        "questionSlug": q_slug,
        "category": category_url(cat_key),
        "regionCategory": region_category_url(cat_key, region_slug),
        "brand": brand_url,
        "target": entity_url(target.get("name"), region_slug) if target.get("name") else None,
        "rank1": entity_url(rank1.get("name"), region_slug) if rank1.get("name") else None,
        "sources": sources_url(),
        "regions": regions_url(),
        "methodology": methodology_url(),
    }
