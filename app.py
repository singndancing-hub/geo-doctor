"""GEO 닥터 — 이번 주 AI 입소문 처방전 (Flask 웹 앱, v5).

실행:  python3 app.py            (개발 서버, 0.0.0.0:5000)
운영:  gunicorn -w 2 -b 0.0.0.0:$PORT app:app

페이지
  /                                  이번 주 처방전(예시 한 장) + 내 가게 처방전 받기
  /rx/<region>/<category>/<brand>    내 브랜드 이번 주 처방전 (실데이터 API)
  /rx/<region>/<category>/<brand>.md 처방전 메모(.md)
  /q/<region>/<category>             질문 페이지(«서초 치과 추천해 줘» 에 대한 6개 AI 답변)
  /c/<category>                      업종 페이지(지역별 처방전 예시)
  (/diagnose·/prescription·/battle·/share 는 /rx 로 301 이동)
"""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone

from flask import Flask, Response, abort, jsonify, redirect, render_template, request, url_for

from geo_doctor import config
from geo_doctor.battle import josa, next_check_datetime
from geo_doctor.derive import derive_diagnosis, simulate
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
from geo_doctor.links import build_links, category_url, question_url, region_category_url, sources_url
from geo_doctor.live import build_snapshot_from_api
from geo_doctor.rx import KST, build_rx
from geo_doctor.share_card import render_share_card
from geo_doctor.snapshots import SnapshotStore, get_store

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
APP_VERSION = "2026-12-23.2"
OG_IMAGE_PATH = os.path.join(BASE_DIR, "static", "og", "geo-doctor-og-1200x630.png")
app = Flask(__name__, template_folder=os.path.join(BASE_DIR, "templates"), static_folder=os.path.join(BASE_DIR, "static"))
app.config["JSON_AS_ASCII"] = False
app.json.ensure_ascii = False

_store: SnapshotStore = get_store()
_live_cache: dict[tuple, tuple[float, dict]] = {}
_live_lock = threading.Lock()
LIVE_TTL = 300          # 초 — 응답을 5분 저장해 두고 쓰고, 지나면 다시 읽는다
LIVE_DISK_TTL = 300     # 초 — 디스크 저장본도 같은 주기로 갱신
LIVE_CACHE_DIR = os.environ.get("GEO_DOCTOR_CACHE_DIR") or os.path.join(BASE_DIR, "data", "cache", "live")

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
    """라이브 스냅샷 캐시 키를 브랜드명/ID 기준으로 정규화한다(B8)."""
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


# ---------------------------------------------------------------- 라이브 응답 저장(메모리 + 디스크)

def _disk_prefix(key: tuple) -> str:
    r, c, b = key
    safe = lambda s: "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in s)[:80]  # noqa: E731
    return f"{safe(r)}__{safe(c)}__{safe(b)}__"


def _disk_read_latest(key: tuple) -> tuple[dict, float] | None:
    """이 키로 저장해 둔 가장 최근 라이브 스냅샷(파일 이름 끝이 {weekLabel}.json)."""
    try:
        prefix = _disk_prefix(key)
        names = [n for n in os.listdir(LIVE_CACHE_DIR) if n.startswith(prefix) and n.endswith(".json")]
    except OSError:
        return None
    best = None
    for n in names:
        p = os.path.join(LIVE_CACHE_DIR, n)
        try:
            mtime = os.path.getmtime(p)
        except OSError:
            continue
        if best is None or mtime > best[1]:
            best = (p, mtime)
    if best is None:
        return None
    try:
        with open(best[0], encoding="utf-8") as f:
            snap = json.load(f)
        return snap, best[1]
    except (OSError, ValueError):
        return None


def _disk_write(key: tuple, snapshot: dict) -> None:
    """성공한 라이브 스냅샷을 측정 주 이름으로 저장해 둔다(다음 요청·재시작 때 재사용)."""
    try:
        os.makedirs(LIVE_CACHE_DIR, exist_ok=True)
        week = str(snapshot.get("weekLabel") or "unknown")
        safe_week = "".join(ch for ch in week if ch.isalnum() or ch in "-") or "unknown"
        with open(os.path.join(LIVE_CACHE_DIR, _disk_prefix(key) + safe_week + ".json"), "w", encoding="utf-8") as f:
            json.dump(snapshot, f, ensure_ascii=False)
    except OSError:
        pass


