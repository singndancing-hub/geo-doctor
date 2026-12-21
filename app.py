"""GEO 닥터 — AI 입소문 처방전 (Flask 웹 앱).

실행:  python3 app.py            (개발 서버, 0.0.0.0:5000)
운영:  gunicorn -w 2 -b 0.0.0.0:$PORT app:app
"""
from __future__ import annotations

import json
import os
import threading
import time

from flask import Flask, Response, abort, jsonify, redirect, render_template, request, url_for

from geo_doctor import config
from geo_doctor.charts import donut_svg, rank_history_svg, sparkline_svg
from geo_doctor.derive import derive_diagnosis, derive_prescription, simulate
from geo_doctor.genrank_client import GenRankClient, GenRankError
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
    """차트 SVG·스파크라인을 미리 계산해 템플릿에 넣는다."""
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
    return d


def _default_surface(d: dict) -> str:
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


@app.context_processor
def inject_globals():
    return {
        "meta_info": {
            "weekStart": "2026-12-20",
            "weekLabel": "2026-52",
            "methodologyVersion": "v7.2",
        },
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
    pair = _store.get_pair("seoul-seocho", "services-health-dental")
    if pair and not _store.is_unpublished(pair):
        preview = derive_diagnosis(pair, pair.get("ourBrandId"))
    return render_template("home.html", index=idx, meta=meta, recent=_recent_pairs(), preview=preview)


@app.get("/diagnose/<region>/<category>/<brand>")
def diagnose(region: str, category: str, brand: str):
    ctx = _resolve(region, category, brand)
    if ctx["unpublished"]:
        return render_template("unpublished.html", ctx=ctx, page="diagnose", meta=ctx["meta"])
    d = _enrich(ctx["diagnosis"])
    return render_template("diagnose.html", d=d, ctx=ctx, meta=ctx["meta"], page="diagnose")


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
    sim_payload = json.dumps({
        "surfaces": d["simulator"]["surfaceCards"],
        "maxWeight": d["simulator"]["maxWeight"],
        "perMentionTarget": d["simulator"]["perMentionTarget"],
        "our": d["simulator"]["our"],
        "target": d["simulator"]["target"],
        "missingCount": d["simulator"]["missingCount"],
        "trialsTotal": d["trialsTotal"],
    }, ensure_ascii=False).replace("</", "<\\/")
    return render_template("prescription.html", d=d, ctx=ctx, meta=ctx["meta"], page="prescription",
                           sim=sim_default, sim_payload=sim_payload,
                           print_mode=request.args.get("print") == "1")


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
                           share_url=request.url_root.rstrip("/") + url_for("share", region=region, category=category, brand=brand))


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
