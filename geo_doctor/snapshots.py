"""정적 스냅샷 로더(데모 모드·라이브 폴백)."""
from __future__ import annotations

import hashlib
import json
import os
import threading

BASE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "snapshots", "ko", "2026-52")


class SnapshotError(Exception):
    pass


class SnapshotStore:
    def __init__(self, base_dir: str | None = None):
        self.base_dir = base_dir or BASE_DIR
        self._lock = threading.Lock()
        self._pairs: dict[str, dict] = {}
        self._manifest: dict | None = None
        self._index: dict | None = None

    @staticmethod
    def pair_key(region: str, category: str) -> str:
        return f"{region}__{category}"

    def manifest(self) -> dict:
        if self._manifest is None:
            with open(os.path.join(self.base_dir, "manifest.json"), encoding="utf-8") as f:
                self._manifest = json.load(f)
        return self._manifest

    def verify_manifest(self) -> tuple[bool, list[str]]:
        errors = []
        manifest = self.manifest()
        for rel, meta in (manifest.get("files") or {}).items():
            p = os.path.join(self.base_dir, rel)
            if not os.path.exists(p):
                errors.append(f"missing: {rel}")
                continue
            sha = hashlib.sha256(open(p, "rb").read()).hexdigest()
            if sha != meta.get("sha256"):
                errors.append(f"sha mismatch: {rel}")
        return (len(errors) == 0), errors

    def index(self) -> dict:
        if self._index is None:
            with open(os.path.join(self.base_dir, "index.json"), encoding="utf-8") as f:
                self._index = json.load(f)
        return self._index

    def pairs(self) -> dict[str, dict]:
        if not self._pairs:
            pdir = os.path.join(self.base_dir, "pairs")
            for name in sorted(os.listdir(pdir)):
                if name.endswith(".json"):
                    with open(os.path.join(pdir, name), encoding="utf-8") as f:
                        self._pairs[name[:-5]] = json.load(f)
        return self._pairs

    def get_pair(self, region: str, category: str) -> dict | None:
        key = self.pair_key(region, category)
        pairs = self.pairs()
        if key in pairs:
            return pairs[key]
        # slug 별칭 허용: region/category 를 id 또는 slug 로 받는다
        for pair in pairs.values():
            r = pair.get("region") or {}
            c = pair.get("category") or {}
            if region in (r.get("id"), r.get("slug")) and category in (c.get("key"),):
                return pair
        return None

    def is_unpublished(self, pair: dict) -> bool:
        if pair.get("published") is False:
            return True
        q = pair.get("question") or {}
        return (q.get("gate") or {}).get("published") is False

    def resolve_brand_id(self, pair: dict, brand: str | None) -> str | None:
        if not brand:
            return pair.get("ourBrandId")
        for r in pair.get("rankings") or []:
            if brand in (r.get("id"), r.get("slug"), r.get("name")):
                return r["id"]
        for b in pair.get("extraBrands") or []:
            if brand in (b.get("id"), b.get("slug"), b.get("name")):
                return b["id"]
        if brand == pair.get("ourBrandId"):
            return brand
        return None

    def brand_name(self, region: str, category: str, brand: str | None) -> str | None:
        pair = self.get_pair(region, category)
        if not pair:
            return None
        bid = self.resolve_brand_id(pair, brand)
        for r in pair.get("rankings") or []:
            if r["id"] == bid:
                return r["name"]
        for b in pair.get("extraBrands") or []:
            if b["id"] == bid:
                return b["name"]
        return None

    def index_brands_for(self, region: str, category: str) -> list[dict]:
        idx = self.index()
        return [b for b in idx.get("brands", []) if b["regionId"] == region and b["categoryKey"] == category]


_store: SnapshotStore | None = None


def get_store() -> SnapshotStore:
    global _store
    if _store is None:
        _store = SnapshotStore()
    return _store
