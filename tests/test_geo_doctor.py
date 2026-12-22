"""GEO 닥터 교차 계산 · 라이브 빌더 단위 테스트 (표준 unittest).

실행: python3 -m unittest discover -s tests -v
"""
from __future__ import annotations

import copy
import io
import json
import os
import re
import sys
import unittest
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from geo_doctor.derive import build_next_week_actions, derive_diagnosis, simulate  # noqa: E402
from geo_doctor.genrank_client import GenRankClient, GenRankError  # noqa: E402
from geo_doctor.labels import iso_week_label, model_short_name  # noqa: E402
from geo_doctor.live import build_snapshot_from_api  # noqa: E402

SNAP_DIR = os.path.join(ROOT, "data", "snapshots", "ko", "2026-52", "pairs")

# API v2 실서버는 regions[].id 자리에 UUID 를 쓰고 parent_id 도 UUID 다(B2).
UUID_SEOUL = "a0000000-0000-4000-8000-000000000001"
UUID_SEOCHO = "a0000000-0000-4000-8000-000000000002"
UUID_GANGNAM = "a0000000-0000-4000-8000-000000000003"
UUID_YONGSAN = "a0000000-0000-4000-8000-000000000004"


def load_pair(name: str) -> dict:
    with open(os.path.join(SNAP_DIR, name), encoding="utf-8") as f:
        return json.load(f)


class SeochoHandCalcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snap = load_pair("seoul-seocho__services-health-dental.json")
        cls.d = derive_diagnosis(cls.snap, "81do-dental")

    def test_rank_and_score(self):
        b = self.d["brand"]
        self.assertEqual(b["rank"], 12)
        self.assertEqual(b["score"], 10.3)
        self.assertEqual(b["rankLabel"], "#12")
        self.assertEqual(b["rankDelta1w"], -3)  # 2026-51 9위 → 2026-52 12위
        self.assertIn("전주 9위 → 12위", b["rankDeltaLabel"])

    def test_mention_rates(self):
        self.assertEqual(self.d["brand"]["mentions4w"], 4)
        self.assertEqual(self.d["brand"]["trials4w"], 24)
        self.assertEqual(self.d["brand"]["mentionRatePct"], "16.7%")
        self.assertEqual(self.d["rank10"]["mentionRatePct"], "20.8%")  # 하루플란트 5/24
        self.assertEqual(self.d["rank1"]["mentionRatePct"], "41.7%")   # 연세굿데이 10/24

    def test_gap_to_10(self):
        self.assertEqual(self.d["target"]["rank"], 10)
        self.assertEqual(self.d["target"]["name"], "하루플란트치과의원")
        self.assertEqual(self.d["gapScore"], 0.4)
        self.assertEqual(self.d["gapScoreLabel"], "0.4")
        self.assertEqual(self.d["gapMentions"], 1)  # 5 - 4

    def test_surface_presence(self):
        rows = {r["id"]: r for r in self.d["presenceRows"]}
        self.assertEqual(rows["ys-goodday"]["presenceCount"], 3)
        self.assertEqual(rows["gangnam-reong"]["presenceCount"], 3)
        self.assertEqual(rows["seoul-top"]["presenceCount"], 3)
        self.assertEqual(rows["81do-dental"]["presenceCount"], 0)
        self.assertEqual(self.d["ourPresenceCount"], 0)
        self.assertEqual(self.d["missingCount"], 6)
        self.assertEqual(self.d["insight"], "1~3위는 6곳 중 3곳에서 불렀고, 우리는 0곳 · 4주 4/24")

    def test_our_cells_per_model(self):
        c = self.d["ourCells"]
        self.assertEqual(c["naver-ai-briefing"], 1)
        self.assertEqual(c["anthropic/claude-haiku-5.5"], 1)
        self.assertEqual(c["google/gemini-3.5-flash-lite"], 1)
        self.assertEqual(c["naver-ai-tab"], 1)
        self.assertEqual(c["openai/gpt-6-luna"], 0)
        self.assertEqual(sum(c.values()), 4)

    def test_source_types_hand_calc(self):
        st = {r["type"]: r for r in self.d["sourceTypes"]}
        self.assertEqual(self.d["sourceTypesTotal"], 38)
        self.assertEqual(st["directory"]["count"], 27)
        self.assertEqual(st["directory"]["pct"], 71.1)
        self.assertEqual(st["specialty"]["count"], 5)
        self.assertEqual(st["specialty"]["pct"], 13.2)
        self.assertEqual(st["official"]["count"], 4)
        self.assertEqual(st["official"]["pct"], 10.5)
        self.assertEqual(st["portal"]["count"], 1)
        self.assertEqual(st["other"]["count"], 1)
        self.assertAlmostEqual(st["portal"]["pct"] + st["other"]["pct"], 5.2, places=1)
        self.assertEqual(sum(r["count"] for r in self.d["sourceTypes"]), 38)

    def test_risers(self):
        names = [(r["name"], r["rankOld"], r["rankNew"], r["delta"], r["riseRate"]) for r in self.d["risingCompetitors"]]
        self.assertEqual(names[:3], [
            ("젊어지는치과의원", 50, 6, 44, 88.0),
            ("하루플란트치과의원", 26, 10, 16, 61.5),
            ("고르다치과의원 강남점", 18, 7, 11, 61.1),
        ])

    def test_simulator_1answer(self):
        sim = simulate(self.snap, self.d, "naver-ai-briefing", 1)
        self.assertEqual(sim["totalOldMentions"], 4)
        self.assertEqual(sim["totalNewMentions"], 5)
        self.assertEqual(sim["newRatePct"], 20.8)
        self.assertEqual(sim["projectedScore"], 12.4)  # 10.3 + (10.7/5)×(0.33/0.33)×1
        self.assertTrue(sim["beatsTarget"])
        self.assertEqual(sim["newMissingCount"], 5)
        combos = [(c["surfaceShort"], c["channelLabel"], c["efficiencyScore"]) for c in self.d["simulator"]["combos"]]
        self.assertEqual(combos[0], ("ChatGPT", "자사 홈페이지", 18.0))
        self.assertIn(("AI 브리핑", "지역 전문 사이트", 16.5), combos)

    def test_national_dental_benchmark(self):
        nb = self.d["nationalBenchmark"]
        rows = {r["name"]: r for r in nb["rows"]}
        self.assertEqual(rows["서울대학교치과병원"]["mentions"], 27)
        self.assertAlmostEqual(27 / 120 * 100, 22.5, places=1)
        self.assertEqual(rows["잘해주는치과"]["mentions"], 4)
        self.assertAlmostEqual(4 / 120 * 100, 3.3, places=1)
        missing = [m for m, v in rows["잘해주는치과"]["byModel"].items() if v == 0]
        self.assertEqual(len(missing), 5)

    def test_out_of_rank_brand(self):
        d = derive_diagnosis(self.snap, "demo-oob-seocho")
        self.assertEqual(d["brand"]["rankState"], "out_of_rank")
        self.assertIsNone(d["brand"]["score"])
        self.assertIsNone(d["gapScore"])
        self.assertEqual(d["brand"]["mentions4w"], 0)
        self.assertEqual(d["brand"]["rankLabel"], "순위권 밖")


class B1SimulatorChannelsTests(unittest.TestCase):
    """B1: surfaceCards['channels'] 에 콤보 딕셔너리가 아니라 채널 유형 목록이 들어가야 한다."""

    @classmethod
    def setUpClass(cls):
        cls.snap = load_pair("seoul-seocho__services-health-dental.json")
        cls.d = derive_diagnosis(cls.snap, "81do-dental")

    def test_surface_cards_channels_are_channel_dicts(self):
        cards = self.d["simulator"]["surfaceCards"]
        self.assertTrue(cards)
        for card in cards:
            self.assertIn("channels", card)
            for ch in card["channels"]:
                for key in ("type", "label", "color", "count", "total", "pct", "share", "topDomains"):
                    self.assertIn(key, ch, f"{card['modelId']} channel missing {key}")
                self.assertNotIn("channelLabel", ch, "콤보 딕셔너리가 채널 자리에 들어가면 undefined/NaN 이 노출된다")
                self.assertNotIn("surfaceId", ch)
                self.assertIsInstance(ch["total"], int)
                self.assertIsInstance(ch["count"], int)
                self.assertIsInstance(ch["pct"], (int, float))
                self.assertIsInstance(ch["share"], float)

    def test_simulate_channels_are_channel_dicts(self):
        first = self.d["simulator"]["surfaceCards"][0]["modelId"]
        sim = simulate(self.snap, self.d, first, 1)
        self.assertTrue(sim["channels"])
        for ch in sim["channels"]:
            self.assertIn("label", ch)
            self.assertIn("total", ch)
            self.assertIn("pct", ch)
            self.assertNotIn("channelLabel", ch)

    def test_api_json_has_no_nan_or_undefined(self):
        text = json.dumps(self.d, ensure_ascii=False)
        self.assertNotIn("NaN", text)
        self.assertNotIn("undefined", text)


class OtherPairsTests(unittest.TestCase):
    def test_gangnam_dermatology(self):
        snap = load_pair("seoul-gangnam__services-health-dermatology.json")
        d = derive_diagnosis(snap, "bls")
        self.assertEqual(d["brand"]["rank"], 11)
        self.assertEqual(d["brand"]["score"], 7.9)
        self.assertEqual(d["brand"]["mentions4w"], 4)
        self.assertEqual(d["target"]["name"], "도곡양재차앤박피부과")
        self.assertEqual(d["gapScore"], 0.1)
        self.assertEqual(d["gapMentions"], -1)  # 우리 4/24 > 10위 3/24
        self.assertEqual(d["brand"]["mentionRatePct"], "16.7%")
        self.assertEqual(d["mentionedThisWeekCount"], 1)  # 네이버 AI탭만 등장
        self.assertEqual(d["missingCount"], 5)

    def test_mapo_cafes(self):
        snap = load_pair("seoul-mapo__places-cafes.json")
        d = derive_diagnosis(snap, "copea")
        self.assertEqual(d["brand"]["rank"], 11)
        self.assertEqual(d["brand"]["score"], 9.3)
        self.assertEqual(d["brand"]["mentionRatePct"], "8.3%")
        self.assertEqual(d["target"]["name"], "숲길 holzwege")
        self.assertEqual(d["gapScore"], 0.5)
        self.assertEqual(d["gapMentions"], 0)
        self.assertEqual(d["missingCount"], 6)
        self.assertEqual(d["risingCompetitors"][0]["name"], "로위하우스")
        self.assertEqual(d["risingCompetitors"][0]["delta"], 56)


