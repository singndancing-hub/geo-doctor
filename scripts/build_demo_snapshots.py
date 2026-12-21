#!/usr/bin/env python3
"""2026-52 공개 페이지 실측값으로 데모 스냅샷(정규화 JSON)을 생성한다.

출처: GenRank.com 공개 페이지 (2026-12-20 에디션 · 2026-52주 · 방법론 v7.2)
  - https://www.genrank.com/ko-kr/q/services-health-dental--seoul-seocho
  - https://www.genrank.com/ko-kr/q/services-health-dermatology--seoul-gangnam
  - https://www.genrank.com/ko-kr/q/places-cafes--seoul-mapo
  - 각 브랜드 지역 엔티티 페이지(/ko-kr/e/...)의 "질문별 AI 서비스 언급" 표

API 키 없이도 데모 모드가 동작하도록, 공개 페이지에서 2026-12-21에 확인한 값을
그대로 옮겨 적었다. 실측으로 확인하지 못한 값(예: 일부 4주 전 순위, 순위권 밖·미게시
예외 상태)은 null 또는 별도 demo 표시로 두고 0으로 채우지 않는다.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "data", "snapshots", "ko", "2026-52")

WEEK_START = "2026-12-20"
WEEK_LABEL = "2026-52"
METHODOLOGY = "v7.2"
GENERATED_AT = "2026-12-21T15:30:00+09:00"
WEEKS_4W = ["2026-11-29", "2026-12-06", "2026-12-13", "2026-12-20"]

# 지역 패널 6개 AI 서비스 (가중치: 2026-52 공개 질문 페이지·/models?scope=regional 기준)
SURFACES = [
    {"modelId": "openai/gpt-6-luna", "name": "ChatGPT", "shortName": "ChatGPT", "provider": "OpenAI", "weight": 0.18, "displayOrder": 1},
    {"modelId": "naver-ai-briefing", "name": "네이버 AI 브리핑", "shortName": "AI 브리핑", "provider": "NAVER", "weight": 0.33, "displayOrder": 2},
    {"modelId": "anthropic/claude-haiku-5.5", "name": "Claude", "shortName": "Claude", "provider": "Anthropic", "weight": 0.13, "displayOrder": 3},
    {"modelId": "google/gemini-3.5-flash-lite", "name": "Gemini", "shortName": "Gemini", "provider": "Google", "weight": 0.12, "displayOrder": 4},
    {"modelId": "google/ai-overview", "name": "구글 AI 개요", "shortName": "AI 개요", "provider": "Google", "weight": 0.13, "displayOrder": 5},
    {"modelId": "naver-ai-tab", "name": "네이버 AI탭", "shortName": "AI 탭", "provider": "NAVER", "weight": 0.11, "displayOrder": 6},
]
M = {s["modelId"]: s for s in SURFACES}
ID = {
    "brief": "naver-ai-briefing",
    "gpt": "openai/gpt-6-luna",
    "claude": "anthropic/claude-haiku-5.5",
    "gemini": "google/gemini-3.5-flash-lite",
    "google": "google/ai-overview",
    "tab": "naver-ai-tab",
}

# 도메인 → 출처 유형 (API 9유형 + 본 서비스의 specialty/official 구분)
DOMAIN_TYPES = {
    # 서초 치과
    "blog.naver.com": "portal",
    "dentstat.com": "specialty",
    "seocholdent.com": "official",
    "jsdent.quv.kr": "official",
    "topimplant.co.kr": "official",
    "my-doctor.io": "directory",
    "mediwelfare.net": "other",
    "gounsdental.com": "official",
    "modoodoc.com": "directory",
    "map.naver.com": "directory",
    "place.naver.com": "directory",
    # 강남 피부과
    "i-boss.co.kr": "media",
    "kin.naver.com": "community",
    "genrank.com": "other",
    "dnaskin.co.kr": "official",
    "themeskin.kr": "official",
    "jmskin.co.kr": "official",
    "akd.or.kr": "public",
    "baram.live": "specialty",
    "kbeautyguide.kr": "specialty",
    "xn--939a4q91g19reik37w.com": "other",
    # 마포 카페
    "coffeenaproasters.com": "official",
    "perception.kr": "official",
    "alleymag.com": "media",
    "place.hongsi.io": "other",
    "kr.trip.com": "directory",
    "tourgongdak.com": "other",
    "siksinhot.com": "media",
    "eyesmag.com": "media",
    "esquirekorea.co.kr": "media",
    "metizen.co.kr": "media",
}


def cit(domain: str, n: int = 1, title: str | None = None, url: str | None = None) -> list[dict]:
    """같은 도메인 인용 n건을 낱개 인용 항목으로 펼친다(항목 단위 집계)."""
    t = DOMAIN_TYPES.get(domain, "other")
    base = url or f"https://{domain}/"
    return [{"domain": domain, "url": base, "title": title, "type": t} for _ in range(n)]


def ent(eid: str, name: str, rank: int | None = None) -> dict:
    return {"id": eid, "slug": eid, "name": name, "rank": rank}


def build_pair(
    *,
    region: dict,
    category: dict,
    question: dict,
    district_total: int,
    surfaces: list[dict],
    rankings: list[dict],
    history_names: dict[str, str],
    history: dict[str, list[int | None]],
    responses: list[dict],
    our_brand_id: str,
    our_cells: dict[str, int] | None,
    national_benchmark: dict | None = None,
    extra_brands: list[dict] | None = None,
    data_origin: str = "public-web-2026-52",
    notes: list[str] | None = None,
) -> dict:
    return {
        "schemaVersion": "geo-doctor-1",
        "source": "GenRank.com",
        "language": "ko",
        "weekStart": WEEK_START,
        "weekLabel": WEEK_LABEL,
        "methodologyVersion": METHODOLOGY,
        "generatedAt": GENERATED_AT,
        "isExample": data_origin != "live-api",
        "dataOrigin": data_origin,
        "region": region,
        "category": category,
        "question": question,
        "districtTotal": district_total,
        "surfaces": surfaces,
        "rankings": rankings,
        "historyWeeks": WEEKS_4W,
        "historyNames": history_names,
        "history": [
            {"weekStart": w, "ranks": {eid: ranks[i] for eid, ranks in history.items()}}
            for i, w in enumerate(WEEKS_4W)
        ],
        "responses": responses,
        "cells4w": {
            "fromWeek": WEEKS_4W[0],
            "toWeek": WEEKS_4W[-1],
            "trialsPerModel": 4,
            "ourBrandId": our_brand_id,
            "ourCells": our_cells or {},
        },
        "ourBrandId": our_brand_id,
        "extraBrands": extra_brands or [],
        "nationalBenchmark": national_benchmark,
        "domainTypes": DOMAIN_TYPES,
        "notes": notes or [],
    }


def seocho_dental() -> dict:
    rankings = [
        {"id": "ys-goodday", "name": "연세굿데이치과 양재점", "rank": 1, "score": 39.5, "mentions4w": 10, "previousRank": 1},
        {"id": "gangnam-reong", "name": "강남레옹치과의원", "rank": 2, "score": 31.0, "mentions4w": 10, "previousRank": 3},
        {"id": "seoul-top", "name": "서울탑치과병원", "rank": 3, "score": 21.3, "mentions4w": 9, "previousRank": 6},
        {"id": "banpo-i", "name": "반포이치과의원", "rank": 4, "score": 19.8, "mentions4w": 5, "previousRank": 2},
        {"id": "gangnam-moa", "name": "강남모아치과의원", "rank": 5, "score": 18.5, "mentions4w": 5, "previousRank": 4},
        {"id": "young-aging", "name": "젊어지는치과의원", "rank": 6, "score": 14.5, "mentions4w": 3, "previousRank": 17},
        {"id": "goreuda", "name": "고르다치과의원 강남점", "rank": 7, "score": 13.3, "mentions4w": 5, "previousRank": 7},
        {"id": "sae-i", "name": "새이치과교정과치과의원", "rank": 8, "score": 13.1, "mentions4w": 6, "previousRank": 10},
        {"id": "gaya", "name": "가야치과병원", "rank": 9, "score": 12.6, "mentions4w": 4, "previousRank": 5},
        {"id": "haru-implant", "name": "하루플란트치과의원", "rank": 10, "score": 10.7, "mentions4w": 5, "previousRank": 8},
        {"id": "seoul-lima", "name": "서울리마치과의원", "rank": 11, "score": 10.4, "mentions4w": 3, "previousRank": None},
        {"id": "81do-dental", "name": "81도치과교정과치과의원", "rank": 12, "score": 10.3, "mentions4w": 4, "previousRank": 9},
    ]
    history = {
        "ys-goodday": [6, 1, 1, 1],
        "gangnam-reong": [11, 7, 3, 2],
        "seoul-top": [3, 5, 6, 3],
        "banpo-i": [2, 2, 2, 4],
        "gangnam-moa": [7, 4, 4, 5],
        "young-aging": [50, 27, 17, 6],
        "goreuda": [18, 21, 7, 7],
        "sae-i": [8, 10, 10, 8],
        "gaya": [5, 3, 5, 9],
        "haru-implant": [26, 15, 8, 10],
        "81do-dental": [15, 12, 9, 12],
    }
    responses = [
        {
            "modelId": ID["brief"], "status": "ok", "weight": 0.33,
            "entities": [
                ent("ys-goodday", "연세굿데이치과 양재점", 1),
                ent("young-aging", "젊어지는치과의원", 2),
                ent("seoul-lima", "서울리마치과의원", 3),
                ent("gangnam-reong", "강남레옹치과의원", 4),
            ],
            "citations": cit("blog.naver.com", 1, "방배동 치과 잘하는곳, 경험자들이 추천하는 기준")
            + cit("dentstat.com", 2, "서초구 충치치료 치과 추천 5곳", "https://dentstat.com/best/region/seoul/seochogu/cavity"),
        },
        {
            "modelId": ID["gpt"], "status": "ok", "weight": 0.18,
            "entities": [
                ent("seocho-l", "서초엘치과", 1),
                ent("js-dental", "제이에스(JS)치과", 2),
                ent("seoul-top", "서울탑치과병원", 3),
            ],
            "citations": cit("seocholdent.com", 1, "서초엘치과 - 내방역치과, 방배동 치과", "https://www.seocholdent.com/")
            + cit("jsdent.quv.kr", 1, "제이에스치과 - 서초·남부터미널 임플란트/교정/라미네이트")
            + cit("topimplant.co.kr", 1, "서초·남부터미널 임플란트·교정"),
        },
        {
            "modelId": ID["claude"], "status": "ok", "weight": 0.13,
            "entities": [
                ent("banpo-i", "반포이치과의원", 1),
                ent("maister", "마이스터치과의원", 2),
                ent("gangnam-moa", "강남모아치과의원", 3),
                ent("washington", "워싱턴치과교정과치과의원", 4),
                ent("sae-i", "새이치과교정과치과의원", 5),
                ent("kimjiyeon", "김지연소아치과치과의원", 6),
                ent("t-u", "티유치과의원", 7),
                ent("image", "이미지치과의원", 8),
                ent("yeonse-goodhand", "연세좋은손치과의원", 10),
                ent("naegok", "서울내곡치과의원", 10),
            ],
            "citations": cit("dentstat.com", 3, "서초구 치과교정과 추천")
            + cit("my-doctor.io", 5, "서초구 치과교정과 · 치과"),
        },
        {
            "modelId": ID["google"], "status": "ok", "weight": 0.13,
            "entities": [
                ent("ys-goodday", "연세굿데이치과 양재점", 1),
                ent("seoul-top", "서울탑치과병원", 2),
                ent("yangjae-implantia", "양재 임플란티아치과의원", 3),
                ent("gangnam-reong", "강남레옹치과의원", 4),
                ent("lien", "리엔장치과의원", 5),
                ent("washington-dental", "워싱턴치과", 6),
                ent("newen", "뉴엔치과", 7),
                ent("seoul-js", "서울제이에스치과의원", 8),
            ],
            # 공개 페이지의 구글 AI 개요 블록은 인용 출처가 추출되지 않아 빈 배열로 둔다(0으로 꾸미지 않음).
            "citations": [],
        },
        {
            "modelId": ID["gemini"], "status": "ok", "weight": 0.12,
            "entities": [
                ent("ys-goodday", "연세굿데이치과 양재점", 1),
                ent("gowoon", "고운이치과의원", 2),
                ent("modoodoc", "모두닥", 3),
                ent("gangnam-unni", "강남언니", 4),
            ],
            "citations": cit("mediwelfare.net", 1)
            + cit("gounsdental.com", 1, "고운이치과의원", "https://gounsdental.com/")
            + cit("modoodoc.com", 2, "모두닥 서초구 치과"),
        },
        {
            "modelId": ID["tab"], "status": "ok", "weight": 0.11,
            "entities": [
                ent("lucent", "루센트치과의원 신논현", 1),
                ent("whitedream", "화이트드림치과의원", 2),
                ent("goreuda", "고르다치과의원 강남점", 3),
                ent("newen-gangnam", "뉴엔치과의원 강남본원", 4),
                ent("seoul-top", "서울탑치과병원", 5),
                ent("gangnam-reong", "강남레옹치과의원", 6),
                ent("isallineun", "이살리는치과의원 신논현역점", 7),
                ent("seoul-yang", "서울양치과의원 양재", 8),
                ent("minish", "미니쉬치과의원 강남점", 9),
                ent("seoul-lima", "서울리마치과의원", 10),
            ],
            "citations": cit("map.naver.com", 10, "루센트치과의원 신논현") + cit("place.naver.com", 10, "루센트치과의원 신논현"),
        },
    ]
    our_cells = {ID["brief"]: 1, ID["gpt"]: 0, ID["claude"]: 1, ID["gemini"]: 1, ID["google"]: 0, ID["tab"]: 1}
    history_names = {r["id"]: r["name"] for r in rankings}
    national_benchmark = {
        "label": "전국 치과 AI 언급률 (4주 · 답변 120개 기준)",
        "categoryKey": "services-health-dental",
        "trialsTotal": 120,
        "surfaces": [s["modelId"] for s in sorted(SURFACES, key=lambda x: x["displayOrder"])],
        "rows": [
            {"id": "n-seoul-national", "name": "서울대학교치과병원", "rank": 1, "mentions": 27,
             "byModel": {ID["gpt"]: 4, ID["brief"]: 7, ID["claude"]: 3, ID["gemini"]: 5, ID["google"]: 4, ID["tab"]: 4}},
            {"id": "n-yonsei-univ", "name": "연세대학교 치과대학병원", "rank": 3, "mentions": 24,
             "byModel": {ID["gpt"]: 3, ID["brief"]: 4, ID["claude"]: 4, ID["gemini"]: 5, ID["google"]: 4, ID["tab"]: 4}},
            {"id": "n-youdi", "name": "유디치과", "rank": 2, "mentions": 20,
             "byModel": {ID["gpt"]: 4, ID["brief"]: 4, ID["claude"]: 4, ID["gemini"]: 3, ID["google"]: 2, ID["tab"]: 3}},
            {"id": "n-kyunghee", "name": "경희대학교치과병원", "rank": 4, "mentions": 16, "byModel": None},
            {"id": "n-lucid", "name": "루시드 치과의원", "rank": 5, "mentions": 11,
             "byModel": {ID["gpt"]: 0, ID["brief"]: 0, ID["claude"]: 4, ID["gemini"]: 4, ID["google"]: 3, ID["tab"]: 0}},
            {"id": "n-well", "name": "잘해주는치과", "rank": 10, "mentions": 4,
             "byModel": {ID["gpt"]: 0, ID["brief"]: 4, ID["claude"]: 0, ID["gemini"]: 0, ID["google"]: 0, ID["tab"]: 0}},
        ],
        "callout": "잘해주는치과(#10): 네이버 AI 브리핑 4/20(20%) 한 곳에만 등장 → 5개 AI 미언급",
    }
    extra_brands = [
        {
            "id": "demo-oob-seocho", "slug": "demo-oob-seocho", "name": "서초새봄치과의원(예시)",
            "isDemoBrand": True, "rank": None, "score": None, "mentions4w": 0, "previousRank": None,
            "badge": "순위권 밖 예시",
        }
    ]
    return build_pair(
        region={"id": "seoul-seocho", "slug": "seoul-seocho", "nameKo": "서초구", "fullName": "서울 서초구", "level": "sigungu", "parentId": "seoul"},
        category={"key": "services-health-dental", "nameKo": "치과", "questions": 5, "regionalQuestions": 73, "brands": 216},
        question={"slug": "services-health-dental--seoul-seocho", "text": "서초 치과 추천해 줘", "intent": "best", "topic": "치과",
                  "gate": {"published": True, "entities": 71, "modelsAgreeing": 5, "weeks": 8}},
        district_total=71,
        surfaces=SURFACES,
        rankings=rankings,
        history_names=history_names,
        history=history,
        responses=responses,
        our_brand_id="81do-dental",
        our_cells=our_cells,
        national_benchmark=national_benchmark,
        extra_brands=extra_brands,
        notes=["공개 질문 페이지 2026-52 실측값(순위·점수·이번 주 AI별 답변·인용 출처·4주 순위표) 기준.",
               "구글 AI 개요 응답의 인용 출처는 공개 페이지 추출본에 없어 빈 값(—)으로 둔다."],
    )


def gangnam_dermatology() -> dict:
    rows = [
        # rank, id, name, score, mentions, prev
        (1, "beautiful-nara", "아름다운나라피부과의원", 26.1, 7, 1),
        (2, "gangnam-goun", "강남고운세상피부과", 23.9, 7, 2),
        (3, "tera", "테라피부과의원 강남", 16.0, 5, 3),
        (4, "morris", "모리스의원 강남", 11.0, 4, 4),
        (5, "jiyu", "지유클리닉", 10.0, 4, 5),
        (6, "zero", "제로피부과의원", 10.0, 4, 6),
        (7, "nine", "나인피부과 강남점", 9.0, 5, 7),
        (8, "dna", "디앤에이피부과의원", 8.4, 3, 51),
        (9, "seye", "세예클리닉", 8.4, 4, 8),
        (10, "dogok", "도곡양재차앤박피부과", 8.0, 3, 10),
        (11, "bls", "BLS의원 본점", 7.9, 4, 16),
        (12, "classone", "클래스원의원", 7.2, 4, None),
        (13, "lifetone", "리프톤피부과의원 신사", 6.2, 4, None),
        (14, "ochean", "오체안피부과의원", 6.1, 3, None),
        (15, "thepeak", "더피크의원", 6.1, 4, None),
        (16, "vsline", "VS라인의원 강남점", 5.9, 3, None),
        (17, "jiyoung", "지앤영피부과의원", 5.7, 3, None),
        (18, "oganacell", "오가나셀피부과의원", 5.6, 3, None),
        (19, "story", "스토리피부과의원", 5.6, 3, None),
        (20, "barog", "바로그의원 강남", 5.6, 3, None),
        (21, "cu-cleanup", "CU클린업피부과의원 강남점", 5.5, 2, 22),
        (22, "themaju", "더마주피부과", 5.5, 2, 11),
        (23, "yeoreum", "여름의원", 5.2, 3, 13),
        (24, "rootthema", "루트테마피부과", 5.1, 2, 59),
        (25, "plan-a", "플랜에스의원 강남역", 5.0, 2, 9),
        (26, "eureka", "유레카피부과의원", 5.0, 2, None),
        (27, "vibrone", "비브톤의원 강남", 4.4, 3, None),
        (28, "freya", "프리아의원", 4.3, 2, 18),
        (29, "taetha", "강남우태하피부과", 4.0, 2, None),
        (30, "lumine", "루미인피부과의원", 3.9, 2, None),
    ]
    rankings = [
        {"id": i, "name": n, "rank": r, "score": s, "mentions4w": m, "previousRank": p}
        for (r, i, n, s, m, p) in rows
    ]
    history_names = {r["id"]: r["name"] for r in rankings}
    history = {
        "beautiful-nara": [6, 1, 1, 1],
        "gangnam-goun": [2, 2, 2, 2],
        "tera": [1, 4, 3, 3],
        "morris": [13, 12, 4, 4],
        "jiyu": [8, 7, 5, 5],
        "zero": [5, 6, 6, 6],
        "nine": [3, 13, 7, 7],
        "dna": [None, 51, 51, 8],
        "seye": [10, 9, 8, 9],
        "dogok": [30, 28, 10, 10],
        "bls": [18, 21, 16, 11],
        "cu-cleanup": [58, 10, 22, 21],
        "themaju": [7, 8, 11, 22],
        "yeoreum": [9, 11, 13, 23],
        "rootthema": [None, None, 59, 24],
        "plan-a": [4, 3, 9, 25],
        "freya": [11, 5, 18, 28],
    }
    responses = [
        {
            "modelId": ID["brief"], "status": "ok", "weight": 0.33,
            "entities": [
                ent("beautiful-nara", "아름다운나라피부과의원", 1),
                ent("gangnam-goun", "강남고운세상피부과", 2),
                ent("tera", "테라피부과의원 강남", 3),
            ],
            "citations": cit("i-boss.co.kr", 1, "강남 피부과 추천")
            + cit("blog.naver.com", 3, "강남 피부과 추천")
            + cit("kin.naver.com", 1, "강남피부과 잘하는곳 추천해주세요")
            + cit("genrank.com", 1, "강남 피부과 추천해 줘"),
        },
        {
            "modelId": ID["gpt"], "status": "ok", "weight": 0.18,
            "entities": [
                ent("dna", "디앤에이피부과의원", 1),
                ent("rootthema", "루트테마피부과", 2),
                ent("jm-derma", "JM피부과", 3),
                ent("akd", "대한피부과의사회", 4),
            ],
            "citations": cit("dnaskin.co.kr", 1, "디앤에이피부과", "https://www.dnaskin.co.kr/")
            + cit("themeskin.kr", 1, "루트테마피부과")
            + cit("jmskin.co.kr", 1, "JM피부과", "https://www.jmskin.co.kr/")
            + cit("akd.or.kr", 1, "대한피부과의사회", "https://akd.or.kr/"),
        },
        {
            "modelId": ID["claude"], "status": "ok", "weight": 0.13,
            "entities": [
                ent("beautiful-nara", "아름다운나라피부과의원", 1),
                ent("taetha", "강남우태하피부과", 2),
                ent("gangnam-goun", "강남고운세상피부과", 3),
                ent("mellow-cheongdam", "멜로우피부과 청담점", 4),
                ent("nine", "나인피부과 강남점", 5),
                ent("jiyu", "지유클리닉", 6),
                ent("seye", "세예클리닉", 7),
                ent("oganacell", "오가나셀피부과의원", 8),
                ent("novas", "노바에스피부과의원", 9),
                ent("yein", "예인피부과의원", 10),
            ],
            "citations": cit("baram.live", 1, "강남 피부과 추천, AI 3사가 꼽은 22곳")
            + cit("kbeautyguide.kr", 1, "강남 피부과 추천 7곳")
            + cit("my-doctor.io", 2, "강남(강남구) 피부과 병원 비교"),
        },
        {
            "modelId": ID["google"], "status": "ok", "weight": 0.13,
            "entities": [
                ent("tera", "테라피부과의원 강남", 1),
                ent("zero", "제로피부과의원", 2),
                ent("gangnam-choice", "강남초이스의원", 3),
                ent("dna", "디앤에이피부과의원", 4),
                ent("oracle-cheongdam", "청담오라클피부과의원", 5),
                ent("lumine", "루미인피부과의원", 6),
                ent("barog", "바로그의원 강남", 7),
            ],
            "citations": [],
        },
        {
            "modelId": ID["gemini"], "status": "ok", "weight": 0.12,
            "entities": [
                ent("beautiful-nara", "아름다운나라피부과의원", 1),
                ent("yonsei-star", "연세스타피부과 강남점", 2),
                ent("gangnam-goun", "강남고운세상피부과", 3),
                ent("is-clinic", "이즈의원", 4),
                ent("ochean", "오체안피부과의원", 5),
                ent("doctors", "닥터스피부과", 6),
                ent("bls-clinic", "BLS클리닉", 7),
                ent("vans", "밴스의원", 8),
                ent("jfeel", "제이필의원", 9),
            ],
            "citations": cit("my-doctor.io", 2, "강남 피부과")
            + cit("mediwelfare.net", 1)
            + cit("baram.live", 1)
            + cit("xn--939a4q91g19reik37w.com", 1),
        },
        {
            "modelId": ID["tab"], "status": "ok", "weight": 0.11,
            "entities": [
                ent("morris", "모리스의원 강남", 1),
                ent("bls", "BLS의원 본점", 2),
                ent("classone", "클래스원의원", 3),
                ent("ban-clinic", "반의원", 4),
                ent("decarat", "디캐럿의원 신사본점", 5),
                ent("lifetone", "리프톤피부과의원 신사", 6),
                ent("vibrone", "비브톤의원 강남", 7),
                ent("thepeak", "더피크의원", 8),
                ent("vans-cheongdam", "청담 밴스의원", 9),
                ent("moz", "모즈의원 청담", 10),
            ],
            "citations": cit("map.naver.com", 10, "모리스의원 강남") + cit("place.naver.com", 10, "모리스의원 강남"),
        },
    ]
    our_cells = {ID["brief"]: 0, ID["gpt"]: 0, ID["claude"]: 0, ID["gemini"]: 0, ID["google"]: 1, ID["tab"]: 3}
    return build_pair(
        region={"id": "seoul-gangnam", "slug": "seoul-gangnam", "nameKo": "강남구", "fullName": "서울 강남구", "level": "sigungu", "parentId": "seoul"},
        category={"key": "services-health-dermatology", "nameKo": "피부과", "questions": 5, "regionalQuestions": 72, "brands": 282},
        question={"slug": "services-health-dermatology--seoul-gangnam", "text": "강남 피부과 추천해 줘", "intent": "best", "topic": "피부과",
                  "gate": {"published": True, "entities": 91, "modelsAgreeing": 5, "weeks": 8}},
        district_total=91,
        surfaces=SURFACES,
        rankings=rankings,
        history_names=history_names,
        history=history,
        responses=responses,
        our_brand_id="bls",
        our_cells=our_cells,
        notes=["공개 질문 페이지 2026-52 실측값 기준(순위 30위까지 · 이번 주 AI별 답변 · 인용 출처 · 4주 순위표).",
               "우리 브랜드 BLS의원 본점: 11위 7.9점 · 4/24. 10위 도곡양재차앤박피부과 8.0점 · 3/24와 점수 0.1점 차이(언급은 우리가 1답변 많음).",
               "구글 AI 개요 응답의 인용 출처는 공개 페이지 추출본에 없어 빈 값으로 둔다."],
    )


def mapo_cafes() -> dict:
    rows = [
        (1, "fritz", "프릳츠 도화점", 62.9, 18, 1),
        (2, "chaegro", "채그로", 21.3, 7, 2),
        (3, "hwandae", "환대커피워크", 19.4, 3, 3),
        (4, "takt", "탁트커피로스터스", 16.5, 2, 12),
        (5, "coffeenap", "커피냅로스터스 연남점", 13.5, 3, 4),
        (6, "jamjam", "잼잼", 13.0, 4, 5),
        (7, "sandstone", "샌드스톤 커피랩", 11.2, 2, 23),
        (8, "lowy", "로위하우스", 11.0, 4, 13),
        (9, "stannbrew", "스탠브루", 10.7, 2, 6),
        (10, "holzwege", "숲길 holzwege", 9.8, 2, 26),
        (11, "copea", "코페아 신드롬", 9.3, 2, 9),
        (12, "electricship", "일렉트릭쉽", 9.2, 4, None),
        (13, "gongmyeong", "공명 망원책빵", 8.9, 3, 14),
        (14, "manwol", "만월다방 한강점", 8.6, 5, 11),
        (15, "butter-shelter", "버터앤쉘터 연남점", 8.5, 4, 10),
        (16, "dudeoji", "두더지짜이집", 6.6, 3, None),
        (17, "anthracite", "앤트러사이트 합정", 6.5, 2, None),
        (18, "woa", "더블유오앤", 6.3, 4, None),
        (19, "perception-hapjeong", "퍼셉션 합정", 6.1, 2, None),
        (20, "pasadena", "파사도 망원", 5.9, 3, None),
        (21, "hipo", "히포 브런치하우스", 5.5, 3, None),
        (22, "tank6", "문화비축기지 TANK6", 5.1, 1, None),
        (23, "weare", "위아더", 5.1, 1, None),
        (24, "maeil", "매일 카페", 5.0, 2, None),
        (25, "itpuku", "잇푸쿠", 4.9, 1, None),
        (26, "gongdeok", "공덕 로스터리", 4.6, 1, None),
        (27, "coffeenap-roastery", "커피냅 로스터스", 4.5, 1, None),
        (28, "bakery-namu", "베이커리 나무 (Bakery Namu)", 4.5, 1, None),
        (29, "hahlt", "하흘", 4.3, 1, None),
        (30, "cafe-kkomma", "카페꼼마 합정점", 4.0, 2, None),
    ]
    rankings = [
        {"id": i, "name": n, "rank": r, "score": s, "mentions4w": m, "previousRank": p}
        for (r, i, n, s, m, p) in rows
    ]
    extra_names = {
        "imi": "이미커피", "grotto": "그로토", "duks": "듁스커피 쇼룸", "portrait": "포트레이트 커피바",
    }
    history_names = {r["id"]: r["name"] for r in rankings}
    history_names.update(extra_names)
    history = {
        "fritz": [1, 1, 1, 1],
        "chaegro": [2, 2, 2, 2],
        "hwandae": [5, 3, 3, 3],
        "takt": [None, None, 12, 4],
        "coffeenap": [31, 11, 4, 5],
        "jamjam": [13, 9, 5, 6],
        "sandstone": [None, None, 23, 7],
        "lowy": [64, 22, 13, 8],
        "stannbrew": [19, 7, 6, 9],
        "holzwege": [None, None, 26, 10],
        "copea": [6, 6, 9, 11],
        "gongmyeong": [21, 25, 14, 13],
        "manwol": [3, 4, 11, 14],
        "butter-shelter": [11, 14, 10, 15],
        "woa": [8, 16, 18, 18],
        "hipo": [16, 31, 19, 21],
        "itpuku": [24, 10, 8, 25],
        "gongdeok": [18, 8, 7, 26],
        "imi": [10, 12, 39, 36],
        "grotto": [7, 15, 52, 48],
        "duks": [57, 54, None, 50],
        "portrait": [51, 42, 37, 64],
    }
    responses = [
        {
            "modelId": ID["brief"], "status": "ok", "weight": 0.33,
            "entities": [
                ent("takt", "탁트커피로스터스", 1),
                ent("fritz", "프릳츠 도화점", 2),
                ent("sandstone", "샌드스톤 커피랩", 3),
                ent("tank6", "문화비축기지 TANK6", 4),
                ent("hwandae", "환대커피워크", 5),
                ent("holzwege", "숲길 holzwege", 6),
                ent("bakery-namu", "베이커리 나무 (Bakery Namu)", 7),
            ],
            "citations": cit("blog.naver.com", 8, "마포구 카페 소개"),
        },
        {
            "modelId": ID["gpt"], "status": "ok", "weight": 0.18,
            "entities": [
                ent("coffeenap", "커피냅로스터스 연남점", 1),
                ent("perception-hapjeong", "퍼셉션 합정", 2),
                ent("gongmyeong", "공명 망원책빵", 3),
                ent("witwins", "위트윈스 망원", 4),
            ],
            "citations": cit("coffeenaproasters.com", 1, "커피냅로스터스 매장 안내")
            + cit("perception.kr", 1, "Perception Cafe")
            + cit("alleymag.com", 1, "공명 망원책빵")
            + cit("place.hongsi.io", 1, "위트윈스 · 서울 마포구 카페"),
        },
        {
            "modelId": ID["claude"], "status": "ok", "weight": 0.13,
            "entities": [
                ent("jamjam", "잼잼", 1),
                ent("maeil", "매일 카페", 2),
                ent("dudeoji", "두더지짜이집", 3),
                ent("electricship", "일렉트릭쉽", 4),
                ent("moonsikppang", "문식빵", 5),
                ent("piano-cafe", "피아노 카페", 6),
                ent("fritz", "프릳츠 도화점", 7),
                ent("ddeurang-blanc", "뜨랑블랑", 8),
                ent("manwol", "만월다방 한강점", 9),
                ent("oldies", "올디스", 10),
            ],
            "citations": cit("kr.trip.com", 1, "마포 카페") + cit("tourgongdak.com", 1, "마포 카페 추천"),
        },
        {
            "modelId": ID["google"], "status": "ok", "weight": 0.13,
            "entities": [
                ent("fritz", "프릳츠 도화점", 1),
                ent("chaegro", "채그로", 2),
                ent("cafe-kkomma", "카페꼼마 합정점", 3),
                ent("dohwa-apartment", "도화아파트먼트 마포", 4),
            ],
            "citations": cit("blog.naver.com", 3, "마포 카페"),
        },
        {
            "modelId": ID["gemini"], "status": "ok", "weight": 0.12,
            "entities": [
                ent("fritz", "프릳츠 도화점", 1),
                ent("duks", "듁스커피 쇼룸", 2),
                ent("young-daughters", "영앤도터스", 3),
                ent("chaegro", "채그로", 4),
                ent("quench-coffee", "퀜치 커피", 5),
                ent("loose-door", "루즈도어", 6),
            ],
            "citations": cit("siksinhot.com", 1)
            + cit("kr.trip.com", 1, "마포 카페")
            + cit("eyesmag.com", 1, "마포 카페")
            + cit("esquirekorea.co.kr", 1, "마포 카페")
            + cit("metizen.co.kr", 1, "마포 카페"),
        },
        {
            "modelId": ID["tab"], "status": "ok", "weight": 0.11,
            "entities": [
                ent("lowy", "로위하우스", 1),
                ent("butter-shelter", "버터앤쉘터 연남점", 2),
                ent("konfi", "콘피 합정점", 3),
                ent("ose", "오에세 ose", 4),
                ent("sogak-coffee", "홍대카페 소각커피", 5),
                ent("cafe-de-rabbit", "카페 드 래빗", 6),
                ent("rough-rough", "러프러프 베이크샵", 7),
                ent("chagok-patisserie", "차곡파티세리 연남점", 8),
                ent("the-bakerst", "더 베이커스트 망원", 9),
                ent("woa", "더블유오앤", 10),
            ],
            "citations": cit("map.naver.com", 10, "로위하우스") + cit("place.naver.com", 10, "로위하우스"),
        },
    ]
    our_cells = {ID["brief"]: 2, ID["gpt"]: 0, ID["claude"]: 0, ID["gemini"]: 0, ID["google"]: 0, ID["tab"]: 0}
    return build_pair(
        region={"id": "seoul-mapo", "slug": "seoul-mapo", "nameKo": "마포구", "fullName": "서울 마포구", "level": "sigungu", "parentId": "seoul"},
        category={"key": "places-cafes", "nameKo": "카페 및 베이커리", "questions": 8, "regionalQuestions": 75, "brands": 361},
        question={"slug": "places-cafes--seoul-mapo", "text": "마포 카페 추천해 줘", "intent": "best", "topic": "카페·베이커리",
                  "gate": {"published": True, "entities": 102, "modelsAgreeing": 6, "weeks": 8}},
        district_total=102,
        surfaces=SURFACES,
        rankings=rankings,
        history_names=history_names,
        history=history,
        responses=responses,
        our_brand_id="copea",
        our_cells=our_cells,
        notes=["공개 질문 페이지 2026-52 실측값 기준(순위 30위까지 · 이번 주 AI별 답변 · 인용 출처 · 4주 순위표).",
               "우리 브랜드 코페아 신드롬: 11위 9.3점 · 2/24(네이버 AI 브리핑 2). 10위 숲길 holzwege 9.8점 · 2/24와 점수 0.5점 차이(언급 수는 동일).",
               "구글 AI 개요 응답의 인용 출처는 공개 페이지 추출본에 없어 빈 값으로 둔다."],
    )


def yongsan_unpublished() -> dict:
    return {
        "schemaVersion": "geo-doctor-1",
        "source": "GenRank.com",
        "language": "ko",
        "weekStart": WEEK_START,
        "weekLabel": WEEK_LABEL,
        "methodologyVersion": METHODOLOGY,
        "generatedAt": GENERATED_AT,
        "isExample": True,
        "dataOrigin": "demo-exception-state",
        "published": False,
        "region": {"id": "seoul-yongsan", "slug": "seoul-yongsan", "nameKo": "용산구", "fullName": "서울 용산구", "level": "sigungu", "parentId": "seoul"},
        "category": {"key": "services-health-dental", "nameKo": "치과", "questions": 5, "regionalQuestions": 73, "brands": 216},
        "question": {"slug": "services-health-dental--seoul-yongsan", "text": "용산 치과 추천해 줘", "gate": {"published": False, "entities": 0, "modelsAgreeing": 0, "weeks": 0}},
        "districtTotal": None,
        "surfaces": SURFACES,
        "rankings": [],
        "historyWeeks": WEEKS_4W,
        "historyNames": {},
        "history": [],
        "responses": [],
        "cells4w": {"fromWeek": WEEKS_4W[0], "toWeek": WEEKS_4W[-1], "trialsPerModel": 4, "ourBrandId": None, "ourCells": {}},
        "ourBrandId": None,
        "extraBrands": [],
        "nationalBenchmark": None,
        "domainTypes": DOMAIN_TYPES,
        "nearbyRegions": [
            {"id": "seoul-gangnam", "nameKo": "서울 강남구", "categoryKey": "services-health-dental", "categoryName": "치과"},
            {"id": "seoul-songpa", "nameKo": "서울 송파구", "categoryKey": "services-health-dental", "categoryName": "치과"},
            {"id": "seoul-mapo", "nameKo": "서울 마포구", "categoryKey": "places-cafes", "categoryName": "카페 및 베이커리"},
        ],
        "notes": ["예외 상태(지역 미게시) UI 확인용 예시 데이터입니다. 실제 측정 결과가 아닙니다."],
    }


def index_from_pairs(pairs: dict[str, dict]) -> dict:
    regions: dict[str, dict] = {}
    categories: dict[str, dict] = {}
    brands: list[dict] = []
    for pair_key, pair in pairs.items():
        reg = pair["region"]
        cat = pair["category"]
        published = pair.get("published", True)
        r = regions.setdefault(reg["id"], {
            "id": reg["id"], "slug": reg["slug"], "nameKo": reg["nameKo"], "fullName": reg["fullName"],
            "level": reg["level"], "parentId": reg["parentId"], "leaves": [],
        })
        r["leaves"].append({"key": cat["key"], "categoryName": cat["nameKo"], "published": published, "pairKey": pair_key})
        categories.setdefault(cat["key"], {
            "key": cat["key"], "nameKo": cat["nameKo"], "questions": cat["questions"],
            "regionalQuestions": cat["regionalQuestions"], "brands": cat["brands"], "published": True,
        })
        if not published:
            continue
        main_rows = [r for r in pair["rankings"] if r["id"] == pair["ourBrandId"] or r["rank"] in (1, 10)]
        main_rows.sort(key=lambda r: (0 if r["id"] == pair["ourBrandId"] else 1, r["rank"] or 999))
        for row in main_rows:
            brands.append({
                "id": row["id"], "slug": row["id"], "name": row["name"], "regionId": reg["id"],
                "categoryKey": cat["key"], "pairKey": pair_key, "rank": row["rank"],
                "score": row["score"], "mentions4w": row["mentions4w"], "isDemoBrand": False,
                "isPrimary": row["id"] == pair["ourBrandId"],
                "badge": "우리 브랜드 예시" if row["id"] == pair["ourBrandId"] else f"{row['rank']}위",
            })
        for eb in pair.get("extraBrands", []):
            brands.append({
                "id": eb["id"], "slug": eb.get("slug", eb["id"]), "name": eb["name"], "regionId": reg["id"],
                "categoryKey": cat["key"], "pairKey": pair_key, "rank": eb.get("rank"),
                "score": eb.get("score"), "mentions4w": eb.get("mentions4w"), "isDemoBrand": True,
                "isPrimary": False, "badge": eb.get("badge", "예시"),
            })
    return {
        "weekStart": WEEK_START,
        "weekLabel": WEEK_LABEL,
        "weekDate": WEEK_START,
        "methodologyVersion": METHODOLOGY,
        "source": "GenRank.com",
        "stats": {"models": 6, "regions": 75, "categories": 561, "questions": 6549, "weeklyAsks": 39294},
        "regions": list(regions.values()),
        "categories": list(categories.values()),
        "brands": brands,
        "pairs": list(pairs.keys()),
    }


def main() -> None:
    os.makedirs(os.path.join(OUT_DIR, "pairs"), exist_ok=True)
    pairs = {
        "seoul-seocho__services-health-dental": seocho_dental(),
        "seoul-gangnam__services-health-dermatology": gangnam_dermatology(),
        "seoul-mapo__places-cafes": mapo_cafes(),
        "seoul-yongsan__services-health-dental": yongsan_unpublished(),
    }
    for key, pair in pairs.items():
        with open(os.path.join(OUT_DIR, "pairs", f"{key}.json"), "w", encoding="utf-8") as f:
            json.dump(pair, f, ensure_ascii=False, indent=2)
    index = index_from_pairs(pairs)
    with open(os.path.join(OUT_DIR, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=2)

    files = ["index.json"] + [f"pairs/{k}.json" for k in pairs]
    import hashlib
    manifest = {
        "schemaVersion": "geo-doctor-1",
        "generatedAt": GENERATED_AT,
        "source": "GenRank.com",
        "language": "ko",
        "latest": {"weekStart": WEEK_START, "weekLabel": WEEK_LABEL, "methodologyVersion": METHODOLOGY},
        "dataOrigin": "public-web-2026-52",
        "pairs": list(pairs.keys()),
        "files": {},
    }
    for rel in files:
        p = os.path.join(OUT_DIR, rel)
        manifest["files"][rel] = {
            "sha256": hashlib.sha256(open(p, "rb").read()).hexdigest(),
            "bytes": os.path.getsize(p),
        }
    with open(os.path.join(OUT_DIR, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print(f"wrote {len(files) + 1} snapshot files to {OUT_DIR}")


if __name__ == "__main__":
    main()
