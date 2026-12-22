"""GEO 닥터 — AI 입소문 처방전 (Flask 웹 앱).

실행:  python3 app.py            (개발 서버, 0.0.0.0:5000)
운영:  gunicorn -w 2 -b 0.0.0.0:$PORT app:app
"""
from __future__ import annotations

import json
import os
import threading
import time

from flask import Flask, Response, abort, jsonify, redirect, render_template, request, send_file, url_for

from geo_doctor import config
from geo_doctor.battle import build_weekly_brief, josa, next_check_datetime
from geo_doctor.charts import donut_svg, rank_history_svg, sparkline_svg
from geo_doctor.derive import derive_diagnosis, derive_prescription, simulate
from geo_doctor.genrank_client import GenRankClient, GenRankError
from geo_doctor.links import build_links, sources_url
from geo_doctor.labels import (
    DEMO_BANNER,
    DISCLAIMER,
    DISCLAIMER_LONG,
    SOURCE_LINE,
    format_pct,
    format_score,
    type_label,
)
from geo_doctor.live import build_snapshot_from_api
from geo_doctor.share_card import render_share_card
from geo_doctor.snapshots import SnapshotStore, get_store

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
APP_VERSION = "2026-12-22.3"
OG_IMAGE_PATH = os.path.join(BASE_DIR, "static", "og", "geo-doctor-og-1200x630.png")
app = Flask(__name__, template_folder=os.path.join(BASE_DIR, "templates"), static_folder=os.path.join(BASE_DIR, "static"))
app.config["JSON_AS_ASCII"] = False

_store: SnapshotStore = get_store()
_live_cache: dict[tuple, tuple[float, dict]] = {}
_live_lock = threading.Lock()
LIVE_TTL = 300

# API 호출 비용(빌드 1회 12~16콜)을 줄이기 위해 ETag/응답 캐시를 가진 클라이언트를 재사용한다(B8).
_live_client_obj: GenRankClient | None = None
_live_client_key: str | None = None
_live_client_lock = threading.Lock()


def _live_client() -> GenRankClient:
    global _live_client_obj, _live_client_key
    api_key = config.get_api_key()
    with _live_client_lock:
        if _live_client_obj is None or _live_client_key != api_key:
            _live_client_obj = GenRankClient(api_key)
            _live_client_key = api_key
        return _live_client_obj


def public_root() -> str:
    """프런트 프록시(Railway) 뒤에서도 공개 URL 은 https 로 만든다."""
    root = request.url_root.rstrip("/")
    if root.startswith("http://") and not any(h in root for h in ("localhost", "127.0.0.1")):
        root = "https://" + root[len("http://"):]
    return root


def _norm_token(value: str | None) -> str:
    return " ".join(str(value or "").split()).strip().lower()


def _live_cache_key(region: str, category: str, brand: str | None, brand_name: str | None) -> tuple:
    """라이브 스냅샷 캐시 키를 브랜드명/ID 기준으로 정규화한다(B8).

    같은 브랜드를 id(예: 81do-dental)로 부르든 이름(예: 81도치과교정과치과의원)으로 부르든
    같은 키가 되어 캐시를 공유한다. 지역도 demo 스냅샷에서 찾을 수 있으면 slug 로 통일한다.
    """
    pair = _store.get_pair(region, category)
    if pair:
        region_key = _norm_token((pair.get("region") or {}).get("id") or region)
        category_key = _norm_token((pair.get("category") or {}).get("key") or category)
    else:
        region_key = _norm_token(region)
        category_key = _norm_token(category)
    if brand_name:
        brand_key = "name:" + _norm_token(brand_name)
    elif brand and brand != "x":
        brand_key = "id:" + _norm_token(brand)
    else:
        brand_key = ""
    return (region_key, category_key, brand_key)


def _live_snapshot(region: str, category: str, brand: str | None) -> tuple[dict | None, str | None]:
    """라이브 모드: API 응답을 스냅샷으로 변환(5분 캐시). 실패하면 (None, error_code)."""
    brand_name = _store.brand_name(region, category, brand)
    key = _live_cache_key(region, category, brand, brand_name)
    now = time.time()
    with _live_lock:
        hit = _live_cache.get(key)
        if hit and now - hit[0] < LIVE_TTL:
            return hit[1], None
    try:
        snap = build_snapshot_from_api(_live_client(), region, category, brand_name=brand_name, our_brand_id_hint=brand or None)
    except GenRankError as e:
        return None, (e.code or f"HTTP_{e.status}" if e.status else (e.code or "ERROR"))
    with _live_lock:
        _live_cache[key] = (now, snap)
    return snap, None


