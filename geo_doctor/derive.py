"""GEO 닥터 교차 계산 (순수 함수 · 네트워크 없음).

설계 문서 `03_API_교차계산_로직.md`의 5갈래(순위 격차 · AI 6곳 온도 · 공략 출처 유형 ·
급상승 경쟁사 · 종합 처방)와 ‘1답변 역전 시뮬레이터’를 같은 원칙으로 구현한다.
값이 없을 때 0으로 채우지 않고 None/‘—’로 둔다.
"""
from __future__ import annotations

import hashlib
from typing import Any

from .labels import (
    MODEL_SHORT,
    TYPE_COLORS,
    TYPE_HINTS,
    TYPE_LABELS,
    format_pct,
    format_rank_delta,
    format_score,
    model_short_name,
    type_label,
)

DASH = "—"


def _round1(x: float) -> float:
    return round(x + 1e-9, 1)


def _score1(v: Any) -> Any:
    """overview 점수 생값(예: 10.317)을 소수점 1자리로 맞춘다(B6)."""
    if v is None:
        return None
    try:
        return round(float(v), 1)
    except (TypeError, ValueError):
        return v


def _pct(count: int, total: int) -> float:
    return _round1(count / total * 100) if total else 0.0


def _cit_type(snapshot: dict, citation: dict, entities: list[dict] | None = None) -> str:
    """인용 출처의 유형. API 가 'other'/빈 값으로 주더라도, 인용 제목이 그 AI가 추천한
    브랜드(엔티티) 이름을 담고 있으면 그 브랜드 자신의 페이지 → 'official'(자사 홈페이지)로 본다."""
    from .textmatch import title_matches_entity

    t = citation.get("type")
    if t and t != "other":
        return t
    domain = (citation.get("domain") or "").lower()
    mapped = (snapshot.get("domainTypes") or {}).get(domain)
    if mapped and mapped != "other":
        return mapped
    if domain.endswith("naver.com"):
        if domain.startswith(("map.", "place.")):
            return "directory"
        if domain.startswith("blog."):
            return "portal"
        if domain.startswith("kin."):
            return "community"
        return "portal"
    if any(k in domain for k in ("my-doctor", "modoodoc", "trip.com", "hongsi")):
        return "directory"
    if "dentstat" in domain or "baram.live" in domain or "kbeautyguide" in domain:
        return "specialty"
    if entities and title_matches_entity_by_list(entities, citation.get("title")):
        return "official"
    if t:
        return t
    return "other"


def title_matches_entity_by_list(entities: list[dict], title: object) -> bool:
    from .textmatch import title_matches_entity

    return any(title_matches_entity(e.get("name"), title) for e in entities or [])

def _ordered_surfaces(snapshot: dict) -> list[dict]:
    surfaces = snapshot.get("surfaces") or []
    return sorted(surfaces, key=lambda s: (s.get("displayOrder", 99), -float(s.get("weight", 0))))


def _model_name(snapshot: dict, model_id: str) -> str:
    for s in snapshot.get("surfaces") or []:
        if s["modelId"] == model_id:
            return s["name"]
    return model_id


def _model_short(snapshot: dict, model_id: str) -> str:
    for s in snapshot.get("surfaces") or []:
        if s["modelId"] == model_id:
            return s.get("shortName") or model_short_name(model_id, s.get("name") or model_id)
    return model_short_name(model_id)


def _response_map(snapshot: dict) -> dict[str, dict]:
    return {r["modelId"]: r for r in snapshot.get("responses") or []}


def _source_types(snapshot: dict, responses: list[dict] | None = None) -> dict:
    """지역 응답 citations[]의 도메인 유형 집계(항목 단위)."""
    responses = responses if responses is not None else snapshot.get("responses") or []
    counts: dict[str, int] = {}
    domains: dict[str, dict[str, int]] = {}
    domain_surfaces: dict[str, dict[str, set]] = {}
    total = 0
    for r in responses:
        if r.get("status") not in (None, "ok"):
            continue
        ents = r.get("entities") or []
        for c in r.get("citations") or []:
            t = _cit_type(snapshot, c, ents)
            d = c.get("domain") or "unknown"
            counts[t] = counts.get(t, 0) + 1
            domains.setdefault(t, {})
            domains[t][d] = domains[t].get(d, 0) + 1
            domain_surfaces.setdefault(t, {}).setdefault(d, set()).add(_model_short(snapshot, r["modelId"]))
            total += 1
    rows = []
    for t, cnt in counts.items():
        top = sorted(domains[t].items(), key=lambda kv: (-kv[1], kv[0]))[:4]
        rows.append({
            "type": t,
            "label": type_label(t),
            "hint": TYPE_HINTS.get(t, ""),
            "color": TYPE_COLORS.get(t, "#64748B"),
            "count": cnt,
            "total": total,
            "pct": _pct(cnt, total),
            "share": (cnt / total) if total else 0.0,
            "topDomains": [
                {"domain": d, "count": n, "surfaces": sorted(domain_surfaces[t][d])} for d, n in top
            ],
        })
    order = list(TYPE_LABELS.keys())
    rows.sort(key=lambda x: (-x["count"], order.index(x["type"]) if x["type"] in order else 99))
    return {"total": total, "rows": rows}


