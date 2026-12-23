"""v5 처방전(Rx) — "이번 주 처방전 한 장" 계산 (순수 함수 · 네트워크 없음).

v4의 '주간 1답변 역전 작전서'를 처방전(복약 카드) 형식으로 다시 쓴다.
  · 처방: 이번 주 할 딱 한 가지 — (AI × 채널) + 그대로 붙여넣는 문단 3줄·FAQ 3문항
  · 문진: "이번 주에 쓸 수 있는 채널"을 고르면 같은 가게라도 처방이 달라진다
  · 복약: 3단계 체크리스트 + 마감 D-day(공휴일·주말 제외 영업일) + 재진(다음 측정 공개)
  · 약사 메모: GenRank 데이터에서 새로 찾은 사실 3가지(전국 vs 동네 · 10위 빈 자리 ·
    인용한 그 가게 페이지가 추천 목록에 그대로)
  · 복약 일정·알림은 .ics(캘린더)로 내보낸다

날짜·공휴일: 우주항공청 「2027년 월력요항」(2026-06-29 발표)과 「관공서의 공휴일에 관한 규정」 기준.
GenRank 주간 측정은 일요일, 결과 공개는 다음 날 월요일 09:00 KST (GenRank.com 공모전 안내 기준).
"""
from __future__ import annotations

import hashlib
import re
from datetime import date, datetime, time, timedelta, timezone

from .battle import build_weekly_brief, josa, next_check_datetime
from .textmatch import matched_citations_for_response

KST = timezone(timedelta(hours=9))
WEEKDAY_KR = "월화수목금토일"
DASH = "—"

# 2026-12 ~ 2027-12 관공서 공휴일(우주항공청 2027년 월력요항 · 관공서의 공휴일에 관한 규정)
HOLIDAYS_KR: dict[str, str] = {
    "2026-12-25": "성탄절",
    "2027-01-01": "신정",
    "2027-02-06": "설 연휴",
    "2027-02-07": "설날",
    "2027-02-08": "설 연휴",
    "2027-02-09": "대체공휴일(설날)",
    "2027-03-01": "삼일절",
    "2027-05-01": "노동절",
    "2027-05-03": "대체공휴일(노동절)",
    "2027-05-05": "어린이날",
    "2027-05-13": "부처님오신날",
    "2027-06-06": "현충일",
    "2027-07-17": "제헌절",
    "2027-07-19": "대체공휴일(제헌절)",
    "2027-08-15": "광복절",
    "2027-08-16": "대체공휴일(광복절)",
    "2027-09-14": "추석 연휴",
    "2027-09-15": "추석",
    "2027-09-16": "추석 연휴",
    "2027-10-03": "개천절",
    "2027-10-04": "대체공휴일(개천절)",
    "2027-10-09": "한글날",
    "2027-10-11": "대체공휴일(한글날)",
    "2027-12-25": "성탄절",
    "2027-12-27": "대체공휴일(성탄절)",
}
HOLIDAY_SOURCE = "우주항공청 「2027년 월력요항」(2026-06-29)·「관공서의 공휴일에 관한 규정」"

# 문진 — "이번 주에 쓸 수 있는 채널" 4가지(+자동). 그룹 → 채널 유형
CHANNEL_GROUPS: list[dict] = [
    {"key": "auto", "label": "어디든 좋아요", "sub": "역전 효율이 가장 높은 1곳 자동", "types": None},
    {"key": "official", "label": "자사 홈페이지", "sub": "공식 홈페이지·예약 페이지", "types": ["official"]},
    {"key": "portal", "label": "블로그·카페", "sub": "네이버 블로그·카페·커뮤니티", "types": ["portal", "community"]},
    {"key": "directory", "label": "지도·플레이스", "sub": "네이버 지도·플레이스·중개", "types": ["directory"]},
    {"key": "specialty", "label": "기사·전문 사이트", "sub": "지역 전문 사이트·언론·공공", "types": ["specialty", "media", "public"]},
]
_GROUP_BY_KEY = {g["key"]: g for g in CHANNEL_GROUPS}
_TYPE_TO_GROUP = {t: g["key"] for g in CHANNEL_GROUPS if g["types"] for t in g["types"]}
CHANNEL_DISPLAY = {
    "official": "자사 홈페이지", "portal": "블로그·카페", "directory": "지도·플레이스",
    "specialty": "지역 전문 사이트", "media": "기사·매체", "community": "커뮤니티",
    "public": "공공", "other": "기타",
}


def channel_display(channel_type: str | None, fallback: str | None = None) -> str:
    return CHANNEL_DISPLAY.get(channel_type or "") or fallback or "인용 채널"


# ------------------------------------------------------------------ 날짜·공휴일

def _date_label(d: date, with_year: bool = False) -> str:
    base = f"{d.month}월 {d.day}일 ({WEEKDAY_KR[d.weekday()]})"
    return f"{d.year}년 {base}" if with_year else base


def _short_date(d: date) -> str:
    return f"{d.month}/{d.day}({WEEKDAY_KR[d.weekday()]})"


def _is_business(d: date) -> bool:
    return d.weekday() < 5 and d.isoformat() not in HOLIDAYS_KR


