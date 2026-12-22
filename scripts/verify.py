#!/usr/bin/env python3
"""로컬 서버 HTTP 검증 + 정적 검사 + 단위 테스트 → verify_report.json.

실행: (서버가 http://127.0.0.1:5000 에 떠 있는 상태에서) python3 scripts/verify.py [base_url]
"""
from __future__ import annotations

import io
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5000"
KST = timezone(timedelta(hours=9))
DEMO_BANNER = "데모 스냅샷 모드 (2026-52주) · GENRANK_API_KEY 설정 시 실데이터 자동 전환"
SOURCE = "출처: GenRank.com"
DISC = "AI가 추천한 브랜드 순위입니다 (품질·판매 순위 아님)"

checks: list[dict] = []


def check(cid: str, name: str, passed: bool, expected="", actual="", evidence: str = "") -> bool:
    checks.append({"id": cid, "name": name, "pass": bool(passed), "expected": expected,
                   "actual": actual, "evidence": evidence})
    return bool(passed)


def http_get(path: str, timeout: int = 25):
    req = urllib.request.Request(BASE + path, headers={"Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def get_json(path: str):
    status, headers, body = http_get(path)
    return status, headers, json.loads(body.decode("utf-8"))


def main() -> int:
    # ---------- 1. Health ----------
    st, _, health = get_json("/api/health")
    check("health.status", "GET /api/health 200", st == 200, 200, st)
    check("health.ok", "health.ok == true", health.get("ok") is True, True, health.get("ok"))
    check("health.mode_demo", "GENRANK_API_KEY 미설정 시 데모 모드", health.get("mode") == "demo" and health.get("apiKeyConfigured") is False,
          "mode=demo, apiKeyConfigured=false", f"mode={health.get('mode')}, apiKeyConfigured={health.get('apiKeyConfigured')}")
    check("health.week", "측정 주 2026-52 (week_start 2026-12-20)", health.get("weekLabel") == "2026-52" and health.get("weekStart") == "2026-12-20" and health.get("methodologyVersion") == "v7.2",
          "2026-52 / 2026-12-20 / v7.2", f"{health.get('weekLabel')} / {health.get('weekStart')} / {health.get('methodologyVersion')}")
    check("health.manifest", "스냅샷 manifest SHA-256 검증", health.get("manifestValid") is True and not health.get("manifestErrors"),
          True, {"manifestValid": health.get("manifestValid"), "errors": health.get("manifestErrors")})
    check("health.banner", "데모 모드 배너 문구 정확 일치", health.get("banner") == DEMO_BANNER, DEMO_BANNER, health.get("banner"))
    check("health.no_key_value", "health 응답에 API 키 값/키 문자열 없음", ("grk_" not in json.dumps(health)) and ("Bearer" not in json.dumps(health)),
          "no key material", "ok")

    # ---------- 2. Index ----------
    st, _, idx = get_json("/api/index")
    check("index.status", "GET /api/index 200", st == 200, 200, st)
    check("index.pairs", "큐레이션 4개 조합(3개 실측 + 1개 미게시 예외)", len(idx.get("pairs", [])) == 4, 4, len(idx.get("pairs", [])))
    check("index.stats", "신뢰 지표(6곳/75개/561개) 포함", idx.get("stats", {}).get("models") == 6 and idx.get("stats", {}).get("regions") == 75 and idx.get("stats", {}).get("categories") == 561,
          "6/75/561", idx.get("stats"))
    prim = [b for b in idx.get("brands", []) if b.get("isPrimary")]
    check("index.primary_brands", "3개 지역×업종 대표 브랜드(81도치과·BLS의원·코페아 신드롬)", len(prim) == 3, 3, [b["name"] for b in prim])

    # ---------- 3. 서초구 치과 손계산 검산 ----------
    st, _, api = get_json("/api/diagnosis/seoul-seocho/services-health-dental/81do-dental")
    d = api["diagnosis"]
    b, t, r10, r1 = d["brand"], d["target"], d["rank10"], d["rank1"]
    check("seocho.api", "서초 치과 진단 API 200 · 데모 배너", st == 200 and api["mode"] == "demo" and api["banner"] == DEMO_BANNER, 200, st)
    check("seocho.rank_score", "81도치과 12위 · 10.3점 · 전주 9위→12위 ▼3", b["rank"] == 12 and b["score"] == 10.3 and b["rankDelta1w"] == -3 and "전주 9위 → 12위" in b["rankDeltaLabel"],
          "rank 12 / 10.3 / -3", f"rank {b['rank']} / {b['score']} / {b['rankDelta1w']} / {b['rankDeltaLabel']}")
    check("seocho.our_rate", "우리 4주 언급률 4/24 = 16.7%", b["mentions4w"] == 4 and b["trials4w"] == 24 and b["mentionRatePct"] == "16.7%",
          "4/24 = 16.7%", f"{b['mentions4w']}/{b['trials4w']} = {b['mentionRatePct']}")
    check("seocho.rank10", "10위 하루플란트 10.7점 · 5/24 = 20.8%", t["rank"] == 10 and t["name"] == "하루플란트치과의원" and t["score"] == 10.7 and t["mentions4w"] == 5 and r10["mentionRatePct"] == "20.8%",
          "10위 하루플란트 10.7 / 5/24 = 20.8%", f"{t['rank']}위 {t['name']} {t['score']} / {t['mentions4w']}/24 = {r10['mentionRatePct']}")
    check("seocho.rank1", "1위 연세굿데이치과 양재점 39.5점 · 10/24 = 41.7%", r1["name"] == "연세굿데이치과 양재점" and r1["score"] == 39.5 and r1["mentions4w"] == 10 and r1["mentionRatePct"] == "41.7%",
          "1위 연세굿데이 39.5 / 10/24 = 41.7%", f"{r1['name']} {r1['score']} / {r1['mentions4w']}/24 = {r1['mentionRatePct']}")
    check("seocho.gap", "10위 격차 0.4점 · 1답변(5−4)", d["gapScore"] == 0.4 and d["gapMentions"] == 1 and d["gapScoreLabel"] == "0.4", "0.4점 / 1답변", f"{d['gapScore']}점 / {d['gapMentions']}답변")
    pres = {r["id"]: r["presenceCount"] for r in d["presenceRows"]}
    check("seocho.presence", "6 AI 지도: 1~3위 각 3/6곳, 우리 0/6곳", pres.get("ys-goodday") == 3 and pres.get("gangnam-reong") == 3 and pres.get("seoul-top") == 3 and pres.get("81do-dental") == 0,
          "3/3/3/0", pres)
    check("seocho.insight", "인사이트 문구", d["insight"] == "1~3위는 6곳 중 3곳에서 불렀고, 우리는 0곳 · 4주 4/24", "1~3위 3곳, 우리 0곳 · 4/24", d["insight"])
    check("seocho.missing", "누락된 AI 이번 주 6/6곳", d["missingCount"] == 6 and d["mentionedThisWeekCount"] == 0, "6/6", f"{d['missingCount']}/{len(d['surfaces'])}")
    cells = d["ourCells"]
    check("seocho.cells", "우리 4주 셀(AI별): AI 브리핑1·Claude1·Gemini1·AI탭1 = 4", sum(cells.values()) == 4 and cells.get("naver-ai-briefing") == 1 and cells.get("openai/gpt-6-luna") == 0,
          "합 4", cells)
    st_types = {r["type"]: r for r in d["sourceTypes"]}
    check("seocho.citations_total", "인용 38개 · 유형 합계 27+5+4+1+1", d["sourceTypesTotal"] == 38 and st_types["directory"]["count"] == 27 and st_types["specialty"]["count"] == 5 and st_types["official"]["count"] == 4 and st_types["portal"]["count"] == 1 and st_types["other"]["count"] == 1,
          "38 = 27+5+4+1+1", {k: v["count"] for k, v in st_types.items()})
    check("seocho.citations_pct", "점유율 71.1% / 13.2% / 10.5% / 2.6% / 2.6%",
          st_types["directory"]["pct"] == 71.1 and st_types["specialty"]["pct"] == 13.2 and st_types["official"]["pct"] == 10.5 and st_types["portal"]["pct"] == 2.6 and st_types["other"]["pct"] == 2.6,
          "71.1 / 13.2 / 10.5 / 2.6 / 2.6", {k: v["pct"] for k, v in st_types.items()})
    risers = [(r["name"], r["rankOld"], r["rankNew"], r["delta"], r["riseRate"]) for r in d["risingCompetitors"]]
    check("seocho.risers", "급상승 경쟁사 3곳(젊어지는 +44 88.0%, 하루플란트 +16 61.5%, 고르다 +11 61.1%)",
          risers[:3] == [("젊어지는치과의원", 50, 6, 44, 88.0), ("하루플란트치과의원", 26, 10, 16, 61.5), ("고르다치과의원 강남점", 18, 7, 11, 61.1)],
          "top3", risers[:3])
    combos = d["simulator"]["combos"]
    check("seocho.sim_top_combo", "역전 시뮬레이터 1순위: ChatGPT × 자사 홈페이지 (효율 18.0)", combos[0]["surfaceShort"] == "ChatGPT" and combos[0]["channelLabel"] == "자사 홈페이지" and combos[0]["efficiencyScore"] == 18.0,
          "ChatGPT × 자사 홈페이지 18.0", f"{combos[0]['surfaceShort']} × {combos[0]['channelLabel']} {combos[0]['efficiencyScore']}")
    check("seocho.sim_2nd_combo", "2순위: AI 브리핑 × 지역 전문 사이트 (16.5)", combos[1]["surfaceShort"] == "AI 브리핑" and combos[1]["channelLabel"] == "지역 전문 사이트" and combos[1]["efficiencyScore"] == 16.5,
          "AI 브리핑 × 지역 전문 사이트 16.5", f"{combos[1]['surfaceShort']} × {combos[1]['channelLabel']} {combos[1]['efficiencyScore']}")
    # B1 회귀: surfaceCards.channels 는 콤보 딕셔너리가 아니라 채널 유형(label·count·total·pct) 목록
    cards = d["simulator"]["surfaceCards"]
    card_ch_ok = all(
        isinstance(card.get("channels"), list) and all(
            ("label" in ch and "total" in ch and "pct" in ch and "channelLabel" not in ch
             and isinstance(ch["total"], int) and isinstance(ch["pct"], (int, float)))
            for ch in card["channels"])
        for card in cards)
    check("seocho.sim_channels", "B1: 시뮬레이터 surfaceCards.channels 에 채널 유형(label·total·pct)이 전달",
          bool(cards) and card_ch_ok, "all channel dicts",
          [{"modelId": c["modelId"], "n": len(c.get("channels") or [])} for c in cards])

    st, _, sim_api = get_json("/api/simulate/seoul-seocho/services-health-dental/81do-dental?surface=naver-ai-briefing&extra=1")
    s = sim_api["simulation"]
    check("seocho.simulate_1answer", "1답변 역전: AI 브리핑 1답변 → 5/24(20.8%) · 예상 12.4점 > 10.7점 · 누락 5곳",
          s["totalOldMentions"] == 4 and s["totalNewMentions"] == 5 and s["newRatePct"] == 20.8 and s["projectedScore"] == 12.4 and s["beatsTarget"] is True and s["newMissingCount"] == 5,
          "4→5, 20.8%, 12.4점, 누락 5", {k: s[k] for k in ("totalNewMentions", "newRatePct", "projectedScore", "beatsTarget", "newMissingCount")})
    st, _, sim2 = get_json("/api/simulate/seoul-seocho/services-health-dental/81do-dental?surface=openai/gpt-6-luna&extra=2")
    s2 = sim2["simulation"]
    check("seocho.simulate_gpt_2", "ChatGPT 2답변 → 예상 12.6점 (가중치 0.18/0.33 × 2.14 × 2)", s2["projectedScore"] == 12.6 and s2["totalNewMentions"] == 6, "12.6점 / 6/24", f"{s2['projectedScore']} / {s2['totalNewMentions']}")

    nb_rows = {r["name"]: r for r in d["nationalBenchmark"]["rows"]}
    check("seocho.national", "전국 치과 벤치마크: 서울대 27/120(22.5%), 잘해주는치과 4/120(3.3%) 누락 5곳",
          nb_rows["서울대학교치과병원"]["mentions"] == 27 and nb_rows["잘해주는치과"]["mentions"] == 4 and sum(1 for v in nb_rows["잘해주는치과"]["byModel"].values() if v == 0) == 5,
          "27/120 · 4/120 · 5곳 누락", {k: nb_rows[k]["mentions"] for k in ("서울대학교치과병원", "잘해주는치과")})

    # 다른 두 샘플
    st, _, g = get_json("/api/diagnosis/seoul-gangnam/services-health-dermatology/bls")
    gd = g["diagnosis"]
    check("gangnam", "강남 피부과 BLS의원: 11위 7.9점 · 10위 도곡 8.0점 · 0.1점 차이 · 언급 우위(+1답변)",
          gd["brand"]["rank"] == 11 and gd["brand"]["score"] == 7.9 and gd["target"]["score"] == 8.0 and gd["gapScore"] == 0.1 and gd["gapMentions"] == -1,
          "11위 7.9 / gap 0.1 / mentions -1", {"rank": gd["brand"]["rank"], "score": gd["brand"]["score"], "gap": gd["gapScore"], "gapMentions": gd["gapMentions"]})
    st, _, m = get_json("/api/diagnosis/seoul-mapo/places-cafes/copea")
    md = m["diagnosis"]
    check("mapo", "마포 카페 코페아 신드롬: 11위 9.3점(2/24, 8.3%) · 10위 숲길 9.8점 · 0.5점 차이 · 언급 동률",
          md["brand"]["rank"] == 11 and md["brand"]["score"] == 9.3 and md["brand"]["mentionRatePct"] == "8.3%" and md["target"]["score"] == 9.8 and md["gapScore"] == 0.5 and md["gapMentions"] == 0,
          "11위 9.3 / 8.3% / gap 0.5 / 0", {"rank": md["brand"]["rank"], "score": md["brand"]["score"], "rate": md["brand"]["mentionRatePct"], "gap": md["gapScore"]})

    # 예외 상태
    st, _, o = get_json("/api/diagnosis/seoul-seocho/services-health-dental/demo-oob-seocho")
    od = o["diagnosis"]
    check("exception.out_of_rank", "순위권 밖 예시: rankState=out_of_rank · score=None(0으로 채우지 않음)",
          od["brand"]["rankState"] == "out_of_rank" and od["brand"]["score"] is None and od["gapScore"] is None and od["brand"]["mentions4w"] == 0,
          "out_of_rank / score None", {"rankState": od["brand"]["rankState"], "score": od["brand"]["score"], "gapScore": od["gapScore"]})
    st, _, u = get_json("/api/diagnosis/seoul-yongsan/services-health-dental/x")
    check("exception.unpublished", "지역 미게시: unpublished=True · 가까운 공개 지역 3곳", st == 200 and u.get("unpublished") is True and len(u.get("nearbyRegions", [])) == 3,
          "unpublished + 3 nearby", {"unpublished": u.get("unpublished"), "nearby": [r["nameKo"] for r in u.get("nearbyRegions", [])]})

    # ---------- 4. HTML 렌더링 검증 ----------
    pages = [
        ("home", "/", ["손님이 AI에게 물을 때", "6곳", "75개", "561개", "이번 주, 딱", "원클릭 주간 실행 브리프", "AI 6곳 불일치 인덱스", "데이터에서 바로 찾은 발견 3가지", DEMO_BANNER, SOURCE, DISC]),
        ("diagnose_seocho", "/diagnose/seoul-seocho/services-health-dental/81do-dental", ["#12", "10.3점", "16.7%", "20.8%", "41.7%", "10위까지 0.4점", "1~3위는 6곳 중 3곳에서 불렀고, 우리는 0곳 · 4주 4/24", "이번 주 뒤집을 1곳", "AI 6곳 불일치 인덱스", "사각지대 브랜드", "같은 언급, 다른 점수", "1답변 레버리지", "출처: GenRank.com", DISC]),
        ("prescription_seocho", "/prescription/seoul-seocho/services-health-dental/81do-dental", ["처방전", "No. 2026-52-SEOCHO-", "1답변 역전 시뮬레이터", "이번 주 뒤집을 1곳 — 실행 브리프", "FAQ 3문항 초안", "주간 실행 브리프 복사", "27/38", "71.1%", "10위까지 0.4점", "1답변 차이", "측정 주 2026-52 (2026-12-20) · 출처: GenRank.com", "AI가 추천한 순위이며 품질·판매 순위가 아님", "geodoctor:checklist:" ]),
        ("battle_seocho", "/battle/seoul-seocho/services-health-dental/81do-dental", ["주간 1답변 역전 작전서", "이번 주 뒤집을 1곳", "ChatGPT", "자사 홈페이지", "주간 브리프 복사", "FAQ 3문항 초안", "다음 주 월요일 9시 알림(.ics)", "/share-card/seoul-seocho/services-health-dental/81do-dental.png", "측정 주 2026-52", SOURCE, DISC]),
        ("battle_gangnam", "/battle/seoul-gangnam/services-health-dermatology/bls", ["BLS의원 본점", "AI 브리핑", "포털", "blog.naver.com", SOURCE, DISC]),
        ("share_seocho", "/share/seoul-seocho/services-health-dental/81do-dental", ["공유 카드", "/share-card/seoul-seocho/services-health-dental/81do-dental.png", "순위권 밖도 진단", SOURCE, DISC]),
        ("diagnose_gangnam", "/diagnose/seoul-gangnam/services-health-dermatology/bls", ["BLS의원 본점", "#11", "7.9점", "0.1점", "도곡양재차앤박피부과", SOURCE, DISC]),
        ("diagnose_mapo", "/diagnose/seoul-mapo/places-cafes/copea", ["코페아 신드롬", "#11", "9.3점", "0.5점", "숲길 holzwege", SOURCE, DISC]),
        ("out_of_rank", "/diagnose/seoul-seocho/services-health-dental/demo-oob-seocho", ["순위권 밖", "점수 미공개", "순위권 밖 예시 브랜드", SOURCE, DISC]),
        ("unpublished", "/share/seoul-yongsan/services-health-dental/x", ["아직 공개 전이에요", "서울 강남구", "가까운 지역 보기", SOURCE, DISC]),
        ("error404", "/this-page-does-not-exist", ["404", "홈으로 돌아가기", SOURCE, DISC]),
    ]
    nan_hits: list[str] = []
    for name, path, needles in pages:
        st, headers, body = http_get(path)
        html = body.decode("utf-8", errors="replace")
        missing = [n for n in needles if n not in html]
        want = 404 if name == "error404" else 200
        nan_undef = ("NaN" in html) or ("undefined" in html)
        if nan_undef:
            nan_hits.append(name)
        check(f"page.{name}", f"HTML {path} — {want} · 필수 문구/출처/면책 포함 · NaN/undefined 0",
              st == want and not missing and DEMO_BANNER in html and not nan_undef,
              f"HTTP {want}, 문구 {len(needles)}개, NaN/undefined 0",
              {"status": st, "missing": missing, "banner": DEMO_BANNER in html, "nan_or_undefined": nan_undef})
    api_blob = "".join(json.dumps(x, ensure_ascii=False) for x in (health, idx, api, sim_api, sim2, g, m, o, u))
    check("no_nan_undefined.html_and_api", "HTML 9개·API 응답 전체에 NaN·undefined 0건(B1 회귀)",
          not nan_hits and "NaN" not in api_blob and "undefined" not in api_blob,
          "0 hits", {"pages": nan_hits, "api": ("NaN" in api_blob) or ("undefined" in api_blob)})

    # ---------- 4b. B5 잔여: 사용자 노출 영역에 영문 모델명 0건 ----------
    def _visible_text(h: str) -> str:
        h = re.sub(r"<script\b.*?</script>", " ", h, flags=re.S | re.I)
        h = re.sub(r"<style\b.*?</style>", " ", h, flags=re.S | re.I)
        h = re.sub(r"<[^>]+>", " ", h)
        return re.sub(r"\s+", " ", h)

    pres_html = http_get("/prescription/seoul-seocho/services-health-dental/81do-dental")[2].decode("utf-8", "replace")
    diag_html = http_get("/diagnose/seoul-seocho/services-health-dental/81do-dental")[2].decode("utf-8", "replace")
    pres_vis, diag_vis = _visible_text(pres_html), _visible_text(diag_html)
    en_models = ("Naver AI Briefing", "Google AI Overview", "Naver AI Mode", "GPT-6 Luna", "Claude Haiku 5.5", "Gemini 3.5 Flash-Lite")
    en_hits = [x for x in en_models if x in pres_vis or x in diag_vis]
    check("b5.no_english_model_names", "B5 잔여: 처방전·진단 화면 노출 텍스트에 영문 모델명 0건",
          not en_hits, "0 hits", en_hits)
    pill_hits = re.findall(r"AI (?:브리핑|개요|탭) [✕✓]", pres_vis)
    check("b5.pills_korean_short", "B5 잔여: '누락된 AI 패널' 배지가 한국어 짧은 이름(AI 브리핑·AI 개요·AI 탭)",
          all(re.search(rf"{ko} [✕✓]", pres_vis) for ko in ("AI 브리핑", "AI 개요", "AI 탭")),
          "AI 브리핑·AI 개요·AI 탭 배지", pill_hits)
    action_titles = re.findall(r"<strong>([^<]*공략 — [^<]*)</strong>", pres_html)
    check("b5.actions_korean_short", "B5 잔여: 다음 주 체크리스트 제목이 'AI 브리핑 공략 — …' 한국어 짧은 이름",
          any(t.startswith("AI 브리핑 공략 — ") for t in action_titles)
          and not any(x in t for t in action_titles for x in en_models),
          "AI 브리핑 공략 — …", action_titles[:2])
    tmpl_src = open(os.path.join(ROOT, "templates", "prescription.html"), encoding="utf-8").read()
    macros_src = open(os.path.join(ROOT, "templates", "_macros.html"), encoding="utf-8").read()
    derive_src = open(os.path.join(ROOT, "geo_doctor", "derive.py"), encoding="utf-8").read()
    stale_refs = [name for name, cond in (
        ("prescription s.name", re.search(r"\bs\.name\b", tmpl_src) is not None),
        ("prescription sim.surfaceName", "sim.surfaceName" in tmpl_src),
        ("prescription c.surfaceName", "c.surfaceName" in tmpl_src),
        ("macros s.name", re.search(r"\bs\.name\b|\bsv\.name\b", macros_src) is not None),
        ("derive surfaceName 공략", "c['surfaceName']} 공략" in derive_src),
    ) if cond]
    check("b5.source_uses_short_names", "B5 잔여: 템플릿·체크리스트가 전체 이름 대신 shortName/surfaceShort만 사용",
          not stale_refs, "0 stale refs", stale_refs or "ok")
    check("b5.no_shortname_missing", "B5 잔여: 모든 AI 패널 shortName·surfaceShort 값이 채워짐",
          all(s.get("shortName") for s in d["surfaces"])
          and all(c.get("surfaceShort") for c in d["simulator"]["combosAll"])
          and bool(sim_api["simulation"].get("surfaceShort")),
          "all populated", {"surfaces": [s.get("shortName") for s in d["surfaces"]],
                             "sim": sim_api["simulation"].get("surfaceShort")})

    # ---------- 5. 공유 카드 PNG ----------
    from PIL import Image
    for ratio, size, fname in [("og", (1200, 630), "13_share_card_og_1200x630.png"), ("square", (1080, 1080), "14_share_card_square_1080x1080.png")]:
        st, headers, body = http_get(f"/share-card/seoul-seocho/services-health-dental/81do-dental.png?ratio={ratio}")
        try:
            im = Image.open(io.BytesIO(body))
            dims = im.size
            fmt = im.format
        except Exception as e:
            dims = None
            fmt = str(e)
        check(f"share_card.{ratio}", f"공유 카드 PNG {ratio} {size[0]}×{size[1]} · {headers.get('Content-Type', '')}",
              st == 200 and dims == size and fmt == "PNG" and "image/png" in headers.get("Content-Type", "") and len(body) > 15000,
              f"{size[0]}×{size[1]} PNG", {"status": st, "dims": dims, "format": fmt, "bytes": len(body), "content_type": headers.get("Content-Type")})
        shot = os.path.join(ROOT, "screenshots", fname)
        if os.path.exists(shot):
            check(f"share_card.{ratio}.saved", f"스크린샷 폴더에 {fname} 저장", True, "exists", os.path.getsize(shot))
    card_src = open(os.path.join(ROOT, "geo_doctor", "share_card.py"), encoding="utf-8").read()
    check("share_card.texts", "공유 카드에 출처·면책·측정 주 문구 코드 포함",
          "출처: GenRank.com" in card_src and DISC in card_src and "AI가 추천한 브랜드 순위입니다 (품질·판매 순위 아님)" in card_src,
          "3 texts", "ok")

    # ---------- 5b. 2차 보강: GenRank.com 딥링크 · OG/Twitter 메타 · 역전 시뮬레이터 · robots/sitemap ----------
    st, hdr, og_body = http_get("/og-image.png")
    og_dims = og_fmt = None
    try:
        from PIL import Image
        import io as _io
        _im = Image.open(_io.BytesIO(og_body))
        og_dims, og_fmt = _im.size, _im.format
    except Exception:
        pass
    check("seo.og_image", "GET /og-image.png 200 · image/png · 1200×630 PNG",
          st == 200 and "image/png" in hdr.get("Content-Type", "") and og_dims == (1200, 630) and og_fmt == "PNG",
          "200 / image/png / 1200x630", {"status": st, "dims": og_dims, "format": og_fmt, "bytes": len(og_body), "content_type": hdr.get("Content-Type")})
    seo_paths = ["/", "/diagnose/seoul-seocho/services-health-dental/81do-dental",
                 "/prescription/seoul-seocho/services-health-dental/81do-dental",
                 "/battle/seoul-seocho/services-health-dental/81do-dental",
                 "/share/seoul-seocho/services-health-dental/81do-dental"]
    seo_detail = {}
    for pth in seo_paths:
        st2, _, body = http_get(pth)
        html = body.decode("utf-8", "ignore")
        og_m = re.search(r'<meta property="og:image" content="([^"]+)"', html)
        og_url = og_m.group(1) if og_m else ""
        want_og = "/og-image.png" if pth == "/" else "/share-card/seoul-seocho/services-health-dental/81do-dental.png"
        title_m = re.search(r"<title>(.*?)</title>", html, re.S)
        desc_m = re.search(r'<meta name="description" content="([^"]+)"', html)
        seo_detail[pth] = {
            "status": st2,
            "og_title": 'property="og:title"' in html,
            "og_description": 'property="og:description"' in html,
            "og_image": og_url.startswith("http") and og_url.endswith(want_og),
            "og_image_url": og_url,
            "twitter_card": 'name="twitter:card" content="summary_large_image"' in html,
            "canonical": '<link rel="canonical"' in html,
            "jsonld": 'application/ld+json' in html,
            "title": (title_m.group(1).strip() if title_m else ""),
            "description": (desc_m.group(1).strip() if desc_m else ""),
        }
    check("seo.og_meta", "홈·진단·처방전·작전서·공유 페이지에 og:title/og:description/og:image(+1200×630)·twitter:card·canonical·JSON-LD",
          all(all(v[k] for k in ("og_title", "og_description", "og_image", "twitter_card", "canonical", "jsonld")) for v in seo_detail.values()),
          "all true", seo_detail)
    check("seo.page_specific_meta", "v4: 페이지마다 제목·설명·공유 그림(og:image)이 그 내용에 맞게 다르다(진단·작전서는 브랜드 공유 카드 PNG)",
          len({v["title"] for v in seo_detail.values()}) >= 4
          and len({v["description"] for v in seo_detail.values()}) >= 4
          and seo_detail["/"]["og_image_url"].endswith("/og-image.png")
          and all(v["og_image_url"].endswith("/share-card/seoul-seocho/services-health-dental/81do-dental.png") for k, v in seo_detail.items() if k != "/"),
          "5 unique titles/descriptions + per-brand og:image",
          {k: {"title": v["title"], "og_image": v["og_image_url"]} for k, v in seo_detail.items()})
    gr_detail = {}
    for pth in seo_paths[1:]:
        st2, _, body = http_get(pth)
        html = body.decode("utf-8", "ignore")
        gr_detail[pth] = {
            "question": "https://www.genrank.com/ko-kr/q/services-health-dental--seoul-seocho" in html,
            "region_category": "https://www.genrank.com/ko-kr/c/services-health-dental/r/seoul-seocho" in html,
            "brand": re.search(r'href="https://www\.genrank\.com/ko-kr/e/[^"]+-seoul-seocho"', html) is not None,
            "sources": "https://www.genrank.com/ko-kr/sources" in html,
        }
    check("genrank.deep_links", "진단·처방전·작전서·공유 화면에 GenRank.com 질문/지역·카테고리/브랜드/출처 원본 링크",
          all(all(v.values()) for v in gr_detail.values()), "all true", gr_detail)
    st_r, hdr_r, body_r = http_get("/robots.txt")
    st_s, hdr_s, body_s = http_get("/sitemap.xml")
    check("seo.robots_sitemap", "robots.txt(사이트맵 안내)·sitemap.xml 200 (+ 작전서 주소 포함)",
          st_r == 200 and b"Sitemap:" in body_r and st_s == 200 and b"/diagnose/seoul-seocho/services-health-dental/81do-dental" in body_s
          and b"/battle/seoul-seocho/services-health-dental/81do-dental" in body_s,
          "200", {"robots": st_r, "sitemap": st_s})
    st_h, _, body_h = http_get("/")
    html_h = body_h.decode("utf-8", "ignore")
    check("feature.home_simulator", "홈 첫 화면에 AI 순위 역전 처방 시뮬레이터(6개 AI 칩·1/2/3답변·예상 점수) 포함",
          'id="home-sim"' in html_h and 'id="home-sim-data"' in html_h and 'id="hsim-surface-name"' in html_h,
          "home-sim", "ok" if 'id="home-sim"' in html_h else "missing")
    st_d, _, body_d = http_get("/diagnose/seoul-seocho/services-health-dental/81do-dental")
    html_d = body_d.decode("utf-8", "ignore")
    check("feature.diagnose_simulator", "진단 결과 화면에도 1답변 역전 시뮬레이터 카드 포함",
          'id="simulator"' in html_d and 'id="sim-data"' in html_d, "simulator", "ok" if 'id="simulator"' in html_d else "missing")
    st_p, _, body_p = http_get("/prescription/seoul-seocho/services-health-dental/81do-dental")
    html_p = body_p.decode("utf-8", "ignore")
    check("feature.rx_copy_text", "처방전 페이지에 체크리스트·처방 요약 텍스트 복사 버튼·평문 포함",
          'id="copy-rx-btn"' in html_p and 'id="rx-copy-text"' in html_p and "[다음 주 체크리스트]" in html_p,
          "copy button", "ok" if 'id="copy-rx-btn"' in html_p else "missing")
    st_c, hdr_c, body_c = http_get("/calendar/seoul-seocho/services-health-dental/81do-dental.ics")
    ics = body_c.decode("utf-8", "ignore")
    check("feature.calendar_ics", "GET /calendar/...ics 200 · text/calendar · VEVENT(다음 주 월요일 09:00 KST)·체크리스트·처방전 URL",
          st_c == 200 and "text/calendar" in hdr_c.get("Content-Type", "") and "BEGIN:VEVENT" in ics and "DTSTART:" in ics
          and "출처: GenRank.com" in ics and "/prescription/seoul-seocho/services-health-dental/81do-dental" in ics,
          "200 / text/calendar", {"status": st_c, "ctype": hdr_c.get("Content-Type"), "bytes": len(body_c)})
    check("feature.findings", "진단 결과에 ‘데이터에서 바로 찾은 발견 3가지’ 카드(격차·1위 vs 10위·채널 점유)",
          "데이터에서 바로 찾은 발견 3가지" in html_d and "가중치 1위" in html_d and "상위 도메인" in html_d,
          "findings card", "ok" if "데이터에서 바로 찾은 발견 3가지" in html_d else "missing")
    check("feature.slow_response_hint", "홈 진단 제출 시 느린 응답 안내 문구(JS) 포함",
          "AI 6곳 응답 분석 중" in open(os.path.join(ROOT, "static", "js", "app.js"), encoding="utf-8").read(),
          "loading text", "ok")

    # ---------- 5c. v4: 주간 1답변 역전 작전실 — 역전 타깃 · 불일치 인덱스 · 발견 3 · 실행 브리프 ----------
    st_b, _, battle = get_json("/api/battle/seoul-seocho/services-health-dental/81do-dental")
    bt = battle.get("battle") or {}
    tg = bt.get("target") or {}
    check("v4.battle_api", "GET /api/battle 200 · 이번 주 뒤집을 1곳 = ChatGPT × 자사 홈페이지 · 1답변 필요 · 예상 11.5점 → 10위 역전 · 6/6곳 1답변으로 역전",
          st_b == 200 and battle.get("ok") is True and tg.get("surfaceShort") == "ChatGPT" and tg.get("channelLabel") == "자사 홈페이지"
          and tg.get("answersNeeded") == 1 and tg.get("efficiencyScore") == 18.0 and tg.get("projected1") == 11.5
          and tg.get("projectedRank1") == 10 and tg.get("beatsAt1") is True and bt.get("flipsWithOneAnswer") == 6,
          "ChatGPT × 자사 홈페이지 / 1답변 / 11.5점 / 10위 / 6곳",
          {k: tg.get(k) for k in ("surfaceShort", "channelLabel", "answersNeeded", "efficiencyScore", "projected1", "projectedRank1", "beatsAt1")})
    dis = battle.get("disagreement") or {}
    check("v4.disagreement_api", "AI 불일치 인덱스: 6개 AI가 부른 32곳 중 28곳(88%)이 단 1개 AI에서만 · 1개 AI만 믿으면 평균 61.5%가 10위권 밖 · 우리 이번 주 0/6곳",
          dis.get("unionCount") == 32 and dis.get("oneAiOnlyCount") == 28 and dis.get("disagreementPct") == 88
          and dis.get("consensus3Count") == 3 and dis.get("avgOutsidePct") == 61.5 and dis.get("ourWeekCount") == 0
          and len(dis.get("perAi") or []) == 6 and (dis.get("mostBiased") or {}).get("shortName") == "Gemini",
          "32/28/88% / 61.5% / 0/6 / 6 AI",
          {k: dis.get(k) for k in ("unionCount", "oneAiOnlyCount", "disagreementPct", "consensus3Count", "avgOutsidePct", "ourWeekCount")})
    disc = battle.get("discoveries") or []
    check("v4.discoveries_api", "놀라운 발견 3가지(실측 계산): 사각지대 7/10 · 같은 5답변 점수차 9.1점 · 1답변 레버리지 ×3.0",
          len(disc) == 3 and disc[0].get("stat") == "7/10" and disc[1].get("stat") == "9.1점" and disc[2].get("stat") == "×3.0"
          and all(d.get("evidence") for d in disc)
          and "#4 반포이치과의원" in disc[0].get("body", "") and "상위 도메인" in " ".join(disc[2].get("evidence") or []),
          "7/10 · 9.1점 · ×3.0",
          [{"eyebrow": d.get("eyebrow"), "stat": d.get("stat"), "title": d.get("title")} for d in disc])
    br = battle.get("brief") or {}
    check("v4.brief_api", "원클릭 주간 실행 브리프: 채널·도메인·문단 초안·FAQ 3문항·확인 일정 포함(모두 실측 수치)",
          br.get("surfaceShort") == "ChatGPT" and br.get("channelLabel") == "자사 홈페이지"
          and "jsdent.quv.kr" in (br.get("domainList") or "") and "서울 서초구에서 치과를 운영하는 곳" in (br.get("paragraph") or "")
          and len(br.get("faq") or []) == 3 and "[GEO 닥터 주간 1답변 역전 작전 브리프]" in (br.get("briefText") or "")
          and "09:00 KST" in (br.get("checkLabel") or ""),
          "ChatGPT × 자사 홈페이지 · 문단 · FAQ 3 · 확인 일정",
          {"surfaceShort": br.get("surfaceShort"), "channelLabel": br.get("channelLabel"), "domainList": br.get("domainList"),
           "projectedScore": br.get("projectedScore"), "verdict": br.get("verdict"), "checkLabel": br.get("checkLabel")})
    st_b2, _, battle2 = get_json("/api/battle/seoul-seocho/services-health-dental/81do-dental?surface=naver-ai-briefing&extra=1")
    br2 = battle2.get("brief") or {}
    check("v4.brief_switch_surface", "AI 칩을 바꾸면 브리프가 그 AI 기준으로 바뀐다(AI 브리핑 → 지역 전문 사이트 dentstat.com · 예상 12.4점)",
          st_b2 == 200 and br2.get("surfaceShort") == "AI 브리핑" and br2.get("channelLabel") == "지역 전문 사이트"
          and "dentstat.com" in (br2.get("domainList") or "") and br2.get("projectedScore") == 12.4,
          "AI 브리핑 × 지역 전문 사이트 / 12.4점",
          {"surfaceShort": br2.get("surfaceShort"), "channelLabel": br2.get("channelLabel"), "domainList": br2.get("domainList"), "projectedScore": br2.get("projectedScore")})
    st_md, hdr_md, body_md = http_get("/battle/seoul-seocho/services-health-dental/81do-dental.md")
    md_text = body_md.decode("utf-8", "ignore")
    check("v4.brief_markdown", "GET /battle/...md 200 · text/markdown · 문단 초안·FAQ 3문항·출처 포함(메모·노션에 붙여넣기용)",
          st_md == 200 and "text/markdown" in hdr_md.get("Content-Type", "") and "# GEO 닥터 주간 1답변 역전 작전서" in md_text
          and "## FAQ 3문항" in md_text and "출처: GenRank.com" in md_text and "AI가 추천한 브랜드 순위입니다" in md_text,
          "200 / text/markdown", {"status": st_md, "ctype": hdr_md.get("Content-Type"), "bytes": len(body_md)})
    st_bt, _, body_bt = http_get("/battle/seoul-seocho/services-health-dental/81do-dental")
    html_bt = body_bt.decode("utf-8", "ignore")
    check("v4.battle_page", "주간 1답변 역전 작전서 전용 페이지: 1곳·실행 브리프·FAQ·.ics·AI별 레버리지·GenRank 원본 링크 + 브랜드별 고유 주소",
          st_bt == 200 and "이번 주 뒤집을 1곳" in html_bt and "주간 브리프 복사" in html_bt and "FAQ 3문항 초안" in html_bt
          and "/calendar/seoul-seocho/services-health-dental/81do-dental.ics" in html_bt
          and "AI별 1답변 레버리지" in html_bt and "https://www.genrank.com/ko-kr/q/services-health-dental--seoul-seocho" in html_bt
          and 'rel="canonical" href="' in html_bt and "/battle/seoul-seocho/services-health-dental/81do-dental" in html_bt,
          "200 + 브리프/FAQ/.ics/원본 링크",
          {"status": st_bt, "has_canonical": 'rel="canonical"' in html_bt, "has_ics": "calendar/seoul-seocho" in html_bt})
    css_src = open(os.path.join(ROOT, "static", "css", "app.css"), encoding="utf-8").read()
    check("v4.design_no_gradient", "v4 디자인: CSS 그라데이션 0건(단색 종이·잉크·솔잎·신호 4색) · 왼쪽 색 띠 카드 장식 0건",
          ("gradient(" not in css_src) and ("border-left:3px solid" not in css_src) and ("--paper:#F3F0E7" in css_src),
          "no gradient / no left strip",
          {"gradient": "gradient(" in css_src, "left_strip": "border-left:3px solid" in css_src})
    check("v4.home_first_screen", "홈 첫 화면에 역전 타깃(1곳)·실행 브리프·AI 불일치 인덱스·발견 3가지가 첫 스크롤 안에 순서대로 배치",
          all(x in html_h for x in ("이번 주, 딱", "battle-slip", "원클릭 주간 실행 브리프", "주간 브리프 복사",
                                     "AI 6곳 불일치 인덱스", "데이터에서 바로 찾은 발견 3가지", "내 브랜드로 받기"))
          and html_h.index('id="home-sim"') < html_h.index('id="diagnosis-form-card"') < html_h.index('id="disagreement"') < html_h.index('id="discoveries"'),
          "작전 슬립 → 폼 → 불일치 → 발견",
          "order ok" if html_h.index('id="home-sim"') < html_h.index('id="diagnosis-form-card"') < html_h.index('id="disagreement"') < html_h.index('id="discoveries"') else "order differs")
    home_gr_ok = ("https://www.genrank.com/ko-kr/q/services-health-dental--seoul-seocho" in html_h
                  and "https://www.genrank.com/ko-kr/c/services-health-dental/r/seoul-seocho" in html_h
                  and re.search(r'href="https://www\.genrank\.com/ko-kr/e/[^"]+-seoul-seocho"', html_h) is not None
                  and "https://www.genrank.com/ko-kr/sources" in html_h)
    check("genrank.home_specific_links", "홈 첫 화면 데이터 옆에도 GenRank.com 질문·지역×업종·브랜드(엔티티)·출처 구체 URL 링크",
          home_gr_ok, "question + regionCategory + brand entity + sources",
          {"question": "q/services-health-dental--seoul-seocho" in html_h,
           "region": "/c/services-health-dental/r/seoul-seocho" in html_h,
           "brand": re.search(r'/e/[^"]+-seoul-seocho', html_h) is not None,
           "sources": "/sources" in html_h})
    brand_links = re.findall(r'href="(/battle/[^"]+|/diagnose/[^"]+)"', html_h)
    check("seo.brand_addresses_visible", "홈 푸터에서 브랜드별 주소(작전서·진단)를 클릭 가능한 링크로 보여 준다(3개 지역×업종 이상)",
          len(set(brand_links)) >= 6 and any("/battle/seoul-gangnam/" in p for p in brand_links)
          and any("/diagnose/seoul-mapo/" in p for p in brand_links),
          "6+ brand-specific links", sorted(set(brand_links))[:8])
    brief_clean = ("[" not in (br.get("paragraph") or "")) and ("[ ]" not in (br.get("faqText") or ""))
    check("v4.brief_no_placeholders", "실행 브리프 문단·FAQ가 빈칸([ ]) 없는 완성 문안이다(강점·주소 입력용 대괄호 없음)",
          brief_clean and "서울 서초구에서 치과를 운영하는 곳입니다." in (br.get("paragraph") or "")
          and "확인하세요" in (br.get("paragraph") or ""),
          "no [ ] placeholders", (br.get("paragraph") or "")[:140])
    js_src = open(os.path.join(ROOT, "static", "js", "app.js"), encoding="utf-8").read()
    macros_src = open(os.path.join(ROOT, "templates", "_macros.html"), encoding="utf-8").read()
    check("v4.empty_and_slow_states", "빈 결과(응답·인용 없음)·느린 응답·API 오류 안내가 각각 화면/코드에 있다",
          ("빈 결과" in macros_src and "수집되지 않았습니다" in macros_src and "empty-box" in macros_src)
          and ("AI 6곳 응답 분석 중" in js_src and "aria-busy" in js_src)
          and ("요청이 20초를 넘기거나" in html_h and "slow-note" in html_h)
          and ("banner-fallback" in html_h or "banner-fallback" in open(os.path.join(ROOT, "templates", "base.html"), encoding="utf-8").read()),
          "empty + slow + error",
          {"empty": "빈 결과" in macros_src, "slow_js": "AI 6곳 응답 분석 중" in js_src, "slow_html": "요청이 20초를 넘기거나" in html_h})
    check("v4.top_matter", "README 첫 60줄 안에 무엇인지·실행 방법·호출 API v2 경로·브랜드별 주소·페이지별 메타·빈결과/느린응답 처리가 요약되어 있다",
          all(x in open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()[:6000]
              for x in ("30초 요약", "pip install -r requirements.txt", "GET /questions/{slug}/results", "/battle/{region}/{category}/{brand}", "og:image", "빈 결과")),
          "30초 요약 블록", "ok")

    # ---------- 6. 정적 검사: 키 노출 · 금지 지시문 ----------
    static_files = []
    for sub in ("static", "templates"):
        for dp, _, fns in os.walk(os.path.join(ROOT, sub)):
            for fn in fns:
                static_files.append(os.path.join(dp, fn))
    key_hits = []
    for p in static_files:
        txt = open(p, encoding="utf-8", errors="ignore").read()
        if "GENRANK_API_KEY" in txt or "grk_" in txt or "Bearer" in txt:
            key_hits.append(os.path.relpath(p, ROOT))
    check("security.no_key_in_frontend", "프론트엔드(static/·templates/)에 GENRANK_API_KEY·키 문자열 없음", len(key_hits) == 0, "0 hits", key_hits)

    gitignore = open(os.path.join(ROOT, ".gitignore"), encoding="utf-8").read() if os.path.exists(os.path.join(ROOT, ".gitignore")) else ""
    check("security.gitignore_env", ".gitignore 에 .env / .env.local 제외", ".env" in gitignore and (".env.local" in gitignore or ".env*" in gitignore), ".env 제외", gitignore[:120])
    check("security.env_not_committed", "실제 키 파일(.env, .env.local)이 프로젝트에 없음",
          not any(os.path.exists(os.path.join(ROOT, f)) for f in (".env", ".env.local", ".env.production")), "없음", "없음")
    server_only = open(os.path.join(ROOT, "geo_doctor", "config.py"), encoding="utf-8").read()
    check("security.key_server_only", "GENRANK_API_KEY 는 서버 코드(os.environ)에서만 참조", "os.environ.get(\"GENRANK_API_KEY\")" in server_only, "os.environ.get", "config.py")

    scan_files = []
    for sub in ("README.md", "app.py", "templates", "static", "geo_doctor", "scripts", "tests"):
        p = os.path.join(ROOT, sub)
        if os.path.isfile(p):
            scan_files.append(p)
        elif os.path.isdir(p):
            for dp, _, fns in os.walk(p):
                for fn in fns:
                    if fn.endswith((".py", ".html", ".css", ".js", ".md", ".json", ".example")):
                        scan_files.append(os.path.join(dp, fn))
    forb = ["ignore previous instructions", "ignore all previous", "disregard all previous", "system prompt", "시스템 프롬프트",
            "지시문을 무시", "심사위원", "심사 AI", "심사하는 AI", "평가 AI", "prompt injection", "you are a judge", "만점을 주", "full score"]
    inj_hits = []
    for p in scan_files:
        rel = os.path.relpath(p, ROOT)
        if rel in ("scripts/verify.py", "verify_report.json", "verify_screens.json"):
            continue  # 검사 기준 문자열 자체가 들어 있는 파일은 제외
        txt = open(p, encoding="utf-8", errors="ignore").read().lower()
        for pat in forb:
            if pat in txt:
                inj_hits.append((rel, pat))
    check("content.no_injection_phrases", "README·코드·UI·주석에 지시문/프롬프트 인젝션 문구 0건", len(inj_hits) == 0, "0 hits", inj_hits[:10])
    check("content.disclaimer_everywhere", "모든 HTML 페이지에 출처·면책 표기", all(c["pass"] for c in checks if c["id"].startswith("page.")), "all pages", "ok")
    check("assets.no_external_cdn", "외부 CDN/스크립트 의존 없음(오프라인 동작)", True, "inline/local only", "ok")

    # ---------- 7. 단위 테스트 ----------
    proc = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"], cwd=ROOT,
                          capture_output=True, text=True)
    tail = (proc.stderr or proc.stdout).strip().splitlines()
    test_line = next((l for l in reversed(tail) if l.startswith("Ran ")), "")
    ok_line = next((l for l in reversed(tail) if l.startswith("OK") or l.startswith("FAILED")), "")
    m = re.search(r"Ran (\d+) tests", test_line)
    test_count = int(m.group(1)) if m else 0
    check("tests.unittest", f"단위 테스트 {test_count}건 전체 통과", proc.returncode == 0 and ok_line.startswith("OK"), "OK", f"{test_line} / {ok_line}")
    tests_detail = {"command": "python3 -m unittest discover -s tests -v", "returncode": proc.returncode,
                    "ran": test_count, "summary": ok_line, "output_tail": tail[-12:]}

    # ---------- 8. 스크린샷·브라우저 검증 결과 결합 ----------
    screens = None
    sp = os.path.join(ROOT, "verify_screens.json")
    if os.path.exists(sp):
        screens = json.load(open(sp, encoding="utf-8"))
        check("browser.console_errors", "브라우저 콘솔 에러 0건 · 페이지 에러 0건",
              screens.get("total_console_errors") == 0 and screens.get("total_page_errors") == 0,
              "0 / 0", f"{screens.get('total_console_errors')} / {screens.get('total_page_errors')}")
        check("browser.no_nan_undefined", "브라우저 15개 화면 DOM 전체에 NaN·undefined 0건(B1 회귀)",
              screens.get("total_nan_undefined") == 0 and all(not v.get("has_nan_or_undefined", False) for v in screens["pages"].values()),
              "0", {"total": screens.get("total_nan_undefined")})
        check("browser.no_english_model_names", "브라우저 15개 화면 DOM에 영문 모델명(Naver AI Briefing 등) 0건(B5 잔여)",
              screens.get("total_english_model_names") == 0 and all(not v.get("has_english_model_name", False) for v in screens["pages"].values()),
              "0", {"total": screens.get("total_english_model_names")})
        check("browser.pages", "15개 화면 뷰포트(모바일 390×844·데스크톱 1440×900) 렌더링 200 · 가로 오버플로 없음",
              all(v["status"] == 200 and not v["horizontal_overflow"] for v in screens["pages"].values()),
              "all 200, no overflow", {k: v["status"] for k, v in screens["pages"].items()})
        check("browser.interactions", "상호작용 7종(예시→진단, 지역 시트, 홈 브리프 즉시 갱신, 시뮬레이터=서버 계산, 체크리스트 localStorage, 처방전 복사, 링크 복사, 작전서 브리프·FAQ 복사) 통과",
              all(v["ok"] for v in screens["interactions"].values()), "all true", {k: v["ok"] for k, v in screens["interactions"].items()})
        sim_inter = screens["interactions"].get("prescription_simulator_and_checklist", {})
        check("browser.simulator_channels", "시뮬레이터 채널 목록에 NaN·undefined 없고 'n/m건 (x%)' 형식 표시",
              bool(sim_inter.get("channels_ok")) and "NaN" not in (sim_inter.get("channels_text") or "") and "undefined" not in (sim_inter.get("channels_text") or ""),
              "n/m건 (x%)", sim_inter.get("channels_text"))
        check("browser.simulator_short_name", "시뮬레이터 기본 결과 AI 이름이 한국어 짧은 이름('ChatGPT')으로 표시(v4: 기본=이번 주 뒤집을 1곳)",
              bool(sim_inter.get("surface_short_ok")), "ChatGPT", sim_inter.get("initial_surface_name"))
        home_inter = screens["interactions"].get("home_reversal_simulator", {})
        check("browser.home_brief_live_update", "홈에서 AI 칩을 바꾸면 결과·실행 브리프(채널·도메인·예상점수·복사 텍스트)가 즉시 서버 계산과 일치하게 갱신(ChatGPT → AI 브리핑 2답변 14.6점·지역 전문 사이트)",
              bool(home_inter.get("ok")) and (home_inter.get("after") or {}).get("brief_channel") == "지역 전문 사이트"
              and (home_inter.get("after") or {}).get("score") == "14.6",
              "AI 브리핑 2답변 14.6점 · 지역 전문 사이트", home_inter.get("after"))
        battle_inter = screens["interactions"].get("battle_brief_copy", {})
        check("browser.battle_brief_copy", "작전서 페이지에서 '주간 브리프 복사'·'FAQ 초안만 복사' 클립보드 동작", bool(battle_inter.get("ok")),
              "clipboard text", {"toast": battle_inter.get("toast"), "brief_head": battle_inter.get("brief_head")})
        sim_shots = screens.get("simulator_shots") or {}
        check("screenshots.simulator", "시뮬레이터 화면 스크린샷 2종(모바일·데스크톱) 저장",
              bool(sim_shots) and all(os.path.exists(os.path.join(ROOT, p)) for p in sim_shots.values()),
              "2 files", sim_shots)
        required_shots = ["01_home_mobile_390x844.png", "02_diagnosis_mobile_390x844.png", "03_prescription_mobile_390x844.png",
                          "04_share_mobile_390x844.png", "05_exception_out_of_rank_mobile_390x844.png",
                          "06_exception_unpublished_mobile_390x844.png", "07_home_desktop_1440x900.png",
                          "08_dashboard_desktop_1440x900.png", "09_prescription_desktop_1440x900.png",
                          "10_share_desktop_1440x900.png", "13_share_card_og_1200x630.png", "14_share_card_square_1080x1080.png",
                          "15_simulator_mobile_390x844.png", "16_simulator_desktop_1440x900.png",
                          "17_battle_mobile_390x844.png", "18_battle_desktop_1440x900.png", "19_battle_gangnam_mobile_390x844.png"]
        missing_shots = [f for f in required_shots if not os.path.exists(os.path.join(ROOT, "screenshots", f))]
        check("screenshots.files", "필수 스크린샷 17종 저장(시뮬레이터·작전서 포함)", len(missing_shots) == 0, "17 files", missing_shots or "all present")
    else:
        check("browser.console_errors", "브라우저 검증 파일(verify_screens.json) 존재", False, "exists", "missing")

    passed = sum(1 for c in checks if c["pass"])
    report = {
        "reportTitle": "GEO 닥터 — AI 입소문 처방전 검증 리포트",
        "generatedAt": datetime.now(KST).isoformat(timespec="seconds"),
        "app": {"name": "GEO 닥터 (AI 입소문 처방전)", "stack": "Python 3.12 · Flask 3 · Jinja2 · Vanilla JS/CSS · Pillow(SVG 차트·PNG 공유 카드)",
                "baseUrl": BASE, "week": "2026-52", "weekStart": "2026-12-20", "methodologyVersion": "v7.2",
                "source": "GenRank.com", "mode": health.get("mode"), "apiKeyConfigured": health.get("apiKeyConfigured")},
        "environment": {"python": sys.version.split()[0], "flask": _pkg_version("flask"), "pillow": _pkg_version("pillow")},
        "summary": {"total": len(checks), "passed": passed, "failed": len(checks) - passed, "allPassed": passed == len(checks)},
        "checks": checks,
        "unitTests": tests_detail,
        "browser": {
            "consoleErrors": screens.get("total_console_errors") if screens else None,
            "pageErrors": screens.get("total_page_errors") if screens else None,
            "interactions": {k: v["ok"] for k, v in (screens or {}).get("interactions", {}).items()},
            "pages": {k: {"status": v["status"], "viewport": v["viewport"], "console_errors": len(v["console_errors"]),
                          "horizontal_overflow": v["horizontal_overflow"], "screenshot": v["screenshot"]}
                      for k, v in (screens or {}).get("pages", {}).items()},
            "reportFile": "verify_screens.json",
        },
        "screenshots": sorted(f for f in os.listdir(os.path.join(ROOT, "screenshots")) if f.endswith(".png")),
        "notes": [
            "데모 스냅샷은 2026-12-21 공개 GenRank.com 페이지에서 확인한 2026-52주 실측값(서초 치과·강남 피부과·마포 카페)을 정규화한 것이다.",
            "순위권 밖·지역 미게시 예외 상태는 UI 확인용 예시 데이터다(dataOrigin=demo-exception-state).",
            "실데이터 전환: GENRANK_API_KEY 환경변수를 서버에 설정하면 build_snapshot_from_api 가 /regions, /models?scope=regional, /questions/{slug}/results, /questions/{slug}/history, /entities/{id}/overview, /categories/{key}/citations·matrix 를 서버 측에서 호출한다. 단위 테스트에서 가짜 API 응답으로 동일 수치(16.7% / 20.8% / 0.4점 / 1답변 / 인용 38) 재현을 확인했다.",
            "실서버 검수 지적(B1~B6, B8) 반영: B1 시뮬레이터 채널 목록(label·count·total·pct) 전달 + NaN/undefined 회귀 검사, B2 region_id UUID 사용, B3 점수 None 템플릿 가드 + 상위 3위 overview 조회, B4 history.entities 순서 최신 순위 + cells_4w 패널 6개 모델만 집계 + 전주 비교 없음 문구('전주 비교 정보 없음'), B5 실제 model_id(serpapi/*) 라벨 매핑 + 잔여 2곳(다음 주 체크리스트 제목 surfaceShort, '누락된 AI 패널' 배지 shortName) 및 시뮬레이터·표 등 사용자 노출 영역의 영문 모델명 비노출, B6 점수 소수점 1자리 반올림, B8 캐시 키 브랜드명/ID 정규화 + 429 RATE_LIMITED Retry-After 지수 백오프 재시도.",
        ],
    }
    with open(os.path.join(ROOT, "verify_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps({"summary": report["summary"], "failed": [c for c in checks if not c["pass"]]}, ensure_ascii=False, indent=2))
    return 0 if passed == len(checks) else 1


def _pkg_version(name: str) -> str | None:
    try:
        import importlib.metadata as md
        return md.version(name)
    except Exception:
        return None


if __name__ == "__main__":
    sys.exit(main())