def _per_surface_channels(snapshot: dict, overall_source: dict) -> dict[str, dict]:
    """AI 서비스별 이번 주 인용의 채널 유형 점유율. 인용이 없으면 전체 인용 유형 비율로 대체(표시함)."""
    out: dict[str, dict] = {}
    overall_total = overall_source.get("total") or 0
    for r in snapshot.get("responses") or []:
        mid = r["modelId"]
        counts: dict[str, int] = {}
        doms: dict[str, dict[str, int]] = {}
        total = 0
        ents = r.get("entities") or []
        for c in r.get("citations") or []:
            t = _cit_type(snapshot, c, ents)
            d = c.get("domain") or "unknown"
            counts[t] = counts.get(t, 0) + 1
            doms.setdefault(t, {})
            doms[t][d] = doms[t].get(d, 0) + 1
            total += 1
        fallback = False
        if total == 0 and overall_total:
            fallback = True
            for row in overall_source["rows"]:
                counts[row["type"]] = row["count"]
                doms[row["type"]] = {td["domain"]: td["count"] for td in row["topDomains"]}
            total = overall_total
        channels = []
        for t, cnt in counts.items():
            top = sorted(doms.get(t, {}).items(), key=lambda kv: (-kv[1], kv[0]))[:3]
            channels.append({
                "type": t,
                "label": type_label(t),
                "color": TYPE_COLORS.get(t, "#64748B"),
                "count": cnt,
                "total": total,
                "pct": _pct(cnt, total),
                "share": (cnt / total) if total else 0.0,
                "topDomains": [{"domain": d, "count": n} for d, n in top],
                "fallback": fallback,
            })
        channels.sort(key=lambda x: (-x["count"], -x["share"]))
        out[mid] = {"channels": channels, "totalCitations": sum(1 for _ in r.get("citations") or []), "fallback": fallback}
    return out


def _risers(snapshot: dict, exclude_id: str | None = None) -> tuple[list[dict], list[dict]]:
    weeks = snapshot.get("historyWeeks") or []
    history = snapshot.get("history") or []
    if not weeks or not history:
        return [], []
    names = {r["id"]: r["name"] for r in snapshot.get("rankings") or []}
    names.update(snapshot.get("historyNames") or {})
    by_entity: dict[str, dict[str, int | None]] = {}
    for block in history:
        w = block.get("weekStart")
        for eid, rk in (block.get("ranks") or {}).items():
            by_entity.setdefault(eid, {})[w] = rk
    w0, wt = weeks[0], weeks[-1]
    rows = []
    for eid, pts in by_entity.items():
        if eid == exclude_id:
            continue
        old = pts.get(w0)
        new = pts.get(wt)
        if old is None and new is None:
            continue
        if old is None:
            rows.append({"entityId": eid, "name": names.get(eid, eid), "rankOld": None, "rankNew": new,
                         "delta": None, "riseRate": None, "state": "new", "spark": [pts.get(w) for w in weeks]})
            continue
        if new is None:
            rows.append({"entityId": eid, "name": names.get(eid, eid), "rankOld": old, "rankNew": None,
                         "delta": None, "riseRate": None, "state": "out", "spark": [pts.get(w) for w in weeks]})
            continue
        delta = old - new
        rate = _round1(delta / old * 100) if old > 0 else None
        rows.append({"entityId": eid, "name": names.get(eid, eid), "rankOld": old, "rankNew": new,
                     "delta": delta, "riseRate": rate, "state": "rising" if delta > 0 else "flat",
                     "spark": [pts.get(w) for w in weeks]})
    rising = [r for r in rows if r["state"] == "rising" and r["rankNew"] is not None and r["rankNew"] <= 50]
    rising.sort(key=lambda r: (-(r["delta"] or 0), -(r["riseRate"] or 0), r["rankNew"] or 999))
    return rising, rows