def build_schedule(diagnosis: dict, now: datetime | None = None) -> dict:
    """이번 주 처방의 유효기간(마감 D-day)과 복약 일정을 계산한다.

    · 다음 측정일: 스냅샷 측정 주(일요일 시작) + 7일 → 일요일
    · 반영 마감: 측정일 전날(토요일) 23:59 KST
    · 결과 공개(재진): 측정일 다음 날 월요일 09:00 KST
    """
    now = now or datetime.now(KST)
    if now.tzinfo is None:
        now = now.replace(tzinfo=KST)
    today = now.astimezone(KST).date()
    ws = diagnosis.get("weekStart")
    try:
        week_start = date.fromisoformat(str(ws)) if ws else today
    except ValueError:
        week_start = today
    measure = week_start + timedelta(days=7)
    while measure - timedelta(days=1) < today:      # 마감(토요일)이 이미 지났으면 다음 주로
        measure += timedelta(days=7)
    deadline = measure - timedelta(days=1)
    publish = datetime.combine(measure + timedelta(days=1), time(9, 0), tzinfo=KST)

    holidays = []
    business: list[date] = []
    d = today
    while d <= deadline:
        iso = d.isoformat()
        if iso in HOLIDAYS_KR:
            holidays.append({"iso": iso, "label": _short_date(d), "name": HOLIDAYS_KR[iso]})
        if _is_business(d):
            business.append(d)
        d += timedelta(days=1)

    holiday_note = " · ".join(f"{h['label']} {h['name']} 휴무" for h in holidays)
    if business:
        remaining_label = f"남은 영업일 {len(business)}일 ({'·'.join(_short_date(x) for x in business)})"
    elif today < deadline:
        remaining_label = f"남은 영업일 없음 ({holiday_note or '주말'} 뒤 {_date_label(deadline)} 마감)"
    else:
        remaining_label = "오늘이 반영 마감일이에요"
    calendar_days = (deadline - today).days
    first = business[0] if business else today
    second = business[1] if len(business) > 1 else first

    return {
        "todayIso": today.isoformat(),
        "todayLabel": _date_label(today, with_year=True),
        "measureIso": measure.isoformat(),
        "measureLabel": _date_label(measure),
        "deadlineIso": deadline.isoformat(),
        "deadlineLabel": _date_label(deadline),
        "deadlineTime": "23:59",
        "dday": calendar_days,
        "ddayLabel": f"D-{calendar_days}" if calendar_days > 0 else "D-DAY",
        "businessDays": len(business),
        "businessDates": [x.isoformat() for x in business],
        "remainingLabel": remaining_label,
        "holidays": holidays,
        "holidayNote": holiday_note,
        "step1Label": _short_date(first),
        "step2Label": _short_date(second),
        "checkIso": publish.isoformat(),
        "checkLabel": f"{publish.month}월 {publish.day}일 ({WEEKDAY_KR[publish.weekday()]}) 09:00 KST",
        "checkShort": _short_date(publish.date()),
        "holidaySource": HOLIDAY_SOURCE,
    }


# ------------------------------------------------------------------ 발견 3가지 (v5)

def _union_entities(snapshot: dict) -> dict[str, dict]:
    """이번 주 6개 AI 응답(entities)의 합집합 — 브랜드별로 부른 AI 집합."""
    out: dict[str, dict] = {}
    for r in snapshot.get("responses") or []:
        if r.get("status") not in (None, "ok"):
            continue
        for e in r.get("entities") or []:
            eid = e.get("id")
            if not eid:
                continue
            row = out.setdefault(eid, {"id": eid, "name": e.get("name") or eid, "ais": set()})
            row["ais"].add(r.get("modelId"))
            if not row["name"] or row["name"] == eid:
                row["name"] = e.get("name") or row["name"]
    return out


def _surface_short(diagnosis: dict, model_id: str) -> str:
    for s in diagnosis.get("surfaces") or []:
        if s.get("modelId") == model_id:
            return s.get("shortName") or s.get("name") or model_id
    return model_id


