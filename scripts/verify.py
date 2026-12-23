#!/usr/bin/env python3
"""로컬 서버(데모 스냅샷 모드) HTTP 검증 + 정적 검사 + 단위 테스트 → verify_report.json.

실행: (GENRANK_API_KEY 없이 서버를 띄운 상태에서) python3 scripts/verify.py [base_url]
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
EN_MODELS = ("Naver AI Briefing", "Google AI Overview", "Naver AI Mode", "GPT-6 Luna", "Claude Haiku 5.5", "Gemini 3.5 Flash-Lite")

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


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def http_get_noredirect(path: str):
    opener = urllib.request.build_opener(NoRedirect)
    try:
        with opener.open(BASE + path, timeout=25) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def get_json(path: str):
    status, headers, body = http_get(path)
    return status, headers, json.loads(body.decode("utf-8"))


def visible_text(html: str) -> str:
    html = re.sub(r"<script\b.*?</script>", " ", html, flags=re.S | re.I)
    html = re.sub(r"<style\b.*?</style>", " ", html, flags=re.S | re.I)
    html = re.sub(r"<[^>]+>", " ", html)
    return re.sub(r"\s+", " ", html)


def main() -> int:
    # ---------- 1. Health ----------
    st, _, health = get_json("/api/health")
    check("health.status", "GET /api/health 200", st == 200, 200, st)
    check("health.ok", "health.ok == true", health.get("ok") is True, True, health.get("ok"))
    check("health.mode_demo", "GENRANK_API_KEY 미설정 시 데모 모드", health.get("mode") == "demo" and health.get("apiKeyConfigured") is False,
          "mode=demo, apiKeyConfigured=false", f"mode={health.get('mode')}, apiKeyConfigured={health.get('apiKeyConfigured')}")
    check("health.week", "측정 주 2026-52 (week_start 2026-12-20) · 방법론 v7.2", health.get("weekLabel") == "2026-52" and health.get("weekStart") == "2026-12-20" and health.get("methodologyVersion") == "v7.2",
          "2026-52 / 2026-12-20 / v7.2", f"{health.get('weekLabel')} / {health.get('weekStart')} / {health.get('methodologyVersion')}")
    check("health.app_version", "appVersion 2026-12-23.2 · uiVersion v5.1-prescription", health.get("appVersion") == "2026-12-23.2" and health.get("uiVersion") == "v5.1-prescription",
          "2026-12-23.2 / v5.1-prescription", f"{health.get('appVersion')} / {health.get('uiVersion')}")
    check("health.manifest", "스냅샷 manifest SHA-256 검증", health.get("manifestValid") is True and not health.get("manifestErrors"), True, health.get("manifestValid"))
    check("health.banner", "데모 모드 배너 문구 정확 일치", health.get("banner") == DEMO_BANNER, DEMO_BANNER, health.get("banner"))
    check("health.no_key_value", "health 응답에 API 키 값/키 문자열 없음", ("grk_" not in json.dumps(health)) and ("Bearer" not in json.dumps(health)), "no key material", "ok")

    # ---------- 2. Index ----------
    st, _, idx = get_json("/api/index")
    check("index.status", "GET /api/index 200", st == 200, 200, st)
    check("index.pairs", "큐레이션 4개 조합(3개 실측 + 1개 미게시 예외)", len(idx.get("pairs", [])) == 4, 4, len(idx.get("pairs", [])))
    prim = [b for b in idx.get("brands", []) if b.get("isPrimary")]
    check("index.primary_brands", "3개 지역×업종 대표 브랜드(81도치과·BLS의원·코페아 신드롬)", len(prim) == 3, 3, [b["name"] for b in prim])

    # ---------- 3. 서초구 치과 손계산 검산 (v4 계산 유지 확인) ----------
    st, _, api = get_json("/api/diagnosis/seoul-seocho/services-health-dental/81do-dental")
    d = api["diagnosis"]
    b, t, r10, r1 = d["brand"], d["target"], d["rank10"], d["rank1"]
    check("seocho.api", "서초 치과 진단 API 200 · 데모 배너", st == 200 and api["mode"] == "demo" and api["banner"] == DEMO_BANNER, 200, st)
    check("seocho.rank_score", "81도치과 12위 · 10.3점", b["rank"] == 12 and b["score"] == 10.3 and b["rankLabel"] == "#12", "12 / 10.3", f"{b['rank']} / {b['score']}")
    check("seocho.our_rate", "우리 4주 언급률 4/24 = 16.7%", b["mentions4w"] == 4 and b["trials4w"] == 24 and b["mentionRatePct"] == "16.7%", "4/24 = 16.7%", f"{b['mentions4w']}/{b['trials4w']}")
    check("seocho.rank10", "10위 하루플란트 10.7점 · 5/24 = 20.8%", t["rank"] == 10 and t["name"] == "하루플란트치과의원" and t["score"] == 10.7 and t["mentions4w"] == 5 and r10["mentionRatePct"] == "20.8%",
          "10위 하루플란트 10.7 / 20.8%", f"{t['rank']}위 {t['name']} {t['score']} / {r10['mentionRatePct']}")
    check("seocho.rank1", "1위 연세굿데이치과 양재점 39.5점 · 10/24 = 41.7%", r1["name"] == "연세굿데이치과 양재점" and r1["score"] == 39.5 and r1["mentions4w"] == 10 and r1["mentionRatePct"] == "41.7%",
          "1위 연세굿데이 39.5 / 41.7%", f"{r1['name']} {r1['score']} / {r1['mentionRatePct']}")
    check("seocho.gap", "10위 격차 0.4점 · 1답변(5−4)", d["gapScore"] == 0.4 and d["gapMentions"] == 1 and d["gapScoreLabel"] == "0.4", "0.4점 / 1답변", f"{d['gapScore']}점 / {d['gapMentions']}답변")
    pres = {r["id"]: r["presenceCount"] for r in d["presenceRows"]}
    check("seocho.presence", "6 AI 지도: 1~3위 각 3/6곳, 우리 0/6곳", pres.get("ys-goodday") == 3 and pres.get("gangnam-reong") == 3 and pres.get("seoul-top") == 3 and pres.get("81do-dental") == 0,
          "3/3/3/0", pres)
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
    combos = d["simulator"]["combos"]
    check("seocho.sim_top_combo", "역전 효율 1순위: ChatGPT × 자사 홈페이지 (18.0)", combos[0]["surfaceShort"] == "ChatGPT" and combos[0]["channelLabel"] == "자사 홈페이지" and combos[0]["efficiencyScore"] == 18.0,
          "ChatGPT × 자사 홈페이지 18.0", f"{combos[0]['surfaceShort']} × {combos[0]['channelLabel']} {combos[0]['efficiencyScore']}")
    check("seocho.sim_2nd_combo", "2순위: AI 브리핑 × 지역 전문 사이트 (16.5)", combos[1]["surfaceShort"] == "AI 브리핑" and combos[1]["channelLabel"] == "지역 전문 사이트" and combos[1]["efficiencyScore"] == 16.5,
          "AI 브리핑 × 지역 전문 사이트 16.5", f"{combos[1]['surfaceShort']} × {combos[1]['channelLabel']} {combos[1]['efficiencyScore']}")
    st, _, sim_api = get_json("/api/simulate/seoul-seocho/services-health-dental/81do-dental?surface=naver-ai-briefing&extra=1")
    s = sim_api["simulation"]
    check("seocho.simulate_1answer", "1답변 역전: AI 브리핑 1답변 → 5/24(20.8%) · 예상 12.4점 > 10.7점 · 누락 5곳",
          s["totalOldMentions"] == 4 and s["totalNewMentions"] == 5 and s["newRatePct"] == 20.8 and s["projectedScore"] == 12.4 and s["beatsTarget"] is True and s["newMissingCount"] == 5,
          "4→5, 20.8%, 12.4점, 누락 5", {k: s[k] for k in ("totalNewMentions", "newRatePct", "projectedScore", "beatsTarget")})
    st, _, sim2 = get_json("/api/simulate/seoul-seocho/services-health-dental/81do-dental?surface=openai/gpt-6-luna&extra=2")
    check("seocho.simulate_gpt_2", "ChatGPT 2답변 → 예상 12.6점", sim2["simulation"]["projectedScore"] == 12.6 and sim2["simulation"]["totalNewMentions"] == 6,
          "12.6점 / 6/24", f"{sim2['simulation']['projectedScore']} / {sim2['simulation']['totalNewMentions']}")
    nb_rows = {r["name"]: r for r in d["nationalBenchmark"]["rows"]}
    check("seocho.national", "전국 치과 벤치마크: 서울대 27/120 · 잘해주는치과 4/120(5곳 미언급)",
          nb_rows["서울대학교치과병원"]["mentions"] == 27 and nb_rows["잘해주는치과"]["mentions"] == 4 and sum(1 for v in nb_rows["잘해주는치과"]["byModel"].values() if v == 0) == 5,
          "27/120 · 4/120", {k: nb_rows[k]["mentions"] for k in ("서울대학교치과병원", "잘해주는치과")})

    st, _, g = get_json("/api/diagnosis/seoul-gangnam/services-health-dermatology/bls")
    gd = g["diagnosis"]
    check("gangnam", "강남 피부과 BLS의원: 11위 7.9점 · 10위 8.0점 · 0.1점 차이", gd["brand"]["rank"] == 11 and gd["brand"]["score"] == 7.9 and gd["target"]["score"] == 8.0 and gd["gapScore"] == 0.1,
          "11위 7.9 / gap 0.1", {"rank": gd["brand"]["rank"], "score": gd["brand"]["score"], "gap": gd["gapScore"]})
    st, _, m = get_json("/api/diagnosis/seoul-mapo/places-cafes/copea")
    md = m["diagnosis"]
    check("mapo", "마포 카페 코페아 신드롬: 11위 9.3점(2/24, 8.3%) · 10위 9.8점 · 0.5점 차이", md["brand"]["rank"] == 11 and md["brand"]["score"] == 9.3 and md["brand"]["mentionRatePct"] == "8.3%" and md["target"]["score"] == 9.8 and md["gapScore"] == 0.5,
          "11위 9.3 / 8.3% / gap 0.5", {"rank": md["brand"]["rank"], "score": md["brand"]["score"], "gap": md["gapScore"]})
    st, _, o = get_json("/api/diagnosis/seoul-seocho/services-health-dental/demo-oob-seocho")
    od = o["diagnosis"]
    check("exception.out_of_rank", "순위권 밖 예시: rankState=out_of_rank · score=None(0으로 채우지 않음)", od["brand"]["rankState"] == "out_of_rank" and od["brand"]["score"] is None and od["gapScore"] is None,
          "out_of_rank / score None", {"rankState": od["brand"]["rankState"], "score": od["brand"]["score"]})
    st, _, u = get_json("/api/diagnosis/seoul-yongsan/services-health-dental/x")
    check("exception.unpublished", "지역 미게시: unpublished=True · 가까운 공개 지역 3곳", st == 200 and u.get("unpublished") is True and len(u.get("nearbyRegions", [])) == 3,
          "unpublished + 3 nearby", {"unpublished": u.get("unpublished"), "nearby": [r["nameKo"] for r in u.get("nearbyRegions", [])]})

    # ---------- 4. v5 처방전 API ----------
    st, _, rx = get_json("/api/rx/seoul-seocho/services-health-dental/81do-dental")
    rxd = rx.get("rx") or {}
    sel = rxd.get("selected") or {}
    check("rx.api_default", "GET /api/rx 200 · 처방 = ChatGPT에 자사 홈페이지 문단 3줄 (효율 18.0 · 1답변 11.5점 · 12→10위 역전 예상)",
          st == 200 and rx.get("ok") is True and rx.get("mode") == "demo" and rxd.get("selectedKey") == "auto"
          and sel.get("headline") == "ChatGPT에 자사 홈페이지 문단 3줄" and sel.get("efficiencyScore") == 18.0
          and sel.get("projectedScore") == 11.5 and sel.get("verdict") == "역전 예상" and sel.get("rankLine") == " (12위 → 10위)",
          "ChatGPT × 자사 홈페이지 / 18.0 / 11.5 / 10위",
          {k: sel.get(k) for k in ("headline", "efficiencyScore", "projectedScore", "verdict", "rankLine")})
    check("rx.api_diagnosis_line", "진단 한 줄: 4주 24답변 중 4번 언급(16.7%) · #12 · 10.3점 · 10위까지 0.4점 차 · 이번 주 6곳 중 0곳 언급",
          rxd.get("diagnosisLine") == "4주 24답변 중 4번 언급(16.7%) · #12 · 10.3점 · 10위까지 0.4점 차 · 이번 주 6곳 중 0곳 언급",
          "진단 한 줄", rxd.get("diagnosisLine"))
    sch = rxd.get("schedule") or {}
    check("rx.api_schedule", "처방 유효기간: 마감 12/26(토) · D-day · 영업일 2일(12/23·12/24) · 12/25 성탄절 휴무 · 재진 12월 28일 (월) 09:00 KST",
          sch.get("deadlineIso") == "2026-12-26" and sch.get("deadlineLabel") == "12월 26일 (토)" and sch.get("businessDays") == 2
          and "12/25(금) 성탄절 휴무" in (sch.get("holidayNote") or "") and sch.get("checkLabel") == "12월 28일 (월) 09:00 KST",
          "12/26(토) / 영업일 2 / 12/25 휴무 / 12/28 09:00", {k: sch.get(k) for k in ("deadlineLabel", "ddayLabel", "businessDays", "holidayNote", "checkLabel")})
    ck = rxd.get("checklist") or []
    check("rx.api_checklist", "복약 3단계: ① 자사 홈페이지에 문단 3줄(jsdent.quv.kr) ② FAQ 3문항 ③ 재진",
          len(ck) == 3 and [c["id"] for c in ck] == ["dose", "faq", "recheck"] and "jsdent.quv.kr" in ck[0]["text"] and "FAQ 3문항" in ck[1]["text"] and "재진" in ck[2]["text"],
          "dose/faq/recheck", [c["text"] for c in ck])
    disc = rxd.get("discoveries") or []
    check("rx.api_discoveries", "약사 메모(발견 3): 전국 1위 서울대학교치과병원이 서초구 AI 6곳에서 0번 · 10위 자리 이번 주 0/6곳 · ChatGPT가 추천한 3곳 중 2곳이 인용한 페이지 주인",
          len(disc) == 3 and disc[0].get("eyebrow") == "전국 vs 동네" and disc[0].get("stat") == "0/6"
          and disc[1].get("eyebrow") == "10위 빈 자리" and disc[1].get("stat") == "0/6곳"
          and disc[2].get("eyebrow") == "인용한 집이 추천됐다" and disc[2].get("stat") == "2/3",
          "전국vs동네 0/6 · 빈자리 0/6 · 인용한집 2/3", [{"eyebrow": x.get("eyebrow"), "stat": x.get("stat")} for x in disc])
    check("rx.api_discoveries_evidence", "발견마다 근거 목록·계산 방법이 붙어 있고 NaN/None 없음",
          all(x.get("evidence") and x.get("method") for x in disc) and "None" not in json.dumps(disc, ensure_ascii=False) and "NaN" not in json.dumps(disc, ensure_ascii=False),
          "evidence+method", [len(x.get("evidence") or []) for x in disc])
    triage = rxd.get("triage") or []
    check("rx.api_triage", "문진 5개(자동·홈페이지·블로그·카페·지도·플레이스·기사·전문 사이트) 모두 후보 있음",
          [x["key"] for x in triage] == ["auto", "official", "portal", "directory", "specialty"] and all(x.get("available") for x in triage),
          "5 available", [(x["key"], x.get("surfaceShort"), x.get("efficiencyScore")) for x in triage])
    st, _, rxp = get_json("/api/rx/seoul-seocho/services-health-dental/81do-dental?can=portal")
    sp = rxp["rx"]["selected"]
    check("rx.api_channel_switch", "문진 '블로그·카페'를 고르면 같은 가게 처방이 바뀐다: AI 브리핑 × 블로그·카페 (효율 8.3 · 12.4점)",
          st == 200 and rxp["rx"]["selectedKey"] == "portal" and sp["headline"] == "AI 브리핑에 블로그·카페 문단 3줄" and sp["efficiencyScore"] == 8.3 and sp["projectedScore"] == 12.4,
          "AI 브리핑 × 블로그·카페 / 8.3 / 12.4", {k: sp.get(k) for k in ("headline", "efficiencyScore", "projectedScore")})
    st, _, rxa = get_json("/api/rx/seoul-seocho/services-health-dental/81do-dental?ai=naver-ai-briefing")
    sa = rxa["rx"]["selected"]
    check("rx.api_ai_switch", "AI를 'AI 브리핑'으로 고르면 처방이 바뀐다: AI 브리핑 × 지역 전문 사이트 (16.5 · 12.4점)",
          st == 200 and rxa["rx"]["selectedKey"] == "ai:naver-ai-briefing" and sa["headline"] == "AI 브리핑에 지역 전문 사이트 문단 3줄" and sa["efficiencyScore"] == 16.5,
          "AI 브리핑 × 지역 전문 사이트", {k: sa.get(k) for k in ("headline", "efficiencyScore", "projectedScore")})

    # ---------- 5. HTML 페이지 ----------
    pages = [
        ("home", "/", ["AI 6곳의 추천은 매주 월요일 바뀝니다", "예시 처방전", "이번 주 처방 — 딱 한 가지", "복약 — 이번 주 3단계",
                       "약사의 메모", "문진 — 이번 주에 쓸 수 있는 건?", "내 가게 처방전 받기", "지역 · 업종 · 브랜드 3가지만",
                       "요청이 20초를 넘기거나", "저장본으로 먼저 보기", "2026-52", SOURCE, DISC]),
        ("rx_seocho", "/rx/seoul-seocho/services-health-dental/81do-dental",
         ["GEO 닥터 · 이번 주 AI 입소문 처방전", "이번 주 처방 — 딱 한 가지", "ChatGPT", "자사 홈페이지", "문단 3줄",
          "처방 유효기간", "복약 — 이번 주 3단계", "어디에", "무엇을", "재진", "약사의 메모", "전국 vs 동네",
          "10위 빈 자리", "인용한 집이 추천됐다", "문진 — 이번 주에 쓸 수 있는 건?", "처방 근거", "제 2026-52-SEOCHO-",
          "2026-52", SOURCE, DISC]),
        ("rx_seocho_portal", "/rx/seoul-seocho/services-health-dental/81do-dental?can=portal", ["AI 브리핑에 ", "블로그·카페", SOURCE, DISC]),
        ("rx_seocho_ai", "/rx/seoul-seocho/services-health-dental/81do-dental?ai=naver-ai-briefing", ["AI 브리핑에 ", "지역 전문 사이트", SOURCE, DISC]),
        ("rx_gangnam", "/rx/seoul-gangnam/services-health-dermatology/bls", ["BLS의원 본점", "AI 브리핑", "블로그·카페", "blog.naver.com", SOURCE, DISC]),
        ("rx_mapo", "/rx/seoul-mapo/places-cafes/copea", ["코페아 신드롬", "AI 브리핑", "blog.naver.com", "10위 빈 자리", SOURCE, DISC]),
        ("rx_oob", "/rx/seoul-seocho/services-health-dental/demo-oob-seocho", ["순위권 밖", "이번 주 처방 — 딱 한 가지", SOURCE, DISC]),
        ("unpublished", "/rx/seoul-yongsan/services-health-dental/x", ["아직 공개 전이에요", "가까운 지역 보기", SOURCE, DISC]),
        ("question", "/q/seoul-seocho/services-health-dental", ["«서초 치과 추천해 줘»", "이번 주 6개 AI가 이 질문에 부른 곳", "ChatGPT", "이 질문의 이번 주 처방전 보기", "2026-52", SOURCE, DISC]),
        ("category", "/c/services-health-dental", ["치과 처방전 예시", "서초구 치과", "이번 주 처방전", "2026-52", SOURCE, DISC]),
        ("error404", "/this-page-does-not-exist", ["404", "홈으로 돌아가기", SOURCE, DISC]),
    ]
    nan_hits: list[str] = []
    page_html: dict[str, str] = {}
    for name, path, needles in pages:
        st, headers, body = http_get(path)
        html = body.decode("utf-8", errors="replace")
        page_html[name] = html
        missing = [n for n in needles if n not in html]
        want = 404 if name == "error404" else 200
        nan_undef = ("NaN" in html) or ("undefined" in html)
        if nan_undef:
            nan_hits.append(name)
        check(f"page.{name}", f"HTML {path} — {want} · 필수 문구 {len(needles)}개 · 출처/면책 · NaN/undefined 0",
              st == want and not missing and SOURCE in html and DISC in html and not nan_undef,
              f"HTTP {want}, 문구 {len(needles)}개, NaN/undefined 0",
              {"status": st, "missing": missing, "nan_or_undefined": nan_undef})

    # ---------- 6. 파일 응답: .md · .ics · 공유 카드 · OG · sitemap ----------
    st, hdr, body = http_get("/rx/seoul-seocho/services-health-dental/81do-dental.md")
    md_text = body.decode("utf-8", "ignore")
    check("file.rx_md", "GET /rx/...md 200 · text/markdown · 처방전 메모(복약 3단계·문단·FAQ·출처)",
          st == 200 and hdr.get("Content-Type") == "text/markdown; charset=utf-8" and "# GEO 닥터 이번 주 처방전 — 81도치과교정과치과의원" in md_text
          and "## 복약 — 이번 주 3단계" in md_text and "- [ ] 1. 자사 홈페이지에 문단 3줄 올리기 — jsdent.quv.kr" in md_text
          and "## FAQ 3문항" in md_text and SOURCE in md_text and DISC in md_text,
          "200 / text/markdown", {"status": st, "ctype": hdr.get("Content-Type"), "bytes": len(body)})
    st, hdr, body = http_get("/calendar/seoul-seocho/services-health-dental/81do-dental.ics")
    ics = body.decode("utf-8", "ignore")
    check("file.calendar_ics", "GET /calendar/...ics 200 · text/calendar · 일정 2개(반영 마감·재진) + VALARM + 출처",
          st == 200 and hdr.get("Content-Type") == "text/calendar; charset=utf-8" and ics.count("BEGIN:VEVENT") == 2
          and "[GEO 닥터] 이번 주 처방 반영 마감" in ics and "[GEO 닥터] 재진" in ics
          and "BEGIN:VALARM" in ics and SOURCE in ics and "/rx/seoul-seocho/services-health-dental/81do-dental" in ics
          and "DTSTART:20261226T090000Z" in ics and "DTSTART:20261228T000000Z" in ics,
          "2 VEVENT / 마감 12/26 18:00 KST / 재진 12/28 09:00 KST",
          {"status": st, "ctype": hdr.get("Content-Type"), "events": ics.count("BEGIN:VEVENT")})
    from PIL import Image
    for ratio, size in [("og", (1200, 630)), ("square", (1080, 1080))]:
        st, hdr, body = http_get(f"/share-card/seoul-seocho/services-health-dental/81do-dental.png?ratio={ratio}")
        try:
            im = Image.open(io.BytesIO(body))
            dims, fmt = im.size, im.format
        except Exception as e:
            dims, fmt = None, str(e)
        check(f"file.share_card_{ratio}", f"처방전 공유 카드 {ratio} {size[0]}×{size[1]} PNG",
              st == 200 and dims == size and fmt == "PNG" and "image/png" in hdr.get("Content-Type", "") and len(body) > 15000,
              f"{size[0]}×{size[1]} PNG", {"dims": dims, "format": fmt, "bytes": len(body)})
    st, hdr, body = http_get("/og-image.png")
    im = Image.open(io.BytesIO(body))
    check("file.og_image", "GET /og-image.png 200 · 1200×630 PNG", st == 200 and im.size == (1200, 630) and "image/png" in hdr.get("Content-Type", ""),
          "1200×630 PNG", im.size)
    st, hdr, body = http_get("/sitemap.xml")
    sm = body.decode("utf-8", "ignore")
    check("file.sitemap", "sitemap.xml: 처방전·질문·업종 주소 포함",
          st == 200 and "/rx/seoul-seocho/services-health-dental/81do-dental" in sm and "/q/seoul-seocho/services-health-dental" in sm
          and "/c/services-health-dental" in sm and "/rx/seoul-mapo/places-cafes/copea" in sm,
          "rx/q/c in sitemap", {"status": st, "urls": sm.count("<loc>")})
    st, hdr, body = http_get("/robots.txt")
    check("file.robots", "robots.txt: 색인 허용 + Sitemap 안내", st == 200 and b"Allow: /" in body and b"Sitemap:" in body, "Allow + Sitemap", st)

    # ---------- 7. v5 핵심: 처방전다운 화면인가 (대시보드 어휘 없음 · 문진/복약 요소) ----------
    home_html = page_html["home"]
    rx_html = page_html["rx_seocho"]
    check("v5.rx_not_dashboard", "처방전 화면에 v4 대시보드 어휘(불일치 인덱스·역전 시뮬레이터·순위표)가 없다",
          all(x not in rx_html for x in ("AI 6곳 불일치 인덱스", "역전 시뮬레이터", "순위표", "레이더")),
          "0 dashboard terms", "ok")
    check("v5.rx_components", "처방전 구성: 복약 체크 3개(role=checkbox) · 문진 칩 5개 · AI 칩 6개 · rx-data JSON(후보 11개)",
          rx_html.count('role="checkbox"') == 3 and rx_html.count("data-rx-key=") == 5 and rx_html.count("data-rx-ai=") == 6
          and 'id="rx-data"' in rx_html,
          "3 checks, 5 triage, 6 AI", {"checkbox": rx_html.count('role="checkbox"'), "triage": rx_html.count("data-rx-key="), "ai": rx_html.count("data-rx-ai=")})
    m = re.search(r'<script type="application/json" id="rx-data">(.*?)</script>', rx_html, re.S)
    payload = json.loads(m.group(1)) if m else {}
    check("v5.rx_payload", "rx-data: 후보 11개(auto+채널4+AI6) 마다 문단 3줄·FAQ·복사문이 있고 visitKey·baseline 포함",
          len(payload.get("candidates") or []) == 11 and all(len(c.get("paragraphLines") or []) == 3 and c.get("copyText", "").startswith("[GEO 닥터 — 이번 주 AI 입소문 처방전]") for c in payload.get("candidates") or [])
          and payload.get("visitKey") == "seoul-seocho|services-health-dental|81do-dental" and (payload.get("baseline") or {}).get("rank") == 12,
          "11 candidates + visitKey + baseline", {"n": len(payload.get("candidates") or []), "visitKey": payload.get("visitKey")})
    check("v5.home_first_screen", "홈 첫 화면: 한 줄 소개 → '내 가게 처방전 받기' 폼(지역·업종·브랜드 3선택+CTA) → 예시 처방전(예시 태그) → 원본 링크 순서 — 첫 화면에서 바로 쓸 수 있다",
          home_html.index("AI 6곳의 추천은 매주 월요일 바뀝니다") < home_html.index('id="rx-form"') < home_html.index('id="diagnose-cta"') < home_html.index("data-example=\"1\"")
          and "매주 월요일 오전 9시, 새 측정 주가 공개된 직후" in home_html,
          "lead → 폼(CTA) → 예시 처방전",
          {"lead": home_html.index("AI 6곳의 추천은 매주 월요일 바뀝니다"), "form": home_html.index('id="rx-form"'), "cta": home_html.index('id="diagnose-cta"'), "example": home_html.index("data-example=\"1\"")})
    check("v5.triage_explains_same_brand_different_result", "문진 문구가 '같은 가게라도 쓸 수 있는 채널이 다르면 처방이 달라진다'를 화면에 설명",
          "같은 가게라도 쓸 수 있는 채널이 다르면 처방이 달라져요" in rx_html and "같은 가게라도 쓸 수 있는 채널이 다르면 처방이 달라져요" in home_html,
          "triage lead text", "ok")
    gr_row_m = re.search(r'<p class="rx-gr-row".*?</p>', rx_html, re.S)
    gr_row = gr_row_m.group(0) if gr_row_m else ""
    check("v5.rx_visible_gr_links", "처방전 본문(접힘 밖)의 ‘원본’ 줄에 GenRank.com 질문·브랜드·지역×업종·인용 출처 링크가 보이게 있다",
          "ko-kr/q/services-health-dental--seoul-seocho" in gr_row and "ko-kr/c/services-health-dental/r/seoul-seocho" in gr_row
          and "ko-kr/sources" in gr_row and re.search(r'ko-kr/e/[^"]+-seoul-seocho', gr_row) is not None
          and "https://www.genrank.com/methodology" in rx_html,
          "4 links visible + methodology", gr_row[:160])
    check("v5.rx_fallback_note", "처방전 꼭지에 느린 응답·저장본 폴백 안내 문구가 있다",
          "응답이 늦어지면 8초 뒤" in rx_html and "디스크 저장본" in rx_html, "fallback note", "ok")
    js_src = open(os.path.join(ROOT, "static", "js", "app.js"), encoding="utf-8").read()
    check("v5.revisit_and_medicine_storage", "복약 체크·재진 비교·최근 처방전이 localStorage(geodoctor:rx:v1 / visit:v1 / recent:v5)에 저장",
          "geodoctor:rx:v1:" in js_src and "geodoctor:visit:v1:" in js_src and "geodoctor:recent:v5" in js_src and "재진 — 지난 방문" in js_src,
          "localStorage keys", "ok")
    check("v5.slow_and_saved_path", "느린 응답 안내(8초)와 '저장본으로 먼저 보기'(?saved=1) 경로가 홈·JS·서버에 있다",
          "저장본으로 보기" in js_src and "saved=1" in js_src and "저장본으로 먼저 보기" in home_html and "force_saved" in open(os.path.join(ROOT, "app.py"), encoding="utf-8").read(),
          "slow notice + saved=1", "ok")

    # ---------- 8. SEO · GenRank 연결 ----------
    meta_detail = {}
    for name, path in [("home", "/"), ("rx", "/rx/seoul-seocho/services-health-dental/81do-dental"),
                       ("rx_gangnam", "/rx/seoul-gangnam/services-health-dermatology/bls"),
                       ("question", "/q/seoul-seocho/services-health-dental"), ("category", "/c/services-health-dental")]:
        st, _, body = http_get(path)
        html = body.decode("utf-8", "ignore")
        og_m = re.search(r'<meta property="og:image" content="([^"]+)"', html)
        tm = re.search(r"<title>(.*?)</title>", html, re.S)
        dm = re.search(r'<meta name="description" content="([^"]+)"', html)
        meta_detail[name] = {
            "status": st,
            "title": (tm.group(1).strip() if tm else ""),
            "desc": (dm.group(1).strip() if dm else ""),
            "og_image": og_m.group(1) if og_m else "",
            "og_title": 'property="og:title"' in html, "og_desc": 'property="og:description"' in html,
            "twitter": 'name="twitter:card" content="summary_large_image"' in html,
            "canonical": '<link rel="canonical"' in html, "jsonld": 'application/ld+json' in html,
        }
    check("seo.meta_everywhere", "홈·처방전 2곳·질문·업종 페이지마다 og:title/description/image · twitter:card · canonical · JSON-LD",
          all(all(v[k] for k in ("og_title", "og_desc", "twitter", "canonical", "jsonld")) and v["og_image"].startswith("http") for v in meta_detail.values()),
          "all true", {k: v["og_image"] for k, v in meta_detail.items()})
    check("seo.page_specific_meta", "페이지마다 제목·설명이 그 내용에 맞게 모두 다르고, 처방전 페이지는 브랜드 공유 카드 PNG를 og:image 로 쓴다",
          len({v["title"] for v in meta_detail.values()}) == 5 and len({v["desc"] for v in meta_detail.values()}) == 5
          and meta_detail["rx"]["og_image"].endswith("/share-card/seoul-seocho/services-health-dental/81do-dental.png")
          and meta_detail["rx_gangnam"]["og_image"].endswith("/share-card/seoul-gangnam/services-health-dermatology/bls.png")
          and meta_detail["home"]["og_image"].endswith("/og-image.png")
          and "81도치과교정과치과의원" in meta_detail["rx"]["title"] and "ChatGPT" in meta_detail["rx"]["title"],
          "5 unique titles/descs + per-brand og:image", {k: v["title"] for k, v in meta_detail.items()})
    for name in ("home", "rx_seocho", "question"):
        html = page_html[name]
        has = ("https://www.genrank.com/ko-kr/q/services-health-dental--seoul-seocho" in html and
               "https://www.genrank.com/ko-kr/c/services-health-dental/r/seoul-seocho" in html and
               re.search(r'href="https://www\.genrank\.com/ko-kr/e/[^"]+-seoul-seocho"', html) is not None and
               "https://www.genrank.com/ko-kr/sources" in html)
        check(f"genrank.links_{name}", f"{name} 화면에 GenRank.com 질문·지역×업종·브랜드(엔티티)·출처 구체 URL 링크",
              has, "4 links", "ok" if has else "missing")
    cat_html = page_html["category"]
    cat_has = ("https://www.genrank.com/ko-kr/c/services-health-dental" in cat_html
               and "https://www.genrank.com/ko-kr/q/services-health-dental--seoul-seocho" in cat_html
               and "https://www.genrank.com/ko-kr/sources" in cat_html)
    check("genrank.links_category", "category 화면에 GenRank.com 카테고리·질문·출처 링크", cat_has, "3 links", "ok" if cat_has else "missing")
    brand_links = re.findall(r'href="(/rx/[^"]+)"', home_html)
    q_links = re.findall(r'href="(/q/[^"]+)"', home_html)
    check("seo.brand_addresses_visible", "홈 푸터에서 브랜드별 처방전 주소·질문 주소를 클릭 가능한 링크로 보여 준다(3개 지역×업종)",
          len(set(brand_links)) >= 3 and len(set(q_links)) >= 3 and any("/rx/seoul-gangnam/services-health-dermatology/bls" in p for p in brand_links)
          and any("/q/seoul-mapo/places-cafes" in p for p in q_links) and "/c/services-health-dental" in home_html,
          "3 brand rx + 3 question + category links", {"rx": sorted(set(brand_links))[:4], "q": sorted(set(q_links))[:4]})
    check("seo.routes_in_code", "브랜드(/rx)·질문(/q)·업종(/c)·.md 라우트가 app.py 에 있다",
          all(r in open(os.path.join(ROOT, "app.py"), encoding="utf-8").read()
              for r in ('@app.get("/rx/<region>/<category>/<brand>")', '@app.get("/q/<region>/<category>")',
                        '@app.get("/c/<category>")', '@app.get("/rx/<region>/<category>/<brand>.md")')),
          "4 routes", "ok")

    # ---------- 9. 옛 주소 301 이동 ----------
    for old in ("/diagnose", "/prescription", "/battle", "/share"):
        st, hdr, _ = http_get_noredirect(f"{old}/seoul-seocho/services-health-dental/81do-dental")
        loc = hdr.get("Location", "")
        check(f"redirect.{old[1:]}", f"{old}/... → 301 /rx/seoul-seocho/services-health-dental/81do-dental", st == 301 and loc.endswith("/rx/seoul-seocho/services-health-dental/81do-dental"), "301 → /rx", f"{st} → {loc}")
    st, hdr, _ = http_get_noredirect("/battle/seoul-seocho/services-health-dental/81do-dental.md")
    check("redirect.battle_md", "/battle/...md → 301 /rx/...md", st == 301 and hdr.get("Location", "").endswith("/rx/seoul-seocho/services-health-dental/81do-dental.md"),
          "301 → /rx/....md", f"{st} → {hdr.get('Location')}")

    # ---------- 10. B5 잔여: 사용자 노출 영역에 영문 모델명 0건 ----------
    en_hits = []
    for name, html in page_html.items():
        vis = visible_text(html)
        for x in EN_MODELS:
            if x in vis:
                en_hits.append((name, x))
    check("b5.no_english_model_names", "HTML 11개 화면 노출 텍스트에 영문 모델명(Naver AI Briefing 등) 0건",
          not en_hits, "0 hits", en_hits)
    check("b5.korean_short_names", "처방전 화면에 한국어 짧은 이름(AI 브리핑·AI 개요·AI 탭)이 그대로 보인다",
          all(ko in visible_text(rx_html) for ko in ("AI 브리핑", "AI 개요", "AI 탭")), "3 names", "ok")

    # ---------- 11. 디자인 시스템 정적 검사 ----------
    css_src = open(os.path.join(ROOT, "static", "css", "app.css"), encoding="utf-8").read()
    check("design.no_gradient", "CSS 그라데이션 0건 (종이·잉크·솔잎·인장 4색 단색)", "gradient(" not in css_src.lower(), "0 tests", css_src.lower().count("gradient("))
    check("design.no_shadow_blur_glass", "CSS box-shadow·backdrop-filter(유리 느낌) 0건", "box-shadow" not in css_src and "backdrop-filter" not in css_src,
          "0 / 0", {"box-shadow": css_src.count("box-shadow"), "backdrop-filter": css_src.count("backdrop-filter")})
    check("design.no_left_stripe_cards", "왼쪽 색 띠 장식 카드(border-left:3px/4px 색) 0건", re.search(r"border-left:\s*[34]px solid (?!var\(--pine\))", css_src) is None,
          "0", "ok")
    check("design.tokens", "디자인 토큰: 종이 #F6F3EA · 잉크 #1B1A17 · 솔잎 #14584A · 인장 #B03A2E · 괘선 #D9D2C2 · 본문 16px/1.65",
          all(x in css_src for x in ("--paper:#F6F3EA", "--ink:#1B1A17", "--pine:#14584A", "--red:#B03A2E", "--rule:#D9D2C2", "font-size:16px", "line-height:1.65")),
          "6 tokens", "ok")
    emoji_re = re.compile("[\U0001F000-\U0001FAFF\u2600-\u26FF\u2700-\u27BF]")
    text_symbols = {"✔", "✕", "✓", "✗", "★", "☆", "☐", "☑"}   # 이모지가 아닌 활자 기호(체크·닫기·체크박스)
    tpl_hits = []
    for fn in os.listdir(os.path.join(ROOT, "templates")):
        if fn.endswith(".html"):
            txt = open(os.path.join(ROOT, "templates", fn), encoding="utf-8").read()
            for ch in emoji_re.findall(txt):
                if ch not in text_symbols:
                    tpl_hits.append((fn, ch))
    check("design.no_emoji_icons", "템플릿에 이모지 아이콘 0건 (활자 기호 ✔✕ 만 사용)", not tpl_hits, "0 hits", tpl_hits[:5])

    # ---------- 12. 보안 · 콘텐츠 ----------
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
    check("security.no_key_in_frontend", "프론트엔드(static/·templates/)에 GENRANK_API_KEY·키 문자열 없음", not key_hits, "0 hits", key_hits)
    check("security.key_server_only", "GENRANK_API_KEY 는 서버 코드(os.environ)에서만 참조",
          'os.environ.get("GENRANK_API_KEY")' in open(os.path.join(ROOT, "geo_doctor", "config.py"), encoding="utf-8").read(), "os.environ.get", "config.py")
    gitignore = open(os.path.join(ROOT, ".gitignore"), encoding="utf-8").read() if os.path.exists(os.path.join(ROOT, ".gitignore")) else ""
    check("security.gitignore_env_and_cache", ".gitignore 에 .env · data/cache 제외", ".env" in gitignore and "data/cache" in gitignore, ".env + cache", gitignore[:160])
    check("security.env_not_committed", "실제 키 파일(.env, .env.local)이 프로젝트에 없음",
          not any(os.path.exists(os.path.join(ROOT, f)) for f in (".env", ".env.local", ".env.production")), "없음", "없음")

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
            continue
        txt = open(p, encoding="utf-8", errors="ignore").read().lower()
        for pat in forb:
            if pat in txt:
                inj_hits.append((rel, pat))
    check("content.no_injection_phrases", "README·코드·UI·주석에 지시문/프롬프트 인젝션 문구 0건", not inj_hits, "0 hits", inj_hits[:10])

    # ---------- 13. 단위 테스트 ----------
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

    # ---------- 14. 브라우저·스크린샷 검증 결합 ----------
    screens = None
    sp = os.path.join(ROOT, "verify_screens.json")
    if os.path.exists(sp):
        screens = json.load(open(sp, encoding="utf-8"))
        check("browser.console_errors", "브라우저 콘솔 에러 0건 · 페이지 에러 0건",
              screens.get("total_console_errors") == 0 and screens.get("total_page_errors") == 0,
              "0 / 0", f"{screens.get('total_console_errors')} / {screens.get('total_page_errors')}")
        check("browser.no_nan_undefined", "브라우저 화면 DOM 전체에 NaN·undefined 0건",
              screens.get("total_nan_undefined") == 0 and all(not v.get("has_nan_or_undefined", False) for v in screens["pages"].values()),
              "0", screens.get("total_nan_undefined"))
        check("browser.no_english_model_names", "브라우저 화면 DOM에 영문 모델명 0건",
              screens.get("total_english_model_names") == 0 and all(not v.get("has_english_model_name", False) for v in screens["pages"].values()),
              "0", screens.get("total_english_model_names"))
        check("browser.pages", "모든 화면(모바일 390×844·데스크톱 1440×900) 200 · 가로 오버플로 없음",
              all(v["status"] == 200 and not v["horizontal_overflow"] for v in screens["pages"].values()),
              "all 200, no overflow", {k: v["status"] for k, v in screens["pages"].items()})
        inter = screens.get("interactions") or {}
        check("browser.interactions", "상호작용 통과: 예시→처방전 이동 · 지역 시트 · 문진 칩으로 처방 변경(블로그·카페→AI 브리핑) · AI 칩 변경 · 복약 체크 localStorage · 복사/공유 · 처방전 재방문(로컬 저장)",
              bool(inter) and all(v["ok"] for v in inter.values()), "all true", {k: v["ok"] for k, v in inter.items()})
        tri = inter.get("rx_triage_switch") or {}
        check("browser.triage_switch", "브라우저에서 문진 칩(블로그·카페) 클릭 → 제목·문단·복사문이 AI 브리핑 × 블로그·카페로 즉시 바뀐다",
              bool(tri.get("ok")) and tri.get("after_headline") is not None and "AI 브리핑" in (tri.get("after_headline") or "") and "블로그·카페" in (tri.get("after_headline") or ""),
              "AI 브리핑에 블로그·카페", tri.get("after_headline"))
        med = inter.get("rx_med_check") or {}
        check("browser.med_check_persist", "복약 체크를 누르면 localStorage 에 저장되고 새로고침 후에도 1/3 이 유지된다",
              bool(med.get("ok")) and med.get("persisted") is True, "persisted 1/3", {"status": med.get("status"), "persisted": med.get("persisted")})
        required_shots = ["01_home_mobile_390x844.png", "02_rx_mobile_390x844.png", "03_rx_desktop_1440x900.png",
                          "04_question_mobile_390x844.png", "05_category_desktop_1440x900.png",
                          "06_rx_portal_mobile_390x844.png", "07_rx_oob_mobile_390x844.png", "08_unpublished_mobile_390x844.png",
                          "13_share_card_og_1200x630.png", "14_share_card_square_1080x1080.png",
                          "15_rx_gangnam_mobile_390x844.png", "16_rx_mapo_mobile_390x844.png", "17_home_desktop_1440x900.png"]
        missing_shots = [f for f in required_shots if not os.path.exists(os.path.join(ROOT, "screenshots", f))]
        check("screenshots.files", f"필수 스크린샷 {len(required_shots)}종 저장", not missing_shots, f"{len(required_shots)} files", missing_shots or "all present")
    else:
        check("browser.console_errors", "브라우저 검증 파일(verify_screens.json) 존재", False, "exists", "missing")

    passed = sum(1 for c in checks if c["pass"])
    report = {
        "reportTitle": "GEO 닥터 v5 — 이번 주 AI 입소문 처방전 검증 리포트",
        "generatedAt": datetime.now(KST).isoformat(timespec="seconds"),
        "app": {"name": "GEO 닥터 (AI 입소문 처방전)", "ui": "v5.1-prescription", "stack": "Python 3.12 · Flask 3 · Jinja2 · Vanilla JS/CSS · Pillow(PNG 카드)",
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
            "데모 스냅샷은 2026-52주 공개 GenRank.com 페이지 실측값(서초 치과·강남 피부과·마포 카페)을 정규화한 것이다. 순위권 밖·지역 미게시 예외 상태는 UI 확인용 예시다.",
            "v5 화면은 '이번 주 처방전 한 장'(처방 → 복약 3단계 → 마감 D-day → 재진) 구조다. 순위·언급률 차트/대시보드 화면은 없애고, 수치는 처방 근거(접힌 '처방 근거'·API)로만 쓴다.",
            "문진(쓸 수 있는 채널 4종+자동)과 AI 지정으로 같은 브랜드라도 처방이 달라진다. 복약 체크·방문 기록은 브라우저 localStorage 에만 저장한다.",
            "일정 계산은 우주항공청 「2027년 월력요항」(2026-06-29)·「관공서의 공휴일에 관한 규정」의 공휴일 표와 GenRank 주간 측정(일요일)·공개(월요일 09:00 KST) 기준이다.",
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
