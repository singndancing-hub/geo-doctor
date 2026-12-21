"""GENRANK_API_KEY 가 설정됐을 때 서버 측에서 GenRank API v2 실데이터를 호출해
데모 스냅샷과 같은 스키마의 스냅샷을 만든다.

사용 엔드포인트(모두 서버에서만 호출):
  GET /regions
  GET /models?scope=regional
  GET /categories/{key}/questions?region_id=
  GET /questions/{slug}/results?region_id=
  GET /questions/{slug}/history?region_id=&weeks=5 [&entity=]
  GET /entities/search?q=&region_id=
  GET /entities/{id}/overview?region_id=
  GET /categories/{key}/citations?limit=50&urls=0
  GET /categories/{key}/matrix?limit=10
  GET /runs?scope=regional&weeks=2 · GET /methodology

API v2 스키마 메모(실서버 검수 확인):
  - /regions 의 regions[].id 는 UUID 이고 parent_id 도 UUID 다. region_id 쿼리는 이 UUID 를
    요구하므로(slug 를 넣으면 400 UNKNOWN_REGION) 모든 호출에 reg["id"](UUID)를 넘긴다.
  - /questions/{slug}/history 는 real API v2 에서 per-model 포인트(model_id != null)만 주고
    교차 모델 순위 포인트(model_id == null)는 과거 런에만 있을 수 있다. 따라서 최신 주
    순위는 history.entities 순서(1~10위)로 보완하고, 전주 비교가 없으면 previousRank=None
    으로 두어 화면에서 "전주 비교 정보 없음"으로 표시한다.
  - cells_4w 에는 패널 외 모델이 섞일 수 있어 패널(surfaces) 6개 모델만 집계한다.
  - overview 의 score 는 10.317 같은 생값이므로 소수점 1자리로 반올림해 저장한다.
"""
from __future__ import annotations

from datetime import datetime, timezone, timedelta

from .genrank_client import GenRankClient, GenRankError
from .labels import iso_week_label, model_short_name

KST = timezone(timedelta(hours=9))

REGION_SUFFIXES = ("특별시", "광역시", "특별자치시", "특별자치도", "도")


def _strip_region_suffix(name: str | None) -> str:
    pn = name or ""
    for suf in REGION_SUFFIXES:
        if pn.endswith(suf):
            return pn[: -len(suf)]
    return pn


def _region_prefix(parent: dict | None) -> str:
    if not parent:
        return ""
    pn = _strip_region_suffix(parent.get("name_ko"))
    return (pn + " ") if pn else ""


def _score1(v) -> float | None:
    """overview 점수 생값(예: 10.317)을 소수점 1자리로 반올림한다(B6)."""
    if v is None:
        return None
    try:
        return round(float(v), 1)
    except (TypeError, ValueError):
        return None


def _surfaces_from_models(models_resp: dict) -> list[dict]:
    surfaces = []
    for i, m in enumerate(models_resp.get("models") or []):
        mid = m.get("model_id")
        surfaces.append({
            "modelId": mid,
            "name": m.get("name") or mid,
            "shortName": model_short_name(mid, m.get("name") or mid),
            "provider": m.get("provider"),
            "weight": float(m.get("weight") or 0),
            "displayOrder": i + 1,
        })
    return surfaces


def _region_obj(reg: dict, regions_resp: dict | None = None) -> dict:
    parent = None
    if regions_resp:
        parent = next((r for r in regions_resp.get("regions") or [] if r.get("id") == reg.get("parent_id")), None)
    pfx = _region_prefix(parent)
    return {
        "id": reg.get("slug") or reg.get("id"), "slug": reg.get("slug"), "apiId": reg.get("id"),
        "nameKo": reg.get("name_ko"), "fullName": pfx + (reg.get("name_ko") or ""),
        "level": reg.get("level"), "parentId": reg.get("parent_id"),
    }