def _disc_local_vs_national(snapshot: dict, diagnosis: dict) -> dict | None:
    """발견 A — 전국 1~10위와 이 동네 AI 답변은 다른 목록."""
    nb = diagnosis.get("nationalBenchmark") or snapshot.get("nationalBenchmark") or {}
    rows = sorted([r for r in (nb.get("rows") or []) if r.get("name")], key=lambda r: r.get("rank") or 99)[:10]
    if not rows:
        return None
    region_name = (diagnosis.get("region") or {}).get("nameKo", "이 지역")
    union = _union_entities(snapshot)
    reg_names = {v["name"] for v in union.values()}
    reg_names |= {r.get("name") for r in diagnosis.get("rankingRowsAll") or [] if r.get("name")}
    overlap = [r for r in rows if r["name"] in reg_names]
    union_n = len(union) if union else len(reg_names)
    top = rows[0]
    bm = top.get("byModel") or {}
    top_ais = [k for k, v in bm.items() if v]
    trials = nb.get("trialsTotal")
    top_ai_txt = (f"{len(top_ais)}개 AI 모두가 " if len(top_ais) >= max(2, len(diagnosis.get("surfaces") or []) - 1) else f"{len(top_ais)}개 AI가 ")
    if overlap:
        title = f"전국 {len(rows)}곳 중 {len(overlap)}곳은 {region_name} AI 답변에도 나온다"
        body = (f"{nb.get('label', '전국 벤치마크')} 상위 {len(rows)}곳과 {region_name} 이번 주 6개 AI 답변 {union_n}곳을 맞대어 보면 "
                f"{len(overlap)}곳이 겹칩니다. 겹친 곳: {', '.join(r['name'] for r in overlap[:4])}. "
                f"나머지는 전국 목록에만, 또는 동네 목록에만 있습니다 — AI는 '전국'과 '동네'를 다른 목록으로 답합니다.")
    else:
        title = f"전국 1위 {josa(top['name'], '은는')} {region_name} AI 6곳에서 한 번도 안 불렸다"
        body = (f"{nb.get('label') or '전국 벤치마크'}에서 {josa(top['name'], '은는')} {top.get('mentions', DASH)}/{trials or DASH}답변·{top_ai_txt}불렸지만, "
                f"{region_name} 이번 주 6개 AI가 부른 {union_n}곳에는 없습니다. 전국 상위 {len(rows)}곳 중 {region_name} 답변에 나온 곳은 "
                f"{len(overlap)}곳 — AI는 '전국'과 '동네'를 완전히 다른 목록으로 답합니다. 동네 1위는 동네 답변에서만 만들어집니다.")
    ev = []
    for r in rows[:3]:
        rb = r.get("byModel") or {}
        n_ai = sum(1 for v in rb.values() if v)
        ev.append(f"전국 #{r.get('rank')} {r['name']} — {r.get('mentions', DASH)}/{trials or DASH}답변 · {n_ai}개 AI")
    reg_sample = [v["name"] for v in list(union.values())[:3]]
    if reg_sample:
        ev.append(f"{region_name} 이번 주 6개 AI가 부른 {union_n}곳: {', '.join(reg_sample)} 등")
    return {
        "eyebrow": "전국 vs 동네",
        "stat": f"{len(overlap)}/{len(rows)}",
        "statLabel": f"전국 {len(rows)}곳 중 {region_name} 6개 AI 답변에 나온 곳",
        "title": title,
        "body": body,
        "evidence": ev,
        "method": "전국 카테고리 matrix(4주) × 지역 질문 results 이번 주 응답 교차",
    }


def _disc_empty_seat(snapshot: dict, diagnosis: dict) -> dict:
    """발견 B — 10위 자리(목표 순위)를 이번 주 AI 몇 곳이 불렀나."""
    target = diagnosis.get("target") or {}
    our = diagnosis.get("brand") or {}
    surfaces = diagnosis.get("surfaces") or []
    n_ai = len(surfaces)
    tid = target.get("id")
    called_by = []
    if tid:
        for r in snapshot.get("responses") or []:
            if r.get("status") not in (None, "ok"):
                continue
            if any(e.get("id") == tid for e in (r.get("entities") or [])):
                called_by.append(_surface_short(diagnosis, r.get("modelId")))
    k = len(called_by)
    tname = target.get("name") or "10위"
    trank = target.get("rank") or 10
    tscore = target.get("score")
    gap = diagnosis.get("gapScoreLabel", DASH)
    gains = [o.get("gain1") for o in ((diagnosis.get("battle") or {}).get("options") or []) if o.get("gain1") is not None]
    gain_min = min(gains) if gains else None
    gain_max = max(gains) if gains else None
    our_name = our.get("name", "우리")
    one_gain = (f"1답변이면(가장 약한 AI에서도 +{gain_min}점)" if gain_min is not None else "1답변이면")
    if k == 0:
        title = f"{trank}위 자리는 이번 주 AI {n_ai}곳 중 0곳이 부른 '빈 자리'"
        body = (f"이번 주 {n_ai}개 AI 어느 곳도 {josa(tname, '을를')} 부르지 않았는데, 4주 누적({target.get('mentions4w', DASH)}답변"
                + (f"·{tscore}점" if tscore is not None else "") + f")으로 {trank}위를 지키고 있어요. "
                f"{josa(our_name, '과와')}는 {gap}점 차 — {one_gain} 뒤집힙니다.")
        stat_label = f"이번 주 {trank}위 자리를 부른 AI"
    elif k >= n_ai:
        title = f"{trank}위 자리는 이번 주 {n_ai}곳 모두가 부르고 있다"
        body = (f"{josa(tname, '은는')} 이번 주 {n_ai}개 AI 모두에서 불렸고 4주 {target.get('mentions4w', DASH)}답변"
                + (f"·{tscore}점" if tscore is not None else "") + f". {josa(our_name, '과와')}의 격차는 {gap}점입니다.")
        stat_label = f"이번 주 {trank}위 자리를 부른 AI"
    else:
        title = f"{trank}위 자리를 이번 주 {k}곳({', '.join(called_by[:2])})이 부르고 있다"
        body = (f"{josa(tname, '은는')} 이번 주 {n_ai}개 AI 중 {k}곳에서 불렸고, 4주 {target.get('mentions4w', DASH)}답변"
                + (f"·{tscore}점" if tscore is not None else "") + f"으로 {trank}위입니다. "
                f"{josa(our_name, '과와')}의 격차는 {gap}점 — {one_gain} 뒤집힙니다.")
        stat_label = f"이번 주 {trank}위 자리를 부른 AI"
    ev = [
        f"{trank}위 {tname} — 4주 {target.get('mentions4w', DASH)}답변" + (f" · {tscore}점" if tscore is not None else "")
        + (f" · 이번 주 {k}곳: {', '.join(called_by)}" if called_by else f" · 이번 주 {n_ai}곳 모두 0곳"),
        f"{our.get('name', '우리')} — {our.get('rankLabel', DASH)}"
        + (f" · {our.get('scoreLabel')}점" if our.get("score") is not None else "")
        + f" · 4주 {our.get('mentions4w', DASH)}/{our.get('trials4w', DASH)} ({our.get('mentionRatePct', DASH)})",
    ]
    if gain_min is not None and gain_max is not None:
        ev.append(f"1답변 점수: AI별 +{gain_min}~+{gain_max}점 → 현재 격차 {gap}점이면 1답변으로 역전")
    return {
        "eyebrow": "10위 빈 자리",
        "stat": f"{k}/{n_ai}곳",
        "statLabel": stat_label,
        "title": title,
        "body": body,
        "evidence": ev,
        "method": "지역 질문 results 이번 주 응답 entities × 지역 순위 목표 브랜드 교차",
    }