def _resolve(region: str, category: str, brand: str | None) -> dict:
    """화면·API가 함께 쓰는 진단 컨텍스트.

    반환: {ok, mode, fallback, error_code, banner, meta, snapshot, brand_id, diagnosis, unpublished}
    """
    banner = config.banner_text()
    mode = config.mode()
    fallback = False
    error_code = None
    snapshot = None
    if mode == "live":
        snapshot, error_code = _live_snapshot(region, category, brand)
        if snapshot is None:
            fallback = True
        else:
            # 라이브 스냅샷의 브랜드 id: API 가 해석한 ourBrandId 우선
            if _store.is_unpublished(snapshot):
                return {"ok": True, "mode": "live", "fallback": False, "error_code": None, "banner": banner,
                        "meta": _meta(snapshot, "live"), "snapshot": snapshot, "unpublished": True,
                        "brand_id": None, "diagnosis": None}
            brand_id = snapshot.get("ourBrandId")
            if brand in [r["id"] for r in snapshot.get("rankings") or []] + [b["id"] for b in snapshot.get("extraBrands") or []]:
                brand_id = brand
            if not brand_id:
                abort(404)
            d = derive_diagnosis(snapshot, brand_id)
            return {"ok": True, "mode": "live", "fallback": False, "error_code": None, "banner": banner,
                    "meta": _meta(snapshot, "live"), "snapshot": snapshot, "brand_id": brand_id,
                    "diagnosis": d, "unpublished": False}
    # 데모(또는 라이브 실패 폴백)
    pair = _store.get_pair(region, category)
    if pair is None:
        abort(404)
    meta = _meta(pair, "demo" if not fallback else "live_fallback")
    if fallback:
        meta["banner"] = f"실데이터 호출 실패({error_code or 'ERROR'}) — 마지막 저장본(2026-52) 기준으로 보여 드려요."
        meta["fallback"] = True
        meta["errorCode"] = error_code
    if _store.is_unpublished(pair):
        return {"ok": True, "mode": mode, "fallback": fallback, "error_code": error_code, "banner": meta["banner"],
                "meta": meta, "snapshot": pair, "unpublished": True, "brand_id": None, "diagnosis": None}
    brand_id = _store.resolve_brand_id(pair, brand)
    if brand_id is None:
        abort(404)
    d = derive_diagnosis(pair, brand_id)
    return {"ok": True, "mode": "demo" if not fallback else "live_fallback", "fallback": fallback,
            "error_code": error_code, "banner": meta["banner"], "meta": meta, "snapshot": pair,
            "brand_id": brand_id, "diagnosis": d, "unpublished": False}


def _meta(snapshot: dict, mode: str) -> dict:
    return {
        "mode": mode,
        "live": mode == "live",
        "fallback": mode == "live_fallback",
        "banner": config.banner_text() if mode == "live" else (DEMO_BANNER if mode == "demo" else ""),
        "weekStart": snapshot.get("weekStart"),
        "weekLabel": snapshot.get("weekLabel"),
        "methodologyVersion": snapshot.get("methodologyVersion"),
        "source": "GenRank.com",
        "isExample": bool(snapshot.get("isExample", True)),
        "dataOrigin": snapshot.get("dataOrigin"),
        "surfacesCount": len(snapshot.get("surfaces") or []),
    }


def _enrich(d: dict) -> dict:
    """차트 SVG·스파크라인·GenRank.com 딥링크를 미리 계산해 템플릿에 넣는다."""
    d = dict(d)
    d["chartSvg"] = rank_history_svg(d["history"])
    d["donutSvg"] = donut_svg(d["sourceTypes"], d["sourceTypesTotal"])
    risers = []
    palette = ["#0F766E", "#1D4ED8", "#7C3AED", "#D97706"]
    for i, r in enumerate(d["risingCompetitors"]):
        r2 = dict(r)
        r2["sparkSvg"] = sparkline_svg(r.get("spark") or [], palette[i % len(palette)])
        risers.append(r2)
    d["risers"] = risers
    d["links"] = build_links(d)
    return d


def _ranks_reliable(d: dict) -> bool:
    """우리 순위 이상(top N)의 순위 행에 점수가 모두 채워져 있을 때만 순위 추정을 신뢰한다."""
    our_rank = (d.get("brand") or {}).get("rank")
    if our_rank is None:
        return False
    rows = d.get("rankingRowsAll") or []
    return all(r.get("score") is not None for r in rows if r.get("rank") is not None and r["rank"] <= our_rank)


