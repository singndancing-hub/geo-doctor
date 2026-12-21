"""공유 카드 PNG 생성 (Pillow). OG 1200×630 · 정사각 1080×1080."""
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

TEAL_DARK = (17, 94, 89)
TEAL = (15, 118, 110)
TEAL_LIGHT = (94, 234, 212)
MINT = (204, 251, 241)
AMBER = (253, 224, 143)
WHITE = (255, 255, 255)
INK = (15, 23, 42)


def _font_path() -> str | None:
    for p in FONT_CANDIDATES:
        if os.path.exists(p):
            return p
    return None


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    p = _font_path()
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
    """점수 표시용 소수점 1자리 반올림(B6)."""
    if v is None:
        return "—"
    try:
        return f"{float(v):.1f}"
    except (TypeError, ValueError):
        return str(v)


def _headline(d: dict) -> str:
    b = d["brand"]
    t = d["target"]
    gap = d["gapScore"]
    if b["rankState"] == "out_of_rank":
        return f"{t.get('rank') or 10}위까지 {d['gapScoreLabel']}점!" if gap is not None else "순위권 밖도 진단"
    if t.get("mode") == "in_top10":
        return f"{t.get('rank')}위까지 {d['gapScoreLabel']}점!" if gap is not None else f"{b['rankLabel']} 유지!"
    return f"{t.get('rank') or 10}위까지 {d['gapScoreLabel']}점!" if gap is not None else "AI 입소문 진단"


def render_share_card(d: dict, ratio: str = "og") -> bytes:
    if ratio == "square":
        W, H = 1080, 1080
        s = 1.24
    else:
        W, H = 1200, 630
        s = 1.0
    img = Image.new("RGB", (W, H), TEAL)
    dr = ImageDraw.Draw(img)
    # 세로 그라디언트
    for y in range(H):
        f = y / max(1, H - 1)
        col = tuple(int(TEAL[i] + (TEAL_DARK[i] - TEAL[i]) * f) for i in range(3))
        dr.line([(0, y), (W, y)], fill=col)
    # 장식 원
    dr.ellipse([W - int(220 * s), -int(70 * s), W + int(40 * s), int(190 * s)], fill=(22, 133, 124))
    dr.ellipse([W - int(130 * s), int(70 * s), W - int(20 * s), int(180 * s)], fill=(13, 104, 98))

    pad = int(64 * (1.0 if ratio != "square" else 1.05))
    if ratio == "square":
        pad = 82
    # 상단 칩
    f_chip = _font(int(24 * s))
    chip_text = "AI 입소문 처방전 · GEO 닥터"
    cw = int(dr.textlength(chip_text, font=f_chip)) + int(44 * s)
    ch = int(48 * s)
    dr.rounded_rectangle([pad, pad, pad + cw, pad + ch], radius=ch // 2, fill=(11, 86, 80))
    dr.text((pad + int(22 * s), pad + int(11 * s)), chip_text, font=f_chip, fill=MINT)

    y = pad + ch + int(34 * s)
    reg = d["region"]["nameKo"]
    cat = d["category"]["nameKo"]
    f_loc = _font(int(32 * s))
    dr.text((pad, y), f"{reg} {cat}", font=f_loc, fill=MINT)
    y += int(48 * s)

    f_head = _font(int(78 * s))
    head = _fit_text(dr, _headline(d), f_head, W - pad * 2)
    dr.text((pad, y), head, font=f_head, fill=WHITE, stroke_width=2, stroke_fill=WHITE)
    y += int(98 * s)

    b = d["brand"]
    if b["rankState"] == "out_of_rank":
        brand_line = f"{b['name']} · 순위권 밖 (10위까지 {d['gapScoreLabel']}점)" if d["gapScore"] is not None else f"{b['name']} · 순위권 밖"
    else:
        brand_line = f"{b['name']} · #{b['rank']} ({_fmt1(b['score'])}점)"
    f_brand = _font(int(33 * s))
    brand_line = _fit_text(dr, brand_line, f_brand, W - pad * 2)
    dr.text((pad, y), brand_line, font=f_brand, fill=WHITE)
    y += int(64 * s)

    # 6 AI 원형 아이콘
    surfaces = d["surfaces"]
    n = len(surfaces)
    circle_r = int(27 * s) if ratio != "square" else 34
    gap = int(112 * s) if ratio != "square" else 128
    if pad + gap * (n - 1) + circle_r * 2 > W - pad:
        gap = (W - pad * 2 - circle_r * 2) // max(1, n - 1)
    f_ai = _font(int(19 * s))
    for i, sv in enumerate(surfaces):
        cx = pad + circle_r + i * gap
        cy = y + circle_r
        box = [cx - circle_r, cy - circle_r, cx + circle_r, cy + circle_r]
        if sv["mentionedThisWeek"]:
            dr.ellipse(box, fill=TEAL_LIGHT, outline=TEAL_LIGHT, width=3)
            # 체크 표시
            dr.line([(cx - 11 * s, cy), (cx - 3 * s, cy + 9 * s), (cx + 12 * s, cy - 9 * s)], fill=TEAL_DARK, width=int(5 * s), joint="curve")
        else:
            dr.ellipse(box, outline=(153, 246, 228), width=3)
        label = sv["shortName"]
        lw = dr.textlength(label, font=f_ai)
        dr.text((cx - lw / 2, cy + circle_r + int(10 * s)), label, font=f_ai, fill=MINT)
    y += circle_r * 2 + int(52 * s)

    f_mid = _font(int(30 * s))
    mid = f"이번 주 6개 AI 중 {d['mentionedThisWeekCount']}곳에서 언급 · 4주 {b['mentions4w']}/{b['trials4w']} ({b['mentionRatePct']})"
    mid = _fit_text(dr, mid, f_mid, W - pad * 2)
    dr.text((pad, y), mid, font=f_mid, fill=AMBER, stroke_width=1, stroke_fill=AMBER)
    y += int(74 * s)

    # 하단 구분선 + 출처/면책
    foot_y = H - (int(118 * s) if ratio != "square" else 148)
    if y < foot_y:
        dr.line([(pad, foot_y - int(22 * s)), (W - pad, foot_y - int(22 * s))], fill=(45, 150, 141), width=2)
    f_src = _font(int(24 * s))
    f_disc = _font(int(21 * s))
    src_line = f"출처: GenRank.com · {d['weekLabel']} ({d['weekStart']})"
    dr.text((pad, foot_y), src_line, font=f_src, fill=WHITE)
    disc = "AI가 추천한 브랜드 순위입니다 (품질·판매 순위 아님)"
    dr.text((pad, foot_y + int(36 * s)), disc, font=f_disc, fill=MINT)
    if d.get("isExample"):
        note = "데모 스냅샷 (2026-52 공개 페이지 실측값 기반)"
        f_note = _font(int(19 * s))
        dr.text((pad, foot_y + int(68 * s)), note, font=f_note, fill=(167, 243, 208))

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