def _disc_homepage_match(snapshot: dict, diagnosis: dict) -> dict | None:
    """발견 C — 어떤 AI는 자기가 인용한 '그 가게 페이지'의 주인을 그대로 추천한다."""
    surfaces = diagnosis.get("surfaces") or []
    best = None
    for r in snapshot.get("responses") or []:
        if r.get("status") not in (None, "ok"):
            continue
        ents = r.get("entities") or []
        if not ents:
            continue
        matched = matched_citations_for_response(r)
        own = [m for m in matched if (m.get("type") not in ("directory", "public"))]
        if best is None or len(own) > len(best["own"]):
            best = {"resp": r, "ents": ents, "own": own, "all": matched}
    if not best or not best["own"]:
        return None
    short = _surface_short(diagnosis, best["resp"].get("modelId"))
    n_ent = len(best["ents"])
    n_own = len(best["own"])
    if n_own >= n_ent:
        title = f"{short}가 추천한 {n_ent}곳은 {short}가 인용한 그 가게 페이지 {n_own}곳 그대로"
        body = (f"{short}는 이번 주 {', '.join(m['domain'] for m in best['own'][:3])}을(를) 인용했고, "
                f"답변에 올린 {n_ent}곳도 정확히 그 페이지의 주인({', '.join(m['entityName'] for m in best['own'][:3])})이었습니다. "
                f"다른 AI는 지도·블로그를 읽고 추천하지만, {short}는 '가게 페이지' 자체를 근거로 답합니다.")
    else:
        title = f"{short}가 추천한 {n_ent}곳 중 {n_own}곳은 {short}가 인용한 그 가게 페이지의 주인"
        body = (f"{short}가 이번 주 부른 {n_ent}곳 가운데 {n_own}곳({', '.join(m['entityName'] for m in best['own'][:3])})은 "
                f"{short}가 같은 답변에서 인용한 페이지({', '.join(m['domain'] for m in best['own'][:3])})의 주인이었습니다. "
                f"AI가 읽은 가게 페이지가 추천 목록으로 그대로 올라오는 경우가 있습니다.")
    ev = []
    for m in best["own"][:4]:
        ev.append(f"{m['entityName']} ← {m['domain']} 「{m.get('title') or ''}」")
    ev.append(f"{short} 추천 {n_ent}곳 중 {n_own}곳이 인용한 페이지의 주인 · 비교: 6개 AI가 인용한 출처 유형에서 지도·플레이스가 가장 많음")
    return {
        "eyebrow": "인용한 집이 추천됐다",
        "stat": f"{n_own}/{n_ent}",
        "statLabel": f"{short} 추천 {n_ent}곳 중 그 AI가 인용한 '그 가게 페이지'의 주인",
        "title": title,
        "body": body,
        "evidence": ev,
        "method": "같은 응답의 citations.title(인용 페이지 제목) ↔ entities(추천 목록) 이름 매칭",
    }


