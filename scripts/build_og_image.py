#!/usr/bin/env python3
"""대표 OG 이미지(1200×630 PNG)를 생성한다.

실행: python3 scripts/build_og_image.py
출력: static/og/geo-doctor-og-1200x630.png
"""
from __future__ import annotations

import math
import os

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "static", "og", "geo-doctor-og-1200x630.png")

FONT_CANDIDATES = [
    "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
    "C:/Windows/Fonts/malgun.ttf",
    "/System/Library/Fonts/AppleSDGothicNeo.ttc",
]

W, H = 1200, 630

TEAL_DARK = (11, 59, 56)
TEAL = (15, 118, 110)
TEAL_MID = (17, 94, 89)
MINT = (204, 251, 241)
MINT_SOFT = (153, 246, 228)
AMBER = (253, 230, 138)
WHITE = (255, 255, 255)
INK = (15, 23, 42)
MUTED = (100, 116, 139)


def _font_path() -> str | None:
    for p in FONT_CANDIDATES:
        if os.path.exists(p):
            return p
    return None


def _font(size: int):
    p = _font_path()
    if p:
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            pass
    return ImageFont.load_default()


def _gradient() -> Image.Image:
    img = Image.new("RGB", (W, H), TEAL_DARK)
    px = img.load()
    for y in range(H):
        for x in range(W):
            t = (x / W) * 0.55 + (y / H) * 0.45
            r = int(9 + (15 - 9) * t)
            g = int(52 + (118 - 52) * t)
            b = int(49 + (110 - 49) * t)
            px[x, y] = (r, g, b)
    return img


def _text_w(draw: ImageDraw.ImageDraw, text: str, font) -> int:
    return int(draw.textlength(text, font=font))


def main() -> int:
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    img = _gradient()
    draw = ImageDraw.Draw(img)

    # 배경 장식 원
    for cx, cy, rad, col in [(1130, 70, 190, (20, 140, 128)), (1090, 560, 260, (13, 92, 86)), (60, 600, 180, (12, 82, 78))]:
        draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=col)

    # 브랜드 마크
    draw.rounded_rectangle([64, 52, 118, 106], radius=16, fill=WHITE)
    cx, cy = 91, 79
    star = []
    for i in range(8):
        ang = -math.pi / 2 + i * math.pi / 4
        rr = 19 if i % 2 == 0 else 7
        star.append((cx + rr * math.cos(ang), cy + rr * math.sin(ang)))
    draw.polygon(star, fill=TEAL)

    f_brand = _font(34)
    f_tag = _font(20)
    draw.text((134, 50), "GEO 닥터", font=f_brand, fill=WHITE, stroke_width=1, stroke_fill=WHITE)
    draw.text((134, 90), "AI 입소문 처방전", font=f_tag, fill=MINT_SOFT)

    # pill
    pill_txt = "AI 순위 역전 처방 시뮬레이터"
    f_pill = _font(22)
    pw = _text_w(draw, pill_txt, f_pill) + 40
    draw.rounded_rectangle([64, 140, 64 + pw, 186], radius=23, fill=MINT)
    draw.text((84, 148), pill_txt, font=f_pill, fill=TEAL_DARK)

    # 헤드라인
    f_h1 = _font(62)
    f_h1b = _font(62)
    draw.text((64, 214), "손님이 AI에게 물을 때,", font=f_h1, fill=WHITE, stroke_width=1, stroke_fill=WHITE)
    draw.text((64, 292), "왜 경쟁사만 나올까요?", font=f_h1b, fill=WHITE, stroke_width=1, stroke_fill=WHITE)

    f_sub = _font(26)
    draw.text((64, 392), "10위와의 점수 격차를 AI 가중치 × 인용 출처로 계산해", font=f_sub, fill=MINT)
    draw.text((64, 430), "‘1답변 역전 처방전’과 체크리스트로 바꿔 드립니다.", font=f_sub, fill=MINT)

    # 오른쪽 결과 카드
    card = [720, 196, 1136, 486]
    draw.rounded_rectangle(card, radius=26, fill=(246, 253, 251))
    draw.rounded_rectangle([748, 222, 914, 260], radius=19, fill=TEAL)
    draw.text((764, 228), "예시 · 서초 치과", font=_font(20), fill=WHITE)

    f_card_small = _font(20)
    f_card_lab = _font(19)
    draw.text((748, 280), "우리 브랜드 #12 · 4주 언급 4/24", font=f_card_lab, fill=MUTED)
    f_big = _font(46)
    draw.text((748, 308), "10.3 → 12.4점", font=f_big, fill=TEAL_DARK, stroke_width=1, stroke_fill=TEAL_DARK)
    draw.text((748, 368), "AI 브리핑 1답변 추가 가정 · 10위 10.7점", font=f_card_small, fill=MUTED)

    draw.rounded_rectangle([748, 408, 1108, 458], radius=14, fill=(254, 243, 199))
    draw.text((768, 419), "10위 역전 예상 ✓  (0.4점 차)", font=_font(24), fill=(146, 64, 14), stroke_width=1, stroke_fill=(146, 64, 14))

    # 하단 띠
    draw.rectangle([0, 540, W, H], fill=(8, 42, 40))
    f_foot = _font(21)
    draw.text((64, 562), "출처: GenRank.com  ·  측정 주 2026-52 (2026-12-20)  ·  방법론 v7.2", font=f_foot, fill=MINT_SOFT)
    draw.text((64, 594), "AI가 추천한 브랜드 순위입니다 (품질·판매 순위 아님)", font=_font(18), fill=(148, 197, 190))

    img.save(OUT, "PNG", optimize=True)
    print("saved", OUT, os.path.getsize(OUT), "bytes", img.size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
