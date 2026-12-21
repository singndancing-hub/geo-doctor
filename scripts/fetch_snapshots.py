#!/usr/bin/env python3
"""GenRank API v2에서 큐레이션 지역×업종 스냅샷을 새로 받아 data/snapshots/ko/{weekLabel}/ 에 저장한다.

- 실행 위치: 서버(또는 운영자 PC). GENRANK_API_KEY 환경변수가 필요하다.
- 브라우저에서는 절대 실행하지 않는다(키 노출 방지 · API에 CORS 헤더 없음).
- 사용 예: GENRANK_API_KEY=... python3 scripts/fetch_snapshots.py
           GENRANK_API_KEY=... python3 scripts/fetch_snapshots.py --week 2026-12-27
- 권장 실행 시각: 월요일 오전(KST). 일요일 KST에는 기본 한도가 낮으므로 대량 갱신을 피한다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from geo_doctor.genrank_client import GenRankClient, GenRankError  # noqa: E402
from geo_doctor.live import build_snapshot_from_api  # noqa: E402

KST = timezone(timedelta(hours=9))

CURATED = [
    {"region": "seoul-seocho", "category": "services-health-dental", "brand_name": "81도치과교정과치과의원"},
    {"region": "seoul-gangnam", "category": "services-health-dermatology", "brand_name": "BLS의원 본점"},
    {"region": "seoul-mapo", "category": "places-cafes", "brand_name": "코페아 신드롬"},
]


def index_from_pairs(pairs: dict[str, dict]) -> dict:
    first = next(iter(pairs.values()))
    regions: dict[str, dict] = {}
    categories: dict[str, dict] = {}
    brands: list[dict] = []
    for pair_key, pair in pairs.items():
        reg, cat = pair["region"], pair["category"]
        published = pair.get("published", True) and (pair.get("question") or {}).get("gate", {}).get("published", True)
        r = regions.setdefault(reg["id"], {"id": reg["id"], "slug": reg["slug"], "nameKo": reg["nameKo"],
                                           "fullName": reg.get("fullName", reg["nameKo"]), "level": reg["level"],
                                           "parentId": reg["parentId"], "leaves": []})
        r["leaves"].append({"key": cat["key"], "categoryName": cat["nameKo"], "published": published, "pairKey": pair_key})
        categories.setdefault(cat["key"], {"key": cat["key"], "nameKo": cat["nameKo"], "questions": cat.get("questions"),
                                           "regionalQuestions": cat.get("regionalQuestions"), "brands": cat.get("brands"), "published": True})
        if not published:
            continue
        main_rows = [x for x in pair.get("rankings") or [] if x["id"] == pair.get("ourBrandId") or x.get("rank") in (1, 10)]
        main_rows.sort(key=lambda x: (0 if x["id"] == pair.get("ourBrandId") else 1, x.get("rank") or 999))
        for row in main_rows:
            brands.append({"id": row["id"], "slug": row["id"], "name": row["name"], "regionId": reg["id"],
                           "categoryKey": cat["key"], "pairKey": pair_key, "rank": row.get("rank"), "score": row.get("score"),
                           "mentions4w": row.get("mentions4w"), "isDemoBrand": False, "isPrimary": row["id"] == pair.get("ourBrandId"),
                           "badge": "우리 브랜드 예시" if row["id"] == pair.get("ourBrandId") else f"{row.get('rank')}위"})
        for eb in pair.get("extraBrands") or []:
            brands.append({"id": eb["id"], "slug": eb.get("slug", eb["id"]), "name": eb["name"], "regionId": reg["id"],
                           "categoryKey": cat["key"], "pairKey": pair_key, "rank": eb.get("rank"), "score": eb.get("score"),
                           "mentions4w": eb.get("mentions4w"), "isDemoBrand": True, "isPrimary": False, "badge": eb.get("badge", "예시")})
    return {"weekStart": first.get("weekStart"), "weekLabel": first.get("weekLabel"), "weekDate": first.get("weekStart"),
            "methodologyVersion": first.get("methodologyVersion"), "source": "GenRank.com",
            "stats": {"models": len(first.get("surfaces") or []), "regions": 75, "categories": 561, "questions": 6549, "weeklyAsks": 39294},
            "regions": list(regions.values()), "categories": list(categories.values()), "brands": brands, "pairs": list(pairs.keys())}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--week", default=None, help="주 시작일(일요일 YYYY-MM-DD). 생략 시 최신 완료 주")
    ap.add_argument("--out-root", default=os.path.join(ROOT, "data", "snapshots", "ko"))
    args = ap.parse_args()
    key = (os.environ.get("GENRANK_API_KEY") or "").strip()
    if not key:
        print("GENRANK_API_KEY 환경변수가 없습니다. 서버 환경에서 키를 설정한 뒤 다시 실행하세요.", file=sys.stderr)
        return 2
    client = GenRankClient(key)
    pairs: dict[str, dict] = {}
    for c in CURATED:
        try:
            snap = build_snapshot_from_api(client, c["region"], c["category"], brand_name=c["brand_name"], week=args.week)
        except GenRankError as e:
            print(f"[skip] {c['region']} {c['category']}: {e.code or e.status}", file=sys.stderr)
            continue
        if snap.get("published") is False:
            print(f"[skip] {c['region']} {c['category']}: 게시 전", file=sys.stderr)
            continue
        pairs[f"{c['region']}__{c['category']}"] = snap
        print(f"[ok] {c['region']}__{c['category']} week={snap['weekLabel']} our={snap['ourBrandId']}")
    if not pairs:
        print("수집된 스냅샷이 없습니다.", file=sys.stderr)
        return 1
    first = next(iter(pairs.values()))
    week_label = first["weekLabel"]
    out_dir = os.path.join(args.out_root, week_label)
    os.makedirs(os.path.join(out_dir, "pairs"), exist_ok=True)
    for key_name, snap in pairs.items():
        with open(os.path.join(out_dir, "pairs", f"{key_name}.json"), "w", encoding="utf-8") as f:
            json.dump(snap, f, ensure_ascii=False, indent=2)
    idx = index_from_pairs(pairs)
    with open(os.path.join(out_dir, "index.json"), "w", encoding="utf-8") as f:
        json.dump(idx, f, ensure_ascii=False, indent=2)
    manifest = {"schemaVersion": "geo-doctor-1", "generatedAt": datetime.now(KST).isoformat(timespec="seconds"),
                "source": "GenRank.com", "language": "ko",
                "latest": {"weekStart": first["weekStart"], "weekLabel": week_label, "methodologyVersion": first["methodologyVersion"]},
                "dataOrigin": "live-api", "pairs": list(pairs.keys()), "files": {}}
    rels = ["index.json"] + [f"pairs/{k}.json" for k in pairs]
    for rel in rels:
        p = os.path.join(out_dir, rel)
        manifest["files"][rel] = {"sha256": hashlib.sha256(open(p, "rb").read()).hexdigest(), "bytes": os.path.getsize(p)}
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print(f"저장 완료: {out_dir} (API 호출 {client.requests_made}건)")
    print("앱이 새 주차를 읽게 하려면 geo_doctor/snapshots.py 의 BASE_DIR 를 새 폴더로 바꾸거나(기본 2026-52), 운영 배포에서 교체하세요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