def _nearby_regions(regions_resp: dict, category_key: str, exclude_id: str, limit: int = 3,
                    parent_id: str | None = None) -> list[dict]:
    """같은 상위 지역(시·도)의 공개된 이웃 지역. exclude_id 는 UUID, parent_id 도 UUID."""
    out = []
    regions = regions_resp.get("regions") or []
    parent = next((r for r in regions if r.get("id") == parent_id), None) if parent_id else None
    pn = _region_prefix(parent)
    for r in regions:
        rid = r.get("id")
        if rid == exclude_id or (r.get("slug") and r.get("slug") == exclude_id):
            continue
        if parent_id and r.get("parent_id") != parent_id:
            continue
        for leaf in r.get("leaves") or []:
            if leaf.get("key") == category_key and leaf.get("published"):
                out.append({"id": r.get("slug") or rid, "apiId": rid,
                            "nameKo": pn + (r.get("name_ko") or ""),
                            "categoryKey": category_key, "categoryName": category_key})
                break
        if len(out) >= limit:
            break
    return out


def _unpublished_snapshot(region_id: str, category_key: str, region_obj: dict, category_obj: dict,
                          surfaces: list[dict], nearby: list[dict], week_start: str, methodology: str,
                          gate: dict | None = None) -> dict:
    return {
        "schemaVersion": "geo-doctor-1", "source": "GenRank.com", "language": "ko",
        "weekStart": week_start, "weekLabel": iso_week_label(week_start),
        "methodologyVersion": methodology, "generatedAt": datetime.now(KST).isoformat(timespec="seconds"),
        "isExample": False, "dataOrigin": "live-api", "published": False,
        "region": region_obj, "category": category_obj,
        "question": {"slug": f"{category_key}--{region_id}", "text": "", "gate": gate or {"published": False}},
        "districtTotal": None, "surfaces": surfaces, "rankings": [], "historyWeeks": [],
        "historyNames": {}, "history": [], "responses": [], "cells4w": {"trialsPerModel": 4, "ourBrandId": None, "ourCells": {}},
        "ourBrandId": None, "extraBrands": [], "nationalBenchmark": None, "domainTypes": {},
        "nearbyRegions": nearby, "notes": ["GenRank API v2 응답 기준: 이 지역·업종은 아직 게시 전입니다."],
    }


def _overview_mentions(ov: dict, question_slug: str) -> int | None:
    for q in ov.get("questions") or []:
        if q.get("slug") == question_slug:
            total = 0
            any_model = False
            for m in q.get("models") or []:
                if m.get("mentions") is not None:
                    total += int(m["mentions"])
                    any_model = True
            return total if any_model else None
    return None


def _overview_region_row(ov: dict, region_id: str, category_key: str,
                         region_uuid: str | None = None) -> dict | None:
    """overview.regions[] 에서 해당 지역·업종 행을 찾는다. region_id(UUID)와 region_slug 모두 허용."""
    ids = {x for x in (region_id, region_uuid) if x}
    for r in ov.get("regions") or []:
        if r.get("category_key") != category_key:
            continue
        if r.get("region_id") in ids or r.get("region_slug") in ids:
            return r
    return None