def _disc_consensus(snapshot: dict, diagnosis: dict) -> dict:
    """발견 D — AI 6곳이 만장일치로 부른 브랜드는 몇 곳인가."""
    dis = diagnosis.get("disagreement") or {}
    union = _union_entities(snapshot)
    n_ai = len(diagnosis.get("surfaces") or [])
    union_n = len(union) or dis.get("unionCount") or 0
    counts = [len(v["ais"]) for v in union.values()] or [0]
    max_k = max(counts)
    all_n = sum(1 for c in counts if c >= n_ai)
    one_n = sum(1 for c in counts if c == 1)
    pct = round(one_n / union_n * 100, 1) if union_n else 0.0
    both = sum(1 for c in counts if c >= 2)
    if all_n == 0:
        title = f"AI {n_ai}곳이 만장일치로 부른 곳은 0곳 — 가장 많이 불려도 {max_k}/{n_ai}곳"
        body = (f"이번 주 {n_ai}개 AI가 부른 브랜드는 모두 {union_n}곳. 그중 {one_n}곳({pct}%)은 단 1곳에서만 불렸고, "
                f"2곳 이상이 동의한 곳은 {both}곳뿐입니다. {n_ai}곳 모두가 부른 브랜드는 한 곳도 없습니다 — "
                f"'한 AI만 불리면 아직 절반'이라는 뜻이에요.")
    else:
        title = f"AI {n_ai}곳이 모두 부른 곳은 {all_n}곳 — 가장 많이 불린 곳은 {max_k}/{n_ai}곳"
        body = (f"이번 주 {n_ai}개 AI가 부른 브랜드 {union_n}곳 중 {all_n}곳은 {n_ai}곳 모두에서 불렸고, "
                f"{one_n}곳({pct}%)은 단 1곳에서만 불렸습니다. 가장 많이 불린 브랜드는 {max_k}곳에서 불렸습니다.")
    ev = [f"합집합 {union_n}곳 · 1곳에서만 {one_n}곳 · 2곳 이상 {both}곳 · {n_ai}곳 모두 {all_n}곳",
          f"가장 많이 불린 곳: {max_k}곳" + (f" · 1개 AI만 믿으면 추천의 평균 {dis.get('avgOutsidePct')}%가 10위권 밖" if dis.get("avgOutsidePct") is not None else "")]
    return {
        "eyebrow": "만장일치의 부재",
        "stat": f"{all_n}곳",
        "statLabel": f"{n_ai}개 AI 모두가 부른 브랜드",
        "title": title,
        "body": body,
        "evidence": ev,
        "method": "이번 주 6개 AI 응답 entities의 브랜드별 등장 AI 수 집계",
    }


def rx_discoveries(snapshot: dict, diagnosis: dict) -> list[dict]:
    """v5 발견 3가지 — 우선순위 [전국vs동네, 10위 빈 자리, 인용한 집이 추천됐다] → 모자라면 [만장일치] 보충."""
    pool = [
        _disc_local_vs_national(snapshot, diagnosis),
        _disc_empty_seat(snapshot, diagnosis),
        _disc_homepage_match(snapshot, diagnosis),
        _disc_consensus(snapshot, diagnosis),
    ]
    out = [x for x in pool if x][:3]
    for i, x in enumerate(out, 1):
        x["no"] = i
    return out


# ------------------------------------------------------------------ 콤보 선택·후보

def _best_combo(diagnosis: dict, group_key: str | None, surface_id: str | None = None) -> dict | None:
    combos = (diagnosis.get("simulator") or {}).get("combosAll") or []
    if not combos:
        return None
    if group_key:
        g = _GROUP_BY_KEY.get(group_key)
        types = g["types"] if g else None
    else:
        types = None
    cand = [c for c in combos if (not surface_id or c.get("surfaceId") == surface_id)
            and (types is None or c.get("channelType") in types)]
    if not cand:
        return None
    # combosAll 은 역전 효율 내림차순. 동점이면 가중치 큰 AI.
    cand.sort(key=lambda c: (-(c.get("efficiencyScore") or 0), -(c.get("weight") or 0), c.get("surfaceId") or ""))
    return cand[0]


def _candidate(diagnosis: dict, key: str, label: str, surface_id: str | None, channel_type: str | None,
               extra: int, now: datetime) -> dict | None:
    brief = build_weekly_brief(diagnosis, surface_id, extra, now, channel_type=channel_type)
    if not brief:
        return None
    b = brief
    return {
        "key": key,
        "label": label,
        "surfaceId": b.get("surfaceId"),
        "surfaceShort": b.get("surfaceShort"),
        "channelType": b.get("channelType"),
        "channelLabel": b.get("channelLabel"),
        "channelColor": b.get("channelColor"),
        "headline": f"{b.get('surfaceShort')}에 {channel_display(b.get('channelType'), b.get('channelLabel'))} 문단 3줄",
        "headlineMain": b.get("surfaceShort"),
        "headlineChannel": channel_display(b.get("channelType"), b.get("channelLabel")),
        "channelDisplay": channel_display(b.get("channelType"), b.get("channelLabel")),
        "domainList": b.get("domainList"),
        "mainDomain": b.get("mainDomain"),
        "sharePct": b.get("sharePct"),
        "count": b.get("count"),
        "channelTotal": b.get("channelTotal"),
        "efficiencyScore": b.get("efficiencyScore"),
        "weightPct": b.get("weightPct"),
        "deficitPct": b.get("deficitPct"),
        "answersNeeded": b.get("answersNeeded"),
        "added": b.get("added"),
        "projectedScore": b.get("projectedScore"),
        "targetScore": b.get("targetScore"),
        "targetRank": b.get("targetRank"),
        "targetName": b.get("targetName"),
        "verdict": b.get("verdict"),
        "beatsTarget": b.get("beatsTarget"),
        "gapAfter": b.get("gapAfter"),
        "projectedRank": b.get("projectedRank"),
        "rankLine": b.get("rankLine"),
        "paragraphLines": b.get("paragraphLines") or [],
        "paragraph": b.get("paragraph") or "",
        "faq": b.get("faq") or [],
        "faqText": b.get("faqText") or "",
        "briefText": b.get("briefText") or "",
        "briefMarkdown": b.get("briefMarkdown") or "",
    }