def _brief_options(d: dict) -> list[dict]:
    """JS 가 AI 칩·답변 수를 바꿀 때 브리프 문구를 즉시 다시 쓰도록 AI 별 값을 넘긴다."""
    options = ((d.get("battle") or {}).get("options") or [])
    out = []
    for o in options:
        combo = o.get("topCombo") or {}
        doms = combo.get("topDomains") or []
        out.append({
            "modelId": o["modelId"], "shortName": o.get("shortName"),
            "weightPct": o.get("weightPct"), "deficitPct": o.get("deficitPct"),
            "gain1": o.get("gain1"), "projected1": o.get("projected1"),
            "projectedRank1": o.get("projectedRank1"), "rankGain1": o.get("rankGain1"),
            "answersNeeded": o.get("answersNeeded"), "beatsAt1": o.get("beatsAt1"),
            "efficiencyScore": o.get("comboEfficiency"),
            "channelLabel": combo.get("channelLabel"), "channelColor": combo.get("channelColor"),
            "sharePct": combo.get("sharePct"), "count": combo.get("count"),
            "channelTotal": combo.get("channelTotal"),
            "domains": [{"domain": x.get("domain"), "count": x.get("count")} for x in doms[:3]],
            "mainDomain": (doms[0].get("domain") if doms else (combo.get("channelLabel") or "")),
            "domainList": (", ".join(f"{x.get('domain')}(×{x.get('count')})" for x in doms[:3])
                           or (combo.get("channelLabel") or "")),
            "mentions4w": o.get("mentions4w"), "trials4w": o.get("trials4w"),
        })
    return out


def _sim_payload(d: dict) -> str:
    """시뮬레이터 JS에 넘기는 입력(공략 AI·가중치·목표 점수)을 JSON 으로 직렬화한다."""
    return json.dumps({
        "surfaces": d["simulator"]["surfaceCards"],
        "maxWeight": d["simulator"]["maxWeight"],
        "perMentionTarget": d["simulator"]["perMentionTarget"],
        "our": d["simulator"]["our"],
        "target": d["simulator"]["target"],
        "missingCount": d["simulator"]["missingCount"],
        "trialsTotal": d["trialsTotal"],
        "briefs": _brief_options(d),
        "gapScoreLabel": d.get("gapScoreLabel"),
        "brand": {"id": d["brand"]["id"], "name": d["brand"]["name"], "rankLabel": d["brand"]["rankLabel"],
                  "scoreLabel": d["brand"].get("scoreLabel")},
        "region": {"id": (d.get("region") or {}).get("id"), "nameKo": (d.get("region") or {}).get("nameKo"),
                   "fullName": (d.get("region") or {}).get("fullName")},
        "category": {"key": (d.get("category") or {}).get("key"), "nameKo": (d.get("category") or {}).get("nameKo")},
        "weekLabel": d.get("weekLabel"),
        "battleTargetSurfaceId": (d.get("battle") or {}).get("targetSurfaceId"),
        "checkLabel": next_check_datetime()[1],
        "scores": [float(r["score"]) for r in (d.get("rankingRowsAll") or []) if r.get("score") is not None],
        "rankReliable": _ranks_reliable(d),
    }, ensure_ascii=False).replace("</", "<\\/")