def _live_snapshot(region: str, category: str, brand: str | None) -> tuple[dict | None, str | None, bool]:
    """라이브 모드: API 응답을 스냅샷으로 변환(5분 캐시).

    반환: (snapshot, error_code, from_saved)
      · 저장해 둔 응답이 5분 안이면 그대로 쓴다(API 를 다시 부르지 않는다).
      · API 호출이 실패하면 마지막으로 저장해 둔 라이브 스냅샷으로 보여 준다(from_saved=True).
    """
    brand_name = _store.brand_name(region, category, brand)
    key = _live_cache_key(region, category, brand, brand_name)
    now = time.time()
    with _live_lock:
        hit = _live_cache.get(key)
        if hit and now - hit[0] < LIVE_TTL:
            return hit[1], None, False
    disk = _disk_read_latest(key)
    if disk and now - disk[1] < LIVE_DISK_TTL:
        with _live_lock:
            _live_cache[key] = (now, disk[0])
        return disk[0], None, False
    try:
        snap = build_snapshot_from_api(_live_client(), region, category, brand_name=brand_name, our_brand_id_hint=brand or None)
    except GenRankError as e:
        code = e.code or f"HTTP_{e.status}" if e.status else (e.code or "ERROR")
        if disk:
            return disk[0], code, True
        return None, code, False
    with _live_lock:
        _live_cache[key] = (now, snap)
    _disk_write(key, snap)
    return snap, None, False


def _snapshot_is_empty(snapshot: dict) -> bool:
    """빈 결과: 이번 주 6개 AI 응답이 하나도 실리지 않았을 때(0으로 채우지 않고 빈 결과라고 알린다)."""
    ok = [r for r in snapshot.get("responses") or []
          if r.get("status") in (None, "ok") and ((r.get("entities") or []) or (r.get("citations") or []))]
    return not ok


def _resolve(region: str, category: str, brand: str | None, *, force_saved: bool = False) -> dict:
    """화면·API가 함께 쓰는 처방 컨텍스트.

    반환: {ok, mode, fallback, error_code, banner, meta, snapshot, brand_id, diagnosis, unpublished, empty}
    """
    banner = config.banner_text()
    mode = config.mode()
    fallback = False
    error_code = None
    saved = False
    snapshot = None
    if mode == "live" and not force_saved:
        snapshot, error_code, saved = _live_snapshot(region, category, brand)
        if snapshot is None:
            fallback = True
        else:
            meta = _meta(snapshot, "live")
            if saved:
                meta["banner"] = (f"실데이터 호출 실패({error_code or 'ERROR'}) — 마지막으로 저장해 둔 실측 스냅샷"
                                  f"(측정 주 {snapshot.get('weekLabel')}) 기준으로 보여 드려요.")
                meta["fallback"] = True
                meta["saved"] = True
            if _store.is_unpublished(snapshot):
                return {"ok": True, "mode": "live", "fallback": False, "error_code": None, "banner": banner,
                        "meta": meta, "snapshot": snapshot, "unpublished": True, "empty": False,
                        "brand_id": None, "diagnosis": None}
            if _snapshot_is_empty(snapshot):
                return {"ok": True, "mode": "live", "fallback": False, "error_code": None, "banner": meta["banner"],
                        "meta": meta, "snapshot": snapshot, "unpublished": False, "empty": True,
                        "brand_id": None, "diagnosis": None}
            brand_id = snapshot.get("ourBrandId")
            if brand in [r["id"] for r in snapshot.get("rankings") or []] + [b["id"] for b in snapshot.get("extraBrands") or []]:
                brand_id = brand
            if not brand_id:
                abort(404)
            d = derive_diagnosis(snapshot, brand_id)
            return {"ok": True, "mode": "live", "fallback": False, "error_code": None, "banner": meta["banner"],
                    "meta": meta, "snapshot": snapshot, "brand_id": brand_id, "diagnosis": d,
                    "unpublished": False, "empty": False}
    # 데모(또는 라이브 실패 폴백 / 저장본으로 먼저 보기)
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
                "meta": meta, "snapshot": pair, "unpublished": True, "empty": False, "brand_id": None, "diagnosis": None}
    if _snapshot_is_empty(pair):
        return {"ok": True, "mode": mode, "fallback": fallback, "error_code": error_code, "banner": meta["banner"],
                "meta": meta, "snapshot": pair, "unpublished": False, "empty": True, "brand_id": None, "diagnosis": None}
    brand_id = _store.resolve_brand_id(pair, brand)
    if brand_id is None:
        abort(404)
    d = derive_diagnosis(pair, brand_id)
    return {"ok": True, "mode": "demo" if not fallback else "live_fallback", "fallback": fallback,
            "error_code": error_code, "banner": meta["banner"], "meta": meta, "snapshot": pair,
            "brand_id": brand_id, "diagnosis": d, "unpublished": False, "empty": False}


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