def _charts(snapshot: dict, our_id: str, rankings_by_id: dict) -> dict:
    """4주 순위 추이 시리즈(상위 3 + 우리 브랜드)."""
    weeks = snapshot.get("historyWeeks") or []
    history = snapshot.get("history") or []
    names = {r["id"]: r["name"] for r in snapshot.get("rankings") or []}
    names.update(snapshot.get("historyNames") or {})
    top_ids = [r["id"] for r in (snapshot.get("rankings") or []) if r.get("rank") in (1, 2, 3)]
    series_ids = [eid for eid in top_ids if eid != our_id]
    if our_id and not any(r["id"] == our_id and r.get("rank") in (1, 2, 3) for r in snapshot.get("rankings") or []):
        series_ids.append(our_id)
    points = {eid: {} for eid in series_ids}
    for block in history:
        w = block.get("weekStart")
        for eid in series_ids:
            points[eid][w] = (block.get("ranks") or {}).get(eid)
    colors = ["#0F766E", "#1D4ED8", "#D97706", "#E11D48"]
    series = []
    for i, eid in enumerate(series_ids):
        row = rankings_by_id.get(eid)
        series.append({
            "id": eid,
            "name": names.get(eid, eid),
            "isOur": eid == our_id,
            "color": "#E11D48" if eid == our_id else colors[i % 3],
            "currentRank": row.get("rank") if row else None,
            "values": [points[eid].get(w) for w in weeks],
        })
    return {"weeks": weeks, "series": series}


