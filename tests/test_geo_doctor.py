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

# ---------------------------------------------------------------- v5 처방전 단위 테스트

from datetime import datetime, timedelta, timezone  # noqa: E402
import tempfile  # noqa: E402
import shutil  # noqa: E402

from geo_doctor.battle import build_weekly_brief  # noqa: E402
from geo_doctor.rx import build_rx, build_schedule, HOLIDAYS_KR  # noqa: E402

KST = timezone(timedelta(hours=9))
FREEZE_NOW = datetime(2026, 12, 23, 10, 0, tzinfo=KST)


def rx_for(snap_name: str, brand_id: str, **kw):
    snap = load_pair(snap_name)
    d = derive_diagnosis(snap, brand_id)
    from geo_doctor.derive import prescription_number
    from geo_doctor.links import build_links
    d["links"] = build_links(d)
    d["prescriptionNo"] = prescription_number(snap, brand_id)
    return snap, d, build_rx(d, snap, now=kw.pop("now", FREEZE_NOW), **kw)


class V5RxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snap, cls.d, cls.rx = rx_for("seoul-seocho__services-health-dental.json", "81do-dental")

    def test_prescription_default_is_one_thing(self):
        rx = self.rx
        self.assertEqual(rx["selectedKey"], "auto")
        sel = rx["selected"]
        self.assertEqual(sel["headline"], "ChatGPT에 자사 홈페이지 문단 3줄")
        self.assertEqual(sel["surfaceShort"], "ChatGPT")
        self.assertEqual(sel["channelDisplay"], "자사 홈페이지")
        self.assertEqual(sel["efficiencyScore"], 18.0)
        self.assertEqual(sel["projectedScore"], 11.5)
        self.assertEqual(sel["verdict"], "역전 예상")
        self.assertEqual(sel["rankLine"], " (12위 → 10위)")
        self.assertIn("jsdent.quv.kr", sel["domainList"])
        self.assertEqual(len(sel["paragraphLines"]), 3)
        self.assertNotIn("[", sel["paragraph"])
        self.assertEqual(len(sel["faq"]), 3)
        self.assertIn("4주 24답변 중 4번 언급(16.7%)", rx["diagnosisLine"])
        self.assertIn("#12", rx["diagnosisLine"])
        self.assertIn("0.4점 차", rx["diagnosisLine"])

    def test_checklist_three_steps(self):
        ck = self.rx["checklist"]
        self.assertEqual([c["id"] for c in ck], ["dose", "faq", "recheck"])
        self.assertIn("자사 홈페이지에 문단 3줄 올리기 — jsdent.quv.kr", ck[0]["text"])
        self.assertIn("FAQ 3문항", ck[1]["text"])
        self.assertIn("12월 28일 (월) 09:00 KST", ck[2]["text"])
        self.assertIn("재진", ck[2]["text"])

    def test_triage_changes_prescription_for_same_brand(self):
        _, _, rx_portal = rx_for("seoul-seocho__services-health-dental.json", "81do-dental", channel_pref="portal")
        self.assertEqual(rx_portal["selectedKey"], "portal")
        sel = rx_portal["selected"]
        self.assertEqual(sel["headline"], "AI 브리핑에 블로그·카페 문단 3줄")
        self.assertEqual(sel["channelType"], "portal")
        self.assertEqual(sel["efficiencyScore"], 8.3)
        self.assertEqual(sel["projectedScore"], 12.4)
        self.assertIn("blog.naver.com", sel["domainList"])
        self.assertIn("블로그·카페", rx_portal["checklist"][0]["text"])
        _, _, rx_spec = rx_for("seoul-seocho__services-health-dental.json", "81do-dental", channel_pref="specialty")
        self.assertEqual(rx_spec["selected"]["headline"], "AI 브리핑에 지역 전문 사이트 문단 3줄")
        self.assertEqual(rx_spec["selected"]["efficiencyScore"], 16.5)
        _, _, rx_dir = rx_for("seoul-seocho__services-health-dental.json", "81do-dental", channel_pref="directory")
        self.assertEqual(rx_dir["selected"]["headline"], "AI 개요에 지도·플레이스 문단 3줄")
        self.assertEqual(rx_dir["selected"]["efficiencyScore"], 9.2)
        # 채널 선택이 달라도 같은 가게·같은 측정 주 — 처방(어디에)이 달라진다
        self.assertEqual(len({rx_portal["selected"]["headline"], rx_spec["selected"]["headline"], rx_dir["selected"]["headline"]}), 3)

    def test_ai_choice_and_extra(self):
        _, _, rx_ai = rx_for("seoul-seocho__services-health-dental.json", "81do-dental", surface_pref="naver-ai-briefing")
        self.assertEqual(rx_ai["selectedKey"], "ai:naver-ai-briefing")
        self.assertEqual(rx_ai["selected"]["headline"], "AI 브리핑에 지역 전문 사이트 문단 3줄")
        self.assertEqual(rx_ai["selected"]["efficiencyScore"], 16.5)
        _, _, rx_e2 = rx_for("seoul-seocho__services-health-dental.json", "81do-dental", surface_pref="openai/gpt-6-luna", extra=2)
        self.assertEqual(rx_e2["selected"]["added"], 2)
        self.assertEqual(rx_e2["selected"]["projectedScore"], 12.6)

    def test_candidates_payload_for_js_switcher(self):
        rx = self.rx
        keys = [c["key"] for c in rx["candidates"]]
        self.assertEqual(keys[:5], ["auto", "official", "portal", "directory", "specialty"])
        self.assertEqual(len(rx["candidates"]), 11)
        self.assertEqual(len(rx["aiChoices"]), 6)
        p = rx["payload"]
        self.assertEqual(p["key"], "auto")
        self.assertEqual(len(p["candidates"]), 11)
        for c in p["candidates"]:
            self.assertTrue(c["copyText"].startswith("[GEO 닥터 — 이번 주 AI 입소문 처방전]"))
            self.assertTrue(c["headline"])
            self.assertEqual(len(c["paragraphLines"]), 3)
        self.assertEqual(p["visitKey"], "seoul-seocho|services-health-dental|81do-dental")
        self.assertEqual(p["baseline"]["rank"], 12)
        self.assertEqual(p["baseline"]["mentions4w"], 4)

    def test_schedule_holidays_and_business_days(self):
        s = self.rx["schedule"]
        self.assertEqual(s["todayIso"], "2026-12-23")
        self.assertEqual(s["deadlineIso"], "2026-12-26")
        self.assertEqual(s["deadlineLabel"], "12월 26일 (토)")
        self.assertEqual(s["dday"], 3)
        self.assertEqual(s["ddayLabel"], "D-3")
        self.assertEqual(s["businessDays"], 2)
        self.assertEqual(s["businessDates"], ["2026-12-23", "2026-12-24"])
        self.assertIn("12/25(금) 성탄절 휴무", s["holidayNote"])
        self.assertEqual(s["measureIso"], "2026-12-27")
        self.assertEqual(s["checkLabel"], "12월 28일 (월) 09:00 KST")
        self.assertEqual(s["step1Label"], "12/23(수)")
        self.assertEqual(s["step2Label"], "12/24(목)")
        self.assertIn("2026-12-25", HOLIDAYS_KR)
        self.assertIn("2027-01-01", HOLIDAYS_KR)
        self.assertIn("2027-02-09", HOLIDAYS_KR)
        self.assertIn("주간 측정", "GenRank 주간 측정은 일요일")

    def test_schedule_rolls_over_after_measure_day(self):
        # 측정일(일요일)이 지나면 다음 주 마감으로 넘어가고, 신정 연휴를 건너뛴다
        sc = build_schedule(self.d, datetime(2026, 12, 27, 10, 0, tzinfo=KST))
        self.assertEqual(sc["deadlineIso"], "2027-01-02")
        self.assertEqual(sc["checkLabel"], "1월 4일 (월) 09:00 KST")
        self.assertEqual(sc["businessDays"], 4)          # 12/28~12/31 (1/1 신정 휴무)
        self.assertIn("1/1(금) 신정 휴무", sc["holidayNote"])
        # 성탄절 당일도 영업일에서 빠진다
        sc2 = build_schedule(self.d, datetime(2026, 12, 25, 10, 0, tzinfo=KST))
        self.assertEqual(sc2["businessDays"], 0)
        self.assertIn("남은 영업일 없음", sc2["remainingLabel"])
        # 기준 측정 주가 지난 뒤(2027-01-01)에도 다음 주로 넘어간다
        sc3 = build_schedule(self.d, datetime(2027, 1, 1, 10, 0, tzinfo=KST))
        self.assertEqual(sc3["deadlineIso"], "2027-01-02")

    def test_discoveries_three_new_facts_seocho(self):
        dc = self.rx["discoveries"]
        self.assertEqual(len(dc), 3)
        self.assertEqual([d["no"] for d in dc], [1, 2, 3])
        self.assertEqual(dc[0]["eyebrow"], "전국 vs 동네")
        self.assertEqual(dc[0]["stat"], "0/6")
        self.assertIn("서울대학교치과병원", dc[0]["title"])
        self.assertIn("한 번도 안 불렸다", dc[0]["title"])
        self.assertIn("27/120답변", dc[0]["body"])
        self.assertTrue(dc[0]["evidence"])
        self.assertEqual(dc[1]["eyebrow"], "10위 빈 자리")
        self.assertEqual(dc[1]["stat"], "0/6곳")
        self.assertIn("빈 자리", dc[1]["title"])
        self.assertIn("하루플란트치과의원", dc[1]["body"])
        self.assertIn("0.4점 차", dc[1]["body"])
        self.assertEqual(dc[2]["eyebrow"], "인용한 집이 추천됐다")
        self.assertEqual(dc[2]["stat"], "2/3")
        self.assertIn("ChatGPT", dc[2]["title"])
        self.assertIn("seocholdent.com", " ".join(dc[2]["evidence"]))
        blob = json.dumps(dc, ensure_ascii=False)
        self.assertNotIn("None", blob)
        self.assertNotIn("NaN", blob)

    def test_discoveries_fallbacks_other_pairs(self):
        _, _, g = rx_for("seoul-gangnam__services-health-dermatology.json", "bls")
        geb = [d["eyebrow"] for d in g["discoveries"]]
        self.assertEqual(geb, ["10위 빈 자리", "인용한 집이 추천됐다", "만장일치의 부재"])
        self.assertEqual(g["discoveries"][0]["stat"], "0/6곳")
        self.assertEqual(g["discoveries"][1]["stat"], "3/4")
        self.assertEqual(g["discoveries"][2]["stat"], "0곳")
        self.assertIn("3/6곳", g["discoveries"][2]["title"])
        _, _, m = rx_for("seoul-mapo__places-cafes.json", "copea")
        meb = [d["eyebrow"] for d in m["discoveries"]]
        self.assertEqual(meb, ["10위 빈 자리", "인용한 집이 추천됐다", "만장일치의 부재"])
        self.assertEqual(m["discoveries"][0]["stat"], "1/6곳")
        self.assertIn("AI 브리핑", m["discoveries"][0]["title"])
        self.assertIn("4/6곳", m["discoveries"][2]["title"])

    def test_copy_text_and_markdown(self):
        txt = self.rx["copyText"]
        self.assertIn("[GEO 닥터 — 이번 주 AI 입소문 처방전]", txt)
        self.assertIn("처방번호 2026-52-SEOCHO-", txt)
        self.assertIn("■ 이번 주 처방: ChatGPT에 자사 홈페이지 문단 3줄", txt)
        self.assertIn("[복약 — 이번 주 3단계]", txt)
        self.assertIn("☐ 1. 자사 홈페이지에 문단 3줄 올리기 — jsdent.quv.kr", txt)
        self.assertIn("[FAQ 3문항]", txt)
        self.assertIn("■ 재진(새 측정 공개): 12월 28일 (월) 09:00 KST", txt)
        self.assertIn("출처: GenRank.com", txt)
        self.assertIn("GenRank.com 질문 원본: https://www.genrank.com/ko-kr/q/services-health-dental--seoul-seocho", txt)
        md = self.rx["markdown"]
        self.assertIn("# GEO 닥터 이번 주 처방전 — 81도치과교정과치과의원", md)
        self.assertIn("- [ ] 1. 자사 홈페이지에 문단 3줄 올리기 — jsdent.quv.kr", md)
        self.assertIn("## FAQ 3문항", md)
        self.assertIn("이번 주 약사 메모", md)

    def test_brief_channel_override_keeps_backward_default(self):
        # channel_type 없이 부르면 v4 와 같은 1순위 콤보(자사 홈페이지)
        b0 = build_weekly_brief(self.d, "openai/gpt-6-luna", 1, FREEZE_NOW)
        self.assertEqual(b0["channelLabel"], "자사 홈페이지")
        b1 = build_weekly_brief(self.d, "naver-ai-briefing", 1, FREEZE_NOW, channel_type="portal")
        self.assertEqual(b1["channelLabel"], "포털")
        self.assertIn("blog.naver.com", b1["domainList"])
        self.assertEqual(b1["efficiencyScore"], 8.3)