class HelperTests(unittest.TestCase):
    def test_week_label_anchor(self):
        self.assertEqual(iso_week_label("2026-12-20"), "2026-52")
        self.assertEqual(iso_week_label("2026-12-13"), "2026-51")
        self.assertEqual(iso_week_label("2026-11-29"), "2026-49")

    def test_new_entrant_no_delta(self):
        snap = copy.deepcopy(load_pair("seoul-gangnam__services-health-dermatology.json"))
        row = next(r for r in snap["rankings"] if r["id"] == "dna")
        row["previousRank"] = None  # previous_rank=null 인 경우
        d = derive_diagnosis(snap, "dna")
        self.assertEqual(d["brand"]["rank"], 8)
        self.assertEqual(d["brand"]["rankState"], "new_entrant")
        self.assertIsNone(d["brand"]["rankDelta1w"])
        # B4: 전주 비교가 없을 때 "신규 진입"이 아니라 "전주 비교 정보 없음"
        self.assertEqual(d["brand"]["rankDeltaLabel"], "전주 비교 정보 없음")
        self.assertNotIn("신규 진입", d["brand"]["rankDeltaLabel"])
        self.assertTrue(any(w["code"] == "new_entrant" and "전주 비교 정보 없음" in w["text"] for w in d["warnings"]))
        # 급상승 경쟁사 계산에서도 2026-49 데이터가 없는 브랜드는 상승률을 만들지 않는다(다른 브랜드 진단에서 확인)
        d2 = derive_diagnosis(snap, "bls")
        mover = next(m for m in d2["allMoves"] if m["entityId"] == "dna")
        self.assertEqual(mover["state"], "new")
        self.assertIsNone(mover["riseRate"])

    def test_model_short_labels_for_real_model_ids(self):
        # B5: 실제 API v2 model_id 라벨 매핑
        self.assertEqual(model_short_name("serpapi/naver-ai-overview"), "AI 브리핑")
        self.assertEqual(model_short_name("serpapi/google-ai-overview"), "AI 개요")
        self.assertEqual(model_short_name("serpapi/naver-ai-mode"), "AI 탭")
        self.assertEqual(model_short_name("unknown/model", "Naver AI Briefing"), "AI 브리핑")
        self.assertEqual(model_short_name("unknown/model", "Google AI Overview"), "AI 개요")
        self.assertEqual(model_short_name("unknown/model", "Naver AI Mode"), "AI 탭")


class FakeLiveClient:
    """라이브 빌더 검증용 가짜 클라이언트 — 공개 2026-52 스냅샷을 API 응답 모양으로 되돌린다.

    regions 는 API v2 와 같이 UUID id + UUID parent_id 를 사용한다(B2).
    """

    def __init__(self, snap: dict):
        self.snap = snap
        self.calls = []

    def get(self, path: str, params: dict | None = None) -> dict:
        params = params or {}
        self.calls.append((path, dict(params)))
        s = self.snap
        if path == "/models":
            return {"models": [{"model_id": x["modelId"], "name": x["name"], "provider": x.get("provider"),
                                "weight": x["weight"]} for x in sorted(s["surfaces"], key=lambda x: x["displayOrder"])]}
        if path == "/methodology":
            return {"current": {"version": s["methodologyVersion"]}}
        if path == "/regions":
            r = s["region"]
            return {"regions": [
                {"id": UUID_SEOUL, "slug": "seoul", "level": "sido", "parent_id": None, "name_ko": "서울특별시", "leaves": []},
                {"id": UUID_SEOCHO, "slug": r["slug"], "level": r["level"], "parent_id": UUID_SEOUL,
                 "name_ko": r["nameKo"], "leaves": [{"key": s["category"]["key"], "published": True, "weeks_measured": 8}]},
            ]}
        if path.startswith("/categories/") and path.endswith("/questions"):
            c = s["category"]
            return {"questions": [{"id": "q-1", "slug": s["question"]["slug"], "text": s["question"]["text"], "region_id": UUID_SEOCHO,
                                   "status": "active", "gate": s["question"]["gate"]}], "total": 1}
        if path == f"/categories/{s['category']['key']}":
            c = s["category"]
            return {"category": {"key": c["key"], "name_ko": c["nameKo"], "questions": c["questions"],
                                 "regional_questions": c["regionalQuestions"], "brands": c["brands"]}}
        if path == f"/questions/{s['question']['slug']}/results":
            models = [{"model_id": x["modelId"], "name": x["name"], "weight": x["weight"]} for x in sorted(s["surfaces"], key=lambda x: x["displayOrder"])]
            responses = []
            for r in s["responses"]:
                responses.append({"model_id": r["modelId"], "status": r["status"],
                                  "entities": [{"id": e["id"], "slug": e["id"], "name": e["name"], "rank": e["rank"]} for e in r["entities"]],
                                  "citations": [{"url": c["url"], "domain": c["domain"], "title": c.get("title"), "type": None} for c in r["citations"]]})
            cells = []
            for mid, mentions in s["cells4w"]["ourCells"].items():
                cells.append({"model_id": mid, "entity_id": "81do-dental", "trials": 4, "mentions": mentions})
            for eid, mid, mentions in [("haru-implant", "naver-ai-tab", 2), ("haru-implant", "naver-ai-briefing", 2), ("haru-implant", "anthropic/claude-haiku-5.5", 1),
                                       ("ys-goodday", "naver-ai-briefing", 4), ("ys-goodday", "google/ai-overview", 2), ("ys-goodday", "anthropic/claude-haiku-5.5", 2), ("ys-goodday", "google/gemini-3.5-flash-lite", 2)]:
                cells.append({"model_id": mid, "entity_id": eid, "trials": 4, "mentions": mentions})
            return {"week_start": s["weekStart"], "methodology_version": s["methodologyVersion"], "models": models,
                    "responses": responses, "cells_4w": {"from_week": s["cells4w"]["fromWeek"], "to_week": s["cells4w"]["toWeek"], "cells": cells}}
        if path == f"/questions/{s['question']['slug']}/history":
            weeks = [{"week_start": w, "methodology_version": s["methodologyVersion"]} for w in s["historyWeeks"]]
            names = {r["id"]: r["name"] for r in s["rankings"]}
            entity_id = params.get("entity")
            if entity_id:
                return {"weeks": weeks, "entities": [{"id": entity_id, "slug": entity_id, "name": names.get(entity_id, entity_id)}],
                        "points": [{"week_start": blk["weekStart"], "entity_id": entity_id, "model_id": None, "mentioned": True,
                                    "rank": blk["ranks"].get(entity_id)} for blk in s["history"] if blk["ranks"].get(entity_id) is not None]}
            entities = [{"id": r["id"], "slug": r["id"], "name": r["name"]} for r in s["rankings"] if r["rank"] <= 10]
            points = []
            for blk in s["history"]:
                for eid, rk in blk["ranks"].items():
                    if rk is not None and eid in [e["id"] for e in entities]:
                        points.append({"week_start": blk["weekStart"], "entity_id": eid, "model_id": None, "mentioned": True, "rank": rk})
            return {"weeks": weeks, "entities": entities, "points": points}
        if path == "/entities/search":
            q = params.get("q", "")
            if "81도" in q:
                return {"entities": [{"id": "81do-dental", "slug": "81do-dental", "name": "81도치과교정과치과의원", "region_id": UUID_SEOCHO, "categories": []}]}
            return {"entities": []}
        if path.startswith("/entities/") and path.endswith("/overview"):
            eid = path.split("/")[2]
            row = next(r for r in s["rankings"] if r["id"] == eid)
            models = [{"model_id": mid, "trials": 4, "mentions": m} for mid, m in s["cells4w"]["ourCells"].items()] if eid == "81do-dental" else \
                     ([{"model_id": "naver-ai-tab", "trials": 4, "mentions": 2}, {"model_id": "naver-ai-briefing", "trials": 4, "mentions": 2}, {"model_id": "anthropic/claude-haiku-5.5", "trials": 4, "mentions": 1}] if eid == "haru-implant" else
                      [{"model_id": "naver-ai-briefing", "trials": 4, "mentions": 4}, {"model_id": "google/ai-overview", "trials": 4, "mentions": 2}, {"model_id": "anthropic/claude-haiku-5.5", "trials": 4, "mentions": 2}, {"model_id": "google/gemini-3.5-flash-lite", "trials": 4, "mentions": 2}])
            return {"entity": {"id": eid, "slug": eid, "name": row["name"]},
                    "regions": [{"region_id": UUID_SEOCHO, "region_slug": "seoul-seocho", "category_key": "services-health-dental",
                                 "question_id": "q-1", "rank": row["rank"], "score": row["score"], "week_start": s["weekStart"]}],
                    "questions": [{"slug": s["question"]["slug"], "models": models}], "partial": []}
        if path == f"/categories/{s['category']['key']}/citations":
            types = {"map.naver.com": "directory", "place.naver.com": "directory", "my-doctor.io": "directory", "modoodoc.com": "directory",
                     "blog.naver.com": "portal", "dentstat.com": "other", "seocholdent.com": "other", "mediwelfare.net": "other"}
            return {"domains": [{"domain": d, "type": t} for d, t in types.items()]}
        if path == f"/categories/{s['category']['key']}/matrix":
            return {"surfaces": [{"model_id": x["modelId"], "name": x["name"], "weight": x["weight"]} for x in s["surfaces"]],
                    "rows": [{"id": "n-well", "name": "잘해주는치과", "rank": 10,
                              "cells": [{"model_id": x["modelId"], "trials": 20, "mentions": 4 if x["modelId"] == "naver-ai-briefing" else 0} for x in s["surfaces"]],
                              "total": {"trials": 120, "mentions": 4}}]}
        raise AssertionError(f"unexpected API call: {path} {params}")