def derive_diagnosis(snapshot: dict, brand_id: str | None = None) -> dict:
    """스냅샷 + 브랜드 id → 화면·API가 쓰는 진단 모델."""
    brand_id = brand_id or snapshot.get("ourBrandId")
    rows = [{**r, "score": _score1(r.get("score"))} for r in snapshot.get("rankings") or []]
    rows_sorted = sorted(rows, key=lambda r: (r.get("rank") if r.get("rank") is not None else 9999))
    rankings_by_id = {r["id"]: r for r in rows}
    extra = {b["id"]: {**b, "score": _score1(b.get("score"))} for b in snapshot.get("extraBrands") or []}
    if brand_id in rankings_by_id:
        brand = dict(rankings_by_id[brand_id])
    elif brand_id in extra:
        brand = dict(extra[brand_id])
    else:
        raise KeyError(f"unknown brand: {brand_id}")

    surfaces_in = _ordered_surfaces(snapshot)
    responses = snapshot.get("responses") or []
    resp_map = _response_map(snapshot)
    trials_per_model = int((snapshot.get("cells4w") or {}).get("trialsPerModel") or 4)
    trials_total = trials_per_model * len(surfaces_in)
    our_cells_in = (snapshot.get("cells4w") or {}).get("ourCells") or {}
    # 스냅샷의 ourCells는 대표 브랜드 것만 실측 분포다. 다른 브랜드를 고른 경우(순위권 밖 예시 등)는
    # 언급 총량을 우선 사용하고, 모델별 분포가 없으면 이번 주 등장 여부만 반영한다.
    if brand_id == snapshot.get("ourBrandId"):
        our_cells = {s["modelId"]: int(our_cells_in.get(s["modelId"], 0)) for s in surfaces_in}
    else:
        total_m = int(brand.get("mentions4w") or 0)
        our_cells = {s["modelId"]: 0 for s in surfaces_in}
        if total_m:
            seen = [s["modelId"] for s in surfaces_in
                    if any(e.get("id") == brand_id for e in (resp_map.get(s["modelId"], {}).get("entities") or []))]
            targets = seen or [s["modelId"] for s in surfaces_in]
            for i in range(total_m):
                our_cells[targets[i % len(targets)]] = min(trials_per_model, our_cells[targets[i % len(targets)]] + 1)
    mentions4w = int(brand.get("mentions4w") if brand.get("mentions4w") is not None else sum(our_cells.values()))
    mention_rate = (mentions4w / trials_total) if trials_total else None

    rank = brand.get("rank")
    score = brand.get("score")
    prev = brand.get("previousRank")
    if rank is None:
        rank_state = "out_of_rank"
    elif prev is None:
        rank_state = "new_entrant"
    else:
        rank_state = "ranked"
    rank_delta_1w = (prev - rank) if (prev is not None and rank is not None) else None

    # 목표 순위(기본 10위). 이미 10위 안이면 바로 위 순위와 격차를 본다.
    rank10 = next((r for r in rows_sorted if r.get("rank") == 10), None)
    rank1 = next((r for r in rows_sorted if r.get("rank") == 1), None)
    target = None
    target_mode = "gap_to_10"
    if rank is None or rank > 10:
        target = rank10
        target_mode = "out_of_rank" if rank is None else "gap_to_10"
    elif rank == 10:
        target = next((r for r in rows_sorted if r.get("rank") == 9), None)
        target_mode = "in_top10"
    else:
        target = next((r for r in rows_sorted if r.get("rank") == rank - 1), None)
        target_mode = "in_top10"
    gap_score = None
    if target is not None and target.get("score") is not None and score is not None:
        gap_score = _round1(target["score"] - score)
    gap_mentions = None
    if target is not None and target.get("mentions4w") is not None:
        gap_mentions = int(target["mentions4w"]) - mentions4w

    # 이번 주 AI별 등장 여부
    mentioned_week: set[str] = set()
    for r in responses:
        if r.get("status") in (None, "ok") and any(e.get("id") == brand_id for e in r.get("entities") or []):
            mentioned_week.add(r["modelId"])

    overall_source = _source_types(snapshot)
    channels_by_model = _per_surface_channels(snapshot, overall_source)

    surfaces = []
    for s in surfaces_in:
        mid = s["modelId"]
        m_mentions = our_cells.get(mid, 0)
        rate = (m_mentions / trials_per_model) if trials_per_model else None
        mentioned = mid in mentioned_week
        surfaces.append({
            "modelId": mid,
            "name": s["name"],
            # B5 잔여: shortName 이 비어 있어도 영문 전체 이름이 아니라 한국어 짧은 이름으로 채운다
            "shortName": s.get("shortName") or model_short_name(mid, s.get("name") or mid),
            "provider": s.get("provider"),
            "weight": float(s.get("weight", 0)),
            "weightPct": _round1(float(s.get("weight", 0)) * 100),
            "trials4w": trials_per_model,
            "mentions4w": m_mentions,
            "rate4w": rate,
            "ratePct": _pct(m_mentions, trials_per_model),
            "mentionedThisWeek": mentioned,
            "missing": not mentioned,
        })
    surface_by_id = {s["modelId"]: s for s in surfaces}
    missing_surfaces = sorted([s for s in surfaces if s["missing"]], key=lambda s: (-s["weight"], -s["rate4w"]))
    mentioned_surfaces = [s for s in surfaces if not s["missing"]]

    # 6 AI 언급 지도: 상위 3 + 우리 브랜드
    top3 = [r for r in rows_sorted if r.get("rank") in (1, 2, 3)]
    display_rows = list(top3)
    if not any(r["id"] == brand_id for r in top3):
        display_rows.append({"id": brand_id, "name": brand["name"], "rank": rank, "score": score, "mentions4w": mentions4w})
    presence_rows = []
    for r in display_rows:
        cells = []
        cnt = 0
        for s in surfaces:
            present = any(e.get("id") == r["id"] for e in (resp_map.get(s["modelId"], {}).get("entities") or []))
            cells.append({"modelId": s["modelId"], "present": present})
            cnt += 1 if present else 0
        presence_rows.append({
            "id": r["id"], "name": r["name"], "rank": r.get("rank"), "score": r.get("score"),
            "mentions4w": r.get("mentions4w"), "isOur": r["id"] == brand_id, "cells": cells,
            "presenceCount": cnt, "surfaceTotal": len(surfaces),
        })
    top3_counts = [p["presenceCount"] for p in presence_rows if not p["isOur"]][:3]
    our_presence_count = next((p["presenceCount"] for p in presence_rows if p["isOur"]), 0)
    if top3_counts and len(set(top3_counts)) == 1:
        top3_txt = f"{top3_counts[0]}곳"
    else:
        top3_txt = "·".join(str(c) for c in top3_counts) + "곳"
    insight = f"1~3위는 {len(surfaces)}곳 중 {top3_txt}에서 불렀고, 우리는 {our_presence_count}곳 · 4주 {mentions4w}/{trials_total}"

    risers, all_moves = _risers(snapshot, exclude_id=brand_id)

    # 급상승 경쟁사 상위 3 (상승률 50% 이상이면 강조)
    top_risers = []
    for r in risers[:3]:
        r2 = dict(r)
        r2["hot"] = (r.get("riseRate") or 0) >= 50
        top_risers.append(r2)

    diagnosis = {
        "weekStart": snapshot.get("weekStart"),
        "weekLabel": snapshot.get("weekLabel"),
        "methodologyVersion": snapshot.get("methodologyVersion"),
        "source": snapshot.get("source", "GenRank.com"),
        "dataOrigin": snapshot.get("dataOrigin"),
        "isExample": snapshot.get("isExample", True),
        "region": snapshot.get("region"),
        "category": snapshot.get("category"),
        "question": snapshot.get("question"),
        "districtTotal": snapshot.get("districtTotal"),
        "surfaces": surfaces,
        "surfaceById": surface_by_id,
        "missingSurfaces": missing_surfaces,
        "mentionedSurfaces": mentioned_surfaces,
        "missingCount": len(missing_surfaces),
        "mentionedThisWeekCount": len(mentioned_surfaces),
        "brand": {
            "id": brand_id, "name": brand["name"], "initial": (brand["name"][:2] if brand["name"] else "?"),
            "isDemoBrand": bool(brand.get("isDemoBrand", False)),
            "rankState": rank_state, "rank": rank, "score": score, "previousRank": prev,
            "rankDelta1w": rank_delta_1w, "rankDeltaLabel": format_rank_delta(prev, rank),
            "mentions4w": mentions4w, "trials4w": trials_total, "mentionRate4w": mention_rate,
            "mentionRatePct": format_pct(mention_rate), "scoreLabel": format_score(score),
            "rankLabel": f"#{rank}" if rank is not None else "순위권 밖",
        },
        "target": {
            "mode": target_mode,
            "rank": target.get("rank") if target else None,
            "label": f"{target.get('rank')}위까지" if target else "10위",
            "id": target.get("id") if target else None,
            "name": target.get("name") if target else None,
            "score": target.get("score") if target else None,
            "mentions4w": target.get("mentions4w") if target else None,
            "mentionRate4w": ((target.get("mentions4w") / trials_total) if target and target.get("mentions4w") is not None and trials_total else None),
            "mentionRatePct": format_pct((target.get("mentions4w") / trials_total) if target and target.get("mentions4w") is not None and trials_total else None),
        },
        "rank1": {
            "id": rank1.get("id") if rank1 else None, "name": rank1.get("name") if rank1 else None,
            "rank": 1 if rank1 else None, "score": rank1.get("score") if rank1 else None,
            "mentions4w": rank1.get("mentions4w") if rank1 else None,
            "mentionRate4w": ((rank1.get("mentions4w") / trials_total) if rank1 and rank1.get("mentions4w") is not None and trials_total else None),
            "mentionRatePct": format_pct((rank1.get("mentions4w") / trials_total) if rank1 and rank1.get("mentions4w") is not None and trials_total else None),
        },
        "rank10": {
            "id": rank10.get("id") if rank10 else None, "name": rank10.get("name") if rank10 else None,
            "rank": 10 if rank10 else None, "score": rank10.get("score") if rank10 else None,
            "mentions4w": rank10.get("mentions4w") if rank10 else None,
            "mentionRate4w": ((rank10.get("mentions4w") / trials_total) if rank10 and rank10.get("mentions4w") is not None and trials_total else None),
            "mentionRatePct": format_pct((rank10.get("mentions4w") / trials_total) if rank10 and rank10.get("mentions4w") is not None and trials_total else None),
        },
        "gapScore": gap_score,
        "gapScoreLabel": ("0" if gap_score == 0 else format_score(gap_score)) if gap_score is not None else DASH,
        "gapMentions": gap_mentions,
        "gapMentionsLabel": (
            f"{gap_mentions}답변" if (gap_mentions is not None and gap_mentions > 0)
            else (f"언급 우위 +{abs(gap_mentions)}답변" if (gap_mentions is not None and gap_mentions < 0) else ("동일" if gap_mentions == 0 else DASH))
        ),
        "ourCells": our_cells,
        "trialsPerModel": trials_per_model,
        "trialsTotal": trials_total,
        "presenceRows": presence_rows,
        "top3PresenceCounts": top3_counts,
        "ourPresenceCount": our_presence_count,
        "insight": insight,
        "history": _charts(snapshot, brand_id, rankings_by_id),
        "risingCompetitors": top_risers,
        "allMoves": [m for m in (all_moves or []) if m["state"] != "flat"],
        "sourceTypes": overall_source["rows"],
        "sourceTypesTotal": overall_source["total"],
        "channelsByModel": channels_by_model,
        "rankingsTop": [{"id": r["id"], "name": r["name"], "rank": r.get("rank"), "score": r.get("score"),
                         "mentions4w": r.get("mentions4w")} for r in rows_sorted[:10]],
        "rankingRowsAll": rows_sorted,
        "nationalBenchmark": snapshot.get("nationalBenchmark"),
        "notes": snapshot.get("notes") or [],
        "warnings": [],
    }
    diagnosis["warnings"] = _warnings(rank_state, trials_total, gap_score, gap_mentions, target_mode, diagnosis)
    diagnosis["simulator"] = build_simulator(snapshot, diagnosis)
    diagnosis["actions"] = build_next_week_actions(diagnosis)
    # v4: 주간 1답변 역전 작전실 — 역전 타깃 · AI 불일치 인덱스 · 발견 3가지
    from .battle import attach_strategy
    attach_strategy(snapshot, diagnosis)
    return diagnosis