def _prescription_copy_text(d: dict, sim: dict) -> str:
    """처방전 요약을 메신저·메모에 붙여 넣을 수 있는 평문으로 만든다."""
    links = d.get("links") or {}
    brand = d["brand"]
    target = d.get("target") or {}
    missing = ", ".join(s["shortName"] for s in d.get("missingSurfaces") or []) or "없음"
    combos = (d.get("simulator") or {}).get("combos") or []
    top = combos[0] if combos else None
    lines = [
        "[GEO 닥터 — AI 입소문 처방전]",
        f"No. {d.get('prescriptionNo', '')} · 측정 주 {d['weekLabel']} ({d['weekStart']}) · 출처: GenRank.com",
        "",
        f"■ 대상: {brand['name']} ({d['region']['nameKo']} {d['category']['nameKo']})",
        f"■ 현재: {brand['rankLabel']}{(' · ' + brand['scoreLabel'] + '점') if brand.get('score') is not None else ''} · 4주 언급 {brand['mentions4w']}/{brand['trials4w']} ({brand['mentionRatePct']})",
    ]
    if target.get("name"):
        gap_txt = f"{d['gapScoreLabel']}점" if d.get("gapScore") is not None else "—"
        gm = d.get("gapMentions")
        gmt = f" · {gm}답변 차이" if (gm is not None and gm > 0) else ("" if gm is None else f" · 언급 격차 {d.get('gapMentionsLabel')}")
        lines.append(f"■ {d['target']['label']} {target['name']}: {('%.1f' % target['score']) if target.get('score') is not None else '—'}점 · {target.get('mentions4w')}/{brand['trials4w']} → 격차 {gap_txt}{gmt}")
    lines.append(f"■ 이번 주 누락 AI: {d['missingCount']}/{len(d['surfaces'])}곳 ({missing})")
    if top:
        lines.append(f"■ 1순위 공략: {top['surfaceShort']} × {top['channelLabel']} (역전 효율 {top['efficiencyScore']}) · 가중치 {top['weightPct']}% · 언급 결손 {int(round(top['deficit'] * 100))}% · 채널 점유 {top['sharePct']}%")
    brief = build_weekly_brief(d, sim.get("surfaceId"), sim.get("extraRequested") or 1)
    if brief:
        lines.append(f"■ 이번 주 뒤집을 1곳: {brief['surfaceShort']} × {brief['channelLabel']} (역전 효율 {brief.get('efficiencyScore')}) · {brief['verdict']}{brief.get('rankLine') or ''}")
        lines.append(f"■ 어디에: {brief['channelLabel']} — {brief['domainList']}")
        lines.append("■ 추가할 문단 초안: " + brief["paragraphLines"][0])
    lines.append(f"■ 시뮬레이터 기본값: {sim['surfaceShort']} {sim['added']}답변 추가 가정 → 예상 {('%.1f' % sim['projectedScore']) if sim.get('projectedScore') is not None else '—'}점 · " + (f"{sim['targetRank']}위 역전 예상 ✓" if sim.get("beatsTarget") else f"격차 {sim['gapAfter']}점 남음" if sim.get("beatsTarget") is False else "점수 미공개"))
    lines.append("")
    lines.append("[다음 주 체크리스트]")
    for i, a in enumerate(d.get("actions") or [], 1):
        lines.append(f"☐ {i}. {a['title']} — {a['detail']}")
    lines.append("")
    if links.get("question"):
        lines.append(f"■ GenRank.com 질문 원본: {links['question']}")
    if links.get("brand"):
        lines.append(f"■ GenRank.com 브랜드 원본: {links['brand']}")
    lines.append("■ AI가 추천한 브랜드 순위입니다 (품질·판매 순위 아님)")
    return "\n".join(lines)


def _default_surface(d: dict) -> str:
    """v4: 이번 주 뒤집을 1곳(역전 타깃)의 AI — 없으면 가중치 높은 누락 AI."""
    target_surface = (d.get("battle") or {}).get("targetSurfaceId")
    if target_surface:
        return target_surface
    if d["missingSurfaces"]:
        return d["missingSurfaces"][0]["modelId"]
    cards = d["simulator"]["surfaceCards"]
    return cards[0]["modelId"] if cards else ""


def _recent_pairs() -> list[dict]:
    preferred = [
        ("seoul-seocho", "services-health-dental"),
        ("seoul-gangnam", "services-health-dermatology"),
        ("seoul-mapo", "places-cafes"),
    ]
    pairs = _store.pairs()

    def sort_key(item):
        pair = item[1]
        key = (pair["region"]["id"], pair["category"]["key"])
        return preferred.index(key) if key in preferred else 99

    out = []
    for _, pair in sorted(pairs.items(), key=sort_key):
        if _store.is_unpublished(pair):
            continue
        bid = pair.get("ourBrandId")
        row = next((r for r in pair.get("rankings") or [] if r["id"] == bid), None)
        out.append({
            "region": pair["region"]["id"], "category": pair["category"]["key"], "brand": bid,
            "regionName": pair["region"]["nameKo"], "categoryName": pair["category"]["nameKo"],
            "brandName": row["name"] if row else bid, "rank": row.get("rank") if row else None,
            "score": row.get("score") if row else None,
        })
    return out