def _checklist_for(rx: dict, c: dict) -> list[dict]:
    qtext = (rx.get("question") or {}).get("text") or "지역 추천"
    return [
        {"no": 1, "id": "dose", "text": f"{c['channelDisplay']}에 문단 3줄 올리기 — {c['mainDomain']}"},
        {"no": 2, "id": "faq", "text": f"같은 곳에 FAQ 3문항 올리기 (질문 «{qtext}» 대응)"},
        {"no": 3, "id": "recheck", "text": f"{rx['schedule']['checkLabel']}에 다시 열어 재진 — 새 측정에서 '{c['surfaceShort']}' 등장 확인"},
    ]


def _rx_copy_text(rx: dict, cand: dict | None = None) -> str:
    b = rx["brand"]
    s = rx["schedule"]
    c = cand or rx["selected"]
    checklist = rx.get("checklist") if cand is None else _checklist_for(rx, c)
    lines = [
        "[GEO 닥터 — 이번 주 AI 입소문 처방전]",
        f"처방번호 {rx['no']} · 측정 주 {rx['weekLabel']} ({rx['weekStart']}) · 출처: GenRank.com",
        f"환자: {b['name']} ({rx['region']['fullName']} · {rx['category']['nameKo']})",
        "",
        f"■ 이번 주 처방: {c['headline']}",
        f"■ 진단: {rx['diagnosisLine']}",
        f"■ 근거: 가중치 {c['weightPct']}% × 언급 결손 {c['deficitPct']}% × 채널 점유 {c['sharePct']}% → 역전 효율 {c['efficiencyScore']}"
        + (f" · {c['added']}답변 확보 시 예상 {c['projectedScore']}점 {c['verdict']}{c['rankLine']}" if c.get("projectedScore") is not None else ""),
        "",
        "[복약 — 이번 주 3단계]",
    ]
    for it in checklist:
        lines.append(f"☐ {it['no']}. {it['text']}")
    lines += [
        "",
        "[어디에] " + f"{c['channelDisplay']} · {c['domainList']}",
        "",
        "[추가할 문단 초안]",
        c["paragraph"],
        "",
        "[FAQ 3문항]",
        c["faqText"],
        "",
        f"■ 이번 주 반영 마감: {s['deadlineLabel']} {s['deadlineTime']} · {s['remainingLabel']}"
        + (f" · {s['holidayNote']}" if s.get("holidayNote") else ""),
        f"■ 재진(새 측정 공개): {s['checkLabel']}",
        f"■ 다음 측정일: {s['measureLabel']} (GenRank 주간 측정은 일요일)",
    ]
    links = rx.get("links") or {}
    if links.get("question"):
        lines.append(f"■ GenRank.com 질문 원본: {links['question']}")
    if links.get("brand"):
        lines.append(f"■ GenRank.com 브랜드 원본: {links['brand']}")
    lines.append("■ AI가 추천한 브랜드 순위입니다 (품질·판매 순위 아님)")
    return "\n".join(lines)


def _rx_markdown(ctx: dict) -> str:
    rx = ctx
    b = rx["brand"]
    s = rx["schedule"]
    c = rx["selected"]
    md = [
        f"# GEO 닥터 이번 주 처방전 — {b['name']}",
        "",
        f"- 처방번호: {rx['no']} · 측정 주 {rx['weekLabel']} ({rx['weekStart']}) · 출처: GenRank.com",
        f"- 환자: {rx['region']['fullName']} {rx['category']['nameKo']} · {b['name']} ({b['rankLabel']}"
        + (f" · {b['scoreLabel']}점" if b.get("score") is not None else "") + ")",
        f"- **이번 주 처방: {c['headline']}**",
        f"- 진단: {rx['diagnosisLine']}",
        f"- 근거: 가중치 {c['weightPct']}% × 언급 결손 {c['deficitPct']}% × 채널 점유 {c['sharePct']}% → 역전 효율 {c['efficiencyScore']}",
        f"- 반영 마감: {s['deadlineLabel']} {s['deadlineTime']} ({s['ddayLabel']} · {s['remainingLabel']})",
        f"- 재진: {s['checkLabel']}",
        "",
        "## 복약 — 이번 주 3단계",
    ]
    for it in rx["checklist"]:
        md.append(f"- [ ] {it['no']}. {it['text']}")
    md += [
        "",
        "## ① 어디에",
        f"{c['channelDisplay']} — 상위 도메인: {c['domainList']}",
        "",
        "## ② 무엇을 — 추가할 문단 초안",
        c["paragraph"],
        "",
        "## FAQ 3문항",
        c["faqText"],
        "",
        "## 이번 주 약사 메모",
    ]
    for d in rx["discoveries"]:
        md.append(f"- **{d['eyebrow']} ({d['stat']})** — {d['title']}")
    md += [
        "",
        "> AI가 추천한 브랜드 순위입니다 (품질·판매 순위 아님). 예상 점수는 참고 추정치이며 GenRank.com 공식 점수가 아닙니다.",
    ]
    return "\n".join(md)