def _warnings(rank_state: str, trials_total: int, gap_score, gap_mentions, target_mode: str, diagnosis: dict | None) -> list[dict]:
    out: list[dict] = []
    if rank_state == "out_of_rank":
        out.append({"code": "out_of_rank", "text": "순위권 밖 — 전체 점수 대신 ‘순위권 밖’으로 표시하고 과장하지 않습니다."})
    if rank_state == "new_entrant":
        out.append({"code": "new_entrant", "text": "전주 비교 정보 없음 — 이전 주 순위 데이터가 없어 상승률을 계산하지 않습니다."})
    if 0 < trials_total < 8:
        out.append({"code": "low_sample", "text": f"표본이 적어 참고용이에요 (답변 {trials_total}개)"})
    if target_mode == "in_top10":
        out.append({"code": "in_top10", "text": "이미 10위 안 — 바로 위 순위와의 격차로 다음 목표를 안내합니다."})
    if diagnosis is not None and diagnosis.get("gapMentions") is not None and diagnosis["gapMentions"] <= 0 and diagnosis["brand"]["rank"] not in (None,):
        out.append({"code": "mentions_ahead", "text": "언급 수만으로는 순위가 정해지지 않아요. 점수는 AI 가중치와 언급 순서에 따라 달라집니다."})
    return out