def _finish_diagnosis(snapshot: dict, diagnosis: dict) -> dict:
    """진단 모델에 GenRank 딥링크·처방번호를 붙인다(처방전 계산의 입력)."""
    d = dict(diagnosis)
    d["links"] = build_links(d)
    d["prescriptionNo"] = _prescription_no(snapshot, d["brand"]["id"])
    return d


def _rx_context(region: str, category: str, brand: str, *, force_saved: bool = False) -> dict:
    """`/rx` 페이지·.md·API 가 함께 쓰는 처리: 컨텍스트 + 처방전(rx)까지 계산."""
    ctx = _resolve(region, category, brand, force_saved=force_saved)
    if ctx.get("unpublished") or ctx.get("empty"):
        return ctx
    d = _finish_diagnosis(ctx["snapshot"], ctx["diagnosis"])
    channel_pref = (request.args.get("can") or request.args.get("channel") or "").strip() or None
    surface_pref = (request.args.get("ai") or request.args.get("surface") or "").strip() or None
    extra = request.args.get("extra", default=1, type=int) or 1
    rx = build_rx(d, ctx["snapshot"], channel_pref=channel_pref, surface_pref=surface_pref, extra=extra, now=datetime.now(KST))
    ctx["diagnosis"] = d
    ctx["rx"] = rx
    return ctx


def _prescription_no(snapshot: dict, brand_id: str) -> str:
    from geo_doctor.derive import prescription_number
    return prescription_number(snapshot, brand_id)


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
            "questionText": (pair.get("question") or {}).get("text") or "",
            "weekLabel": pair.get("weekLabel"),
        })
    return out


def _category_pages() -> list[dict]:
    seen: dict[str, dict] = {}
    for r in _recent_pairs():
        if r["category"] not in seen:
            seen[r["category"]] = {"key": r["category"], "nameKo": r["categoryName"],
                                   "url": url_for("category_page", category=r["category"])}
    return list(seen.values())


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
                "rx": url_for("rx", region=r["region"], category=r["category"], brand=r["brand"]),
                "question": url_for("question", region=r["region"], category=r["category"]),
            })
    except Exception:
        brand_pages = []
    try:
        cat_pages = _category_pages()
    except Exception:
        cat_pages = []
    return {
        "BRAND_PAGES": brand_pages,
        "CATEGORY_PAGES": cat_pages,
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
    home_rx = None
    home_pair = _store.get_pair("seoul-seocho", "services-health-dental")
    if home_pair and not _store.is_unpublished(home_pair) and not _snapshot_is_empty(home_pair):
        d = _finish_diagnosis(home_pair, derive_diagnosis(home_pair, home_pair.get("ourBrandId")))
        home_rx = build_rx(d, home_pair, now=datetime.now(KST))
    return render_template(
        "home.html", index=idx, meta=meta, recent=_recent_pairs(), home_rx=home_rx,
        home_calendar_url=url_for("calendar_ics", region="seoul-seocho", category="services-health-dental", brand="81do-dental"),
        home_md_url=url_for("rx_md", region="seoul-seocho", category="services-health-dental", brand="81do-dental"),
    )


@app.get("/rx/<region>/<category>/<brand>")
def rx(region: str, category: str, brand: str):
    """이번 주 처방전 — 내 브랜드 (실데이터 API)."""
    ctx = _rx_context(region, category, brand, force_saved=request.args.get("saved") == "1")
    if ctx["unpublished"]:
        return render_template("unpublished.html", ctx=ctx, page="unpublished", meta=ctx["meta"])
    if ctx["empty"]:
        return render_template("empty.html", ctx=ctx, snap=ctx["snapshot"], page="empty", meta=ctx["meta"])
    r = ctx["rx"]
    og_desc = (f"{r['region']['fullName']} {r['category']['nameKo']} {r['brand']['name']}: {r['diagnosisLine']}. "
               f"이번 주 처방은 {r['selected']['headline']} — {r['schedule']['deadlineLabel']} 마감, "
               f"{r['schedule']['checkLabel']} 재진. GenRank.com API v2 실측.")
    return render_template(
        "rx.html", rx=r, ctx=ctx, meta=ctx["meta"], page="rx", links=r["links"], og_desc=og_desc,
        calendar_url=url_for("calendar_ics", region=region, category=category, brand=brand),
        md_url=url_for("rx_md", region=region, category=category, brand=brand),
        og_image_override=public_root() + url_for("share_card", region=region, category=category, brand=brand),
    )


@app.get("/rx/<region>/<category>/<brand>.md")
def rx_md(region: str, category: str, brand: str):
    """처방전 메모를 노션·메신저에 붙일 수 있는 Markdown 파일로 내려받는다."""
    ctx = _rx_context(region, category, brand, force_saved=request.args.get("saved") == "1")
    if ctx["unpublished"] or ctx["empty"]:
        abort(404)
    md = ctx["rx"]["markdown"]
    base = public_root()
    md += (f"\n\n——\n처방전 주소: {base}{url_for('rx', region=region, category=category, brand=brand, can=ctx['rx']['channelPref'])}\n")
    return Response(md, content_type="text/markdown; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="geo-doctor-rx-{region}-{brand}.md"',
        "Cache-Control": "no-store",
    })