# ---------------------------------------------------------------- v5 화면 렌더 회귀

class B5ResidualEnglishRenderTests(unittest.TestCase):
    """실서버 모드(영문 모델명)에서 처방전 화면의 사용자 노출 텍스트에 영문 모델명 0건."""

    @classmethod
    def setUpClass(cls):
        import app as app_module
        cls.app_module = app_module

    def setUp(self):
        self._old_key = os.environ.get("GENRANK_API_KEY")
        os.environ["GENRANK_API_KEY"] = "grk_test_only_not_real"
        self.app_module._live_cache.clear()
        self._tmpdir = tempfile.mkdtemp(prefix="gd_cache_")
        self._old_cache_dir = self.app_module.LIVE_CACHE_DIR
        self.app_module.LIVE_CACHE_DIR = self._tmpdir
        self._orig_live_client = self.app_module._live_client
        self.app_module._live_client = lambda: EnglishNameLiveClient()
        self.client = self.app_module.app.test_client()

    def tearDown(self):
        self.app_module._live_client = self._orig_live_client
        self.app_module._live_cache.clear()
        self.app_module.LIVE_CACHE_DIR = self._old_cache_dir
        shutil.rmtree(self._tmpdir, ignore_errors=True)
        if self._old_key is None:
            os.environ.pop("GENRANK_API_KEY", None)
        else:
            os.environ["GENRANK_API_KEY"] = self._old_key

    def test_live_rx_page_has_no_english_model_names(self):
        r = self.client.get("/rx/seoul-seocho/services-health-dental/81do-dental")
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        visible = visible_text(html)
        for en in ENGLISH_FULL_NAMES:
            self.assertNotIn(en, visible, f"노출: {en}")
        for ko in ("AI 브리핑", "AI 개요", "AI 탭"):
            self.assertIn(ko, visible, ko)
        m = re.search(r'<script type="application/json" id="rx-data">(.*?)</script>', html, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        self.assertEqual(payload["key"], "auto")
        for c in payload["candidates"]:
            self.assertEqual(c["surfaceShort"], KOREAN_SHORT_NAMES[c["surfaceId"]])
            self.assertNotIn(c["surfaceShort"], ENGLISH_FULL_NAMES)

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


class PageRenderTestsV5(unittest.TestCase):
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
        for path in ("/", "/rx/seoul-seocho/services-health-dental/81do-dental",
                     "/rx/seoul-gangnam/services-health-dermatology/bls",
                     "/rx/seoul-mapo/places-cafes/copea",
                     "/rx/seoul-seocho/services-health-dental/demo-oob-seocho",
                     "/rx/seoul-yongsan/services-health-dental/x",
                     "/q/seoul-seocho/services-health-dental", "/c/services-health-dental"):
            html = self._get(path)
            self.assertNotIn("NaN", html, path)
            self.assertNotIn("undefined", html, path)

    def test_rx_page_is_a_prescription_not_a_dashboard(self):
        html = self._get("/rx/seoul-seocho/services-health-dental/81do-dental")
        for needle in ("GEO 닥터 · 이번 주 AI 입소문 처방전", "이번 주 처방 — 딱 한 가지",
                       "ChatGPT", "자사 홈페이지", "문단 3줄",
                       "처방 유효기간", "복약 — 이번 주 3단계", "어디에", "무엇을", "재진",
                       "약사의 메모", "문진 — 이번 주에 쓸 수 있는 건?",
                       "출처: GenRank.com", "AI가 추천한 브랜드 순위입니다 (품질·판매 순위 아님)"):
            self.assertIn(needle, html, needle)
        # v4 대시보드 어휘(순위표·불일치 인덱스·레이더)는 화면에 없다
        for gone in ("AI 6곳 불일치 인덱스", "역전 시뮬레이터", "순위표"):
            self.assertNotIn(gone, html)
        # 복약 체크 3개 · 문진 칩 5개 · AI 칩 6개
        self.assertEqual(html.count('role="checkbox"'), 3)
        self.assertEqual(html.count("data-rx-key="), 5)
        self.assertEqual(html.count("data-rx-ai="), 6)
        m = re.search(r'<script type="application/json" id="rx-data">(.*?)</script>', html, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        self.assertEqual(len(payload["candidates"]), 11)
        self.assertEqual(payload["key"], "auto")
        self.assertEqual([c["key"] for c in payload["candidates"]][:5], ["auto", "official", "portal", "directory", "specialty"])
        self.assertEqual(payload["checklistIds"], ["dose", "faq", "recheck"])
        # 측정 주와 GenRank 링크가 데이터 옆에 있다
        self.assertIn("2026-52", html)
        self.assertIn("https://www.genrank.com/ko-kr/q/services-health-dental--seoul-seocho", html)
        self.assertIn("https://www.genrank.com/ko-kr/c/services-health-dental/r/seoul-seocho", html)
        self.assertRegex(html, r'href="https://www\.genrank\.com/ko-kr/e/[^"]+-seoul-seocho"')
        self.assertIn("https://www.genrank.com/ko-kr/sources", html)
        # v5.1: 원본 링크가 접힌 ‘처방 근거’ 밖 처방전 본문에 보이게 있다
        gr_row = re.search(r'<p class="rx-gr-row".*?</p>', html, re.S).group(0)
        self.assertIn("https://www.genrank.com/ko-kr/q/services-health-dental--seoul-seocho", gr_row)
        self.assertIn("https://www.genrank.com/ko-kr/c/services-health-dental/r/seoul-seocho", gr_row)
        self.assertIn("https://www.genrank.com/ko-kr/sources", gr_row)
        self.assertRegex(gr_row, r'href="https://www\.genrank\.com/ko-kr/e/[^"]+-seoul-seocho"')
        self.assertIn("https://www.genrank.com/methodology", html)
        # v5.1: 홈 첫 화면은 폼이 예시 처방전보다 먼저 온다
        home = self._get("/")
        self.assertTrue(home.index('id="rx-form"') < home.index('data-example="1"'))
        self.assertIn("매주 월요일 오전 9시, 새 측정 주가 공개된 직후", home)
        self.assertIn("응답이 늦어지면 8초 뒤", html)

    def test_rx_channel_and_ai_query_change_prescription(self):
        base = self._get("/rx/seoul-seocho/services-health-dental/81do-dental")
        portal = self._get("/rx/seoul-seocho/services-health-dental/81do-dental?can=portal")
        self.assertIn("AI 브리핑에 ", portal)
        self.assertIn("블로그·카페", portal)
        self.assertNotEqual(base, portal)
        ai = self._get("/rx/seoul-seocho/services-health-dental/81do-dental?ai=naver-ai-briefing")
        self.assertIn("지역 전문 사이트", ai)
        # selected 칩이 선택 상태로 렌더된다
        self.assertRegex(portal, r'data-rx-key="portal"[^>]*aria-pressed="true"')

    def test_home_has_example_prescription_and_form(self):
        html = self._get("/")
        for needle in ("AI 6곳의 추천은 매주 월요일 바뀝니다", "내 가게 처방전 받기", "예시 처방전",
                       "이번 주 처방 — 딱 한 가지", "복약 — 이번 주 3단계", "지역 · 업종 · 브랜드 3가지만",
                       "내 가게 처방전 받기 ↓", "data-example=\"1\"", 'id="rx-data"',
                       "https://www.genrank.com/ko-kr/q/services-health-dental--seoul-seocho",
                       "https://www.genrank.com/ko-kr/c/services-health-dental/r/seoul-seocho",
                       "요청이 20초를 넘기거나", "저장본으로 먼저 보기"):
            self.assertIn(needle, html, needle)
        # 홈에는 v4 시뮬레이터·불일치 카드가 없다
        self.assertNotIn('id="home-sim"', html)
        self.assertNotIn("AI 6곳 불일치 인덱스", html)
        self.assertIn('id="diagnosis-form"', html)
        self.assertIn('id="geo-index-data"', html)

    def test_exception_states(self):
        oob = self._get("/rx/seoul-seocho/services-health-dental/demo-oob-seocho")
        self.assertIn("순위권 밖", oob)
        self.assertIn("이번 주 처방 — 딱 한 가지", oob)
        unpub = self._get("/rx/seoul-yongsan/services-health-dental/x")
        self.assertIn("아직 공개 전이에요", unpub)
        self.assertIn("가까운 지역 보기", unpub)

    def test_legacy_urls_redirect_to_rx(self):
        for old in ("/diagnose", "/prescription", "/battle", "/share"):
            r = self.client.get(f"{old}/seoul-seocho/services-health-dental/81do-dental")
            self.assertEqual(r.status_code, 301, old)
            self.assertTrue(r.headers["Location"].endswith("/rx/seoul-seocho/services-health-dental/81do-dental"), r.headers["Location"])
        r = self.client.get("/battle/seoul-seocho/services-health-dental/81do-dental?surface=naver-ai-briefing")
        self.assertEqual(r.status_code, 301)
        self.assertIn("surface=naver-ai-briefing", r.headers["Location"])
        r = self.client.get("/battle/seoul-seocho/services-health-dental/81do-dental.md")
        self.assertEqual(r.status_code, 301)
        self.assertTrue(r.headers["Location"].endswith("/rx/seoul-seocho/services-health-dental/81do-dental.md"))

    def test_question_and_category_pages(self):
        q = self._get("/q/seoul-seocho/services-health-dental")
        self.assertIn("«서초 치과 추천해 줘»", q)
        self.assertIn("이번 주 6개 AI가 이 질문에 부른 곳", q)
        self.assertIn("ChatGPT", q)
        self.assertIn("이 질문의 이번 주 처방전 보기", q)
        self.assertIn("/rx/seoul-seocho/services-health-dental/81do-dental", q)
        c = self._get("/c/services-health-dental")
        self.assertIn("치과 처방전 예시", c)
        self.assertIn("서초구 치과", c)
        self.assertIn("/q/seoul-seocho/services-health-dental", c)
        self.assertIn("https://www.genrank.com/ko-kr/c/services-health-dental", c)

    def test_rx_md_and_api(self):
        r = self.client.get("/rx/seoul-seocho/services-health-dental/81do-dental.md")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/markdown", r.headers.get("Content-Type", ""))
        self.assertEqual(r.headers.get("Content-Type"), "text/markdown; charset=utf-8")
        md = r.get_data(as_text=True)
        self.assertIn("# GEO 닥터 이번 주 처방전 — 81도치과교정과치과의원", md)
        self.assertIn("## FAQ 3문항", md)
        self.assertIn("## 복약 — 이번 주 3단계", md)
        self.assertIn("출처: GenRank.com", md)
        self.assertIn("/rx/seoul-seocho/services-health-dental/81do-dental", md)
        rj = self.client.get("/api/rx/seoul-seocho/services-health-dental/81do-dental?can=portal")
        self.assertEqual(rj.status_code, 200)
        data = rj.get_json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["mode"], "demo")
        rx = data["rx"]
        for key in ("selected", "schedule", "checklist", "discoveries", "triage", "diagnosisLine", "links"):
            self.assertIn(key, rx)
        self.assertEqual(rx["selectedKey"], "portal")
        self.assertEqual(rx["selected"]["channelType"], "portal")
        self.assertEqual(len(rx["discoveries"]), 3)
        self.assertNotIn("NaN", json.dumps(data, ensure_ascii=False))
        # v4 호환 별칭
        alias = self.client.get("/api/battle/seoul-seocho/services-health-dental/81do-dental")
        self.assertEqual(alias.status_code, 200)
        self.assertEqual(alias.get_json()["rx"]["selectedKey"], "auto")

    def test_empty_result_snapshot_renders_empty_page(self):
        empty = {
            "weekLabel": "2026-52", "weekStart": "2026-12-20", "methodologyVersion": "v7.2",
            "isExample": False, "dataOrigin": "live-api",
            "region": {"id": "seoul-seocho", "nameKo": "서초구", "fullName": "서울 서초구"},
            "category": {"key": "services-health-dental", "nameKo": "치과"},
            "question": {"slug": "services-health-dental--seoul-seocho", "text": "서초 치과 추천해 줘", "gate": {"published": True}},
            "surfaces": [], "rankings": [], "responses": [], "extraBrands": [],
        }
        self.assertTrue(self.app_module._snapshot_is_empty(empty))
        self.assertFalse(self.app_module._snapshot_is_empty(load_pair("seoul-seocho__services-health-dental.json")))
        orig = self.app_module._resolve
        try:
            self.app_module._resolve = lambda region, category, brand, force_saved=False: {
                "ok": True, "mode": "live", "fallback": False, "error_code": None, "banner": "", "meta": self.app_module._meta(empty, "live"),
                "snapshot": empty, "unpublished": False, "empty": True, "brand_id": None, "diagnosis": None}
            r = self.client.get("/rx/seoul-seocho/services-health-dental/81do-dental")
            self.assertEqual(r.status_code, 200)
            html = r.get_data(as_text=True)
            self.assertIn("아직 이번 주 응답이 수집되지 않았어요", html)
            self.assertIn("빈 결과", html)
            self.assertNotIn("NaN", html)
        finally:
            self.app_module._resolve = orig


class LiveModeRenderTestsV5(unittest.TestCase):
    """GENRANK_API_KEY 가 있는 실서버 모드를 가짜 클라이언트로 앱 전체 검증한다."""

    @classmethod
    def setUpClass(cls):
        import app as app_module
        cls.app_module = app_module

    def setUp(self):
        self._old_key = os.environ.get("GENRANK_API_KEY")
        os.environ["GENRANK_API_KEY"] = "grk_test_only_not_real"
        self.app_module._live_cache.clear()
        self._tmpdir = tempfile.mkdtemp(prefix="gd_cache_")
        self._old_cache_dir = self.app_module.LIVE_CACHE_DIR
        self.app_module.LIVE_CACHE_DIR = self._tmpdir
        self._orig_live_client = self.app_module._live_client
        self.fake = RealSchemaLiveClient()
        self.app_module._live_client = lambda: self.fake
        self.client = self.app_module.app.test_client()

    def tearDown(self):
        self.app_module._live_client = self._orig_live_client
        self.app_module._live_cache.clear()
        self.app_module.LIVE_CACHE_DIR = self._old_cache_dir
        shutil.rmtree(self._tmpdir, ignore_errors=True)
        if self._old_key is None:
            os.environ.pop("GENRANK_API_KEY", None)
        else:
            os.environ["GENRANK_API_KEY"] = self._old_key

    def test_live_rx_renders_and_rounds_scores(self):
        r = self.client.get("/rx/seoul-seocho/services-health-dental/81do-dental")
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        self.assertNotIn("NaN", html)
        self.assertNotIn("undefined", html)
        for raw in ("10.317", "10.717", "39.543", "31.06", "21.28"):
            self.assertNotIn(raw, html)
        self.assertIn("10.3점", html)
        self.assertIn("AI 브리핑", html)
        self.assertIn("AI 개요", html)
        self.assertIn("AI 탭", html)
        self.assertIn("이번 주 처방 — 딱 한 가지", html)

    def test_live_share_card_png_renders(self):
        r = self.client.get("/share-card/seoul-seocho/services-health-dental/81do-dental.png?ratio=og")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers.get("Content-Type"), "image/png")
        from PIL import Image
        im = Image.open(io.BytesIO(r.data))
        self.assertEqual(im.size, (1200, 630))
        r2 = self.client.get("/share-card/seoul-seocho/services-health-dental/81do-dental.png?ratio=square")
        im2 = Image.open(io.BytesIO(r2.data))
        self.assertEqual(im2.size, (1080, 1080))

    def test_live_cache_shared_between_brand_id_and_brand_name(self):
        r1 = self.client.get("/api/rx/seoul-seocho/services-health-dental/81do-dental")
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(self.fake.count("/models"), 1)
        quoted = urllib.parse.quote("81도치과교정과치과의원")
        r2 = self.client.get(f"/api/rx/seoul-seocho/services-health-dental/{quoted}")
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(self.fake.count("/models"), 1)
        self.assertEqual(r2.get_json()["rx"]["brand"]["name"], "81도치과교정과치과의원")
        for p, pr in self.fake.calls:
            if "region_id" in pr:
                self.assertEqual(pr["region_id"], UUID_SEOCHO, p)
        # 디스크에도 측정 주 이름으로 저장된다
        files = os.listdir(self._tmpdir)
        self.assertEqual(len(files), 1)
        self.assertTrue(files[0].endswith("__2026-12-20.json") or files[0].endswith("__2026-52.json"), files)

    def test_disk_cache_reused_and_refreshed(self):
        r1 = self.client.get("/api/rx/seoul-seocho/services-health-dental/81do-dental")
        self.assertEqual(r1.status_code, 200)
        calls_after_first = len(self.fake.calls)
        # 메모리 캐시를 비워도 디스크 저장본(5분 이내)으로 API 를 다시 부르지 않는다
        self.app_module._live_cache.clear()
        r2 = self.client.get("/api/rx/seoul-seocho/services-health-dental/81do-dental")
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(len(self.fake.calls), calls_after_first)
        # 저장본이 오래되면(5분 초과) 다시 불러 갱신한다
        f = os.path.join(self._tmpdir, os.listdir(self._tmpdir)[0])
        old = os.path.getmtime(f) - 3600
        os.utime(f, (old, old))
        self.app_module._live_cache.clear()
        r3 = self.client.get("/api/rx/seoul-seocho/services-health-dental/81do-dental")
        self.assertEqual(r3.status_code, 200)
        self.assertGreater(len(self.fake.calls), calls_after_first)

    def test_live_fallback_uses_saved_snapshot_then_demo(self):
        class RateLimitedClient:
            def get(self, path, params=None):
                raise GenRankError("Too Many Requests", status=429, code="RATE_LIMITED")

        # 저장본이 있으면 마지막 저장 실측 스냅샷으로 보여 준다
        self.client.get("/api/rx/seoul-seocho/services-health-dental/81do-dental")
        f = os.path.join(self._tmpdir, os.listdir(self._tmpdir)[0])
        old = os.path.getmtime(f) - 3600
        os.utime(f, (old, old))
        self.app_module._live_cache.clear()
        self.app_module._live_client = lambda: RateLimitedClient()
        r = self.client.get("/api/rx/seoul-seocho/services-health-dental/81do-dental")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertEqual(data["mode"], "live")
        self.assertTrue(data["meta"].get("saved"))
        self.assertIn("RATE_LIMITED", data["meta"]["banner"])
        self.assertIn("저장해 둔 실측 스냅샷", data["meta"]["banner"])
        # 저장본도 없으면(다른 브랜드 키) 데모 스냅샷으로 폴백한다
        self.app_module._live_cache.clear()
        r2 = self.client.get("/api/rx/seoul-gangnam/services-health-dermatology/bls")
        self.assertEqual(r2.status_code, 200)
        data2 = r2.get_json()
        self.assertEqual(data2["mode"], "live_fallback")
        self.assertIn("RATE_LIMITED", data2["meta"]["banner"])

    def test_saved_query_skips_live_api(self):
        r = self.client.get("/rx/seoul-seocho/services-health-dental/81do-dental?saved=1")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(self.fake.calls), 0)
        self.assertIn("이번 주 처방 — 딱 한 가지", r.get_data(as_text=True))