def build_simulator(snapshot: dict, diagnosis: dict) -> dict:
    """1답변 역전 시뮬레이터 · AI × 채널 공략 우선순위."""
    surfaces = diagnosis["surfaces"]
    weights = [s["weight"] for s in surfaces]
    max_weight = max(weights) if weights else 1.0
    channels_by_model = diagnosis["channelsByModel"]
    missing_ids = [s["modelId"] for s in diagnosis["missingSurfaces"]]
    pool = [s for s in surfaces if s["modelId"] in missing_ids] or list(surfaces)
    combos = []
    for s in pool:
        mid = s["modelId"]
        deficit = 1.0 - (s["rate4w"] if s["rate4w"] is not None else 0.0)
        ch = channels_by_model.get(mid) or {"channels": [], "totalCitations": 0, "fallback": False}
        for c in ch["channels"]:
            eff = s["weight"] * deficit * c["share"]
            combos.append({
                "surfaceId": mid,
                "surfaceName": s["name"],
                "surfaceShort": s.get("shortName") or model_short_name(mid, s.get("name") or mid),
                "weight": s["weight"],
                "weightPct": s["weightPct"],
                "deficit": round(deficit, 4),
                "rate4wPct": s["ratePct"],
                "channelType": c["type"],
                "channelLabel": c["label"],
                "channelColor": c["color"],
                "share": c["share"],
                "sharePct": c["pct"],
                "count": c["count"],
                "channelTotal": c["total"],
                "fallback": c.get("fallback", False),
                "topDomains": c["topDomains"],
                "efficiency": round(eff, 5),
                "efficiencyScore": _round1(eff * 100),
                "missingThisWeek": s["missing"],
                "mentionedThisWeek": s["mentionedThisWeek"],
            })
    combos.sort(key=lambda x: (-x["efficiency"], -x["weight"], -x["count"], x["channelType"]))
    for i, c in enumerate(combos):
        c["rank"] = i + 1
    by_surface: dict[str, list[dict]] = {}
    for c in combos:
        by_surface.setdefault(c["surfaceId"], []).append(c)
    surface_cards = []
    for s in sorted(surfaces, key=lambda x: (-(x["weight"] * (1 - (x["rate4w"] or 0))), -x["weight"])):
        mid = s["modelId"]
        deficit = 1.0 - (s["rate4w"] if s["rate4w"] is not None else 0.0)
        priority = s["weight"] * deficit
        surface_cards.append({
            **s,
            "deficit": round(deficit, 4),
            "priority": round(priority, 5),
            "priorityScore": _round1(priority * 100),
            # B1: 화면·JS가 쓰는 채널 유형 목록(label·count·total·pct)을 넘긴다(콤보 딕셔너리 아님)
            "channels": ((channels_by_model.get(mid) or {}).get("channels") or [])[:4],
            "topChannel": (by_surface.get(mid) or [None])[0],
            "totalCitations": (channels_by_model.get(mid) or {}).get("totalCitations", 0),
            "fallback": (channels_by_model.get(mid) or {}).get("fallback", False),
        })
    target = diagnosis["target"]
    our = diagnosis["brand"]
    per_mention_target = None
    if target.get("score") is not None and target.get("mentions4w"):
        per_mention_target = target["score"] / max(int(target["mentions4w"]), 1)
    return {
        "formula": "역전 효율 = AI 가중치 × (1 − 우리 4주 언급률) × 해당 AI 인용 중 채널 유형 점유율",
        "disclaimer": "본 서비스의 참고 지표이며 GenRank.com 공식 점수가 아닙니다. 점수는 같은 카테고리·같은 주 안에서만 비교합니다.",
        "combos": combos[:8],
        "combosAll": combos,
        "surfaceCards": surface_cards,
        "maxWeight": max_weight,
        "perMentionTarget": round(per_mention_target, 3) if per_mention_target is not None else None,
        "target": target,
        "our": {"id": our["id"], "rank": our["rank"], "score": our["score"], "mentions4w": our["mentions4w"],
                "trials4w": our["trials4w"], "scoreLabel": our["scoreLabel"]},
        "missingCount": diagnosis["missingCount"],
        "baseline": {
            "gapScore": diagnosis["gapScore"],
            "gapMentions": diagnosis["gapMentions"],
            "targetScore": target.get("score"),
            "targetMentions": target.get("mentions4w"),
            "targetName": target.get("name"),
            "targetRank": target.get("rank"),
        },
    }