@app.get("/api/rx/<region>/<category>/<brand>")
def api_rx(region: str, category: str, brand: str):
    ctx = _rx_context(region, category, brand, force_saved=request.args.get("saved") == "1")
    if ctx["unpublished"]:
        return jsonify({"ok": True, "unpublished": True, "mode": ctx["mode"], "meta": ctx["meta"],
                        "nearbyRegions": ctx["snapshot"].get("nearbyRegions", [])})
    if ctx["empty"]:
        return jsonify({"ok": True, "empty": True, "mode": ctx["mode"], "meta": ctx["meta"]})
    r = dict(ctx["rx"])
    r.pop("payload", None)
    r.pop("candidates", None)
    r.pop("copyText", None)
    r.pop("markdown", None)
    return jsonify({"ok": True, "mode": ctx["mode"], "meta": ctx["meta"], "rx": r})


@app.get("/api/battle/<region>/<category>/<brand>")
def api_battle(region: str, category: str, brand: str):
    """v4 호환 별칭 — /api/rx 와 같은 응답."""
    return api_rx(region, category, brand)


# ---------------------------------------------------------------- 질문·업종 페이지 (질문/카테고리마다 따로 열리는 주소)

@app.get("/q/<region>/<category>")
def question(region: str, category: str):
    pair = _store.get_pair(region, category)
    if pair is None:
        abort(404)
    if _store.is_unpublished(pair) or _snapshot_is_empty(pair):
        snap = pair
        meta = _meta(pair, "demo")
        return render_template("unpublished.html", ctx={"snapshot": pair, "meta": meta}, page="unpublished", meta=meta)
    d = derive_diagnosis(pair, pair.get("ourBrandId"))
    links = build_links(d)
    surfaces = d["surfaces"]
    resp_map = {r.get("modelId"): r for r in pair.get("responses") or [] if r.get("status") in (None, "ok")}
    answers = []
    for s in surfaces:
        r = resp_map.get(s["modelId"]) or {}
        ents = sorted([e for e in (r.get("entities") or []) if e.get("id")],
                      key=lambda e: (e.get("rank") if e.get("rank") is not None else 99))
        answers.append({
            "modelId": s["modelId"], "shortName": s.get("shortName") or s.get("name"),
            "weightPct": s.get("weightPct"), "mentions4w": s.get("mentions4w"), "trials4w": s.get("trials4w"),
            "missing": s.get("missing"), "entities": ents,
            "names": [e.get("name") for e in ents],
            "hasResponse": bool(r),
        })
    rows = [r for r in (pair.get("rankings") or []) if r.get("id")]
    rows_sorted = sorted(rows, key=lambda r: r.get("rank") if r.get("rank") is not None else 9999)
    primary = next((r for r in rows_sorted if r["id"] == pair.get("ourBrandId")), rows_sorted[0] if rows_sorted else None)
    brands = [{"id": r["id"], "name": r["name"], "rank": r.get("rank")} for r in rows_sorted[:5]]
    if primary and all(b["id"] != primary["id"] for b in brands):
        brands.insert(0, {"id": primary["id"], "name": primary["name"], "rank": primary.get("rank")})
    meta = _meta(pair, "demo")
    return render_template(
        "question.html", snap=pair, q=pair.get("question") or {}, answers=answers, brands=brands,
        primary=primary, our_name=(primary or {}).get("name"), links=links, meta=meta, page="question",
        og_desc=(f"«{(pair.get('question') or {}).get('text')}» — {pair['region']['fullName']} {pair['category']['nameKo']} 질문에 "
                 f"AI 6곳이 이번 주 부른 곳 상위 3곳과 브랜드별 처방전 주소. GenRank.com 측정 주 {pair.get('weekLabel')}."),
    )