class GenRankLinkAndSeoTestsV5(unittest.TestCase):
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

    def test_entity_slug_matches_genrank_url_rule(self):
        from geo_doctor.links import entity_url, entity_slug, question_url, region_category_url
        self.assertEqual(entity_slug("81도치과교정과치과의원"), "81도치과교정과치과의원")
        self.assertEqual(entity_slug("BLS의원 본점"), "bls의원-본점")
        self.assertEqual(entity_url("BLS의원 본점", "seoul-gangnam"),
                         "https://www.genrank.com/ko-kr/e/bls%EC%9D%98%EC%9B%90-%EB%B3%B8%EC%A0%90-seoul-gangnam")
        self.assertEqual(question_url("services-health-dental--seoul-seocho"),
                         "https://www.genrank.com/ko-kr/q/services-health-dental--seoul-seocho")
        self.assertEqual(region_category_url("services-health-dental", "seoul-seocho"),
                         "https://www.genrank.com/ko-kr/c/services-health-dental/r/seoul-seocho")

    def test_og_and_twitter_meta_on_all_pages(self):
        for path in ("/", "/rx/seoul-seocho/services-health-dental/81do-dental",
                     "/rx/seoul-gangnam/services-health-dermatology/bls",
                     "/q/seoul-seocho/services-health-dental", "/c/services-health-dental"):
            html = self._get(path)
            self.assertIn('property="og:title"', html, path)
            self.assertIn('property="og:description"', html, path)
            self.assertIn('property="og:image"', html, path)
            self.assertIn('name="twitter:card" content="summary_large_image"', html, path)
            m = re.search(r'<meta property="og:image" content="(https?://[^"]+)"', html)
            self.assertIsNotNone(m, path)
            if path.startswith("/rx/"):
                self.assertIn("/share-card/", m.group(1))
                self.assertIn(".png", m.group(1))
                self.assertNotEqual(m.group(1), self._get("/q/seoul-seocho/services-health-dental").split('property="og:image" content="')[1].split('"')[0])
            self.assertIn("application/ld+json", html, path)
            self.assertIn('<link rel="canonical"', html, path)
            self.assertRegex(html, r"<title>[^<]+</title>")
            self.assertRegex(html, r'<meta name="description" content="[^"]{20,}"')

    def test_page_meta_is_page_specific(self):
        paths = ["/", "/rx/seoul-seocho/services-health-dental/81do-dental",
                 "/rx/seoul-gangnam/services-health-dermatology/bls",
                 "/q/seoul-seocho/services-health-dental", "/c/services-health-dental"]
        titles, descs = [], []
        for p in paths:
            h = self._get(p)
            titles.append(re.search(r"<title>(.*?)</title>", h, re.S).group(1).strip())
            descs.append(re.search(r'<meta name="description" content="([^"]+)"', h).group(1))
        self.assertEqual(len(set(titles)), len(paths), titles)
        self.assertEqual(len(set(descs)), len(paths), descs)
        self.assertIn("81도치과교정과치과의원", titles[1])
        self.assertIn("ChatGPT", titles[1])
        self.assertIn("BLS의원 본점", titles[2])
        self.assertIn("서초 치과 추천해 줘", titles[3])
        self.assertIn("치과", titles[4])

    def test_og_image_route_serves_png_1200x630(self):
        from PIL import Image
        r = self.client.get("/og-image.png")
        self.assertEqual(r.status_code, 200)
        im = Image.open(io.BytesIO(r.data))
        self.assertEqual(im.size, (1200, 630))

    def test_robots_and_sitemap(self):
        robots = self._get("/robots.txt")
        self.assertIn("Sitemap:", robots)
        sitemap = self._get("/sitemap.xml")
        for p in ("/rx/seoul-seocho/services-health-dental/81do-dental",
                  "/q/seoul-seocho/services-health-dental", "/c/services-health-dental", "/rx/seoul-mapo/places-cafes/copea"):
            self.assertIn(p, sitemap, p)

    def test_brand_category_question_addresses_are_distinct_routes(self):
        # 브랜드 · 카테고리 · 질문마다 따로 열리는 주소가 라우팅 코드에 있다
        src = open(os.path.join(ROOT, "app.py"), encoding="utf-8").read()
        for rule in ('@app.get("/rx/<region>/<category>/<brand>")', '@app.get("/q/<region>/<category>")',
                     '@app.get("/c/<category>")', '@app.get("/rx/<region>/<category>/<brand>.md")'):
            self.assertIn(rule, src, rule)
        # 세 주소가 실제로 서로 다른 화면을 연다
        self.assertIn("처방전", self._get("/rx/seoul-seocho/services-health-dental/81do-dental"))
        self.assertIn("질문", self._get("/q/seoul-seocho/services-health-dental"))
        self.assertIn("업종", self._get("/c/services-health-dental"))

    def test_calendar_ics_has_deadline_and_recheck_events(self):
        r = self.client.get("/calendar/seoul-seocho/services-health-dental/81do-dental.ics")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers.get("Content-Type"), "text/calendar; charset=utf-8")
        body = r.get_data(as_text=True)
        self.assertEqual(body.count("BEGIN:VEVENT"), 2)
        self.assertIn("[GEO 닥터] 이번 주 처방 반영 마감", body)
        self.assertIn("[GEO 닥터] 재진", body)
        self.assertIn("출처: GenRank.com", body)
        self.assertIn("/rx/seoul-seocho/services-health-dental/81do-dental", body)
        self.assertIn("DTSTART:", body)
        self.assertIn("BEGIN:VALARM", body)

    def test_home_form_submits_to_rx_route(self):
        src = open(os.path.join(ROOT, "static", "js", "app.js"), encoding="utf-8").read()
        self.assertIn('"/rx/" + encodeURIComponent(state.region)', src)
        self.assertIn("저장본으로 보기", src)
        self.assertIn("geodoctor:rx:v1:", src)
        self.assertIn("geodoctor:visit:v1:", src)
        self.assertIn("navigator.share", src)
        self.assertIn("window.print()", src)