def build_rx(diagnosis: dict, snapshot: dict | None = None, *, channel_pref: str | None = None,
             surface_pref: str | None = None, extra: int = 1, now: datetime | None = None) -> dict:
    """처방전 모델. diagnosis(+snapshot) → 화면·.md·API 가 함께 쓰는 dict."""
    now = now or datetime.now(KST)
    if now.tzinfo is None:
        now = now.replace(tzinfo=KST)
    snapshot = snapshot or {}
    surfaces = diagnosis.get("surfaces") or []
    surface_ids = {s["modelId"] for s in surfaces}
    battle = diagnosis.get("battle") or {}
    target = battle.get("target") or {}
    extra = max(1, min(5, int(extra or 1)))

    # 후보: auto + 채널 4 + AI 6
    cands: dict[str, dict] = {}
    auto_c = _candidate(diagnosis, "auto", "자동 (역전 효율 1순위)",
                        battle.get("targetSurfaceId"), None, extra, now)
    if auto_c:
        cands["auto"] = auto_c
    group_best: dict[str, dict] = {}
    for g in CHANNEL_GROUPS:
        if g["key"] == "auto":
            continue
        combo = _best_combo(diagnosis, g["key"])
        if not combo:
            continue
        c = _candidate(diagnosis, g["key"], g["label"], combo.get("surfaceId"), combo.get("channelType"), extra, now)
        if c:
            cands[g["key"]] = c
            group_best[g["key"]] = {"surfaceShort": c["surfaceShort"], "channelLabel": c["channelLabel"],
                                    "efficiencyScore": c["efficiencyScore"]}
    for s in surfaces:
        c = _candidate(diagnosis, "ai:" + s["modelId"], s.get("shortName") or s.get("name"),
                       s["modelId"], None, extra, now)
        if c:
            cands[c["key"]] = c

    # 선택: 채널 문진 → AI 지정 → 자동
    channel_pref = (channel_pref or "").strip().lower() or None
    selected_key = "auto"
    if channel_pref and channel_pref in cands and channel_pref != "auto":
        selected_key = channel_pref
    elif surface_pref and ("ai:" + surface_pref) in cands:
        selected_key = "ai:" + surface_pref
    elif channel_pref and channel_pref.startswith("ai:"):
        # AI 지정: 그 AI의 1순위 채널
        real = channel_pref[3:]
        if ("ai:" + real) in cands:
            selected_key = "ai:" + real
    if selected_key == "auto" and not cands.get("auto"):
        # 자동 후보가 없으면 첫 후보
        selected_key = next(iter(cands), None)
    if selected_key is None:
        raise ValueError("no prescription candidate")
    sel = cands[selected_key]

    schedule = build_schedule(diagnosis, now)
    brand = diagnosis["brand"]
    target_d = diagnosis.get("target") or {}
    region = diagnosis.get("region") or {}
    category = diagnosis.get("category") or {}
    links = diagnosis.get("links") or {}

    disclosures = [r for r in snapshot.get("responses") or [] if r.get("status") in (None, "ok")]
    our_week_ai = sum(1 for r in disclosures if any(e.get("id") == brand["id"] for e in (r.get("entities") or [])))
    n_ai = len(surfaces)
    diagnosis_line = (f"4주 {brand['trials4w']}답변 중 {brand['mentions4w']}번 언급({brand['mentionRatePct']}) · "
                      f"{brand['rankLabel']}" + (f" · {brand['scoreLabel']}점" if brand.get("score") is not None else "")
                      + (f" · {target_d.get('label')} {diagnosis.get('gapScoreLabel')}점 차" if diagnosis.get("gapScore") is not None else "")
                      + f" · 이번 주 {n_ai}곳 중 {our_week_ai}곳 언급")

    checklist = _checklist_for({"question": diagnosis.get("question") or {}, "schedule": schedule}, sel)

    rx = {
        "version": "v5",
        "no": diagnosis.get("prescriptionNo") or "",
        "weekLabel": diagnosis.get("weekLabel"),
        "weekStart": diagnosis.get("weekStart"),
        "methodologyVersion": diagnosis.get("methodologyVersion"),
        "region": region,
        "category": category,
        "question": diagnosis.get("question") or {},
        "brand": {
            "id": brand["id"], "name": brand["name"], "rank": brand.get("rank"), "rankLabel": brand["rankLabel"],
            "score": brand.get("score"), "scoreLabel": brand.get("scoreLabel"),
            "mentions4w": brand.get("mentions4w"), "trials4w": brand.get("trials4w"),
            "mentionRatePct": brand.get("mentionRatePct"),
        },
        "target": target_d,
        "diagnosisLine": diagnosis_line,
        "ourWeekAi": our_week_ai,
        "surfaceCount": n_ai,
        "selectedKey": selected_key,
        "channelPref": selected_key if selected_key in _GROUP_BY_KEY else "auto",
        "surfacePref": selected_key[3:] if selected_key.startswith("ai:") else None,
        "selected": sel,
        "triage": [
            {"key": g["key"], "label": g["label"], "sub": g["sub"],
             "available": g["key"] in cands,
             "surfaceShort": (group_best.get(g["key"]) or {}).get("surfaceShort", ""),
             "efficiencyScore": (group_best.get(g["key"]) or {}).get("efficiencyScore")}
            for g in CHANNEL_GROUPS
        ],
        "aiChoices": [
            {"modelId": s["modelId"], "shortName": s.get("shortName") or s.get("name"),
             "weightPct": s.get("weightPct"), "mentions4w": s.get("mentions4w"), "trials4w": s.get("trials4w"),
             "missing": s.get("missing")}
            for s in surfaces
        ],
        "schedule": schedule,
        "checklist": checklist,
        "discoveries": rx_discoveries(snapshot, diagnosis),
        "links": links,
        "baseline": {
            "weekLabel": diagnosis.get("weekLabel"), "weekStart": diagnosis.get("weekStart"),
            "rank": brand.get("rank"), "score": brand.get("score"),
            "mentions4w": brand.get("mentions4w"), "trials4w": brand.get("trials4w"),
            "ourWeekAi": our_week_ai,
        },
        "gapScoreLabel": diagnosis.get("gapScoreLabel"),
        "gapMentions": diagnosis.get("gapMentions"),
        "gapMentionsLabel": diagnosis.get("gapMentionsLabel"),
        "battle": {
            "targetSurfaceId": battle.get("targetSurfaceId"),
            "flipsWithOneAnswer": battle.get("flipsWithOneAnswer"),
            "surfaceCount": battle.get("surfaceCount"),
            "anyAiFlipsWith1": battle.get("anyAiFlipsWith1"),
            "leverage": battle.get("leverage"),
            "criterion": battle.get("criterion"),
        },
        "disagreement": diagnosis.get("disagreement") or {},
        "formula": (diagnosis.get("simulator") or {}).get("formula") or "",
        "disclaimerSim": (diagnosis.get("simulator") or {}).get("disclaimer") or "",
        "candidates": [cands[k] for k in ["auto"] + [g["key"] for g in CHANNEL_GROUPS if g["key"] != "auto"] + [f"ai:{s['modelId']}" for s in surfaces] if k in cands],
    }
    rx["copyText"] = _rx_copy_text(rx)
    rx["markdown"] = _rx_markdown(rx)
    rx["payload"] = _rx_payload(rx)
    return rx