@app.get("/c/<category>")
def category_page(category: str):
    pairs = [p for p in (_store.pairs() or {}).values()
             if (p.get("category") or {}).get("key") == category and not _store.is_unpublished(p)]
    if not pairs:
        abort(404)
    cat = pairs[0].get("category") or {"key": category, "nameKo": category}
    regions = []
    for p in sorted(pairs, key=lambda x: (x.get("region") or {}).get("id") or ""):
        bid = p.get("ourBrandId")
        row = next((r for r in p.get("rankings") or [] if r.get("id") == bid), None)
        q = p.get("question") or {}
        regions.append({
            "regionName": (p.get("region") or {}).get("nameKo"),
            "questionText": q.get("text") or "",
            "weekLabel": p.get("weekLabel"),
            "responses": len([r for r in p.get("responses") or [] if r.get("status") in (None, "ok")]),
            "brands": p.get("districtTotal") or (p.get("category") or {}).get("brands"),
            "primaryName": row["name"] if row else (bid or ""),
            "rx_url": url_for("rx", region=(p.get("region") or {}).get("id"), category=category, brand=bid),
            "question_url": url_for("question", region=(p.get("region") or {}).get("id"), category=category),
            "gr_url": question_url(q.get("slug")),
        })
    meta = _meta(pairs[0], "demo")
    return render_template(
        "category.html", category=cat, regions=regions, meta=meta, page="category",
        links={"category": category_url(category)},
        og_desc=(f"{cat.get('nameKo')} AI 입소문 처방전 예시 — {len(regions)}개 지역의 질문 페이지와 이번 주 처방전. "
                 f"질문 {cat.get('questions', '—')}개 · 지역 질문 {cat.get('regionalQuestions', '—')}개 · GenRank.com 측정 주 {meta['weekLabel']}."),
    )


# ---------------------------------------------------------------- 옛 주소 → /rx 로 이동

def _redirect_to_rx(region: str, category: str, brand: str, target: str = "rx"):
    qs = request.query_string.decode("utf-8", "ignore")
    tail = ("?" + qs) if qs else ""
    if target == "md":
        return redirect(url_for("rx_md", region=region, category=category, brand=brand) + tail, code=301)
    return redirect(url_for("rx", region=region, category=category, brand=brand) + tail, code=301)


@app.get("/diagnose/<region>/<category>/<brand>")
def legacy_diagnose(region: str, category: str, brand: str):
    return _redirect_to_rx(region, category, brand)


@app.get("/prescription/<region>/<category>/<brand>")
def legacy_prescription(region: str, category: str, brand: str):
    return _redirect_to_rx(region, category, brand)


@app.get("/battle/<region>/<category>/<brand>")
def legacy_battle(region: str, category: str, brand: str):
    return _redirect_to_rx(region, category, brand)


@app.get("/battle/<region>/<category>/<brand>.md")
def legacy_battle_md(region: str, category: str, brand: str):
    return _redirect_to_rx(region, category, brand, target="md")