def short_brand(name: str) -> str:
    """6 AI 지도 행 라벨용 짧은 브랜드명(전체 이름은 title·표로 보기에 유지)."""
    n = str(name or "")
    for a, b in [("교정과치과의원", ""), ("치과의원", "치과"), ("피부과의원", "피부과"), ("의원", ""), ("(예시)", "")]:
        n = n.replace(a, b)
    if len(n) > 10 and " " in n:
        n = n.split(" ")[0]
    return n if len(n) <= 11 else n[:10] + "…"


app.jinja_env.filters["short_brand"] = short_brand
app.jinja_env.filters["josa"] = josa
app.jinja_env.filters["pct0"] = lambda v: ("—" if v is None else (str(int(v)) if float(v) == int(float(v)) else ("%.1f" % float(v))))


@app.context_processor
def inject_globals():
    brand_pages = []
    try:
        for r in _recent_pairs():
            brand_pages.append({
                "label": f"{r['regionName']} {r['categoryName']}",
                "brand": r["brandName"],
                "diagnose": url_for("diagnose", region=r["region"], category=r["category"], brand=r["brand"]),
                "battle": url_for("battle", region=r["region"], category=r["category"], brand=r["brand"]),
                "prescription": url_for("prescription", region=r["region"], category=r["category"], brand=r["brand"]),
            })
    except Exception:
        brand_pages = []
    return {
        "BRAND_PAGES": brand_pages,
        "meta_info": {
            "weekStart": "2026-12-20",
            "weekLabel": "2026-52",
            "methodologyVersion": "v7.2",
        },
        "APP_VERSION": APP_VERSION,
        "PUBLIC_ROOT": public_root() if request else "",
        "GR_SOURCES": sources_url(),
        "GR_HOME": "https://www.genrank.com/ko-kr",
        "GR_REGIONS": "https://www.genrank.com/ko-kr/r",
        "GR_METHODOLOGY": "https://www.genrank.com/methodology",
        "DISCLAIMER": DISCLAIMER,
        "DISCLAIMER_LONG": DISCLAIMER_LONG,
        "SOURCE_LINE": SOURCE_LINE,
        "DEMO_BANNER": DEMO_BANNER,
        "format_pct": format_pct,
        "format_score": format_score,
        "type_label": type_label,
    }


# ---------------------------------------------------------------- pages

@app.get("/")
def home():
    idx = _store.index()
    meta = {"mode": config.mode(), "banner": config.banner_text(), "weekStart": idx["weekStart"],
            "weekLabel": idx["weekLabel"], "methodologyVersion": idx["methodologyVersion"]}
    preview = None
    home_sim = None
    home_sim_payload = None
    home_brief = None
    pair = _store.get_pair("seoul-seocho", "services-health-dental")
    if pair and not _store.is_unpublished(pair):
        preview = derive_diagnosis(pair, pair.get("ourBrandId"))
        preview["links"] = build_links(preview)
        preview["prescriptionNo"] = _prescription_no(pair, preview["brand"]["id"])
        sim_surface = _default_surface(preview)
        home_sim = simulate(pair, preview, sim_surface, 1)
        home_brief = build_weekly_brief(preview, sim_surface, 1)
        home_sim_payload = _sim_payload(preview)
    return render_template("home.html", index=idx, meta=meta, recent=_recent_pairs(), preview=preview,
                           home_sim=home_sim, home_sim_payload=home_sim_payload, home_brief=home_brief)


@app.get("/diagnose/<region>/<category>/<brand>")
def diagnose(region: str, category: str, brand: str):
    ctx = _resolve(region, category, brand)
    if ctx["unpublished"]:
        return render_template("unpublished.html", ctx=ctx, page="diagnose", meta=ctx["meta"])
    d = _enrich(ctx["diagnosis"])
    d["prescriptionNo"] = _prescription_no(ctx["snapshot"], d["brand"]["id"])
    sim_default = simulate(ctx["snapshot"], ctx["diagnosis"], _default_surface(d), 1)
    sim_payload = _sim_payload(d)
    brief = build_weekly_brief(d, _default_surface(d), 1)
    return render_template("diagnose.html", d=d, ctx=ctx, meta=ctx["meta"], page="diagnose",
                           sim=sim_default, sim_payload=sim_payload, brief=brief,
                           og_image_override=public_root() + url_for("share_card", region=region, category=category, brand=brand))


