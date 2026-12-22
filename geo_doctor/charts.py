"""서버 렌더 SVG 차트(외부 차트 라이브러리 없음). 문자열은 템플릿에서 |safe 로 넣는다."""
from __future__ import annotations

from datetime import date
from html import escape


def _x(i: int, n: int, left: float, right: float) -> float:
    if n <= 1:
        return (left + right) / 2
    return left + (right - left) * i / (n - 1)


def week_tick(week_start: str) -> str:
    try:
        d = date.fromisoformat(week_start)
        return f"{d.month}/{d.day}"
    except Exception:
        return week_start


def rank_history_svg(history: dict, width: int = 420, height: int = 210) -> str:
    weeks = history.get("weeks") or []
    series = history.get("series") or []
    vals = [v for s in series for v in (s.get("values") or []) if v]
    max_rank = max(vals) if vals else 10
    if max_rank <= 12:
        ticks = [1, 4, 8, 12]
        y_max = 12
    elif max_rank <= 30:
        ticks = [1, 10, 20, 30]
        y_max = 30
    elif max_rank <= 50:
        ticks = [1, 10, 25, 50]
        y_max = 50
    else:
        ticks = [1, 20, 40, 60, 80]
        y_max = max(80, int(max_rank))
    if max_rank > y_max:
        y_max = int(max_rank * 1.1)
        ticks = [1, y_max // 3, (y_max * 2) // 3, y_max]
    left, right, top, bottom = 34.0, width - 12.0, 14.0, height - 26.0

    def y(r: float) -> float:
        return top + (bottom - top) * (r - 1) / max(1, (y_max - 1))

    parts = [
        f'<svg class="chart-svg" viewBox="0 0 {width} {height}" width="100%" role="img" '
        f'aria-label="최근 {len(weeks)}주 지역 순위 추이 그래프" xmlns="http://www.w3.org/2000/svg">'
    ]
    # grid + y labels
    for t in ticks:
        yy = y(t)
        parts.append(f'<line x1="{left:.1f}" y1="{yy:.1f}" x2="{right:.1f}" y2="{yy:.1f}" stroke="#E2E8F0" stroke-width="1"/>')
        parts.append(f'<text x="{left-6:.1f}" y="{yy+3.5:.1f}" text-anchor="end" font-size="11" font-weight="600" fill="#475569">{t}위</text>')
    # x labels
    n = len(weeks)
    for i, w in enumerate(weeks):
        xx = _x(i, n, left, right)
        parts.append(f'<text x="{xx:.1f}" y="{height-7}" text-anchor="middle" font-size="11" font-weight="600" fill="#475569">{escape(week_tick(w))}</text>')
    # series
    for s in series:
        color = s.get("color", "#0F766E")
        values = s.get("values") or []
        seg: list[str] = []
        segments: list[list[tuple[float, float]]] = []
        for i, v in enumerate(values):
            if v is None:
                if seg:
                    segments.append(seg)
                    seg = []
                continue
            seg.append((_x(i, n, left, right), y(float(v))))
        if seg:
            segments.append(seg)
        stroke_w = "2.6" if s.get("isOur") else "2"
        for sg in segments:
            if len(sg) == 1:
                x0, y0 = sg[0]
                parts.append(f'<circle cx="{x0:.1f}" cy="{y0:.1f}" r="3" fill="{color}"/>')
                continue
            pts = " ".join(f"{px:.1f},{py:.1f}" for px, py in sg)
            parts.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="{stroke_w}" '
                         f'stroke-linejoin="round" stroke-linecap="round"/>')
            for px, py in sg:
                parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="2.6" fill="#fff" stroke="{color}" stroke-width="1.8"/>')
    parts.append("</svg>")
    return "".join(parts)


def donut_svg(source_types: list[dict], total: int | None = None, size: int = 176) -> str:
    rows = [r for r in source_types if r.get("count")]
    total = total if total is not None else sum(r["count"] for r in rows)
    cx = cy = size / 2
    r = size / 2 - 14
    circ = 2 * 3.141592653589793 * r
    parts = [f'<svg class="donut-svg" viewBox="0 0 {size} {size}" width="{size}" height="{size}" '
             f'role="img" aria-label="공략 출처 유형별 인용 비중 도넛 차트" xmlns="http://www.w3.org/2000/svg">']
    parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r:.1f}" fill="none" stroke="#E2E8F0" stroke-width="20"/>')
    offset = 0.0
    for row in rows:
        frac = row["count"] / total if total else 0
        length = circ * frac
        if length <= 0:
            continue
        parts.append(
            f'<circle cx="{cx}" cy="{cy}" r="{r:.1f}" fill="none" stroke="{row["color"]}" stroke-width="20" '
            f'stroke-dasharray="{length:.2f} {circ - length:.2f}" stroke-dashoffset="{-offset:.2f}" '
            f'transform="rotate(-90 {cx} {cy})" stroke-linecap="butt"/>'
        )
        offset += length
    parts.append(f'<text x="{cx}" y="{cy-2}" text-anchor="middle" font-size="26" font-weight="700" fill="#0F172A">{total}</text>')
    parts.append(f'<text x="{cx}" y="{cy+16}" text-anchor="middle" font-size="10" fill="#64748B">인용</text>')
    parts.append("</svg>")
    return "".join(parts)


def sparkline_svg(values: list, color: str = "#0F766E", width: int = 84, height: int = 28) -> str:
    nums = [(i, float(v)) for i, v in enumerate(values or []) if v is not None]
    if not nums:
        return ""
    vmin = min(v for _, v in nums)
    vmax = max(v for _, v in nums)
    span = max(1.0, vmax - vmin)
    pad = 4.0
    pts = []
    for i, v in nums:
        x = pad + (width - 2 * pad) * (i / max(1, len(values) - 1))
        y = pad + (height - 2 * pad) * ((v - vmin) / span)  # 낮은 순위(작은 숫자)=위
        pts.append((x, y))
    out = [f'<svg class="spark-svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" aria-hidden="true" '
           f'xmlns="http://www.w3.org/2000/svg">']
    if len(pts) > 1:
        out.append('<polyline points="' + " ".join(f"{x:.1f},{y:.1f}" for x, y in pts) +
                   f'" fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>')
    for x, y in pts:
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.2" fill="{color}"/>')
    out.append("</svg>")
    return "".join(out)
