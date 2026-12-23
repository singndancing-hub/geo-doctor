#!/usr/bin/env python3
"""실제 로컬 서버에 Playwright(Chromium)로 접속해 v5 화면을 캡처하고 콘솔 에러 0건을 검증한다.

실행: (서버를 띄운 상태에서) python3 scripts/screenshots.py [base_url]
결과: screenshots/*.png · verify_screens.json
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request

os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "/workspace/.cache/ms-playwright")

from playwright.sync_api import sync_playwright  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = os.path.join(ROOT, "screenshots")
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5000"

PAGES = [
    # name, path, viewport, full
    ("01_home_mobile", "/", (390, 844), True),
    ("02_rx_mobile", "/rx/seoul-seocho/services-health-dental/81do-dental", (390, 844), True),
    ("03_rx_desktop", "/rx/seoul-seocho/services-health-dental/81do-dental", (1440, 900), False),
    ("04_question_mobile", "/q/seoul-seocho/services-health-dental", (390, 844), True),
    ("05_category_desktop", "/c/services-health-dental", (1440, 900), False),
    ("06_rx_portal_mobile", "/rx/seoul-seocho/services-health-dental/81do-dental?can=portal", (390, 844), False),
    ("07_rx_oob_mobile", "/rx/seoul-seocho/services-health-dental/demo-oob-seocho", (390, 844), False),
    ("08_unpublished_mobile", "/rx/seoul-yongsan/services-health-dental/x", (390, 844), False),
    ("15_rx_gangnam_mobile", "/rx/seoul-gangnam/services-health-dermatology/bls", (390, 844), False),
    ("16_rx_mapo_mobile", "/rx/seoul-mapo/places-cafes/copea", (390, 844), False),
    ("17_home_desktop", "/", (1440, 900), False),
    ("18_rx_desktop_full", "/rx/seoul-seocho/services-health-dental/81do-dental", (1440, 900), True),
]


def main() -> int:
    os.makedirs(SHOTS, exist_ok=True)
    report = {"base_url": BASE, "pages": {}, "interactions": {},
              "total_console_errors": 0, "total_page_errors": 0, "total_nan_undefined": 0,
              "total_english_model_names": 0, "failed_requests": []}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for name, path, (w, h), take_full in PAGES:
            ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=1, locale="ko-KR")
            page = ctx.new_page()
            console_errors, page_errors, failed = [], [], []
            page.on("console", lambda msg, ce=console_errors: ce.append(msg.text) if msg.type == "error" else None)
            page.on("pageerror", lambda exc, pe=page_errors: pe.append(str(exc)))
            page.on("requestfailed", lambda req, f=failed: f.append(f"{req.url} :: {req.failure}"))
            resp = page.goto(BASE + path, wait_until="networkidle", timeout=45000)
            page.wait_for_timeout(400)
            overflow = page.evaluate("() => ({sw: document.documentElement.scrollWidth, iw: window.innerWidth})")
            dom_check = page.evaluate("() => { const t = document.body.innerText || ''; return {nan: (t.match(/NaN/g) || []).length, undef: (t.match(/undefined/g) || []).length, english: (t.match(/Naver AI Briefing|Google AI Overview|Naver AI Mode|GPT-6 Luna|Claude Haiku 5.5|Gemini 3.5 Flash-Lite/g) || []).length}; }")
            vp_path = os.path.join(SHOTS, f"{name}_{w}x{h}.png")
            page.screenshot(path=vp_path, full_page=False)
            full_path = None
            if take_full:
                full_path = os.path.join(SHOTS, f"{name}_full.png")
                page.screenshot(path=full_path, full_page=True)
            report["pages"][name] = {
                "path": path, "status": resp.status if resp else None, "viewport": [w, h],
                "screenshot": os.path.relpath(vp_path, ROOT),
                "full_screenshot": os.path.relpath(full_path, ROOT) if full_path else None,
                "console_errors": console_errors, "page_errors": page_errors, "request_failed": failed,
                "horizontal_overflow": overflow["sw"] > overflow["iw"] + 1,
                "scroll_width": overflow["sw"], "inner_width": overflow["iw"],
                "has_source_line": page.locator("text=출처: GenRank.com").count() > 0,
                "has_disclaimer": page.locator("text=AI가 추천한 브랜드 순위입니다 (품질·판매 순위 아님)").count() > 0,
                "nan_count": dom_check["nan"], "undefined_count": dom_check["undef"],
                "has_nan_or_undefined": bool(dom_check["nan"] or dom_check["undef"]),
                "english_model_name_count": dom_check["english"],
                "has_english_model_name": bool(dom_check["english"]),
            }
            report["total_nan_undefined"] += dom_check["nan"] + dom_check["undef"]
            report["total_english_model_names"] += dom_check["english"]
            report["total_console_errors"] += len(console_errors)
            report["total_page_errors"] += len(page_errors)
            report["failed_requests"].extend(failed)
            ctx.close()

        # ---------- 상호작용 1: 홈 — 빠른 예시 칩 → 강남 피부과 선택 → CTA → /rx 이동 ----------
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
        page = ctx.new_page()
        errors = []
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(BASE + "/", wait_until="networkidle")
        page.locator('[data-example][data-region="seoul-gangnam"]').click()
        page.wait_for_timeout(200)
        brand_val = page.locator('[data-value="brand"]').inner_text()
        cat_val = page.locator('[data-value="category"]').inner_text()
        page.locator("#diagnose-cta").click()
        page.wait_for_url("**/rx/seoul-gangnam/services-health-dermatology/**", timeout=15000)
        page.wait_for_load_state("networkidle")
        report["interactions"]["home_example_to_rx"] = {
            "ok": ("피부과" in cat_val) and ("BLS" in brand_val) and "/rx/seoul-gangnam/services-health-dermatology/" in page.url
                  and page.locator("#rx-headline").count() == 1,
            "brand_field": brand_val, "category_field": cat_val, "url_after": page.url, "console_errors": errors,
        }
        # 홈 시트: 지역 시트 열고 검색
        page.goto(BASE + "/", wait_until="networkidle")
        page.locator("#region-btn").click()
        page.wait_for_timeout(150)
        sheet_open = page.locator("#sheet-region").is_visible()
        page.fill("#sheet-region-search", "마포")
        page.wait_for_timeout(150)
        items = page.locator("#sheet-region-list .sheet-item").count()
        page.locator("#sheet-region-list .sheet-item").first.click()
        page.wait_for_timeout(200)
        region_val = page.locator('[data-value="region"]').inner_text()
        brand_after = page.locator('[data-value="brand"]').inner_text()
        report["interactions"]["home_region_sheet"] = {
            "ok": sheet_open and items == 1 and "마포" in region_val and "코페아" in brand_after,
            "sheet_open": sheet_open, "search_items": items, "region_value": region_val, "brand_value": brand_after,
            "console_errors": errors,
        }
        ctx.close()

        # ---------- 상호작용 2: 처방전 문진 — 쓸 수 있는 채널(블로그·카페) → 처방 즉시 변경 ----------
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
        page = ctx.new_page()
        errors = []
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(BASE + "/rx/seoul-seocho/services-health-dental/81do-dental", wait_until="networkidle")
        before_channel = page.locator("#rx-head-channel").inner_text()
        before_snippet = page.locator("#rx-snippet").inner_text()
        page.locator('[data-rx-key="portal"]').click()
        page.wait_for_timeout(250)
        after_surface = page.locator("#rx-head-surface").inner_text()
        after_channel = page.locator("#rx-head-channel").inner_text()
        after_headline = page.locator("#rx-headline").inner_text()
        after_snippet = page.locator("#rx-snippet").inner_text()
        after_domain = page.locator("#rx-step-domain").inner_text()
        after_copy = page.locator("#rx-copy-text").input_value()
        after_url = page.url
        page.locator('[data-rx-ai="naver-ai-briefing"]').click()
        page.wait_for_timeout(200)
        ai_surface = page.locator("#rx-head-surface").inner_text()
        ai_channel = page.locator("#rx-head-channel").inner_text()
        page.screenshot(path=os.path.join(SHOTS, "19_rx_triage_switched_mobile_390x844.png"), full_page=False)
        report["interactions"]["rx_triage_switch"] = {
            "ok": before_channel == "자사 홈페이지" and after_surface == "AI 브리핑" and after_channel == "블로그·카페"
                  and "AI 브리핑에 블로그·카페 문단 3줄" in after_headline
                  and after_snippet != before_snippet and "blog.naver.com" in after_snippet and "blog.naver.com" in after_domain
                  and "■ 이번 주 처방: AI 브리핑에 블로그·카페 문단 3줄" in after_copy
                  and "can=portal" in after_url and ai_surface == "AI 브리핑" and ai_channel == "지역 전문 사이트",
            "before_channel": before_channel, "after_headline": after_headline, "after_domain": after_domain,
            "after_url": after_url, "ai_switch": f"{ai_surface} × {ai_channel}", "console_errors": errors,
        }
        ctx.close()

        # ---------- 상호작용 3: 복약 체크 localStorage + 새로고침 유지 + 처방전 복사 ----------
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR", permissions=["clipboard-read", "clipboard-write"])
        page = ctx.new_page()
        errors = []
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(BASE + "/rx/seoul-seocho/services-health-dental/81do-dental", wait_until="networkidle")
        status_before = page.locator("#rx-med-status").inner_text()
        page.locator('[data-med="dose"]').click()
        page.wait_for_timeout(200)
        status_after = page.locator("#rx-med-status").inner_text()
        page.reload(wait_until="networkidle")
        status_reload = page.locator("#rx-med-status").inner_text()
        checked = page.locator('[data-med="dose"]').get_attribute("aria-checked")
        stored = page.evaluate("() => localStorage.getItem('geodoctor:rx:v1:2026-52-SEOCHO-172')")
        report["interactions"]["rx_med_check"] = {
            "ok": "0/3" in status_before and "1/3" in status_after and "1/3" in status_reload and checked == "true" and stored is not None and '"dose":true' in stored,
            "status": status_reload, "persisted": ("1/3" in status_reload), "aria_checked": checked, "console_errors": errors,
        }
        page.locator('[data-copy-text="rx-copy-text"]').click()
        page.wait_for_timeout(350)
        toast = page.locator("#toast").inner_text()
        try:
            copied = page.evaluate("navigator.clipboard.readText()")
        except Exception:
            copied = ""
        report["interactions"]["rx_copy"] = {
            "ok": ("복사" in toast) and "[GEO 닥터 — 이번 주 AI 입소문 처방전]" in copied and "[복약 — 이번 주 3단계]" in copied,
            "toast": toast, "copied_head": copied[:120], "console_errors": errors,
        }
        ctx.close()

        # ---------- 상호작용 4: 재진 — 지난 방문(이전 측정 주) 기록이 있으면 비교 문구 ----------
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
        page = ctx.new_page()
        errors = []
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(BASE + "/rx/seoul-seocho/services-health-dental/81do-dental", wait_until="networkidle")
        page.evaluate("""() => localStorage.setItem('geodoctor:visit:v1:seoul-seocho|services-health-dental|81do-dental',
            JSON.stringify({weekLabel:'2026-51', rank:15, score:8.0, mentions4w:3, ourWeekAi:1, at:'2026-12-16T09:00:00Z'}))""")
        page.reload(wait_until="networkidle")
        revisit_visible = page.locator("#rx-revisit").is_visible()
        revisit_text = page.locator("#rx-revisit").inner_text()
        recent = page.evaluate("() => localStorage.getItem('geodoctor:recent:v5')")
        report["interactions"]["rx_revisit"] = {
            "ok": revisit_visible and "지난 방문(2026-51) 대비" in revisit_text and "4주 언급 3→4" in revisit_text
                  and "#15→#12" in revisit_text and "이번 주 언급 AI 1→0곳" in revisit_text and recent is not None and "81도" in recent,
            "revisit_text": revisit_text, "console_errors": errors,
        }
        ctx.close()
        browser.close()

    # 처방전 공유 카드 PNG 2종을 screenshots/에 보관
    for ratio, fname in [("og", "13_share_card_og_1200x630.png"), ("square", "14_share_card_square_1080x1080.png")]:
        urllib.request.urlretrieve(BASE + f"/share-card/seoul-seocho/services-health-dental/81do-dental.png?ratio={ratio}",
                                   os.path.join(SHOTS, fname))

    with open(os.path.join(ROOT, "verify_screens.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print(json.dumps({
        "pages": {k: {"status": v["status"], "console_errors": len(v["console_errors"]),
                      "page_errors": len(v["page_errors"]), "overflow": v["horizontal_overflow"],
                      "nan_or_undefined": v["has_nan_or_undefined"]}
                  for k, v in report["pages"].items()},
        "interactions": {k: v["ok"] for k, v in report["interactions"].items()},
        "console_errors": report["total_console_errors"], "page_errors": report["total_page_errors"],
        "nan_undefined": report["total_nan_undefined"],
        "english_model_names": report["total_english_model_names"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