class LiveBuilderTests(unittest.TestCase):
    def test_build_from_api_matches_demo_numbers(self):
        demo = load_pair("seoul-seocho__services-health-dental.json")
        client = FakeLiveClient(demo)
        snap = build_snapshot_from_api(client, "seoul-seocho", "services-health-dental",
                                       brand_name="81도치과교정과치과의원", our_brand_id_hint="81do-dental")
        self.assertEqual(snap["dataOrigin"], "live-api")
        self.assertFalse(snap["isExample"])
        self.assertEqual(snap["ourBrandId"], "81do-dental")
        self.assertEqual(snap["weekLabel"], "2026-52")
        d = derive_diagnosis(snap, "81do-dental")
        self.assertEqual(d["brand"]["rank"], 12)
        self.assertEqual(d["brand"]["score"], 10.3)
        self.assertEqual(d["brand"]["mentions4w"], 4)
        self.assertEqual(d["brand"]["mentionRatePct"], "16.7%")
        self.assertEqual(d["rank10"]["name"], "하루플란트치과의원")
        self.assertEqual(d["rank10"]["score"], 10.7)
        self.assertEqual(d["rank10"]["mentionRatePct"], "20.8%")
        self.assertEqual(d["gapScore"], 0.4)
        self.assertEqual(d["gapMentions"], 1)
        self.assertEqual(d["ourPresenceCount"], 0)
        # cit type null 이므로 /categories/{key}/citations 의 domainTypes 로 채워진다(dentstat→other)
        total = sum(r["count"] for r in d["sourceTypes"])
        self.assertEqual(total, 38)
        self.assertIsNotNone(d["nationalBenchmark"])
        self.assertEqual(d["nationalBenchmark"]["rows"][0]["name"], "잘해주는치과")
        # B2: 모든 region_id 쿼리는 slug 가 아니라 UUID
        rid_calls = [(p, pr) for p, pr in client.calls if "region_id" in pr]
        self.assertTrue(rid_calls)
        for p, pr in rid_calls:
            self.assertEqual(pr["region_id"], UUID_SEOCHO, f"{p} called with {pr['region_id']}")
        self.assertNotIn("seoul-seocho", [pr["region_id"] for _, pr in rid_calls])
        # 지역 표시용 id 는 slug 유지(화면 링크용)
        self.assertEqual(snap["region"]["id"], "seoul-seocho")
        self.assertEqual(snap["region"]["apiId"], UUID_SEOCHO)
        self.assertEqual(snap["region"]["fullName"], "서울 서초구")

    def test_unpublished_pair_from_api(self):
        demo = load_pair("seoul-seocho__services-health-dental.json")
        client = FakeLiveClient(demo)

        class UnpubClient(FakeLiveClient):
            def get(self, path, params=None):
                if path.endswith("/questions"):
                    self.calls.append((path, dict(params or {})))
                    return {"questions": [{"id": "q", "slug": "services-health-dental--seoul-yongsan", "text": "용산 치과", "region_id": UUID_YONGSAN,
                                           "status": "active", "gate": {"published": False, "entities": 0, "models_agreeing": 0, "weeks": 0}}], "total": 1}
                if path == "/regions":
                    self.calls.append((path, dict(params or {})))
                    return {"regions": [
                        {"id": UUID_SEOUL, "slug": "seoul", "level": "sido", "parent_id": None, "name_ko": "서울특별시", "leaves": []},
                        {"id": UUID_YONGSAN, "slug": "seoul-yongsan", "level": "sigungu", "parent_id": UUID_SEOUL, "name_ko": "용산구",
                         "leaves": [{"key": "services-health-dental", "published": False, "weeks_measured": 0}]},
                        {"id": UUID_GANGNAM, "slug": "seoul-gangnam", "level": "sigungu", "parent_id": UUID_SEOUL, "name_ko": "강남구",
                         "leaves": [{"key": "services-health-dental", "published": True, "weeks_measured": 8}]},
                    ]}
                return super().get(path, params)

        c = UnpubClient(demo)
        snap = build_snapshot_from_api(c, "seoul-yongsan", "services-health-dental", brand_name="테스트")
        self.assertFalse(snap.get("published", True))
        self.assertEqual(snap["dataOrigin"], "live-api")
        self.assertEqual(snap["nearbyRegions"][0]["id"], "seoul-gangnam")
        self.assertEqual(snap["nearbyRegions"][0]["apiId"], UUID_GANGNAM)
        self.assertEqual(snap["nearbyRegions"][0]["nameKo"], "서울 강남구")
        self.assertEqual(snap["region"]["fullName"], "서울 용산구")
        q_calls = [pr for p, pr in c.calls if p.endswith("/questions")]
        self.assertEqual(q_calls[0]["region_id"], UUID_YONGSAN)


# ---------------------------------------------------------------- 실API v2 스키마(B2·B3·B4·B5·B6)

REAL_MODELS = [
    ("serpapi/naver-ai-overview", "네이버 AI 브리핑", "Naver", 0.33),
    ("openai/gpt-6-luna", "GPT-6 Luna", "OpenAI", 0.18),
    ("anthropic/claude-haiku-5.5", "Claude Haiku 5.5", "Anthropic", 0.13),
    ("serpapi/google-ai-overview", "Google AI Overviews", "Google", 0.13),
    ("google/gemini-3.5-flash-lite", "Gemini 3.5 Flash-Lite", "Google", 0.12),
    ("serpapi/naver-ai-mode", "네이버 AI 모드", "Naver", 0.11),
]
REAL_PANEL_IDS = [m[0] for m in REAL_MODELS]

# history.entities 순서(1~10위). score 는 overview 생값(소수 3자리)을 일부러 넣는다.
REAL_TOP10 = [
    ("ent-1", "연세굿데이치과 양재점", 39.543, 10),
    ("ent-2", "강남레옹치과의원", 31.06, 9),
    ("ent-3", "서울탑치과병원", 21.28, 9),
    ("ent-4", "반포이치과의원", 19.81, 5),
    ("ent-5", "강남모아치과의원", 18.52, 5),
    ("ent-6", "젊어지는치과의원", 14.51, 3),
    ("ent-7", "고르다치과의원 강남점", 13.33, 5),
    ("ent-8", "새이치과교정과치과의원", 13.11, 6),
    ("ent-9", "가야치과병원", 12.62, 4),
    ("ent-10", "하루플란트치과의원", 10.717, 5),
]
REAL_WEEKS = ["2026-11-22", "2026-11-29", "2026-12-06", "2026-12-13", "2026-12-20"]


class RealSchemaLiveClient:
    """실제 API v2 응답 모양(UUID region_id, serpapi/* model_id, per-model history,
    패널 외 모델이 섞인 cells_4w, overview 점수 생값)을 흉내 내는 가짜 클라이언트."""

    def __init__(self):
        self.calls = []

    def count(self, path: str) -> int:
        return sum(1 for p, _ in self.calls if p == path)

    def get(self, path: str, params: dict | None = None) -> dict:
        params = params or {}
        self.calls.append((path, dict(params)))
        slug = "services-health-dental--seoul-seocho"
        if path == "/models":
            return {"models": [{"model_id": m[0], "name": m[1], "provider": m[2], "weight": m[3]} for m in REAL_MODELS]}
        if path == "/methodology":
            return {"current": {"version": "v7.2"}}
        if path == "/regions":
            return {"regions": [
                {"id": UUID_SEOUL, "slug": "seoul", "level": "sido", "parent_id": None, "name_ko": "서울특별시", "leaves": []},
                {"id": UUID_SEOCHO, "slug": "seoul-seocho", "level": "sigungu", "parent_id": UUID_SEOUL, "name_ko": "서초구",
                 "leaves": [{"key": "services-health-dental", "published": True, "weeks_measured": 8},
                            {"key": "services-health-dermatology", "published": True, "weeks_measured": 8}]},
                {"id": UUID_GANGNAM, "slug": "seoul-gangnam", "level": "sigungu", "parent_id": UUID_SEOUL, "name_ko": "강남구",
                 "leaves": [{"key": "services-health-dental", "published": True, "weeks_measured": 8}]},
            ]}
        if path == "/categories/services-health-dental":
            return {"category": {"key": "services-health-dental", "name_ko": "치과", "questions": 40, "regional_questions": 120, "brands": 89}}
        if path == "/categories/services-health-dental/questions":
            return {"questions": [{"id": "q-1", "slug": slug, "text": "서초구 치과 추천해 줘", "region_id": UUID_SEOCHO,
                                   "status": "active", "gate": {"published": True, "entities": 89, "weeks": 8}}], "total": 1}
        if path == f"/questions/{slug}/results":
            responses = []
            for mid in REAL_PANEL_IDS:
                ents = [{"id": e[0], "slug": e[0], "name": e[1], "rank": i + 1} for i, e in enumerate(REAL_TOP10[:3])]
                if mid == "serpapi/naver-ai-mode":
                    ents.append({"id": "ent-81do", "slug": "ent-81do", "name": "81도치과교정과치과의원", "rank": 4})
                cits = ([{"url": "https://map.naver.com/x", "domain": "map.naver.com", "title": "네이버 지도", "type": None},
                         {"url": "https://map.naver.com/y", "domain": "map.naver.com", "title": "네이버 지도", "type": None},
                         {"url": "https://dentstat.com/z", "domain": "dentstat.com", "title": "덴트스탯", "type": None}]
                        if mid == "serpapi/naver-ai-overview" else [])
                responses.append({"model_id": mid, "status": "ok", "entities": ents, "citations": cits})
            cells = []
            # 우리 브랜드: 패널 4개 모델에서 1씩(합 4)
            for mid, n in [("serpapi/naver-ai-overview", 1), ("anthropic/claude-haiku-5.5", 1),
                           ("google/gemini-3.5-flash-lite", 1), ("serpapi/naver-ai-mode", 1)]:
                cells.append({"model_id": mid, "entity_id": "ent-81do", "trials": 4, "mentions": n})
            # 패널 외 모델(예전 model_id): 반드시 제외되어야 한다
            cells.append({"model_id": "google/ai-mode", "entity_id": "ent-81do", "trials": 4, "mentions": 4})
            cells.append({"model_id": "serpapi/naver-ai-overview-old", "entity_id": "ent-81do", "trials": 4, "mentions": 2})
            # 10위 하루플란트: 패널 3개 모델 합 5, 패널 외 3 → 제외되어야 5
            cells.append({"model_id": "serpapi/naver-ai-overview", "entity_id": "ent-10", "trials": 4, "mentions": 2})
            cells.append({"model_id": "serpapi/naver-ai-mode", "entity_id": "ent-10", "trials": 4, "mentions": 2})
            cells.append({"model_id": "anthropic/claude-haiku-5.5", "entity_id": "ent-10", "trials": 4, "mentions": 1})
            cells.append({"model_id": "google/ai-mode", "entity_id": "ent-10", "trials": 4, "mentions": 3})
            return {"week_start": REAL_WEEKS[-1], "methodology_version": "v7.2",
                    "models": [{"model_id": m[0], "name": m[1], "weight": m[3]} for m in REAL_MODELS],
                    "responses": responses,
                    "cells_4w": {"from_week": REAL_WEEKS[-4], "to_week": REAL_WEEKS[-1], "cells": cells}}
        if path == f"/questions/{slug}/history":
            weeks = [{"week_start": w, "methodology_version": "v7.2"} for w in REAL_WEEKS]
            names = {e[0]: e[1] for e in REAL_TOP10}
            names["ent-81do"] = "81도치과교정과치과의원"
            entity_id = params.get("entity")
            if entity_id:
                # per-model 포인트만 존재 (교차 모델 rank point 없음)
                pts = [{"week_start": w, "entity_id": entity_id, "model_id": "serpapi/naver-ai-mode",
                        "mentioned": True, "rank": 4} for w in REAL_WEEKS]
                return {"weeks": weeks, "entities": [{"id": entity_id, "slug": entity_id, "name": names.get(entity_id, entity_id)}],
                        "points": pts}
            # 실API v2: model_id 가 항상 non-null (교차 모델 순위 포인트 없음)
            pts = []
            for w in REAL_WEEKS:
                for i, e in enumerate(REAL_TOP10):
                    pts.append({"week_start": w, "entity_id": e[0], "model_id": "serpapi/naver-ai-overview",
                                "mentioned": True, "rank": i + 1})
            entities = [{"id": e[0], "slug": e[0], "name": e[1]} for e in REAL_TOP10]
            return {"weeks": weeks, "entities": entities, "points": pts}
        if path == "/entities/search":
            q = params.get("q", "")
            if "81도" in q:
                return {"entities": [{"id": "ent-81do", "slug": "ent-81do", "name": "81도치과교정과치과의원",
                                      "region_id": UUID_SEOCHO, "categories": []}]}
            return {"entities": []}
        if path.startswith("/entities/") and path.endswith("/overview"):
            eid = path.split("/")[2]
            overview = {e[0]: {"rank": i + 1, "score": e[2], "name": e[1], "mentions": e[3]} for i, e in enumerate(REAL_TOP10)}
            overview["ent-81do"] = {"rank": 12, "score": 10.317, "name": "81도치과교정과치과의원", "mentions": 4}
            info = overview.get(eid)
            if not info:
                return {"entity": {"id": eid, "slug": eid, "name": eid}, "regions": [], "questions": [], "partial": []}
            models = [{"model_id": mid, "trials": 4, "mentions": (1 if mid in ("serpapi/naver-ai-overview", "anthropic/claude-haiku-5.5", "google/gemini-3.5-flash-lite", "serpapi/naver-ai-mode") else 0)}
                      for mid in REAL_PANEL_IDS] if eid == "ent-81do" else \
                     [{"model_id": mid, "trials": 4, "mentions": 0} for mid in REAL_PANEL_IDS]
            return {"entity": {"id": eid, "slug": eid, "name": info["name"]},
                    "regions": [{"region_id": UUID_SEOCHO, "region_slug": "seoul-seocho", "category_key": "services-health-dental",
                                 "question_id": "q-1", "rank": info["rank"], "score": info["score"], "week_start": REAL_WEEKS[-1]}],
                    "questions": [{"slug": slug, "models": models}], "partial": []}
        if path == "/categories/services-health-dental/citations":
            return {"domains": [{"domain": "map.naver.com", "type": "directory"}, {"domain": "dentstat.com", "type": "specialty"}]}
        if path == "/categories/services-health-dental/matrix":
            return {"surfaces": [{"model_id": m[0], "name": m[1], "weight": m[3]} for m in REAL_MODELS],
                    "rows": [{"id": "ent-1", "name": "연세굿데이치과 양재점", "rank": 1,
                              "cells": [{"model_id": m[0], "trials": 20, "mentions": 4 if m[0] == "serpapi/naver-ai-overview" else 0} for m in REAL_MODELS],
                              "total": {"trials": 120, "mentions": 4}}]}
        raise AssertionError(f"unexpected API call: {path} {params}")


class RealSchemaLiveBuilderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = RealSchemaLiveClient()
        cls.snap = build_snapshot_from_api(cls.client, "seoul-seocho", "services-health-dental",
                                           brand_name="81도치과교정과치과의원", our_brand_id_hint="81do-dental")
        cls.d = derive_diagnosis(cls.snap, cls.snap["ourBrandId"])

    def test_b2_all_region_id_params_use_uuid(self):
        rid_calls = [(p, pr) for p, pr in self.client.calls if "region_id" in pr]
        self.assertGreaterEqual(len(rid_calls), 10)
        for p, pr in rid_calls:
            self.assertEqual(pr["region_id"], UUID_SEOCHO, f"{p} region_id={pr['region_id']}")
        # overview 의 regions[] 도 UUID 로 조회된다
        self.assertEqual(self.d["brand"]["rank"], 12)

    def test_b4_history_entities_order_is_latest_rank(self):
        ranks = [(r["rank"], r["id"]) for r in self.snap["rankings"] if r["rank"] <= 10]
        self.assertEqual(ranks, [(i + 1, e[0]) for i, e in enumerate(REAL_TOP10)])
        self.assertEqual(self.snap["rankings"][0]["name"], "연세굿데이치과 양재점")
        # 전주 비교 없음 → previousRank None, "전주 비교 정보 없음"
        self.assertIsNone(self.snap["rankings"][0]["previousRank"])
        self.assertIsNone(self.d["brand"]["previousRank"])
        self.assertEqual(self.d["brand"]["rankState"], "new_entrant")
        self.assertEqual(self.d["brand"]["rankDeltaLabel"], "전주 비교 정보 없음")
        self.assertNotIn("신규 진입", self.d["brand"]["rankDeltaLabel"])
        self.assertTrue(any("전주 비교 정보 없음" in w["text"] for w in self.d["warnings"]))

    def test_b3_b6_top3_and_rank10_scores_from_overview_rounded(self):
        rows = {r["id"]: r for r in self.d["presenceRows"]}
        # 상위 3위 score 가 None 이 아니다(overview 조회)
        self.assertEqual(rows["ent-1"]["score"], 39.5)
        self.assertEqual(rows["ent-2"]["score"], 31.1)
        self.assertEqual(rows["ent-3"]["score"], 21.3)
        self.assertEqual(rows["ent-81do"]["score"], 10.3)
        for r in self.d["presenceRows"]:
            self.assertIsNotNone(r["score"])
        # 우리/10위 overview 생값 반올림
        self.assertEqual(self.d["brand"]["score"], 10.3)
        self.assertEqual(self.d["target"]["score"], 10.7)
        self.assertEqual(self.d["rank1"]["score"], 39.5)
        self.assertEqual(self.d["gapScore"], 0.4)
        self.assertEqual(self.d["brand"]["scoreLabel"], "10.3")
        text = json.dumps(self.d, ensure_ascii=False)
        for raw in ("10.317", "10.717", "39.543", "31.06", "21.28"):
            self.assertNotIn(raw, text)

    def test_b4_cells_4w_only_panel_models(self):
        self.assertEqual(self.d["ourCells"], {
            "serpapi/naver-ai-overview": 1, "openai/gpt-6-luna": 0, "anthropic/claude-haiku-5.5": 1,
            "serpapi/google-ai-overview": 0, "google/gemini-3.5-flash-lite": 1, "serpapi/naver-ai-mode": 1,
        })
        self.assertEqual(sum(self.d["ourCells"].values()), 4)
        # 패널 외 모델(google/ai-mode 등)은 집계에서 제외 → 10위 언급 5 (8 이 아님)
        r10 = next(r for r in self.snap["rankings"] if r["id"] == "ent-10")
        self.assertEqual(r10["mentions4w"], 5)
        self.assertEqual(self.d["gapMentions"], 1)

    def test_b5_real_model_id_labels(self):
        shorts = {s["modelId"]: s["shortName"] for s in self.d["surfaces"]}
        self.assertEqual(shorts["serpapi/naver-ai-overview"], "AI 브리핑")
        self.assertEqual(shorts["serpapi/google-ai-overview"], "AI 개요")
        self.assertEqual(shorts["serpapi/naver-ai-mode"], "AI 탭")
        # 화면 어디에도 원시 model_id 가 라벨로 새지 않는다
        html_labels = [s["shortName"] for s in self.d["surfaces"]]
        self.assertFalse(any(x.startswith("serpapi/") for x in html_labels))

    def test_b1_channels_in_live_schema(self):
        for card in self.d["simulator"]["surfaceCards"]:
            for ch in card["channels"]:
                self.assertNotIn("channelLabel", ch)
                self.assertIsInstance(ch["total"], int)
                self.assertIsInstance(ch["pct"], (int, float))


# ---------------------------------------------------------------- B5 잔여: 영문 모델명 비노출

# 실서버가 영문 전체 이름을 내려줄 때의 모델명(재검수 지적 예시 그대로)
ENGLISH_MODEL_NAMES = {
    "serpapi/naver-ai-overview": "Naver AI Briefing",
    "openai/gpt-6-luna": "GPT-6 Luna",
    "anthropic/claude-haiku-5.5": "Claude Haiku 5.5",
    "serpapi/google-ai-overview": "Google AI Overview",
    "google/gemini-3.5-flash-lite": "Gemini 3.5 Flash-Lite",
    "serpapi/naver-ai-mode": "Naver AI Mode",
}
ENGLISH_FULL_NAMES = tuple(ENGLISH_MODEL_NAMES.values())
KOREAN_SHORT_NAMES = {
    "serpapi/naver-ai-overview": "AI 브리핑",
    "serpapi/google-ai-overview": "AI 개요",
    "serpapi/naver-ai-mode": "AI 탭",
    "openai/gpt-6-luna": "ChatGPT",
    "anthropic/claude-haiku-5.5": "Claude",
    "google/gemini-3.5-flash-lite": "Gemini",
}


def visible_text(html: str) -> str:
    """<script>·<style>·태그를 제거한 사용자 노출 텍스트만 돌려준다."""
    html = re.sub(r"<script\b.*?</script>", " ", html, flags=re.S | re.I)
    html = re.sub(r"<style\b.*?</style>", " ", html, flags=re.S | re.I)
    html = re.sub(r"<[^>]+>", " ", html)
    return re.sub(r"\s+", " ", html)


class EnglishNameLiveClient(RealSchemaLiveClient):
    """실API가 영문 모델명(Naver AI Briefing, Google AI Overview 등)을 반환하는 경우를 흉내 낸다(B5 잔여)."""

    def get(self, path, params=None):
        data = super().get(path, params)
        if isinstance(data, dict) and isinstance(data.get("models"), list):
            for m in data["models"]:
                if m.get("model_id") in ENGLISH_MODEL_NAMES:
                    m["name"] = ENGLISH_MODEL_NAMES[m["model_id"]]
        if isinstance(data, dict) and isinstance(data.get("surfaces"), list):
            for s in data["surfaces"]:
                if s.get("model_id") in ENGLISH_MODEL_NAMES:
                    s["name"] = ENGLISH_MODEL_NAMES[s["model_id"]]
        return data