@app.get("/prescription/<region>/<category>/<brand>")
def prescription(region: str, category: str, brand: str):
    ctx = _resolve(region, category, brand)
    if ctx["unpublished"]:
        return render_template("unpublished.html", ctx=ctx, page="prescription", meta=ctx["meta"])
    d = _enrich(ctx["diagnosis"])
    d["prescriptionNo"] = _prescription_no(ctx["snapshot"], d["brand"]["id"])
    surface_id = request.args.get("surface") or _default_surface(d)
    extra = request.args.get("extra", type=int) or 1
    sim_default = simulate(ctx["snapshot"], ctx["diagnosis"], surface_id, extra)
    sim_payload = _sim_payload(d)
    brief = build_weekly_brief(d, surface_id, extra)
    return render_template("prescription.html", d=d, ctx=ctx, meta=ctx["meta"], page="prescription",
                           sim=sim_default, sim_payload=sim_payload, brief=brief,
                           copy_text=_prescription_copy_text(d, sim_default),
                           calendar_url=url_for("calendar_ics", region=region, category=category, brand=brand),
                           battle_url=url_for("battle", region=region, category=category, brand=brand),
                           brief_md_url=url_for("battle_md", region=region, category=category, brand=brand),
                           print_mode=request.args.get("print") == "1",
                           og_image_override=public_root() + url_for("share_card", region=region, category=category, brand=brand))


@app.get("/battle/<region>/<category>/<brand>")
def battle(region: str, category: str, brand: str):
    """v4: 주간 1답변 역전 작전서 — 이번 주 뒤집을 1곳 + 실행 브리프(문단·FAQ)."""
    ctx = _resolve(region, category, brand)
    if ctx["unpublished"]:
        return render_template("unpublished.html", ctx=ctx, page="battle", meta=ctx["meta"])
    d = _enrich(ctx["diagnosis"])
    d["prescriptionNo"] = _prescription_no(ctx["snapshot"], d["brand"]["id"])
    surface_id = request.args.get("surface") or _default_surface(d)
    extra = request.args.get("extra", type=int) or 1
    brief = build_weekly_brief(d, surface_id, extra)
    sim_default = simulate(ctx["snapshot"], ctx["diagnosis"], surface_id, extra)
    sim_payload = _sim_payload(d)
    return render_template("battle.html", d=d, ctx=ctx, meta=ctx["meta"], page="battle", brief=brief,
                           sim=sim_default, sim_payload=sim_payload,
                           copy_text=brief.get("briefText"),
                           calendar_url=url_for("calendar_ics", region=region, category=category, brand=brand),
                           brief_md_url=url_for("battle_md", region=region, category=category, brand=brand),
                           og_image_override=public_root() + url_for("share_card", region=region, category=category, brand=brand),
                           print_mode=request.args.get("print") == "1")


@app.get("/battle/<region>/<category>/<brand>.md")
def battle_md(region: str, category: str, brand: str):
    """주간 실행 브리프를 메모·노션·메신저에 붙일 수 있는 Markdown 파일로 내려받는다."""
    ctx = _resolve(region, category, brand)
    if ctx["unpublished"]:
        abort(404)
    d = ctx["diagnosis"]
    d["prescriptionNo"] = _prescription_no(ctx["snapshot"], d["brand"]["id"])
    surface_id = request.args.get("surface") or _default_surface(d)
    extra = request.args.get("extra", type=int) or 1
    brief = build_weekly_brief(d, surface_id, extra)
    base = public_root()
    md = brief.get("briefMarkdown", "") + f"\n\n——\n라이브 작전서: {base}{url_for('battle', region=region, category=category, brand=brand)}\n"
    return Response(md, mimetype="text/markdown; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="geo-doctor-brief-{region}-{brand}.md"',
        "Cache-Control": "no-store",
    })


@app.get("/api/battle/<region>/<category>/<brand>")
def api_battle(region: str, category: str, brand: str):
    ctx = _resolve(region, category, brand)
    if ctx["unpublished"]:
        abort(404)
    d = ctx["diagnosis"]
    d["prescriptionNo"] = _prescription_no(ctx["snapshot"], d["brand"]["id"])
    surface_id = request.args.get("surface") or _default_surface(d)
    extra = request.args.get("extra", default=1, type=int)
    brief = build_weekly_brief(d, surface_id, extra)
    brief_out = {k: v for k, v in brief.items() if k not in ("paragraphLines",)}
    return jsonify({"ok": True, "mode": ctx["mode"], "meta": ctx["meta"],
                    "battle": d["battle"], "disagreement": d["disagreement"],
                    "discoveries": d["discoveries"], "brief": brief_out})


def _prescription_no(snapshot: dict, brand_id: str) -> str:
    from geo_doctor.derive import prescription_number
    return prescription_number(snapshot, brand_id)