def simulate(snapshot: dict, diagnosis: dict, surface_id: str, extra: int = 1) -> dict:
    """선택한 AI에서 답변 k개를 추가로 확보했을 때의 언급·점수 추정."""
    sim = diagnosis["simulator"]
    cards = {c["modelId"]: c for c in sim["surfaceCards"]}
    if surface_id not in cards:
        surface_id = sim["surfaceCards"][0]["modelId"] if sim["surfaceCards"] else None
    s = cards[surface_id]
    k = max(1, min(int(extra or 1), 5))
    trials_m = s["trials4w"]
    old_m = s["mentions4w"]
    new_m = min(trials_m, old_m + k)
    added = new_m - old_m
    total_old = diagnosis["brand"]["mentions4w"]
    total_new = total_old + added
    trials_total = diagnosis["trialsTotal"]
    new_rate = (total_new / trials_total) if trials_total else None

    our_score = diagnosis["brand"]["score"]
    target_score = diagnosis["target"].get("score")
    max_w = sim["maxWeight"] or 1.0
    estimated_gain = None
    projected = None
    if our_score is not None and sim.get("perMentionTarget") is not None and added > 0:
        estimated_gain = _round1(sim["perMentionTarget"] * (s["weight"] / max_w) * added)
        projected = _round1(our_score + estimated_gain)
    gap_after = None
    beats = None
    if projected is not None and target_score is not None:
        gap_after = _round1(max(0.0, target_score - projected))
        beats = projected >= target_score
    new_missing = sim["missingCount"] - (1 if s["missing"] else 0)
    return {
        "surfaceId": surface_id,
        "surfaceName": s["name"],
        "surfaceShort": s.get("shortName") or model_short_name(surface_id, s.get("name") or surface_id),
        "weight": s["weight"],
        "weightPct": s["weightPct"],
        "extraRequested": k,
        "added": added,
        "capped": added < k,
        "trialsPerModel": trials_m,
        "surfaceOldMentions": old_m,
        "surfaceNewMentions": new_m,
        "surfaceOldRatePct": _pct(old_m, trials_m),
        "surfaceNewRatePct": _pct(new_m, trials_m),
        "totalOldMentions": total_old,
        "totalNewMentions": total_new,
        "trialsTotal": trials_total,
        "oldRatePct": _pct(total_old, trials_total),
        "newRatePct": _pct(total_new, trials_total),
        "estimatedGain": estimated_gain,
        "ourScore": our_score,
        "projectedScore": projected,
        "targetScore": target_score,
        "targetName": diagnosis["target"].get("name"),
        "targetRank": diagnosis["target"].get("rank"),
        "gapAfter": gap_after,
        "beatsTarget": beats,
        "newMissingCount": new_missing,
        "wasMissing": s["missing"],
        "channels": s["channels"][:3],
        "fallback": s["fallback"],
        "disclaimer": sim["disclaimer"],
        "formula": sim["formula"],
    }