class B5ResidualEnglishNameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = EnglishNameLiveClient()
        cls.snap = build_snapshot_from_api(cls.client, "seoul-seocho", "services-health-dental",
                                           brand_name="81도치과교정과치과의원", our_brand_id_hint="81do-dental")
        cls.d = derive_diagnosis(cls.snap, cls.snap["ourBrandId"])

    def test_short_names_korean_and_full_names_preserved(self):
        # 원본 영문 전체 이름은 데이터(name)로 남지만 shortName 은 한국어 짧은 이름으로 채워진다
        names = {s["modelId"]: s["name"] for s in self.d["surfaces"]}
        shorts = {s["modelId"]: s["shortName"] for s in self.d["surfaces"]}
        self.assertEqual(names["serpapi/naver-ai-overview"], "Naver AI Briefing")
        self.assertEqual(names["serpapi/google-ai-overview"], "Google AI Overview")
        for mid, expect in KOREAN_SHORT_NAMES.items():
            self.assertEqual(shorts[mid], expect, mid)

    def test_surface_short_filled_when_missing_from_snapshot(self):
        # shortName 키가 없는 스냅샷이어도 기존 짧은 이름 매핑으로 한국어 짧은 이름을 채운다
        snap = copy.deepcopy(self.snap)
        for s in snap["surfaces"]:
            s.pop("shortName", None)
        d = derive_diagnosis(snap, snap["ourBrandId"])
        shorts = {s["modelId"]: s["shortName"] for s in d["surfaces"]}
        for mid, expect in KOREAN_SHORT_NAMES.items():
            self.assertEqual(shorts[mid], expect, mid)
        for card in d["simulator"]["surfaceCards"]:
            self.assertEqual(card["shortName"], KOREAN_SHORT_NAMES[card["modelId"]])
            self.assertNotIn(card["shortName"], ENGLISH_FULL_NAMES)
        for c in d["simulator"]["combosAll"]:
            self.assertEqual(c["surfaceShort"], KOREAN_SHORT_NAMES[c["surfaceId"]])
            self.assertNotIn(c["surfaceShort"], ENGLISH_FULL_NAMES)
        for a in d["actions"]:
            for en in ENGLISH_FULL_NAMES:
                self.assertNotIn(en, a["title"], a["title"])

    def test_next_week_actions_use_korean_short_names(self):
        titles = [a["title"] for a in self.d["actions"]]
        self.assertTrue(any(t.startswith("AI 브리핑 공략 — ") for t in titles), titles)
        self.assertFalse(any(t.startswith("Naver AI Briefing") for t in titles), titles)
        blob = " ".join(titles + [a["detail"] for a in self.d["actions"]] + [a["basis"] for a in self.d["actions"]])
        for en in ENGLISH_FULL_NAMES:
            self.assertNotIn(en, blob)
        # 모든 콤보 surfaceShort 는 한국어 짧은 이름
        for c in self.d["simulator"]["combosAll"]:
            self.assertEqual(c["surfaceShort"], KOREAN_SHORT_NAMES[c["surfaceId"]])

    def test_actions_fallback_when_combos_lack_surface_short(self):
        # 구버전 캐시 등으로 combos 에 surfaceShort 키가 빠져도 model_id 매핑으로 한국어 짧은 이름을 쓴다
        d2 = copy.deepcopy(self.d)
        for c in d2["simulator"]["combosAll"]:
            c.pop("surfaceShort", None)
        actions = build_next_week_actions(d2)
        titles = [a["title"] for a in actions]
        self.assertTrue(any(t.startswith("AI 브리핑 공략 — ") for t in titles), titles)
        joined = " ".join(titles)
        for en in ENGLISH_FULL_NAMES:
            self.assertNotIn(en, joined)

    def test_simulate_returns_korean_short_name(self):
        sim = simulate(self.snap, self.d, "serpapi/naver-ai-overview", 1)
        self.assertEqual(sim["surfaceShort"], "AI 브리핑")
        self.assertEqual(sim["surfaceShort"], KOREAN_SHORT_NAMES["serpapi/naver-ai-overview"])


class B5ResidualEnglishRenderTests(unittest.TestCase):
    """실서버 모드(영문 모델명)에서 처방전·진단 화면의 사용자 노출 텍스트에 영문 모델명 0건."""

    @classmethod
    def setUpClass(cls):
        import app as app_module
        cls.app_module = app_module

    def setUp(self):
        self._old_key = os.environ.get("GENRANK_API_KEY")
        os.environ["GENRANK_API_KEY"] = "grk_test_only_not_real"
        self.app_module._live_cache.clear()
        self._orig_live_client = self.app_module._live_client
        self.app_module._live_client = lambda: EnglishNameLiveClient()
        self.client = self.app_module.app.test_client()

    def tearDown(self):
        self.app_module._live_client = self._orig_live_client
        self.app_module._live_cache.clear()
        if self._old_key is None:
            os.environ.pop("GENRANK_API_KEY", None)
        else:
            os.environ["GENRANK_API_KEY"] = self._old_key

    def test_live_screens_have_no_english_model_names(self):
        for path in ("/diagnose/seoul-seocho/services-health-dental/81do-dental",
                     "/prescription/seoul-seocho/services-health-dental/81do-dental",
                     "/share/seoul-seocho/services-health-dental/81do-dental"):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 200, path)
            html = r.get_data(as_text=True)
            visible = visible_text(html)
            for en in ENGLISH_FULL_NAMES:
                self.assertNotIn(en, visible, f"{path} 노출: {en}")
            if path != "/share/seoul-seocho/services-health-dental/81do-dental":  # 공유 페이지는 카드 이미지뿐
                for ko in ("AI 브리핑", "AI 개요", "AI 탭"):
                    self.assertIn(ko, visible, f"{path}: {ko}")

        r = self.client.get("/prescription/seoul-seocho/services-health-dental/81do-dental")
        html = r.get_data(as_text=True)
        visible = visible_text(html)
        # '누락된 AI 패널' 배지: 한국어 짧은 이름(미언급 ✕ / 등장 ✓)
        self.assertRegex(visible, r"AI 브리핑 [✕✓]")
        self.assertRegex(visible, r"AI 개요 [✕✓]")
        self.assertRegex(visible, r"AI 탭 [✕✓]")
        # 다음 주 처방 체크리스트: 'AI 브리핑 공략 — ...'
        self.assertRegex(visible, r"AI 브리핑 공략 — ")
        self.assertNotRegex(visible, r"(Naver AI Briefing|Google AI Overview|Naver AI Mode) 공략")
        # 시뮬레이터 결과·우선순위 콤보도 짧은 이름
        self.assertIn('<strong id="sim-surface-name">AI 브리핑</strong>', html)
        self.assertRegex(html, r'<div class="combo-top"><strong>AI 브리핑</strong>')
        # 처방전 안내 문구의 'shortName' 은 항상 채워져 있다(sim-data surfaceCards)
        m = re.search(r'<script type="application/json" id="sim-data">(.*?)</script>', html, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        self.assertTrue(payload["surfaces"])
        for card in payload["surfaces"]:
            self.assertTrue(card.get("shortName"))
            self.assertEqual(card["shortName"], KOREAN_SHORT_NAMES[card["modelId"]])
            self.assertNotIn(card["shortName"], ENGLISH_FULL_NAMES)

    def test_live_simulate_api_short_name(self):
        r = self.client.get("/api/simulate/seoul-seocho/services-health-dental/81do-dental?surface=serpapi/naver-ai-overview&extra=1")
        self.assertEqual(r.status_code, 200)
        sim = r.get_json()["simulation"]
        self.assertEqual(sim["surfaceShort"], "AI 브리핑")
        self.assertEqual(sim["surfaceId"], "serpapi/naver-ai-overview")

    def test_live_share_card_png_renders_with_english_names(self):
        r = self.client.get("/share-card/seoul-seocho/services-health-dental/81do-dental.png?ratio=og")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers.get("Content-Type"), "image/png")


# ---------------------------------------------------------------- 429 재시도 · 캐시(B8)

class FakeResp:
    def __init__(self, status: int, body: dict | None = None, headers: dict | None = None):
        self.status_code = status
        self._body = body if body is not None else {}
        self.headers = headers or {}

    def json(self):
        return self._body


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append({"url": url, "params": dict(params or {}), "headers": dict(headers or {})})
        if not self.responses:
            raise AssertionError("no more fake responses")
        return self.responses.pop(0)


class GenRankClientRetryTests(unittest.TestCase):
    def test_429_rate_limited_retries_with_retry_after_and_exponential_backoff(self):
        sleeps = []
        sess = FakeSession([
            FakeResp(429, {"error": "Too Many Requests", "code": "RATE_LIMITED"}, {"Retry-After": "3"}),
            FakeResp(429, {"error": "Too Many Requests", "code": "RATE_LIMITED"}, {"Retry-After": "4"}),
            FakeResp(200, {"regions": []}, {"ETag": '"v1"'}),
        ])
        c = GenRankClient("grk_secret_key_value", session=sess, sleep_fn=sleeps.append, max_retries=2, retry_base=1.0)
        data = c.get("/regions")
        self.assertEqual(data, {"regions": []})
        self.assertEqual(len(sess.calls), 3)
        self.assertEqual(sleeps, [3.0, 4.0])
        self.assertEqual(c.requests_made, 3)
        self.assertEqual(c.retries_made, 2)
        # 키는 헤더에만 있고 repr 에 노출되지 않는다
        self.assertTrue(all(x["headers"].get("Authorization") == "Bearer grk_secret_key_value" for x in sess.calls))
        self.assertNotIn("grk_secret_key_value", repr(c))

    def test_backoff_without_retry_after_header(self):
        sleeps = []
        sess = FakeSession([
            FakeResp(429, {"error": "Too Many Requests", "code": "RATE_LIMITED"}, {}),
            FakeResp(429, {"error": "Too Many Requests", "code": "RATE_LIMITED"}, {}),
            FakeResp(200, {"ok": True}, {}),
        ])
        c = GenRankClient("grk_x", session=sess, sleep_fn=sleeps.append, max_retries=2, retry_base=1.0)
        self.assertEqual(c.get("/models"), {"ok": True})
        self.assertEqual(sleeps, [1.0, 2.0])

    def test_retry_after_header_wins_over_smaller_backoff(self):
        sleeps = []
        sess = FakeSession([
            FakeResp(429, {"error": "slow down", "code": "RATE_LIMITED"}, {"Retry-After": "0.1"}),
            FakeResp(200, {"ok": True}, {}),
        ])
        c = GenRankClient("grk_x", session=sess, sleep_fn=sleeps.append, max_retries=1, retry_base=2.0)
        c.get("/regions")
        self.assertEqual(sleeps, [2.0])  # max(backoff 2.0, Retry-After 0.1)

    def test_quota_exceeded_not_retried(self):
        sleeps = []
        sess = FakeSession([FakeResp(429, {"error": "quota used up", "code": "QUOTA_EXCEEDED"}, {"Retry-After": "3600"})])
        c = GenRankClient("grk_x", session=sess, sleep_fn=sleeps.append, max_retries=2)
        with self.assertRaises(GenRankError) as cm:
            c.get("/regions")
        self.assertEqual(cm.exception.status, 429)
        self.assertEqual(cm.exception.code, "QUOTA_EXCEEDED")
        self.assertEqual(len(sess.calls), 1)
        self.assertEqual(sleeps, [])
        self.assertNotIn("grk_x", str(cm.exception))

    def test_429_gives_up_after_max_retries(self):
        sleeps = []
        sess = FakeSession([
            FakeResp(429, {"error": "Too Many Requests", "code": "RATE_LIMITED"}, {"Retry-After": "1"}),
            FakeResp(429, {"error": "Too Many Requests", "code": "RATE_LIMITED"}, {"Retry-After": "2"}),
            FakeResp(429, {"error": "Too Many Requests", "code": "RATE_LIMITED"}, {"Retry-After": "4"}),
        ])
        c = GenRankClient("grk_x", session=sess, sleep_fn=sleeps.append, max_retries=2)
        with self.assertRaises(GenRankError) as cm:
            c.get("/regions")
        self.assertEqual(cm.exception.status, 429)
        self.assertEqual(cm.exception.code, "RATE_LIMITED")
        self.assertEqual(len(sess.calls), 3)
        self.assertEqual(sleeps, [1.0, 2.0])

    def test_cache_hit_and_etag_revalidation(self):
        sess = FakeSession([
            FakeResp(200, {"entities": []}, {"ETag": '"e1"'}),
            FakeResp(304, {}, {"ETag": '"e1"'}),
        ])
        c = GenRankClient("grk_x", session=sess, sleep_fn=lambda s: None, cache_ttl=0)
        first = c.get("/entities/search", {"q": "81도치과  교정과", "region_id": UUID_SEOCHO})
        self.assertEqual(first, {"entities": []})
        self.assertEqual(len(sess.calls), 1)
        # 공백만 다른 같은 브랜드명 검색어는 같은 캐시 키로 정규화된다
        second = c.get("/entities/search", {"q": " 81도치과 교정과 ", "region_id": UUID_SEOCHO})
        self.assertEqual(second, {"entities": []})
        self.assertEqual(len(sess.calls), 2)  # cache_ttl=0 → 재검증 1회
        self.assertEqual(sess.calls[1]["headers"].get("If-None-Match"), '"e1"')
        self.assertEqual(sess.calls[0]["params"]["q"], "81도치과 교정과")

    def test_cache_key_normalizes_query(self):
        sess = FakeSession([FakeResp(200, {"entities": []}, {})])
        c = GenRankClient("grk_x", session=sess, sleep_fn=lambda s: None)
        c.get("/entities/search", {"q": "81도치과  교정과", "region_id": UUID_SEOCHO, "limit": 20})
        c.get("/entities/search", {"limit": 20, "region_id": UUID_SEOCHO, "q": " 81도치과 교정과 "})
        self.assertEqual(len(sess.calls), 1)