@app.get("/share/<region>/<category>/<brand>")
def share(region: str, category: str, brand: str):
    ctx = _resolve(region, category, brand)
    if ctx["unpublished"]:
        return render_template("unpublished.html", ctx=ctx, page="share", meta=ctx["meta"])
    d = _enrich(ctx["diagnosis"])
    card_out = request.args.get("card") == "out"
    return render_template("share.html", d=d, ctx=ctx, meta=ctx["meta"], page="share", card_out=card_out,
                           share_url=request.url_root.rstrip("/") + url_for("share", region=region, category=category, brand=brand),
                           og_image_override=public_root() + url_for("share_card", region=region, category=category, brand=brand))


# ---------------------------------------------------------------- API

@app.get("/api/health")
def api_health():
    ok_manifest, errors = _store.verify_manifest()
    manifest = _store.manifest()
    latest = manifest.get("latest", {})
    return jsonify({
        "ok": True and ok_manifest,
        "service": "geo-doctor",
        "source": "GenRank.com",
        "appVersion": APP_VERSION,
        "mode": config.mode(),
        "live": config.live_enabled(),
        "apiKeyConfigured": config.live_enabled(),
        "weekStart": latest.get("weekStart"),
        "weekLabel": latest.get("weekLabel"),
        "methodologyVersion": latest.get("methodologyVersion"),
        "pairs": manifest.get("pairs"),
        "manifestValid": ok_manifest,
        "manifestErrors": errors,
        "banner": config.banner_text(),
        "generatedAt": manifest.get("generatedAt"),
    })


@app.get("/api/index")
def api_index():
    return jsonify(_store.index())


@app.get("/api/diagnosis/<region>/<category>/<brand>")
def api_diagnosis(region: str, category: str, brand: str):
    ctx = _resolve(region, category, brand)
    if ctx["unpublished"]:
        return jsonify({"ok": True, "unpublished": True, "mode": ctx["mode"], "meta": ctx["meta"],
                        "nearbyRegions": ctx["snapshot"].get("nearbyRegions", [])})
    d = ctx["diagnosis"]
    slim = {k: v for k, v in d.items() if k not in ("surfaceById",)}
    return jsonify({"ok": True, "unpublished": False, "mode": ctx["mode"], "banner": ctx["banner"],
                    "meta": ctx["meta"], "diagnosis": slim})


@app.get("/api/simulate/<region>/<category>/<brand>")
def api_simulate(region: str, category: str, brand: str):
    ctx = _resolve(region, category, brand)
    if ctx["unpublished"]:
        abort(404)
    d = ctx["diagnosis"]
    surface_id = request.args.get("surface") or _default_surface(d)
    extra = request.args.get("extra", default=1, type=int)
    return jsonify({"ok": True, "simulation": simulate(ctx["snapshot"], d, surface_id, extra),
                    "simulator": {"formula": d["simulator"]["formula"], "disclaimer": d["simulator"]["disclaimer"],
                                  "combos": d["simulator"]["combos"]}})


@app.get("/share-card/<region>/<category>/<brand>.png")
def share_card(region: str, category: str, brand: str):
    ctx = _resolve(region, category, brand)
    if ctx["unpublished"]:
        abort(404)
    ratio = request.args.get("ratio", "og")
    ratio = "square" if ratio in ("square", "1080x1080", "1:1") else "og"
    png = render_share_card(ctx["diagnosis"], ratio=ratio)
    return Response(png, mimetype="image/png", headers={"Cache-Control": "public, max-age=300"})


_og_bytes: bytes | None = None