@app.get("/share/<region>/<category>/<brand>")
def legacy_share(region: str, category: str, brand: str):
    return _redirect_to_rx(region, category, brand)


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
        "uiVersion": "v5.1-prescription",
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
    ctx = _resolve(region, category, brand, force_saved=request.args.get("saved") == "1")
    if ctx["unpublished"]:
        return jsonify({"ok": True, "unpublished": True, "mode": ctx["mode"], "meta": ctx["meta"],
                        "nearbyRegions": ctx["snapshot"].get("nearbyRegions", [])})
    if ctx["empty"]:
        return jsonify({"ok": True, "empty": True, "mode": ctx["mode"], "meta": ctx["meta"]})
    d = ctx["diagnosis"]
    d = _finish_diagnosis(ctx["snapshot"], d)
    slim = {k: v for k, v in d.items() if k not in ("surfaceById",)}
    return jsonify({"ok": True, "unpublished": False, "empty": False, "mode": ctx["mode"], "banner": ctx["banner"],
                    "meta": ctx["meta"], "diagnosis": slim})


@app.get("/api/simulate/<region>/<category>/<brand>")
def api_simulate(region: str, category: str, brand: str):
    ctx = _resolve(region, category, brand, force_saved=request.args.get("saved") == "1")
    if ctx["unpublished"] or ctx["empty"]:
        abort(404)
    d = ctx["diagnosis"]
    surface_id = request.args.get("surface") or (d.get("battle") or {}).get("targetSurfaceId") or \
        (d["missingSurfaces"][0]["modelId"] if d["missingSurfaces"] else d["surfaces"][0]["modelId"])
    extra = request.args.get("extra", default=1, type=int)
    return jsonify({"ok": True, "simulation": simulate(ctx["snapshot"], d, surface_id, extra),
                    "simulator": {"formula": d["simulator"]["formula"], "disclaimer": d["simulator"]["disclaimer"],
                                  "combos": d["simulator"]["combos"]}})


@app.get("/share-card/<region>/<category>/<brand>.png")
def share_card(region: str, category: str, brand: str):
    ctx = _rx_context(region, category, brand, force_saved=request.args.get("saved") == "1")
    if ctx["unpublished"] or ctx["empty"]:
        abort(404)
    ratio = request.args.get("ratio", "og")
    ratio = "square" if ratio in ("square", "1080x1080", "1:1") else "og"
    png = render_share_card(ctx["rx"], ratio=ratio)
    return Response(png, mimetype="image/png", headers={"Cache-Control": "public, max-age=300"})


