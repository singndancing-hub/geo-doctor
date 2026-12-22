#!/usr/bin/env python3
"""실제 로컬 서버에 Playwright(Chromium)로 접속해 화면을 캡처하고 콘솔 에러 0건을 검증한다.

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
    ("02_diagnosis_mobile", "/diagnose/seoul-seocho/services-health-dental/81do-dental", (390, 844), True),
    ("03_prescription_mobile", "/prescription/seoul-seocho/services-health-dental/81do-dental", (390, 844), True),
    ("04_share_mobile", "/share/seoul-seocho/services-health-dental/81do-dental", (390, 844), True),
    ("05_exception_out_of_rank_mobile", "/diagnose/seoul-seocho/services-health-dental/demo-oob-seocho", (390, 844), True),
    ("06_exception_unpublished_mobile", "/share/seoul-yongsan/services-health-dental/x", (390, 844), True),
    ("07_home_desktop", "/", (1440, 900), False),
    ("08_dashboard_desktop", "/diagnose/seoul-seocho/services-health-dental/81do-dental", (1440, 900), True),
    ("09_prescription_desktop", "/prescription/seoul-seocho/services-health-dental/81do-dental", (1440, 900), False),
    ("10_share_desktop", "/share/seoul-seocho/services-health-dental/81do-dental", (1440, 900), False),
    ("11_diagnosis_gangnam_mobile", "/diagnose/seoul-gangnam/services-health-dermatology/bls", (390, 844), False),
    ("12_diagnosis_mapo_mobile", "/diagnose/seoul-mapo/places-cafes/copea", (390, 844), False),
    ("17_battle_mobile", "/battle/seoul-seocho/services-health-dental/81do-dental", (390, 844), True),
    ("18_battle_desktop", "/battle/seoul-seocho/services-health-dental/81do-dental", (1440, 900), False),
    ("19_battle_gangnam_mobile", "/battle/seoul-gangnam/services-health-dermatology/bls", (390, 844), False),
]


def main() -> int:
    os.makedirs(SHOTS, exist_ok=True)
    report = {"base_url": BASE, "pages": {}, "interactions": {}, "simulator_shots": {},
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

        # ---------- 상호작용 검증 1: 홈 — 빠른 예시 칩 → 강남 피부과 선택 → CTA 이동 ----------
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
        page.wait_for_url("**/diagnose/seoul-gangnam/services-health-dermatology/**", timeout=15000)
        page.wait_for_load_state("networkidle")
        report["interactions"]["home_example_to_diagnose"] = {
            "ok": ("강남" in cat_val or "피부과" in cat_val) and ("BLS" in brand_val) and "/diagnose/seoul-gangnam/" in page.url,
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

        # ---------- 상호작용 검증 1b: 홈 — 이번 주 뒤집을 1곳(역전 타깃) + 실행 브리프 즉시 갱신 ----------
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
        page = ctx.new_page()
        errors = []
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(BASE + "/", wait_until="networkidle")
        hs_init = {"surface": page.locator("#hsim-surface-name").inner_text(), "score": page.locator("#hsim-new-score").inner_text(),
                   "beats": page.locator("#hsim-beats").inner_text(),
                   "brief_channel": page.locator("#hsim-brief-channel").inner_text(),
                   "brief_domain": page.locator("#hsim-brief-domain").inner_text()}
        page.locator('#home-sim .sim-chip[data-sim-surface="naver-ai-briefing"]').click()
        page.locator('#home-sim .extra-btn[data-extra="2"]').click()
        page.wait_for_timeout(150)
        hs_after = {"surface": page.locator("#hsim-surface-name").inner_text(), "added": page.locator("#hsim-added").inner_text(),
                    "score": page.locator("#hsim-new-score").inner_text(), "beats": page.locator("#hsim-beats").inner_text(),
                    "missing": page.locator("#hsim-missing").inner_text(), "chips": page.locator("#home-sim .sim-chip.selected").count(),
                    "brief_channel": page.locator("#hsim-brief-channel").inner_text(),
                    "brief_proj": page.locator("#hsim-brief-proj").inner_text(),
                    "brief_verdict": page.locator("#hsim-brief-verdict").inner_text(),
                    "brief_copy": page.locator("#brief-copy-text").input_value()}
        report["interactions"]["home_reversal_simulator"] = {
            "ok": hs_init["surface"] == "ChatGPT" and hs_init["brief_channel"] == "자사 홈페이지"
                  and hs_after["surface"] == "AI 브리핑" and hs_after["added"] == "2"
                  and hs_after["score"] == "14.6" and "역전 예상" in hs_after["beats"] and hs_after["chips"] == 1
                  and hs_after["brief_channel"] == "지역 전문 사이트" and "dentstat.com" in hs_after["brief_copy"]
                  and "14.6" in hs_after["brief_proj"] and "역전 예상" in hs_after["brief_verdict"],
            "initial": hs_init, "after": hs_after, "console_errors": errors,
        }
        ctx.close()

        # ---------- 상호작용 검증 2: 처방전 — 시뮬레이터 JS == 서버 계산, 체크리스트 localStorage ----------
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR", permissions=["clipboard-read", "clipboard-write"])
        page = ctx.new_page()
        errors = []
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        url = BASE + "/prescription/seoul-seocho/services-health-dental/81do-dental"
        page.goto(url, wait_until="networkidle")
        initial_surface_name = page.locator("#sim-surface-name").inner_text()
        surface_short_ok = initial_surface_name == "ChatGPT"  # v4: 기본 선택 = 이번 주 뒤집을 1곳(역전 타깃)
        page.locator('.sim-chip[data-sim-surface="naver-ai-briefing"]').click()
        page.locator('.extra-btn[data-extra="2"]').click()
        page.wait_for_timeout(150)
        js_state = {
            "surface": page.locator("#sim-surface-name").inner_text(),
            "added": page.locator("#sim-added").inner_text(),
            "new_mentions": page.locator("#sim-new-mentions").inner_text(),
            "new_score": page.locator("#sim-new-score").inner_text(),
            "target_score": page.locator("#sim-target-score").inner_text(),
            "beats": page.locator("#sim-beats").inner_text(),
            "missing": page.locator("#sim-missing").inner_text(),
        }
        api = json.load(urllib.request.urlopen(
            BASE + "/api/simulate/seoul-seocho/services-health-dental/81do-dental?surface=naver-ai-briefing&extra=2"))
        s = api["simulation"]
        expected = {
            "surface": "AI 브리핑", "added": str(s["added"]), "new_mentions": str(s["totalNewMentions"]),
            "new_score": f"{s['projectedScore']:.1f}", "target_score": f"{s['targetScore']:.1f}",
            "beats": f"{s['targetRank']}위 역전 예상 ✓", "missing": str(s["newMissingCount"]),
        }
        sim_match = all(js_state[k] == expected[k] for k in expected)
        channels_text = page.locator("#sim-channels-list").inner_text()
        channels_ok = ("NaN" not in channels_text) and ("undefined" not in channels_text) and ("건 (" in channels_text) and ("%)" in channels_text)
        # 시뮬레이터 화면 모바일 스크린샷(요소 단위) — 고정 헤더·하단 바가 겹치지 않게 잠시 숨긴다
        sim_mobile = os.path.join(SHOTS, "15_simulator_mobile_390x844.png")
        page.locator("#simulator").scroll_into_view_if_needed()
        page.wait_for_timeout(200)
        page.add_style_tag(content=".app-header,.rx-action-bar,.rx-mobile-actions{visibility:hidden!important}")
        page.locator("#simulator").screenshot(path=sim_mobile)
        report["simulator_shots"]["mobile"] = os.path.relpath(sim_mobile, ROOT)
        # 체크리스트 저장
        cb = page.locator(".check-box").first
        cb.check()
        page.wait_for_timeout(150)
        status1 = page.locator("#check-status").inner_text()
        page.reload(wait_until="networkidle")
        cb_after = page.locator(".check-box").first.is_checked()
        status2 = page.locator("#check-status").inner_text()
        recent = page.evaluate("() => JSON.parse(localStorage.getItem('geodoctor:recent') || '[]')")
        # 처방전·체크리스트 텍스트 복사 버튼
        page.locator("#copy-rx-btn").click()
        page.wait_for_timeout(350)
        copy_toast = page.locator("#toast").inner_text()
        try:
            copied = page.evaluate("navigator.clipboard.readText()")
        except Exception:
            copied = ""
        copy_ok = ("복사" in copy_toast) and ("[GEO 닥터 — AI 입소문 처방전]" in copied) and ("[다음 주 체크리스트]" in copied)
        report["interactions"]["rx_copy_text"] = {"ok": copy_ok, "toast": copy_toast, "copied_head": copied[:120], "console_errors": errors}
        report["interactions"]["prescription_simulator_and_checklist"] = {
            "ok": sim_match and channels_ok and cb_after and surface_short_ok and ("1/" in status1) and bool(recent),
            "js_state": js_state, "api_expected": expected, "sim_match": sim_match,
            "initial_surface_name": initial_surface_name, "surface_short_ok": surface_short_ok,
            "channels_text": channels_text, "channels_ok": channels_ok,
            "checklist_checked_after_reload": cb_after, "status_before": status1, "status_after": status2,
            "recent_count": len(recent), "console_errors": errors,
        }
        ctx.close()

        # 시뮬레이터 화면 데스크톱 스크린샷(요소 단위)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR")
        page = ctx.new_page()
        page.goto(BASE + "/prescription/seoul-seocho/services-health-dental/81do-dental", wait_until="networkidle")
        page.wait_for_timeout(300)
        sim_desktop = os.path.join(SHOTS, "16_simulator_desktop_1440x900.png")
        page.add_style_tag(content=".app-header{visibility:hidden!important}")
        page.locator("#simulator").screenshot(path=sim_desktop)
        report["simulator_shots"]["desktop"] = os.path.relpath(sim_desktop, ROOT)
        ctx.close()

        # ---------- 상호작용 검증 3: 공유 — 링크 복사 토스트 ----------
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
        page = ctx.new_page()
        errors = []
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(BASE + "/share/seoul-seocho/services-health-dental/81do-dental", wait_until="networkidle")
        img_ok = page.evaluate("() => { const i = document.querySelector('.share-preview-img'); return i && i.complete && i.naturalWidth > 0; }")
        page.locator("#copy-link-btn").click()
        page.wait_for_timeout(400)
        toast = page.locator("#toast").inner_text()
        report["interactions"]["share_copy"] = {
            "ok": bool(img_ok) and ("복사" in toast),
            "card_image_loaded": img_ok, "toast": toast, "console_errors": errors,
        }
        ctx.close()

        # ---------- 상호작용 검증 4: 주간 작전서 — 실행 브리프 복사 · FAQ 복사 ----------
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR", permissions=["clipboard-read", "clipboard-write"])
        page = ctx.new_page()
        errors = []
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(BASE + "/battle/seoul-seocho/services-health-dental/81do-dental", wait_until="networkidle")
        page.locator("#copy-brief-btn").click()
        page.wait_for_timeout(350)
        brief_toast = page.locator("#toast").inner_text()
        try:
            brief_copied = page.evaluate("navigator.clipboard.readText()")
        except Exception:
            brief_copied = ""
        page.locator("#copy-faq-btn").click()
        page.wait_for_timeout(350)
        try:
            faq_copied = page.evaluate("navigator.clipboard.readText()")
        except Exception:
            faq_copied = ""
        report["interactions"]["battle_brief_copy"] = {
            "ok": ("복사" in brief_toast) and ("[GEO 닥터 주간 1답변 역전 작전 브리프]" in brief_copied)
                  and ("[FAQ 3문항]" in brief_copied) and ("[추가할 문단 초안]" in brief_copied)
                  and ("Q1." in faq_copied and "A3." in faq_copied) and ("역전" in page.locator(".battle-hero").inner_text()),
            "toast": brief_toast, "brief_head": brief_copied[:160], "faq_head": faq_copied[:120], "console_errors": errors,
        }
        ctx.close()
        browser.close()

    # 공유 카드 PNG 2종을 screenshots/에 보관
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