def build_snapshot_from_api(
    client: GenRankClient,
    region_id: str,
    category_key: str,
    brand_name: str | None = None,
    our_brand_id_hint: str | None = None,
    week: str | None = None,
) -> dict:
    """API 응답을 데모 스냅샷과 같은 정규화 스키마로 변환한다."""
    models_resp = client.get("/models", {"scope": "regional"})
    surfaces = _surfaces_from_models(models_resp)
    week_now = datetime.now(KST).date().isoformat()
    methodology = "—"
    try:
        meth = client.get("/methodology")
        methodology = (meth.get("current") or {}).get("version") or methodology
    except GenRankError:
        pass

    regions_resp = client.get("/regions")
    reg = next((r for r in regions_resp.get("regions") or [] if region_id in (r.get("id"), r.get("slug"))), None)
    if reg is None:
        raise GenRankError(f"unknown region {region_id}", status=400, code="UNKNOWN_REGION")
    region_obj = _region_obj(reg, regions_resp)
    reg_uuid = reg.get("id")          # API v2 region_id 쿼리용 UUID (B2)
    region_slug = reg.get("slug") or region_id
    leaf = next((l for l in reg.get("leaves") or [] if l.get("key") == category_key), None)

    cat_detail = {}
    try:
        cat_detail = client.get(f"/categories/{category_key}").get("category") or {}
    except GenRankError:
        pass
    category_obj = {
        "key": category_key, "nameKo": cat_detail.get("name_ko") or category_key,
        "questions": cat_detail.get("questions"), "regionalQuestions": cat_detail.get("regional_questions"),
        "brands": cat_detail.get("brands"),
    }

    q_resp = client.get(f"/categories/{category_key}/questions", {"region_id": reg_uuid, "limit": 200})
    questions = q_resp.get("questions") or []
    question = next((q for q in questions if q.get("region_id") == reg_uuid and q.get("status") == "active"), None) \
        or next((q for q in questions if q.get("status") == "active"), None)
    if question is None or leaf is None or not leaf.get("published") or not (question.get("gate") or {}).get("published"):
        nearby = _nearby_regions(regions_resp, category_key, reg_uuid, parent_id=reg.get("parent_id"))
        return _unpublished_snapshot(region_slug, category_key, region_obj, category_obj, surfaces, nearby,
                                     week or week_now, methodology, (question or {}).get("gate"))

    slug = question["slug"]
    results = client.get(f"/questions/{slug}/results", {"region_id": reg_uuid, "week": week})
    week_start = results.get("week_start") or week or week_now
    week_label = iso_week_label(week_start)
    methodology = results.get("methodology_version") or methodology
    resp_models = {m.get("model_id"): m for m in results.get("models") or []}
    # results.models 가중치가 /models 와 다를 수 있어 결과 응답의 가중치를 우선
    for s in surfaces:
        m = resp_models.get(s["modelId"])
        if m and m.get("weight") is not None:
            s["weight"] = float(m["weight"])
            s["name"] = m.get("name") or s["name"]
            s["shortName"] = model_short_name(s["modelId"], s["name"])

    # 응답 정규화
    responses = []
    for r in results.get("responses") or []:
        responses.append({
            "modelId": r.get("model_id"),
            "status": r.get("status") or "ok",
            "entities": [{"id": e.get("id"), "slug": e.get("slug"), "name": e.get("name"), "rank": e.get("rank")}
                         for e in r.get("entities") or []],
            "citations": [{"url": c.get("url"), "domain": c.get("domain"), "title": c.get("title"), "type": c.get("type")}
                          for c in r.get("citations") or []],
        })

    # 4주 셀 — 패널 6개 모델만 집계(B4). 응답에 섞인 패널 외 모델은 무시한다.
    panel_ids = {s["modelId"] for s in surfaces}
    cells_raw = ((results.get("cells_4w") or {}).get("cells")) or []
    cells_panel = [c for c in cells_raw if c.get("model_id") in panel_ids]
    trials_per_model = None
    for c in cells_panel:
        if c.get("trials"):
            trials_per_model = int(c["trials"])
            break
    trials_per_model = trials_per_model or 4
    entity_mentions: dict[str, int] = {}
    entity_cells: dict[str, dict[str, int]] = {}
    for c in cells_panel:
        eid = c.get("entity_id")
        mid = c.get("model_id")
        entity_mentions[eid] = entity_mentions.get(eid, 0) + int(c.get("mentions") or 0)
        entity_cells.setdefault(eid, {})[mid] = int(c.get("mentions") or 0)

    # 우리 브랜드 id 확인 (지역 스코프 검색)
    our_id = our_brand_id_hint
    our_name = brand_name
    if brand_name:
        try:
            search = client.get("/entities/search", {"q": brand_name[:100], "region_id": reg_uuid, "limit": 20})
            cands = [e for e in search.get("entities") or [] if e.get("region_id") == reg_uuid] or (search.get("entities") or [])
            if cands:
                exact = next((e for e in cands if e.get("name") == brand_name), None)
                chosen = exact or cands[0]
                our_id = chosen.get("id")
                our_name = chosen.get("name") or brand_name
        except GenRankError:
            pass
    if not our_id:
        our_id = our_brand_id_hint or "unknown-brand"

    # 추이: 상위 10 + 우리 브랜드
    hist = client.get(f"/questions/{slug}/history", {"region_id": reg_uuid, "weeks": 5})
    ent_names = {e["id"]: e.get("name") for e in hist.get("entities") or []}
    points = list(hist.get("points") or [])
    if our_id and our_id not in ent_names:
        try:
            our_hist = client.get(f"/questions/{slug}/history", {"region_id": reg_uuid, "weeks": 5, "entity": our_id})
            for e in our_hist.get("entities") or []:
                ent_names.setdefault(e["id"], e.get("name"))
            points.extend(our_hist.get("points") or [])
        except GenRankError:
            pass
    weeks_meta = hist.get("weeks") or []
    all_weeks = [w.get("week_start") for w in weeks_meta if w.get("week_start")]
    if not all_weeks:
        all_weeks = sorted({p.get("week_start") for p in points if p.get("week_start")})
    weeks4 = all_weeks[-4:] if len(all_weeks) > 4 else all_weeks
    ranks_by_entity: dict[str, dict[str, int | None]] = {}
    for p in points:
        if p.get("model_id") is not None:
            continue
        eid = p.get("entity_id")
        w = p.get("week_start")
        if eid is None or w is None:
            continue
        ranks_by_entity.setdefault(eid, {})[w] = p.get("rank")
    latest_w = all_weeks[-1] if all_weeks else week_start
    prev_w = all_weeks[-2] if len(all_weeks) >= 2 else None
    # API v2 /history 는 per-model 포인트만 제공(교차 모델 순위 포인트는 과거 런에만 있음).
    # 최신 주 교차 모델 순위가 없으면 history.entities(상위 10, 순서대로)를 최신 순위로 사용한다(B4).
    latest_overall = {eid: rk.get(latest_w) for eid, rk in ranks_by_entity.items() if rk.get(latest_w) is not None}
    for idx, e in enumerate(hist.get("entities") or []):
        eid = e.get("id")
        if eid and eid not in latest_overall:
            latest_overall[eid] = idx + 1
            ranks_by_entity.setdefault(eid, {})[latest_w] = idx + 1

    # 우리 브랜드 overview (지역 순위·점수·언급 수)
    our_row = None
    our_mentions_ov = None
    if our_id:
        try:
            ov = client.get(f"/entities/{our_id}/overview", {"region_id": reg_uuid})
            rr = _overview_region_row(ov, region_slug, category_key, reg_uuid)
            our_row = rr
            our_mentions_ov = _overview_mentions(ov, slug)
            ent_names.setdefault(ov.get("entity", {}).get("id", our_id), ov.get("entity", {}).get("name") or our_name)
        except GenRankError:
            our_row = None

    # 순위 목록 구성
    latest_ranks = []
    for eid, rk in ranks_by_entity.items():
        rank = rk.get(latest_w)
        if rank is not None:
            latest_ranks.append((rank, eid))
    latest_ranks.sort()
    if our_row and our_row.get("rank") is not None and our_id not in [e for _, e in latest_ranks]:
        latest_ranks.append((our_row["rank"], our_id))
        latest_ranks.sort()

    score_cache: dict[str, dict] = {}
    if our_row is not None:
        score_cache[our_id] = {"score": _score1(our_row.get("score")),
                               "mentions4w": our_mentions_ov if our_mentions_ov is not None else entity_mentions.get(our_id),
                               "rank": our_row.get("rank")}
    # 상위 3위(6 AI 지도 행) + 10위(격차 목표)는 overview 로 score/mentions 를 채운다(B3·B4·B6).
    target_ids: list[str] = []
    for r, eid in latest_ranks:
        if r in (1, 2, 3, 10) and eid not in score_cache and eid not in target_ids:
            target_ids.append(eid)
    for target_id in target_ids:
        try:
            ov = client.get(f"/entities/{target_id}/overview", {"region_id": reg_uuid})
            rr = _overview_region_row(ov, region_slug, category_key, reg_uuid)
            score_cache[target_id] = {
                "score": _score1(rr.get("score")) if rr else None,
                "mentions4w": _overview_mentions(ov, slug),
                "rank": rr.get("rank") if rr else None,
            }
            ent_names.setdefault(target_id, ov.get("entity", {}).get("name") or target_id)
        except GenRankError:
            pass

    rankings = []
    for rank, eid in latest_ranks:
        if eid not in ent_names and eid != our_id:
            continue
        sc = score_cache.get(eid, {})
        m4 = entity_mentions.get(eid)
        if m4 is None:
            m4 = sc.get("mentions4w")
        prev_rank = ranks_by_entity.get(eid, {}).get(prev_w) if prev_w else None
        rankings.append({
            "id": eid, "name": ent_names.get(eid) or eid, "rank": rank,
            "score": sc.get("score"), "mentions4w": m4, "previousRank": prev_rank,
        })
    extra_brands = []
    if our_row is None or our_row.get("rank") is None:
        if not any(r["id"] == our_id for r in rankings):
            extra_brands.append({
                "id": our_id, "slug": our_id, "name": our_name or our_id, "isDemoBrand": False,
                "rank": None, "score": None, "mentions4w": int(our_mentions_ov if our_mentions_ov is not None else entity_mentions.get(our_id, 0) or 0),
                "previousRank": None, "badge": "순위권 밖",
            })

    # 도메인 유형
    domain_types: dict[str, str] = {}
    try:
        cits = client.get(f"/categories/{category_key}/citations", {"limit": 50, "urls": 0})
        for d in cits.get("domains") or []:
            if d.get("domain") and d.get("type"):
                domain_types[d["domain"].lower()] = d["type"]
    except GenRankError:
        pass

    # 전국 벤치마크(선택)
    national = None
    try:
        matrix = client.get(f"/categories/{category_key}/matrix", {"limit": 10})
        rows = matrix.get("rows") or []
        surf_ids = [s["model_id"] for s in matrix.get("surfaces") or []]
        bench_rows = []
        trials_total = None
        for row in rows:
            tot = row.get("total") or {}
            trials_total = trials_total or tot.get("trials")
            bench_rows.append({
                "id": row.get("id"), "name": row.get("name"), "rank": row.get("rank"),
                "mentions": tot.get("mentions"),
                "byModel": {c.get("model_id"): c.get("mentions") for c in row.get("cells") or []},
            })
        callout = None
        for row in bench_rows:
            bm = row.get("byModel") or {}
            nonzero = {k: v for k, v in bm.items() if v}
            if row.get("mentions") and len(nonzero) == 1:
                k, v = next(iter(nonzero.items()))
                # B5 잔여: 안내 문구에도 영문 전체 이름이 아니라 한국어 짧은 이름을 쓴다
                surf_name = next((s.get("shortName") or model_short_name(s["modelId"], s.get("name") or s["modelId"])
                                  for s in surfaces if s["modelId"] == k), model_short_name(k))
                trials_m = next((c.get("trials") for r in rows if r.get("id") == row["id"] for c in r.get("cells") or [] if c.get("model_id") == k), None)
                callout = f"{row['name']}(#{row['rank']}): {surf_name} {v}/{trials_m or '—'} 한 곳에만 등장 → {len(surf_ids) - 1}개 AI 미언급"
                break
        if bench_rows:
            national = {
                "label": f"전국 {category_obj['nameKo']} AI 언급률 (4주 · 답변 {trials_total or '—'}개 기준)",
                "categoryKey": category_key, "trialsTotal": trials_total, "surfaces": surf_ids,
                "rows": bench_rows, "callout": callout,
            }
    except GenRankError:
        national = None

    our_cells = {s["modelId"]: int(entity_cells.get(our_id, {}).get(s["modelId"], 0)) for s in surfaces}
    our_mentions = int(entity_mentions.get(our_id, sum(our_cells.values())))

    history = [{"weekStart": w, "ranks": {eid: rk.get(w) for eid, rk in ranks_by_entity.items()}} for w in weeks4]

    return {
        "schemaVersion": "geo-doctor-1", "source": "GenRank.com", "language": "ko",
        "weekStart": week_start, "weekLabel": week_label, "methodologyVersion": methodology,
        "generatedAt": datetime.now(KST).isoformat(timespec="seconds"),
        "isExample": False, "dataOrigin": "live-api",
        "region": region_obj, "category": category_obj,
        "question": {"slug": slug, "text": question.get("text"), "intent": question.get("intent"),
                     "topic": question.get("topic"), "gate": question.get("gate") or {}},
        "districtTotal": (question.get("gate") or {}).get("entities"),
        "surfaces": surfaces,
        "rankings": rankings,
        "historyWeeks": weeks4,
        "historyNames": ent_names,
        "history": history,
        "responses": responses,
        "cells4w": {"fromWeek": (results.get("cells_4w") or {}).get("from_week"), "toWeek": (results.get("cells_4w") or {}).get("to_week"),
                    "trialsPerModel": trials_per_model, "ourBrandId": our_id, "ourCells": our_cells},
        "ourBrandId": our_id,
        "extraBrands": extra_brands,
        "nationalBenchmark": national,
        "domainTypes": domain_types,
        "notes": [f"GenRank API v2 실데이터(/questions/{slug}/results?region_id={reg_uuid}) 기준."],
    }
