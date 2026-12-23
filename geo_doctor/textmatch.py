"""브랜드 이름 ↔ 인용 출처 제목 매칭 (순수 함수 · 네트워크 없음).

GenRank 응답의 citations.title 에는 인용된 페이지의 제목이 들어 있다.
제목 안에 그 AI가 추천한 브랜드(엔티티) 이름이 들어 있으면, 그 인용은
"그 브랜드 자신의 페이지(홈페이지·가게 소개 글)"를 읽은 것이다.
"""
from __future__ import annotations

import re
import unicodedata

_SUFFIXES = ("교정과치과의원", "치과의원", "피부과의원", "한의원", "의원", "병원", "치과")
_PAREN = re.compile(r"\(.*?\)")


def norm(s: object) -> str:
    """NFKC 정규화 후 한글·영문·숫자만 남긴다."""
    t = unicodedata.normalize("NFKC", str(s or "")).lower()
    return re.sub(r"[^0-9a-z가-힣]", "", t)


def entity_keys(name: object) -> set[str]:
    """엔티티 이름에서 제목 매칭에 쓸 키(전체·접미어 제거·토큰)를 만든다."""
    raw = unicodedata.normalize("NFKC", str(name or ""))
    no_paren = _PAREN.sub("", raw)
    keys: set[str] = set()
    n = norm(no_paren)
    if len(n) >= 2:
        keys.add(n)
    for suf in _SUFFIXES:
        if n.endswith(suf) and len(n) - len(suf) >= 3:
            keys.add(n[: -len(suf)])
            break
    for tok in re.split(r"[^0-9a-z가-힣]+", unicodedata.normalize("NFKC", raw).lower()):
        t = norm(tok)
        if len(t) >= 3:
            keys.add(t)
    return {k for k in keys if len(k) >= 3}


def title_matches_entity(name: object, title: object) -> bool:
    t = norm(title)
    if not t:
        return False
    return any(k in t for k in entity_keys(name))


def matched_citations_for_response(resp: dict) -> list[dict]:
    """그 AI 응답에서 '추천한 브랜드 자신의 페이지'를 인용한 쌍을 찾는다.

    반환: [{entityId, entityName, domain, title, type, url}] (중복 제거: 엔티티별 첫 1건)
    """
    out: list[dict] = []
    seen: set[str] = set()
    entities = resp.get("entities") or []
    for e in entities:
        eid = e.get("id")
        if eid in seen:
            continue
        for c in resp.get("citations") or []:
            if title_matches_entity(e.get("name"), c.get("title")):
                seen.add(eid)
                out.append({
                    "entityId": eid,
                    "entityName": e.get("name"),
                    "domain": c.get("domain"),
                    "title": c.get("title"),
                    "type": c.get("type"),
                    "url": c.get("url"),
                })
                break
    return out