def _rx_payload(rx: dict) -> dict:
    """JS 스위처가 쓰는 최소 데이터(후보별 문안·수치·복사문)."""
    out = []
    for c in rx["candidates"]:
        out.append({
            "key": c["key"], "label": c["label"], "surfaceId": c["surfaceId"],
            "surfaceShort": c["surfaceShort"], "channelType": c["channelType"],
            "channelLabel": c["channelLabel"], "channelDisplay": c["channelDisplay"], "headline": c["headline"],
            "headlineMain": c["headlineMain"], "headlineChannel": c["headlineChannel"],
            "domainList": c["domainList"], "mainDomain": c["mainDomain"],
            "sharePct": c["sharePct"], "count": c["count"], "channelTotal": c["channelTotal"],
            "efficiencyScore": c["efficiencyScore"], "weightPct": c["weightPct"], "deficitPct": c["deficitPct"],
            "added": c["added"], "projectedScore": c["projectedScore"], "targetScore": c["targetScore"],
            "verdict": c["verdict"], "rankLine": c["rankLine"], "beatsTarget": c["beatsTarget"],
            "paragraphLines": c["paragraphLines"], "faq": c["faq"], "faqText": c["faqText"],
            "copyText": _rx_copy_text(rx, c),
        })
    return {
        "key": rx["selectedKey"],
        "rxNo": rx["no"],
        "weekLabel": rx["weekLabel"],
        "brandName": rx["brand"]["name"],
        "regionId": rx["region"].get("id"), "categoryKey": rx["category"].get("key"), "brandId": rx["brand"].get("id"),
        "regionName": rx["region"].get("nameKo"), "categoryName": rx["category"].get("nameKo"),
        "questionText": (rx.get("question") or {}).get("text") or "",
        "basePath": f"/rx/{rx['region']['id']}/{rx['category']['key']}/{rx['brand']['id']}",
        "candidates": out,
        "checklistIds": [c["id"] for c in rx["checklist"]],
        "checklistTexts": [c["text"] for c in rx["checklist"]],
        "checkLabel": rx["schedule"]["checkLabel"],
        "deadlineLabel": rx["schedule"]["deadlineLabel"],
        "copyHeader": rx["copyText"].split("\n")[:4],
        "disclaimer": "AI가 추천한 브랜드 순위입니다 (품질·판매 순위 아님)",
        "baseline": rx["baseline"],
        "visitKey": f"{rx['region']['id']}|{rx['category']['key']}|{rx['brand']['id']}",
    }