@app.get("/calendar/<region>/<category>/<brand>.ics")
def calendar_ics(region: str, category: str, brand: str):
    """다음 주 월요일 오전 9시(KST)에 처방전 확인을 알려 주는 캘린더(.ics) 파일."""
    from datetime import datetime, timedelta, timezone
    ctx = _resolve(region, category, brand)
    if ctx["unpublished"]:
        abort(404)
    d = _enrich(ctx["diagnosis"])
    kst = timezone(timedelta(hours=9))
    now = datetime.now(kst)
    days_ahead = (7 - now.weekday()) % 7 or 7          # 다음 월요일
    start = (now + timedelta(days=days_ahead)).replace(hour=9, minute=0, second=0, microsecond=0)
    end = start + timedelta(minutes=30)
    fmt = "%Y%m%dT%H%M%SZ"
    start_utc = start.astimezone(timezone.utc).strftime(fmt)
    end_utc = end.astimezone(timezone.utc).strftime(fmt)
    base = public_root()
    rx_url = base + url_for("prescription", region=region, category=category, brand=brand)
    title = f"[GEO 닥터] 다음 주 AI 입소문 처방 확인 — {d['brand']['name']}"
    checklist = "\n".join(f"- {a['title']}" for a in d.get("actions") or [])
    desc = (f"{d['region']['nameKo']} {d['category']['nameKo']} · {d['brand']['name']} {d['brand']['rankLabel']}"
            f" · {d['target']['label']} {d['gapScoreLabel']}점\n{checklist}\n처방전: {rx_url}\n출처: GenRank.com · 측정 주 {d['weekLabel']} ({d['weekStart']})\n"
            "AI가 추천한 브랜드 순위입니다 (품질·판매 순위 아님)")

    def esc(s: str) -> str:
        return str(s).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

    ics = "\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//GEO Doctor//AI Word-of-Mouth Prescription//KO",
        "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:geo-doctor-{region}-{category}-{d['brand']['id']}@railway.app",
        f"DTSTAMP:{now.astimezone(timezone.utc).strftime(fmt)}",
        f"DTSTART:{start_utc}", f"DTEND:{end_utc}",
        f"SUMMARY:{esc(title)}", f"DESCRIPTION:{esc(desc)}",
        f"URL:{rx_url}",
        "BEGIN:VALARM", "TRIGGER:-PT30M", "ACTION:DISPLAY", "DESCRIPTION:GEO 닥터 주간 처방전 확인", "END:VALARM",
        "END:VEVENT", "END:VCALENDAR", "",
    ])
    return Response(ics, mimetype="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="geo-doctor-{region}-{d["brand"]["id"]}.ics"'})


@app.get("/og-image.png")
def og_image():
    """대표 OG 이미지(1200×630 PNG) — 홈·진단·처방전 모든 페이지의 og:image 대상."""
    global _og_bytes
    if _og_bytes is None:
        with open(OG_IMAGE_PATH, "rb") as f:
            _og_bytes = f.read()
    return Response(_og_bytes, mimetype="image/png", headers={"Cache-Control": "public, max-age=3600"})


@app.get("/robots.txt")
def robots_txt():
    body = ("User-agent: *\nAllow: /\n"
            f"Sitemap: {public_root()}/sitemap.xml\n")
    return Response(body, mimetype="text/plain")


@app.get("/sitemap.xml")
def sitemap_xml():
    root = public_root()
    paths = ["/"]
    for region, category, brand in (
        ("seoul-seocho", "services-health-dental", "81do-dental"),
        ("seoul-gangnam", "services-health-dermatology", "bls"),
        ("seoul-mapo", "places-cafes", "copea"),
    ):
        paths.append(f"/battle/{region}/{category}/{brand}")
        paths.append(f"/diagnose/{region}/{category}/{brand}")
        paths.append(f"/prescription/{region}/{category}/{brand}")
        paths.append(f"/share/{region}/{category}/{brand}")
    items = "".join(f"<url><loc>{root}{p}</loc><changefreq>weekly</changefreq><priority>{'1.0' if p == '/' else '0.8'}</priority></url>" for p in paths)
    xml = '<?xml version="1.0" encoding="UTF-8"?>' \
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + items + '</urlset>'
    return Response(xml, mimetype="application/xml")


# ---------------------------------------------------------------- errors

@app.errorhandler(404)
def not_found(e):
    meta = {"mode": config.mode(), "banner": config.banner_text(), "weekStart": "2026-12-20", "weekLabel": "2026-52", "methodologyVersion": "v7.2"}
    return render_template("error.html", page="error", code=404, meta=meta,
                           title="이 진단 조합을 찾을 수 없어요",
                           message="지역·업종·브랜드 조합이 스냅샷에 없어요. 홈에서 지역과 업종을 다시 골라 주세요."), 404


@app.errorhandler(500)
def server_error(e):
    meta = {"mode": config.mode(), "banner": config.banner_text(), "weekStart": "2026-12-20", "weekLabel": "2026-52", "methodologyVersion": "v7.2"}
    return render_template("error.html", page="error", code=500, meta=meta,
                           title="진단 데이터를 불러오지 못했어요",
                           message="잠시 후 다시 시도해 주세요. 문제가 계속되면 홈으로 돌아가 다시 선택해 주세요."), 500


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=False)