class LiveCacheKeyTests(unittest.TestCase):
    def test_live_cache_key_normalizes_brand_id_and_name(self):
        import app as app_module
        k_id = app_module._live_cache_key("seoul-seocho", "services-health-dental", "81do-dental", "81도치과교정과치과의원")
        k_name = app_module._live_cache_key("seoul-seocho", "services-health-dental", "81도치과교정과치과의원", "81도치과교정과치과의원")
        k_spaces = app_module._live_cache_key("seoul-seocho", "services-health-dental", "81do-dental", "  81도치과교정과치과의원 ")
        self.assertEqual(k_id, k_name)
        self.assertEqual(k_id, k_spaces)
        k_other = app_module._live_cache_key("seoul-seocho", "services-health-dental", "demo-oob-seocho", "서초새봄치과의원(예시)")
        self.assertNotEqual(k_id, k_other)


# ---------------------------------------------------------------- 화면 렌더 회귀(B1·B3·B6)

class PageRenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.pop("GENRANK_API_KEY", None)
        import app as app_module
        cls.app_module = app_module
        app_module._live_cache.clear()
        cls.client = app_module.app.test_client()

    def _get(self, path: str) -> str:
        r = self.client.get(path)
        self.assertEqual(r.status_code, 200, path)
        return r.get_data(as_text=True)

    def test_demo_pages_have_no_nan_or_undefined(self):
        for path in ("/", "/diagnose/seoul-seocho/services-health-dental/81do-dental",
                     "/prescription/seoul-seocho/services-health-dental/81do-dental",
                     "/share/seoul-seocho/services-health-dental/81do-dental",
                     "/diagnose/seoul-gangnam/services-health-dermatology/bls",
                     "/diagnose/seoul-mapo/places-cafes/copea",
                     "/diagnose/seoul-seocho/services-health-dental/demo-oob-seocho",
                     "/share/seoul-yongsan/services-health-dental/x"):
            html = self._get(path)
            self.assertNotIn("NaN", html, path)
            self.assertNotIn("undefined", html, path)

    def test_prescription_sim_payload_channels_have_numeric_total_pct(self):
        html = self._get("/prescription/seoul-seocho/services-health-dental/81do-dental")
        m = re.search(r'<script type="application/json" id="sim-data">(.*?)</script>', html, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        for card in payload["surfaces"]:
            for ch in card["channels"]:
                self.assertIn("label", ch)
                self.assertIsInstance(ch["total"], int)
                self.assertIsInstance(ch["pct"], (int, float))
                self.assertNotIn("channelLabel", ch)
        self.assertNotIn("undefined", m.group(1))

    def test_surface_map_macro_guards_none_score(self):
        # B3: row.score 가 None 이어도 템플릿이 TypeError(500) 없이 "점수 미조회"로 렌더한다
        snap = copy.deepcopy(load_pair("seoul-seocho__services-health-dental.json"))
        for r in snap["rankings"]:
            if r["id"] in ("ys-goodday", "gangnam-reong", "seoul-top"):
                r["score"] = None
        d = derive_diagnosis(snap, "81do-dental")
        self.assertTrue(all(p["score"] is None for p in d["presenceRows"] if not p["isOur"]))
        with self.app_module.app.test_request_context("/"):
            from flask import render_template_string
            html = render_template_string("{% from '_macros.html' import surface_map %}{{ surface_map(d) }}", d=d)
        self.assertIn("점수 미조회", html)
        self.assertNotIn("None점", html)


class LiveModeRenderTests(unittest.TestCase):
    """GENRANK_API_KEY 가 있는 실서버 모드를 앱 전체(HTTP 렌더·PNG·캐시)로 검증한다."""

    @classmethod
    def setUpClass(cls):
        import app as app_module
        cls.app_module = app_module

    def setUp(self):
        self._old_key = os.environ.get("GENRANK_API_KEY")
        os.environ["GENRANK_API_KEY"] = "grk_test_only_not_real"
        self.app_module._live_cache.clear()
        self._orig_live_client = self.app_module._live_client
        self.fake = RealSchemaLiveClient()
        self.app_module._live_client = lambda: self.fake
        self.client = self.app_module.app.test_client()

    def tearDown(self):
        self.app_module._live_client = self._orig_live_client
        self.app_module._live_cache.clear()
        if self._old_key is None:
            os.environ.pop("GENRANK_API_KEY", None)
        else:
            os.environ["GENRANK_API_KEY"] = self._old_key

    def _get(self, path: str):
        return self.client.get(path)

    def test_live_diagnose_prescription_share_render_ok(self):
        # B3: 실데이터(top3 score 를 overview 로 조회, 일부 None)에서도 /diagnose 200
        for path in ("/diagnose/seoul-seocho/services-health-dental/81do-dental",
                     "/prescription/seoul-seocho/services-health-dental/81do-dental",
                     "/share/seoul-seocho/services-health-dental/81do-dental"):
            r = self._get(path)
            self.assertEqual(r.status_code, 200, path)
            html = r.get_data(as_text=True)
            self.assertNotIn("NaN", html, path)
            self.assertNotIn("undefined", html, path)
            # B6: overview 점수 생값이 그대로 노출되지 않는다
            for raw in ("10.317", "10.717", "39.543", "31.06", "21.28"):
                self.assertNotIn(raw, html, path)
            self.assertIn("10.3점", html, path)
        html = self._get("/diagnose/seoul-seocho/services-health-dental/81do-dental").get_data(as_text=True)
        self.assertIn("전주 비교 정보 없음", html)
        self.assertNotIn("신규 진입", html)
        self.assertIn("AI 브리핑", html)
        self.assertIn("AI 개요", html)
        self.assertIn("AI 탭", html)

    def test_live_share_card_png_renders(self):
        r = self._get("/share-card/seoul-seocho/services-health-dental/81do-dental.png?ratio=og")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers.get("Content-Type"), "image/png")
        from PIL import Image
        im = Image.open(io.BytesIO(r.data))
        self.assertEqual(im.size, (1200, 630))

    def test_live_cache_shared_between_brand_id_and_brand_name(self):
        r1 = self._get("/api/diagnosis/seoul-seocho/services-health-dental/81do-dental")
        self.assertEqual(r1.status_code, 200)
        builds_after_first = self.fake.count("/models")
        self.assertEqual(builds_after_first, 1)
        quoted = urllib.parse.quote("81도치과교정과치과의원")
        r2 = self._get(f"/api/diagnosis/seoul-seocho/services-health-dental/{quoted}")
        self.assertEqual(r2.status_code, 200)
        # 브랜드 ID 로 부르든 이름으로 부르든 같은 캐시 키 → 빌드 1회만
        self.assertEqual(self.fake.count("/models"), 1)
        self.assertEqual(r2.get_json()["diagnosis"]["brand"]["name"], "81도치과교정과치과의원")
        # 모든 region_id 쿼리는 UUID
        for p, pr in self.fake.calls:
            if "region_id" in pr:
                self.assertEqual(pr["region_id"], UUID_SEOCHO, p)

    def test_live_fallback_on_rate_limit_keeps_demo_snapshot(self):
        class RateLimitedClient:
            def get(self, path, params=None):
                raise GenRankError("Too Many Requests", status=429, code="RATE_LIMITED")

        self.app_module._live_client = lambda: RateLimitedClient()
        r = self._get("/api/diagnosis/seoul-seocho/services-health-dental/81do-dental")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertEqual(data["mode"], "live_fallback")
        self.assertEqual(data["diagnosis"]["brand"]["rank"], 12)
        self.assertIn("RATE_LIMITED", data["banner"])