class V4BattleMathTests(unittest.TestCase):
    """v4 계산(역전 타깃·레버리지·불일치·브리프)은 v5 처방전의 입력으로 그대로 유지된다."""

    @classmethod
    def setUpClass(cls):
        cls.seocho = derive_diagnosis(load_pair("seoul-seocho__services-health-dental.json"), "81do-dental")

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
        self.assertEqual(opts["AI 탭"]["projected1"], 11.0)
        self.assertTrue(all(o["beatsAt1"] for o in self.seocho["battle"]["options"]))

    def test_disagreement_index(self):
        dis = self.seocho["disagreement"]
        self.assertEqual(dis["unionCount"], 32)
        self.assertEqual(dis["oneAiOnlyCount"], 28)
        self.assertEqual(dis["disagreementPct"], 88)
        self.assertEqual(dis["consensus3Count"], 3)
        self.assertEqual(dis["avgOutsidePct"], 61.5)
        self.assertEqual(dis["ourWeekCount"], 0)
        self.assertEqual(dis["mostBiased"]["shortName"], "Gemini")

    def test_weekly_brief_content(self):
        brief = build_weekly_brief(self.seocho)
        self.assertEqual(brief["surfaceShort"], "ChatGPT")
        self.assertEqual(brief["channelLabel"], "자사 홈페이지")
        self.assertIn("jsdent.quv.kr", brief["domainList"])
        self.assertEqual(brief["projectedScore"], 11.5)
        self.assertTrue(brief["beatsTarget"])
        self.assertIn("역전 예상", brief["verdict"])
        self.assertIn("12위 → 10위", brief["rankLine"])
        self.assertNotIn("[", brief["paragraph"])
        self.assertEqual(len(brief["faq"]), 3)
        self.assertIn("서초 치과 추천해 줘", brief["faq"][0]["q"])
        self.assertIn("09:00 KST", brief["checkLabel"])
        brief2 = build_weekly_brief(self.seocho, "naver-ai-briefing", 1)
        self.assertEqual(brief2["channelLabel"], "지역 전문 사이트")
        self.assertIn("dentstat.com", brief2["domainList"])
        self.assertEqual(brief2["projectedScore"], 12.4)

    def test_other_pairs_battle(self):
        g = derive_diagnosis(load_pair("seoul-gangnam__services-health-dermatology.json"), "bls")
        m = derive_diagnosis(load_pair("seoul-mapo__places-cafes.json"), "copea")
        self.assertEqual(g["battle"]["target"]["surfaceShort"], "AI 브리핑")
        self.assertEqual(g["battle"]["target"]["channelLabel"], "포털")
        self.assertEqual(g["battle"]["target"]["projectedRank1"], 5)
        self.assertEqual(g["disagreement"]["disagreementPct"], 89)
        self.assertEqual(m["battle"]["target"]["surfaceShort"], "AI 브리핑")
        self.assertEqual(m["disagreement"]["disagreementPct"], 95)
        self.assertIn("blog.naver.com", m["battle"]["target"]["topDomains"][0]["domain"])


if __name__ == "__main__":
    unittest.main()