def build_next_week_actions(diagnosis: dict) -> list[dict]:
    """누락 AI·인용 출처 유형·급상승 경쟁사를 조합한 결정적 체크리스트(최대 5개)."""
    sim = diagnosis["simulator"]
    combos = sim["combosAll"]
    actions: list[dict] = []
    used_surfaces: set[str] = set()
    used_types: set[str] = set()

    def add(title: str, detail: str, basis: str, kind: str):
        actions.append({"title": title, "detail": detail, "basis": basis, "kind": kind})

    # ① 상위 누락 AI 1순위: 이 AI에서 가장 많이 인용된 채널
    for c in combos:
        if len(actions) >= 2:
            break
        if c["surfaceId"] in used_surfaces:
            continue
        doms = ", ".join(d["domain"] for d in c["topDomains"][:2]) or c["channelLabel"]
        used_surfaces.add(c["surfaceId"])
        used_types.add(c["channelType"])
        fallback_note = " (전체 인용 유형 기준)" if c["fallback"] else ""
        add(
            # B5 잔여: 체크리스트에는 영문 전체 모델명이 아니라 한국어 짧은 이름을 표시한다
            f"{c.get('surfaceShort') or model_short_name(c['surfaceId'], c.get('surfaceName') or '')} 공략 — {c['channelLabel']}",
            f"가중치 {c['weightPct']}% · 이번 주 이 AI 인용 중 {c['count']}/{c['channelTotal']}건({c['sharePct']}%){fallback_note}. 근거 도메인: {doms}",
            f"가중치 {c['weight']:.2f} × 언급 결손 {int(round(c['deficit']*100))}% × 채널 점유 {c['sharePct']}% → 효율 {c['efficiencyScore']}",
            "ai_channel",
        )

    # ② 출처 유형 상위(리뷰·중개 / 지역 전문) 프로필·콘텐츠 보강
    region_name = (diagnosis.get("region") or {}).get("nameKo", "지역")
    for row in diagnosis["sourceTypes"]:
        if len(actions) >= 4:
            break
        if row["type"] in used_types:
            continue
        doms = ", ".join(d["domain"] for d in row["topDomains"][:3])
        add(
            f"{row['label']} 채널 보강",
            f"이번 주 {region_name} 응답 인용 {row['count']}/{row['total']}건({row['pct']}%). 상위 도메인: {doms}",
            f"응답 인용 유형 점유율 {row['pct']}%",
            "source_type",
        )
        used_types.add(row["type"])

    # ③ 급상승 경쟁사 경고(상승률 50% 이상이면 강조)
    hot = [r for r in diagnosis["risingCompetitors"] if r.get("hot")]
    if hot:
        r = hot[0]
        add(
            f"급상승 경쟁사 벤치마크: {r['name']}",
            f"{r['rankOld']}위 → {r['rankNew']}위 (+{r['delta']}, {r['riseRate']}%). 어떤 채널로 올라왔는지 처방전 ③·④와 같은 기준으로 점검하세요.",
            f"최근 4주 순위 변화 {r['rankOld']}→{r['rankNew']}",
            "riser",
        )
    elif diagnosis["risingCompetitors"]:
        r = diagnosis["risingCompetitors"][0]
        add(
            f"경쟁사 추이 확인: {r['name']}",
            f"{r['rankOld']}위 → {r['rankNew']}위 (+{r['delta']}, {r['riseRate']}%)",
            "최근 4주 순위 변화",
            "riser",
        )

    # ④ 자사 홈페이지 구조화(공식 홈페이지 인용이 있을 때만)
    official = next((row for row in diagnosis["sourceTypes"] if row["type"] == "official"), None)
    if official and len(actions) < 5 and "official" not in used_types:
        doms = ", ".join(d["domain"] for d in official["topDomains"][:3])
        add(
            "자사 홈페이지 구조화",
            f"진료 항목·위치·예약 정보를 구조화해 AI가 인용하기 쉽게 정리. 이번 주 인용 도메인: {doms}",
            f"자사 홈페이지 인용 {official['count']}/{official['total']}건({official['pct']}%)",
            "official",
        )
    return actions[:5]


def prescription_number(snapshot: dict, brand_id: str) -> str:
    region = snapshot["region"]
    code = region["nameKo"].replace(" ", "")
    code_en = {"서초구": "SEOCHO", "강남구": "GANGNAM", "마포구": "MAPO", "용산구": "YONGSAN"}.get(code)
    if not code_en:
        code_en = hashlib.sha1(region["id"].encode()).hexdigest()[:6].upper()
    seq = int(hashlib.sha1(f"{region['id']}:{snapshot['category']['key']}:{brand_id}".encode()).hexdigest(), 16) % 900 + 100
    return f"{snapshot.get('weekLabel')}-{code_en}-{seq:03d}"


def derive_prescription(snapshot: dict, brand_id: str | None = None) -> dict:
    d = derive_diagnosis(snapshot, brand_id)
    d["prescriptionNo"] = prescription_number(snapshot, d["brand"]["id"])
    return d