class GenRankLinkAndSeoTests(unittest.TestCase):
    """2차 보강: GenRank.com 딥링크 · og:image/twitter 메타 · 홈 역전 시뮬레이터 · 처방전 텍스트 복사."""

    @classmethod
    def setUpClass(cls):
        os.environ.pop("GENRANK_API_KEY", None)
        import app as app_module
        cls.app_module = app_module
        app_module._live_cache.clear()
        cls.client = app_module.app.test_client()

    def _get(self, path: str):
        r = self.client.get(path)
        self.assertEqual(r.status_code, 200, path)
        return r.get_data(as_text=True)

    def test_entity_slug_matches_genrank_url_rule(self):
        from geo_doctor.links import entity_url, entity_slug, question_url, region_category_url
        self.assertEqual(entity_slug("81도치과교정과치과의원"), "81도치과교정과치과의원")
        self.assertEqual(entity_slug("BLS의원 본점"), "bls의원-본점")
        self.assertEqual(entity_slug("코페아 신드롬"), "코페아-신드롬")
        self.assertEqual(entity_url("BLS의원 본점", "seoul-gangnam"),
                         "https://www.genrank.com/ko-kr/e/bls%EC%9D%98%EC%9B%90-%EB%B3%B8%EC%A0%90-seoul-gangnam")
        self.assertEqual(question_url("services-health-dental--seoul-seocho"),
                         "https://www.genrank.com/ko-kr/q/services-health-dental--seoul-seocho")
        self.assertEqual(region_category_url("services-health-dental", "seoul-seocho"),
                         "https://www.genrank.com/ko-kr/c/services-health-dental/r/seoul-seocho")

    def test_build_links_for_demo_and_exception_brands(self):
        from geo_doctor.links import build_links
        d = derive_diagnosis(load_pair("seoul-seocho__services-health-dental.json"), "81do-dental")
        links = build_links(d)
        self.assertEqual(links["question"], "https://www.genrank.com/ko-kr/q/services-health-dental--seoul-seocho")
        self.assertEqual(links["category"], "https://www.genrank.com/ko-kr/c/services-health-dental")
        self.assertEqual(links["regionCategory"], "https://www.genrank.com/ko-kr/c/services-health-dental/r/seoul-seocho")
        self.assertTrue(links["brand"].startswith("https://www.genrank.com/ko-kr/e/"))
        self.assertIn("-seoul-seocho", links["brand"])
        self.assertEqual(links["sources"], "https://www.genrank.com/ko-kr/sources")
        # 예시 브랜드(순위권 밖 예외 상태)는 원본 페이지가 없으므로 브랜드 링크를 만들지 않는다
        d2 = derive_diagnosis(load_pair("seoul-seocho__services-health-dental.json"), "demo-oob-seocho")
        self.assertIsNone(build_links(d2)["brand"])

    def test_og_and_twitter_meta_on_all_pages(self):
        for path in ("/", "/diagnose/seoul-seocho/services-health-dental/81do-dental",
                     "/prescription/seoul-seocho/services-health-dental/81do-dental",
                     "/battle/seoul-seocho/services-health-dental/81do-dental",
                     "/share/seoul-seocho/services-health-dental/81do-dental"):
            html = self._get(path)
            self.assertIn('property="og:title"', html, path)
            self.assertIn('property="og:description"', html, path)
            self.assertIn('property="og:image"', html, path)
            self.assertIn('name="twitter:card" content="summary_large_image"', html, path)
            m = re.search(r'<meta property="og:image" content="(https?://[^"]+)"', html)
            self.assertIsNotNone(m, path)
            if path == "/":
                self.assertTrue(m.group(1).endswith("/og-image.png"), m.group(1))
            else:
                # v4: 페이지(브랜드)마다 그 내용에 맞는 공유 그림(브랜드 공유 카드 PNG)을 og:image 로 쓴다
                self.assertTrue(m.group(1).endswith("/share-card/seoul-seocho/services-health-dental/81do-dental.png"), m.group(1))
                self.assertNotIn(m.group(1), html.replace('property="og:image" content="' + m.group(1) + '"', '').replace('name="twitter:image" content="' + m.group(1) + '"', ''), path)
            self.assertIn('application/ld+json', html, path)
            self.assertIn('<link rel="canonical"', html, path)
            # 페이지마다 제목·설명이 다르다
            self.assertRegex(html, r'<title>[^<]+</title>')

    def test_page_meta_is_page_specific(self):
        home = self._get("/")
        diag = self._get("/diagnose/seoul-gangnam/services-health-dermatology/bls")
        bat = self._get("/battle/seoul-gangnam/services-health-dermatology/bls")
        titles = [re.search(r'<title>(.*?)</title>', h, re.S).group(1) for h in (home, diag, bat)]
        self.assertEqual(len(set(titles)), 3, titles)
        for h, must in ((diag, "BLS의원 본점"), (bat, "주간 1답변 역전 작전서")):
            desc = re.search(r'<meta name="description" content="([^"]+)"', h).group(1)
            self.assertIn(must, desc + h[:3000])
        self.assertIn("/share-card/seoul-gangnam/services-health-dermatology/bls.png", bat)

    def test_og_image_route_serves_png_1200x630(self):
        from PIL import Image
        r = self.client.get("/og-image.png")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers.get("Content-Type"), "image/png")
        im = Image.open(io.BytesIO(r.data))
        self.assertEqual(im.size, (1200, 630))
        self.assertEqual(im.format, "PNG")

    def test_robots_and_sitemap(self):
        robots = self._get("/robots.txt")
        self.assertIn("Sitemap:", robots)
        sitemap = self._get("/sitemap.xml")
        self.assertIn("/diagnose/seoul-seocho/services-health-dental/81do-dental", sitemap)
        self.assertIn("/prescription/seoul-seocho/services-health-dental/81do-dental", sitemap)

    def test_genrank_links_on_diagnose_prescription_share(self):
        for path in ("/diagnose/seoul-seocho/services-health-dental/81do-dental",
                     "/prescription/seoul-seocho/services-health-dental/81do-dental",
                     "/share/seoul-seocho/services-health-dental/81do-dental"):
            html = self._get(path)
            self.assertIn("https://www.genrank.com/ko-kr/q/services-health-dental--seoul-seocho", html, path)
            self.assertIn("https://www.genrank.com/ko-kr/c/services-health-dental/r/seoul-seocho", html, path)
            self.assertIn("https://www.genrank.com/ko-kr/sources", html, path)
            self.assertRegex(html, r'href="https://www\.genrank\.com/ko-kr/e/[^"]+-seoul-seocho"', path)

    def test_home_has_interactive_reversal_simulator(self):
        html = self._get("/")
        self.assertIn('id="home-sim"', html)
        self.assertIn('AI 순위 역전 처방 시뮬레이터', html)
        self.assertIn('<script type="application/json" id="home-sim-data">', html)
        # v4: 첫 화면의 기본 선택은 '이번 주 뒤집을 1곳'(역전 타깃 = ChatGPT × 자사 홈페이지)
        self.assertIn('<strong id="hsim-surface-name">ChatGPT</strong>', html)
        self.assertIn('id="hsim-brief-channel"', html)
        self.assertIn('id="copy-brief-btn"', html)
        self.assertIn('id="brief-copy-text"', html)
        self.assertIn('주간 1답변 역전 작전', html)
        m = re.search(r'<script type="application/json" id="home-sim-data">(.*?)</script>', html, re.S)
        payload = json.loads(m.group(1))
        self.assertEqual(len(payload["surfaces"]), 6)
        self.assertEqual(len(payload["briefs"]), 6)
        self.assertEqual(payload["battleTargetSurfaceId"], "openai/gpt-6-luna")
        self.assertTrue(all("domainList" in b and "efficiencyScore" in b for b in payload["briefs"]))

    def test_calendar_ics_export(self):
        r = self.client.get("/calendar/seoul-seocho/services-health-dental/81do-dental.ics")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/calendar", r.headers.get("Content-Type", ""))
        body = r.get_data(as_text=True)
        self.assertIn("BEGIN:VCALENDAR", body)
        self.assertIn("BEGIN:VEVENT", body)
        self.assertIn("DTSTART:", body)
        self.assertIn("[GEO 닥터] 다음 주 AI 입소문 처방 확인", body)
        self.assertIn("출처: GenRank.com", body)
        self.assertIn("/prescription/seoul-seocho/services-health-dental/81do-dental", body)
        self.assertIn("DTSTART:2026", body)

    def test_diagnose_findings_card(self):
        html = self._get("/diagnose/seoul-seocho/services-health-dental/81do-dental")
        self.assertIn("데이터에서 바로 찾은 발견 3가지", html)
        self.assertIn("가중치 1위", html)
        self.assertIn("1위 연세굿데이치과 양재점", html)
        self.assertIn("하위 도메인" if False else "상위 도메인", html)
        rx = self._get("/prescription/seoul-seocho/services-health-dental/81do-dental")
        self.assertIn("리마인드 캘린더(.ics)", rx)
        self.assertIn("/calendar/seoul-seocho/services-health-dental/81do-dental.ics", rx)

    def test_diagnose_has_compact_simulator_and_prescription_has_copy_text(self):
        diag = self._get("/diagnose/seoul-seocho/services-health-dental/81do-dental")
        self.assertIn('id="simulator"', diag)
        self.assertIn('id="sim-data"', diag)
        self.assertIn("처방전에서 AI × 채널 우선순위·체크리스트 전체 보기", diag)
        rx = self._get("/prescription/seoul-seocho/services-health-dental/81do-dental")
        self.assertIn('id="copy-rx-btn"', rx)
        m = re.search(r'<textarea id="rx-copy-text"[^>]*>(.*?)</textarea>', rx, re.S)
        self.assertIsNotNone(m)
        txt = m.group(1)
        self.assertIn("[GEO 닥터 — AI 입소문 처방전]", txt)
        self.assertIn("[다음 주 체크리스트]", txt)
        self.assertIn("GenRank.com 질문 원본: https://www.genrank.com/ko-kr/q/services-health-dental--seoul-seocho", txt)
        self.assertIn("출처: GenRank.com", txt)


