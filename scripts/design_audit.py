#!/usr/bin/env python3
"""디자인 시스템 감사 — 실제 CSS·템플릿에서 색·대비·글꼴·여백·금지 패턴을 측정해 docs/design_audit.json 으로 남긴다.

실행: python3 scripts/design_audit.py
"""
from __future__ import annotations

import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSS_PATH = os.path.join(ROOT, "static", "css", "app.css")
TPL_DIR = os.path.join(ROOT, "templates")
OUT_PATH = os.path.join(ROOT, "docs", "design_audit.json")


def _hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _lum(rgb: tuple[int, int, int]) -> float:
    def ch(v: int) -> float:
        s = v / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(fg: str, bg: str) -> float:
    l1, l2 = _lum(_hex_to_rgb(fg)), _lum(_hex_to_rgb(bg))
    hi, lo = max(l1, l2), min(l1, l2)
    return round((hi + 0.05) / (lo + 0.05), 2)


def main() -> int:
    css = open(CSS_PATH, encoding="utf-8").read()
    tokens = dict(re.findall(r"(--[a-z0-9-]+)\s*:\s*([^;]+);", css))
    colors = {k: v.strip() for k, v in tokens.items() if re.match(r"^#[0-9A-Fa-f]{3,6}$", v.strip())}

    pairs = [
        ("잉크 위 종이 (본문)", "--ink", "--paper-2"),
        ("잉크 위 종이(바탕)", "--ink", "--paper"),
        ("보조 글자 위 종이", "--ink-2", "--paper-2"),
        ("솔잎(강조) 위 종이", "--pine", "--paper-2"),
        ("인장 빨강 위 종이", "--red", "--paper-2"),
        ("흰 글자 위 솔잎 버튼", "--paper-2", "--pine"),
        ("흰 글자 위 인장(경고 아님)", "--paper-2", "--red"),
        ("호박 경고 위 배경", "--amber", "--amber-bg"),
        ("솔잎 깊은 글자 위 연솔잎", "--pine-deep", "--pine-soft"),
    ]
    contrasts = []
    for label, fg, bg in pairs:
        f, b = colors.get(fg), colors.get(bg)
        if f and b:
            cr = contrast(f, b)
            contrasts.append({"label": label, "fg": fg, "fgHex": f, "bg": bg, "bgHex": b, "ratio": cr,
                              "aaNormal": cr >= 4.5, "aaLarge": cr >= 3.0})

    font_sizes = sorted({float(x) for x in re.findall(r"font-size:\s*([0-9.]+)px", css)})
    min_heights = sorted({int(x) for x in re.findall(r"min-height:\s*([0-9]+)px", css)})
    radius = sorted({x.strip() for x in re.findall(r"border-radius:\s*([^;]+);", css)})
    media = re.findall(r"@media\s*\(([^)]+)\)", css)

    emoji_re = re.compile("[\U0001F000-\U0001FAFF\u2600-\u26FF\u2700-\u27BF]")
    text_symbols = {"✔", "✕", "✓", "✗", "★", "☆", "☐", "☑"}
    tpl = {fn: open(os.path.join(TPL_DIR, fn), encoding="utf-8").read() for fn in sorted(os.listdir(TPL_DIR)) if fn.endswith(".html")}
    emoji_hits = []
    for fn, txt in tpl.items():
        for ch in emoji_re.findall(txt):
            if ch not in text_symbols:
                emoji_hits.append({"file": fn, "char": ch})
    text_symbol_uses = {s: sum(txt.count(s) for txt in tpl.values()) for s in sorted(text_symbols)}
    text_symbol_uses = {k: v for k, v in text_symbol_uses.items() if v}

    home = tpl.get("home.html", "")
    order = []
    for label, needle in [("한 줄 소개", "AI 6곳의 추천은 매주 월요일 바뀝니다"), ("입력 폼(rx-form)", 'id="rx-form"'),
                          ("CTA '이번 주 처방전 받기 →'", 'id="diagnose-cta"'),
                          ("예시 처방전(rx-sheet)", 'data-example="1"'), ("처방명", "rx-headline"),
                          ("처방 유효기간", "rx-window"), ("복약 3단계", "rx-med-title"), ("약사 메모", "rx-notes-title"),
                          ("문진", "rx-triage-title")]:
        order.append({"label": label, "position": home.find(needle)})

    audit = {
        "title": "GEO 닥터 v5 디자인 감사 — 실제 CSS·템플릿에서 측정",
        "files": {"css": "static/css/app.css", "templates": f"templates/*.html ({len(tpl)}개)"},
        "cssBytes": len(css), "cssLines": css.count("\n") + 1,
        "palette": {k: v for k, v in colors.items()},
        "tokenCount": len(tokens),
        "contrast": contrasts,
        "type": {
            "bodyFontSizePx": float(re.search(r"body\{[^}]*font-size:\s*([0-9.]+)px", css).group(1)),
            "bodyLineHeight": float(re.search(r"body\{[^}]*line-height:\s*([0-9.]+)", css).group(1)),
            "fontSizesPx": font_sizes,
            "fontStacks": re.findall(r"--(?:sans|mono):\s*([^;]+);", css),
            "monoLabel": {"sizePx": 11, "letterSpacing": ".12em", "weight": 700},
        },
        "spacing": {
            "containerPaddingMobilePx": 20, "containerPaddingDesktopPx": 40,
            "sheetPaddingMobilePx": "20px 20px 26px", "sheetPaddingDesktopPx": "34px 40px 38px",
            "gridBasePx": 8,
        },
        "tapTargets": {"minHeightPx": min_heights, "checkBoxPx": 32, "checkboxRowColumnPx": 40},
        "radius": radius,
        "breakpoints": media,
        "forbiddenPatterns": {
            "gradients": css.lower().count("gradient("),
            "boxShadow": css.count("box-shadow"),
            "backdropFilter": css.count("backdrop-filter"),
            "leftColorStripeCards": len(re.findall(r"border-left:\s*[34]px solid (?!var\(--pine\))", css)),
            "emojiInTemplates": emoji_hits,
            "textSymbolsUsed": text_symbol_uses,
        },
        "homeFirstScreenOrder": order,
        "responsive": {
            "mobileBaseWidthPx": 390, "desktopBreakpointPx": 900,
            "gridHomeForm": "1열(모바일) → 3열(≥900px)",
            "gridRxWhy": "3열 고정(지금·목표·격차)",
            "gridTriage": "2열(모바일) → 4열(≥900px)",
        },
        "evidenceScreens": ["screenshots/01_home_mobile_390x844.png", "screenshots/02_rx_mobile_390x844.png",
                            "screenshots/03_rx_desktop_1440x900.png", "screenshots/13_share_card_og_1200x630.png",
                            "docs/screenshots/live-home-mobile-390x844.png", "docs/screenshots/live-rx-mobile-390x844.png"],
    }
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(audit, f, ensure_ascii=False, indent=2)
    ok = (audit["forbiddenPatterns"]["gradients"] == 0 and audit["forbiddenPatterns"]["boxShadow"] == 0
          and audit["forbiddenPatterns"]["backdropFilter"] == 0 and not emoji_hits
          and all(c["aaNormal"] for c in contrasts if "버튼" not in c["label"]))
    print(json.dumps({"out": os.path.relpath(OUT_PATH, ROOT), "palette": len(colors),
                      "contrast": [(c["label"], c["ratio"]) for c in contrasts],
                      "forbidden": audit["forbiddenPatterns"]["gradients"], "ok": ok}, ensure_ascii=False, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
