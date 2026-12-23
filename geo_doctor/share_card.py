"""처방전 공유 카드 PNG (Pillow). OG 1200×630 · 정사각 1080×1080.

v5 디자인: 종이(#F6F3EA) · 잉크(#1B1A17) · 솔잎(#14584A) · 인장 빨강(#B03A2E) — 그라데이션 없음.
"""
from __future__ import annotations

import io
import os

from PIL import Image, ImageDraw, ImageFont

FONT_CANDIDATES = [
    "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
    "C:/Windows/Fonts/malgun.ttf",
    "/System/Library/Fonts/AppleSDGothicNeo.ttc",
]
FONT_BOLD_CANDIDATES = [
    "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Bold.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
]

PAPER = (246, 243, 234)
PAPER2 = (253, 251, 245)
INK = (27, 26, 23)
INK2 = (74, 70, 62)
RULE = (217, 210, 194)
PINE = (20, 88, 74)
RED = (176, 58, 46)


def _font_path(bold: bool = False) -> str | None:
    for p in (FONT_BOLD_CANDIDATES if bold else []) + FONT_CANDIDATES:
        if os.path.exists(p):
            return p
    return None


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    p = _font_path(bold) or _font_path(False)
    if p:
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            pass
    return ImageFont.load_default()


def _fit_text(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> str:
    if draw.textlength(text, font=font) <= max_width:
        return text
    t = text
    while len(t) > 1 and draw.textlength(t + "…", font=font) > max_width:
        t = t[:-1]
    return t + "…"


def _fmt1(v) -> str:
    if v is None:
        return "—"
    try:
        return f"{float(v):.1f}"
    except (TypeError, ValueError):
        return str(v)


def render_share_card(rx: dict, ratio: str = "og") -> bytes:
    """rx: geo_doctor.rx.build_rx() 결과."""
    if ratio == "square":
        W, H = 1080, 1080
        s = 1.25
    else:
        W, H = 1200, 630
        s = 1.0
    img = Image.new("RGB", (W, H), PAPER)
    dr = ImageDraw.Draw(img)
    pad = int(56 * s)
    b = rx["brand"]
    sel = rx["selected"]
    sch = rx["schedule"]
    reg = rx["region"]["nameKo"]
    cat = rx["category"]["nameKo"]

    # 종이 테두리 이중 괘선 (그라데이션·그림자 없음)
    dr.rectangle([pad, pad, W - pad, H - pad], outline=INK, width=max(2, int(2 * s)))
    dr.rectangle([pad + int(8 * s), pad + int(8 * s), W - pad - int(8 * s), H - pad - int(8 * s)], outline=RULE, width=max(1, int(1.5 * s)))

    x = pad + int(30 * s)
    y = pad + int(22 * s)
    f_mono = _font(int(19 * s))
    dr.text((x, y), "GEO 닥터 · 이번 주 AI 입소문 처방전", font=f_mono, fill=PINE)
    rtxt = f"제 {rx['no']}호 · 측정 주 {rx['weekLabel']}"
    dr.text((W - pad - int(30 * s) - dr.textlength(rtxt, font=f_mono), y), rtxt, font=f_mono, fill=INK2)
    y += int(32 * s)
    dr.line([(x, y), (W - x, y)], fill=INK, width=max(1, int(2 * s)))
    dr.line([(x, y + int(5 * s)), (W - x, y + int(5 * s))], fill=RULE, width=max(1, int(1.5 * s)))
    y += int(22 * s)

    # 환자 줄
    f_pat = _font(int(24 * s))
    pat = f"{reg} {cat} · {b['name']} · {b['rankLabel']}"
    if b.get("score") is not None:
        pat += f" {_fmt1(b['score'])}점"
    dr.text((x, y), _fit_text(dr, pat, f_pat, W - x - pad - int(30 * s)), font=f_pat, fill=INK2)
    y += int(36 * s)

    # 인장 (오른쪽 위)
    seal = int(108 * s)
    sx, sy = W - pad - int(30 * s) - seal, pad + int(96 * s)
    dr.rectangle([sx, sy, sx + seal, sy + seal], outline=RED, width=max(3, int(4 * s)))
    dr.rectangle([sx + int(6 * s), sy + int(6 * s), sx + seal - int(6 * s), sy + seal - int(6 * s)], outline=RED, width=max(1, int(1.5 * s)))
    f_seal = _font(int(32 * s), bold=True)
    tw = dr.textlength("처방", font=f_seal)
    dr.text((sx + (seal - tw) / 2, sy + int(24 * s)), "처방", font=f_seal, fill=RED)
    f_seal2 = _font(int(15 * s))
    tw2 = dr.textlength(rx["weekLabel"], font=f_seal2)
    dr.text((sx + (seal - tw2) / 2, sy + int(68 * s)), rx["weekLabel"], font=f_seal2, fill=RED)

    # 큰 처방명 — 두 줄
    f_kick = _font(int(20 * s))
    dr.text((x, y), "이번 주 처방 — 딱 한 가지", font=f_kick, fill=RED)
    y += int(28 * s)
    f_head = _font(int(50 * s), bold=True)
    max_w = sx - x - int(16 * s)
    dr.text((x, y), _fit_text(dr, f"{sel['headlineMain']}에", f_head, max_w), font=f_head, fill=INK)
    y += int(58 * s)
    dr.text((x, y), _fit_text(dr, f"{sel['channelDisplay']} 문단 3줄", f_head, W - x - pad - int(30 * s)), font=f_head, fill=PINE)
    y += int(64 * s)

    # 수치 3개
    f_small = _font(int(19 * s))
    f_num = _font(int(29 * s), bold=True)
    cols = [
        ("지금", f"{b['rankLabel']} · {b['scoreLabel']}점", f"4주 {b['mentions4w']}/{b['trials4w']} ({b['mentionRatePct']})"),
        ("목표", (f"{_fmt1(rx['target']['score'])}점" if rx.get("target") and rx["target"].get("score") is not None else "—"),
         (rx.get("target") or {}).get("name") or ""),
        ("격차", f"{rx.get('gapScoreLabel', '—')}점", "1답변이면 역전"),
    ]
    col_w = (W - x - pad - int(30 * s)) // 3
    for i, (k, v, sub) in enumerate(cols):
        cx = x + i * col_w
        dr.text((cx, y), k, font=f_small, fill=PINE)
        dr.text((cx, y + int(24 * s)), _fit_text(dr, v, f_num, col_w - int(12 * s)), font=f_num, fill=INK)
        dr.text((cx, y + int(58 * s)), _fit_text(dr, sub, f_small, col_w - int(12 * s)), font=f_small, fill=INK2)
    y += int(90 * s)

    # 복약 3단계 · D-day
    dr.line([(x, y), (W - x, y)], fill=RULE, width=max(1, int(1.5 * s)))
    y += int(14 * s)
    f_step = _font(int(20 * s))
    steps_txt = f"① {sel['channelDisplay']}에 문단 3줄  ② 같은 곳에 FAQ 3문항  ③ {sch['checkShort']} 재진"
    dr.text((x, y), _fit_text(dr, steps_txt, f_step, W - x - pad - int(30 * s)), font=f_step, fill=INK)
    y += int(34 * s)
    f_dday = _font(int(21 * s), bold=True)
    dday_txt = f"{sch['ddayLabel']} · {sch['deadlineLabel']} {sch['deadlineTime']} 마감 · {sch['remainingLabel']}"
    dr.text((x, y), _fit_text(dr, dday_txt, f_dday, W - x - pad - int(30 * s)), font=f_dday, fill=PINE)

    # 하단 출처
    foot_y = H - pad - int(60 * s)
    dr.line([(x, foot_y - int(12 * s)), (W - x, foot_y - int(12 * s))], fill=RULE, width=max(1, int(1.5 * s)))
    f_src = _font(int(18 * s))
    dr.text((x, foot_y), _fit_text(dr, f"출처: GenRank.com · 측정 주 {rx['weekLabel']} ({rx['weekStart']}) · {rx.get('question', {}).get('text') or ''}", f_src, W - x - pad - int(30 * s)), font=f_src, fill=INK2)
    dr.text((x, foot_y + int(26 * s)), "AI가 추천한 브랜드 순위입니다 (품질·판매 순위 아님)", font=f_src, fill=INK2)

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