@app.get("/calendar/<region>/<category>/<brand>.ics")
def calendar_ics(region: str, category: str, brand: str):
    """복약 일정(.ics): ① 반영 마감 ② 재진(새 측정 공개) 두 일정으로 캘린더에 넣는다."""
    ctx = _rx_context(region, category, brand, force_saved=request.args.get("saved") == "1")
    if ctx["unpublished"] or ctx["empty"]:
        abort(404)
    r = ctx["rx"]
    s = r["schedule"]
    now = datetime.now(KST)
    fmt = "%Y%m%dT%H%M%SZ"

    def dt_utc(iso_date: str, hour: int) -> str:
        y, m, d = [int(x) for x in iso_date.split("-")]
        return datetime(y, m, d, hour, 0, tzinfo=KST).astimezone(timezone.utc).strftime(fmt)

    base = public_root()
    rx_url = base + url_for("rx", region=region, category=category, brand=brand)
    checklist = "\\n".join(f"- {c['text']}" for c in r["checklist"])
    summary1 = f"[GEO 닥터] 이번 주 처방 반영 마감 — {r['brand']['name']}"
    desc1 = (f"처방: {r['selected']['headline']}\\n"
             f"마감 {s['deadlineLabel']} {s['deadlineTime']} · {s['remainingLabel']}"
             + (f" · {s['holidayNote']}" if s.get("holidayNote") else "") + f"\\n{checklist}\\n처방전: {rx_url}\\n"
             f"출처: GenRank.com · 측정 주 {r['weekLabel']} ({r['weekStart']})")
    summary2 = f"[GEO 닥터] 재진 — 새 측정 주 처방 확인 ({r['brand']['name']})"
    desc2 = (f"새 측정 주 공개({s['checkLabel']}). 같은 처방전 주소를 다시 열면 새 처방과 지난 방문 대비 변화를 보여 드려요."
             f"\\n처방전: {rx_url}\\n출처: GenRank.com")

    def esc(t: str) -> str:
        return str(t).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

    ics = "\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//GEO Doctor//Weekly AI Word-of-Mouth Prescription//KO",
        "CALSCALE:GREGORIAN", "METHOD:PUBLISH", "X-WR-CALNAME:GEO 닥터 복약 일정",
        "BEGIN:VEVENT",
        f"UID:geo-doctor-rx-deadline-{region}-{category}-{r['brand']['id']}@railway.app",
        f"DTSTAMP:{now.astimezone(timezone.utc).strftime(fmt)}",
        f"DTSTART:{dt_utc(s['deadlineIso'], 18)}", f"DTEND:{dt_utc(s['deadlineIso'], 19)}",
        f"SUMMARY:{esc(summary1)}", f"DESCRIPTION:{esc(desc1)}", f"URL:{rx_url}",
        "BEGIN:VALARM", "TRIGGER:-PT2H", "ACTION:DISPLAY", "DESCRIPTION:GEO 닥터 반영 마감 2시간 전", "END:VALARM",
        "END:VEVENT",
        "BEGIN:VEVENT",
        f"UID:geo-doctor-rx-recheck-{region}-{category}-{r['brand']['id']}@railway.app",
        f"DTSTAMP:{now.astimezone(timezone.utc).strftime(fmt)}",
        f"DTSTART:{datetime.fromisoformat(s['checkIso']).astimezone(timezone.utc).strftime(fmt)}",
        f"DTEND:{(datetime.fromisoformat(s['checkIso']) + timedelta(minutes=30)).astimezone(timezone.utc).strftime(fmt)}",
        f"SUMMARY:{esc(summary2)}", f"DESCRIPTION:{esc(desc2)}", f"URL:{rx_url}",
        "BEGIN:VALARM", "TRIGGER:-PT30M", "ACTION:DISPLAY", "DESCRIPTION:GEO 닥터 재진 30분 전", "END:VALARM",
        "END:VEVENT", "END:VCALENDAR", "",
    ])
    return Response(ics, content_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="geo-doctor-rx-{region}-{r["brand"]["id"]}.ics"'})


@app.get("/og-image.png")
def og_image():
    """대표 OG 이미지(1200×630 PNG)."""
    with open(OG_IMAGE_PATH, "rb") as f:
        data = f.read()
    return Response(data, mimetype="image/png", headers={"Cache-Control": "public, max-age=3600"})


@app.get("/robots.txt")
def robots_txt():
    body = ("User-agent: *\nAllow: /\n"
            f"Sitemap: {public_root()}/sitemap.xml\n")
    return Response(body, mimetype="text/plain")


@app.get("/sitemap.xml")
def sitemap_xml():
    root = public_root()
    paths = ["/"]
    for r in _recent_pairs():
        paths.append(url_for("question", region=r["region"], category=r["category"]))
        paths.append(url_for("rx", region=r["region"], category=r["category"], brand=r["brand"]))
    for c in _category_pages():
        paths.append(c["url"])
    items = "".join(f"<url><loc>{root}{p}</loc><changefreq>weekly</changefreq><priority>{'1.0' if p == '/' else '0.8'}</priority></url>" for p in paths)
    xml = '<?xml version="1.0" encoding="UTF-8"?>' \
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + items + '</urlset>'
    return Response(xml, mimetype="application/xml")


# ---------------------------------------------------------------- errors

@app.errorhandler(404)
def not_found(e):
    meta = {"mode": config.mode(), "banner": config.banner_text(), "weekStart": "2026-12-20", "weekLabel": "2026-52", "methodologyVersion": "v7.2"}
    return render_template("error.html", page="error", code=404, meta=meta,
                           title="이 처방전 주소를 찾을 수 없어요",
                           message="지역·업종·브랜드 조합이 저장된 스냅샷에 없어요. 홈에서 지역과 업종을 다시 골라 주세요."), 404


@app.errorhandler(500)
def server_error(e):
    meta = {"mode": config.mode(), "banner": config.banner_text(), "weekStart": "2026-12-20", "weekLabel": "2026-52", "methodologyVersion": "v7.2"}
    return render_template("error.html", page="error", code=500, meta=meta,
                           title="처방전 데이터를 불러오지 못했어요",
                           message="잠시 후 다시 시도해 주세요. 문제가 계속되면 홈으로 돌아가 다시 선택해 주세요."), 500


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=False)