class V4BattlePlanTests(unittest.TestCase):
    """v4: 주간 1답변 역전 작전실 — 역전 타깃 · AI 불일치 인덱스 · 발견 3 · 실행 브리프."""

    @classmethod
    def setUpClass(cls):
        os.environ.pop("GENRANK_API_KEY", None)
        import app as app_module
        cls.app_module = app_module
        app_module._live_cache.clear()
        cls.client = app_module.app.test_client()
        cls.seocho = derive_diagnosis(load_pair("seoul-seocho__services-health-dental.json"), "81do-dental")

    def _get(self, path: str):
        return self.client.get(path)

    def test_reversal_target_seocho(self):
        bt = self.seocho["battle"]
        t = bt["target"]
        self.assertEqual(t["surfaceShort"], "ChatGPT")
        self.assertEqual(t["channelLabel"], "자사 홈페이지")
        self.assertEqual(t["answersNeeded"], 1)
        self.assertEqual(t["efficiencyScore"], 18.0)
        self.assertEqual(t["gain1"], 1.2)
        self.assertEqual(t["projected1"], 11.5)
        self.assertEqual(t["projectedRank1"], 10)
        self.assertTrue(t["beatsAt1"])
        self.assertEqual(bt["flipsWithOneAnswer"], 6)
        self.assertTrue(bt["anyAiFlipsWith1"])
        self.assertEqual(len(bt["options"]), 6)
        # 두 번째 효율은 AI 브리핑 × 지역 전문 사이트
        self.assertEqual(t["topDomains"][0]["domain"], "jsdent.quv.kr")

    def test_leverage_per_ai(self):
        lev = self.seocho["battle"]["leverage"]
        self.assertEqual(lev["strongest"]["shortName"], "AI 브리핑")
        self.assertEqual(lev["strongest"]["gain1"], 2.1)
        self.assertEqual(lev["weakest"]["shortName"], "AI 탭")
        self.assertEqual(lev["weakest"]["gain1"], 0.7)
        self.assertEqual(lev["ratio"], 3.0)
        opts = {o["shortName"]: o for o in self.seocho["battle"]["options"]}
        self.assertEqual(opts["AI 브리핑"]["projectedRank1"], 10)
        self.assertEqual(opts["AI 브리핑"]["rankGain1"], 2)
        self.assertEqual(opts["AI 탭"]["projected1"], 11.0)
        self.assertEqual(opts["AI 탭"]["projectedRank1"], 10)
        self.assertEqual(opts["AI 탭"]["rankGain1"], 2)
        # 약한 AI(11%) 1답변 0.7점도 현재 격차 0.4점을 넘는다 → 6/6곳 모두 1답변으로 역전
        self.assertTrue(all(o["beatsAt1"] for o in self.seocho["battle"]["options"]))

    def test_disagreement_index(self):
        dis = self.seocho["disagreement"]
        self.assertEqual(dis["unionCount"], 32)
        self.assertEqual(dis["oneAiOnlyCount"], 28)
        self.assertEqual(dis["disagreementPct"], 88)
        self.assertEqual(dis["consensus3Count"], 3)
        self.assertEqual(dis["avgOutsidePct"], 61.5)
        self.assertEqual(len(dis["perAi"]), 6)
        self.assertEqual(dis["ourWeekCount"], 0)
        self.assertEqual(dis["mostBiased"]["shortName"], "Gemini")
        self.assertEqual(dis["mostBiased"]["outsidePct"], 75.0)
        ai = {a["shortName"]: a for a in dis["perAi"]}
        self.assertEqual(ai["ChatGPT"]["outsideTop10"], 2)
        self.assertEqual(ai["AI 브리핑"]["matchPct"], 75.0)

    def test_discoveries_three_real_numbers(self):
        disc = self.seocho["discoveries"]
        self.assertEqual(len(disc), 3)
        self.assertEqual(disc[0]["eyebrow"], "사각지대 브랜드")
        self.assertEqual(disc[0]["stat"], "7/10")
        self.assertIn("#4 반포이치과의원", disc[0]["body"])
        self.assertTrue(disc[0]["evidence"])
        self.assertEqual(disc[1]["stat"], "9.1점")
        self.assertIn("19.8", disc[1]["title"])
        self.assertIn("10.7", disc[1]["title"])
        self.assertIn("우리 81도치과교정과치과의원", " ".join(disc[1]["evidence"]))
        self.assertEqual(disc[2]["stat"], "×3.0")
        self.assertIn("AI 브리핑 +2.1점", disc[2]["title"])
        self.assertIn("상위 도메인", " ".join(disc[2]["evidence"]))
        blob = json.dumps(disc, ensure_ascii=False)
        self.assertNotIn("None", blob)
        self.assertNotIn("NaN", blob)

    def test_disagreement_and_discoveries_per_pair(self):
        g = derive_diagnosis(load_pair("seoul-gangnam__services-health-dermatology.json"), "bls")
        m = derive_diagnosis(load_pair("seoul-mapo__places-cafes.json"), "copea")
        self.assertEqual(g["battle"]["target"]["surfaceShort"], "AI 브리핑")
        self.assertEqual(g["battle"]["target"]["channelLabel"], "포털")
        self.assertEqual(g["battle"]["target"]["projectedRank1"], 5)
        self.assertEqual(g["battle"]["target"]["answersNeeded"], 1)
        self.assertEqual(g["disagreement"]["disagreementPct"], 89)
        self.assertEqual(g["discoveries"][1]["stat"], "7.0점")
        self.assertEqual(m["battle"]["target"]["surfaceShort"], "AI 브리핑")
        self.assertEqual(m["battle"]["target"]["channelLabel"], "포털")
        self.assertEqual(m["disagreement"]["disagreementPct"], 95)
        self.assertEqual(m["discoveries"][1]["stat"], "6.7점")
        self.assertIn("blog.naver.com", m["battle"]["target"]["topDomains"][0]["domain"])

    def test_weekly_brief_content(self):
        from geo_doctor.battle import build_weekly_brief
        brief = build_weekly_brief(self.seocho)
        self.assertEqual(brief["surfaceShort"], "ChatGPT")
        self.assertEqual(brief["channelLabel"], "자사 홈페이지")
        self.assertIn("jsdent.quv.kr", brief["domainList"])
        self.assertEqual(brief["answersNeeded"], 1)
        self.assertEqual(brief["projectedScore"], 11.5)
        self.assertTrue(brief["beatsTarget"])
        self.assertIn("역전 예상", brief["verdict"])
        self.assertIn("12위 → 10위", brief["rankLine"])
        self.assertIn("서울 서초구에서 치과를 운영하는 곳", brief["paragraph"])
        self.assertNotIn("[", brief["paragraph"])
        self.assertNotIn("[ ]", brief["faqText"])
        self.assertIn("확인하세요", brief["paragraph"])
        self.assertEqual(len(brief["faq"]), 3)
        self.assertIn("서초 치과 추천해 줘", brief["faq"][0]["q"])
        self.assertIn("[GEO 닥터 주간 1답변 역전 작전 브리프]", brief["briefText"])
        self.assertIn("출처: GenRank.com", brief["briefText"])
        self.assertIn("09:00 KST", brief["checkLabel"])
        self.assertEqual(len(brief["steps"]), 3)
        self.assertIn("# GEO 닥터 주간 1답변 역전 작전서", brief["briefMarkdown"])
        # 다른 AI 를 고르면 채널·근거가 바뀐다
        brief2 = build_weekly_brief(self.seocho, "naver-ai-briefing", 1)
        self.assertEqual(brief2["channelLabel"], "지역 전문 사이트")
        self.assertIn("dentstat.com", brief2["domainList"])
        self.assertEqual(brief2["projectedScore"], 12.4)

    def test_battle_page_and_api(self):
        r = self._get("/battle/seoul-seocho/services-health-dental/81do-dental")
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        for needle in ("주간 1답변 역전 작전서", "ChatGPT", "자사 홈페이지", "FAQ 3문항 초안", "주간 브리프 복사",
                       "다음 주 월요일 9시 알림(.ics)", "AI 6곳 불일치 인덱스", "데이터에서 바로 찾은 발견 3가지",
                       "출처: GenRank.com", "AI가 추천한 브랜드 순위입니다 (품질·판매 순위 아님)"):
            self.assertIn(needle, html)
        self.assertNotIn("NaN", html)
        self.assertNotIn("undefined", html)
        self.assertIn("/share-card/seoul-seocho/services-health-dental/81do-dental.png", html)
        # 다른 AI로 바꾼 작전서
        r2 = self._get("/battle/seoul-seocho/services-health-dental/81do-dental?surface=naver-ai-briefing&extra=1")
        self.assertEqual(r2.status_code, 200)
        html2 = r2.get_data(as_text=True)
        self.assertIn("지역 전문 사이트", html2)
        self.assertIn("12.4", html2)
        # Markdown 내려받기
        rmd = self._get("/battle/seoul-seocho/services-health-dental/81do-dental.md")
        self.assertEqual(rmd.status_code, 200)
        self.assertIn("text/markdown", rmd.headers.get("Content-Type", ""))
        md = rmd.get_data(as_text=True)
        self.assertIn("# GEO 닥터 주간 1답변 역전 작전서", md)
        self.assertIn("## FAQ 3문항", md)
        # API
        rj = self._get("/api/battle/seoul-seocho/services-health-dental/81do-dental?surface=naver-ai-briefing")
        self.assertEqual(rj.status_code, 200)
        data = rj.get_json()
        self.assertTrue(data["ok"])
        for key in ("battle", "disagreement", "discoveries", "brief"):
            self.assertIn(key, data)
        self.assertEqual(data["brief"]["surfaceShort"], "AI 브리핑")
        self.assertEqual(data["disagreement"]["disagreementPct"], 88)
        self.assertEqual(len(data["discoveries"]), 3)

    def test_battle_pages_for_other_pairs_and_exceptions(self):
        for path in ("/battle/seoul-gangnam/services-health-dermatology/bls",
                     "/battle/seoul-mapo/places-cafes/copea",
                     "/battle/seoul-seocho/services-health-dental/demo-oob-seocho"):
            r = self._get(path)
            self.assertEqual(r.status_code, 200, path)
            html = r.get_data(as_text=True)
            self.assertIn("주간 1답변 역전 작전서", html, path)
            self.assertNotIn("NaN", html, path)
            self.assertNotIn("undefined", html, path)
        # 지역 미게시는 예외 안내
        r = self._get("/battle/seoul-yongsan/services-health-dental/x")
        self.assertEqual(r.status_code, 200)
        self.assertIn("아직 공개 전이에요", r.get_data(as_text=True))

    def test_home_specific_genrank_links_and_brand_addresses(self):
        home = self._get("/").get_data(as_text=True)
        # 홈 첫 화면에도 데이터 옆에 브랜드·지역·질문별 GenRank.com 원본 링크가 구체 URL로 있다
        self.assertIn("https://www.genrank.com/ko-kr/q/services-health-dental--seoul-seocho", home)
        self.assertIn("https://www.genrank.com/ko-kr/c/services-health-dental/r/seoul-seocho", home)
        self.assertRegex(home, r'href="https://www\.genrank\.com/ko-kr/e/[^"]+-seoul-seocho"')
        self.assertIn("https://www.genrank.com/ko-kr/sources", home)
        # 페이지별 브랜드 주소가 푸터에서 클릭 가능한 링크로 보인다
        for path in ("/battle/seoul-gangnam/services-health-dermatology/bls",
                     "/diagnose/seoul-mapo/places-cafes/copea",
                     "/battle/seoul-seocho/services-health-dental/81do-dental"):
            self.assertIn(f'href="{path}"', home)
        # 빈 결과·느린 응답 안내가 코드와 화면에 있다
        self.assertIn("요청이 20초를 넘기거나", home)
        macros = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "templates", "_macros.html"), encoding="utf-8").read()
        self.assertIn("빈 결과", macros)
        self.assertIn("수집되지 않았습니다", macros)

    def test_diagnose_and_home_show_v4_sections(self):
        diag = self._get("/diagnose/seoul-seocho/services-health-dental/81do-dental").get_data(as_text=True)
        for needle in ("이번 주 뒤집을 1곳", "AI 6곳 불일치 인덱스", "사각지대 브랜드", "같은 언급, 다른 점수",
                       "1답변 레버리지", "주간 작전서 · 실행 브리프 열기", "상위 도메인"):
            self.assertIn(needle, diag)
        home = self._get("/").get_data(as_text=True)
        for needle in ("이번 주, 딱", "AI 6곳 불일치 인덱스", "데이터에서 바로 찾은 발견 3가지",
                       "원클릭 주간 실행 브리프", "이번 주 작전서 받기"):
            self.assertIn(needle, home)
        rx = self._get("/prescription/seoul-seocho/services-health-dental/81do-dental").get_data(as_text=True)
        for needle in ("이번 주 뒤집을 1곳 — 실행 브리프", "FAQ 3문항 초안", "주간 실행 브리프 복사",
                       ".md", "/battle/seoul-seocho/services-health-dental/81do-dental"):
            self.assertIn(needle, rx)
        sm = self._get("/sitemap.xml").get_data(as_text=True)
        self.assertIn("/battle/seoul-seocho/services-health-dental/81do-dental", sm)


if __name__ == "__main__":
    unittest.main()
