"""주간 1답변 역전 작전실(Battle Plan) 계산 — 순수 함수 · 네트워크 없음.

기존 진단(derive_diagnosis) 위에서 다음 4가지를 계산한다.
  1) 역전 타깃(pick): 가장 적은 노력(필요 답변 수 최소 → 역전 효율 최고)으로
     목표 순위를 뒤집는 "AI 1곳 × 인용 채널 1개"
  2) AI 불일치 인덱스: 이번 주 6개 AI가 서로 얼마나 다른 브랜드를 부르는지,
     1개 AI만 믿었을 때 추천의 몇 %가 전체 10위권 밖인지
  3) 놀라운 발견 3가지: 사각지대 브랜드 · 같은 언급 수 다른 점수 · 1답변 레버리지
  4) 주간 실행 브리프: 위 1곳에 이번 주 쓸 문단·FAQ 3문항·확인 일정 초안

모든 숫자는 snapshot / diagnosis 에서 계산한다. 값이 없으면 None(또는 '—')로 둔다.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from statistics import mean
from typing import Any

KST = timezone(timedelta(hours=9))
DASH = "—"


def _r1(x: Any) -> Any:
    if x is None:
        return None
    try:
        return round(float(x) + 1e-9, 1)
    except (TypeError, ValueError):
        return None


def _has_batchim(word: str) -> bool:
    """마지막 글자에 받침이 있는지(한글 음절만 판단, 그 외는 False)."""
    s = str(word or "").strip()
    if not s:
        return False
    code = ord(s[-1])
    if 0xAC00 <= code <= 0xD7A3:
        return (code - 0xAC00) % 28 != 0
    return False


def josa(word: Any, pair: str) -> str:
    """조사 붙임: josa('치과', '을를') → '치과를', josa('의원', '은는') → '의원은'."""
    w = str(word or "")
    return w + (pair[0] if _has_batchim(w) else pair[1])


def _projected_rank(diagnosis: dict, projected: float | None) -> int | None:
    """추정 점수(projected)가 들어갔을 때 지역 순위(점수가 더 높은 브랜드 수 + 1).

    우리 순위 이상(top N)의 행에 점수가 비어 있으면(실데이터에서 상위 3·10위만 overview 로
    점수를 채우는 경우) 순위를 추정하지 않고 None 을 돌려준다 — 과소 계산한 순위를 보여 주지 않기 위함.
    """
    if projected is None:
        return None
    rows = diagnosis.get("rankingRowsAll") or []
    our_rank = (diagnosis.get("brand") or {}).get("rank")
    scored = [r for r in rows if r.get("score") is not None]
    if not scored:
        return None
    for r in rows:
        if r.get("score") is None and r.get("rank") is not None and our_rank is not None and r["rank"] <= our_rank:
            return None
    above = sum(1 for r in scored if float(r["score"]) > projected + 1e-9)
    return 1 + above


def build_battle(diagnosis: dict) -> dict:
    """이번 주 뒤집을 1곳(AI × 채널)과 AI별 1답변 레버리지."""
    sim = diagnosis.get("simulator") or {}
    per_m = sim.get("perMentionTarget")
    max_w = sim.get("maxWeight") or 1.0
    our = diagnosis["brand"]
    target = diagnosis.get("target") or {}
    our_score = our.get("score")
    target_score = target.get("score")
    combos = sim.get("combosAll") or []

    top_combo_by_surface: dict[str, dict] = {}
    for c in combos:
        top_combo_by_surface.setdefault(c["surfaceId"], c)

    options: list[dict] = []
    for card in sim.get("surfaceCards") or []:
        mid = card["modelId"]
        old_m = int(card.get("mentions4w") or 0)
        trials_m = int(card.get("trials4w") or 4)
        max_add = max(0, trials_m - old_m)
        gain1 = None
        if per_m is not None and card.get("weight") is not None:
            gain1 = _r1(per_m * (float(card["weight"]) / max_w))
        proj1 = _r1(our_score + gain1) if (our_score is not None and gain1 is not None and max_add >= 1) else None
        need = None
        if our_score is not None and target_score is not None and per_m is not None:
            for k in range(1, max_add + 1):
                p = _r1(our_score + per_m * (float(card["weight"]) / max_w) * k)
                if p is not None and p >= target_score:
                    need = k
                    break
        top = top_combo_by_surface.get(mid)
        pr1 = _projected_rank(diagnosis, proj1)
        our_rank = our.get("rank")
        beats1 = (proj1 >= target_score) if (proj1 is not None and target_score is not None) else None
        options.append({
            "modelId": mid,
            "shortName": card.get("shortName") or card.get("name"),
            "weight": float(card.get("weight") or 0),
            "weightPct": card.get("weightPct"),
            "mentions4w": old_m,
            "trials4w": trials_m,
            "ratePct": card.get("ratePct"),
            "deficitPct": int(round((1 - float(card.get("rate4w") or 0)) * 100)),
            "missingThisWeek": bool(card.get("missing")),
            "gain1": gain1,
            "projected1": proj1,
            "projectedRank1": pr1,
            "rankGain1": (our_rank - pr1) if (our_rank is not None and pr1 is not None) else None,
            "answersNeeded": need,
            "beatsAt1": beats1,
            "gapAfter1": _r1(max(0.0, target_score - proj1)) if (proj1 is not None and target_score is not None) else None,
            "topCombo": top,
            "comboEfficiency": top.get("efficiencyScore") if top else 0,
            "channels": card.get("channels") or [],
        })

    # 1곳 선정: ① 뒤집는 데 필요한 답변 수 최소 → ② 역전 효율 최고 → ③ 가중치 최고
    feasible = [o for o in options if o["answersNeeded"] is not None]
    pool = feasible or options
    ranked = sorted(pool, key=lambda o: (
        o["answersNeeded"] if o["answersNeeded"] is not None else 99,
        -(o.get("comboEfficiency") or 0),
        -(o.get("weight") or 0),
    ))
    chosen = ranked[0] if ranked else None
    chosen_combo = (chosen or {}).get("topCombo") or {}

    gains = [o["gain1"] for o in options if o.get("gain1") is not None]
    strongest = max((o for o in options if o.get("gain1") is not None), key=lambda o: o["gain1"], default=None)
    weakest = min((o for o in options if o.get("gain1") is not None), key=lambda o: o["gain1"], default=None)
    ratio = None
    if strongest and weakest and weakest["gain1"]:
        ratio = round(strongest["gain1"] / weakest["gain1"], 1)

    flips_with_1 = sum(1 for o in options if o.get("beatsAt1") is True)
    answers_needed_count = sum(1 for o in options if o.get("answersNeeded") is not None)

    target_obj = None
    if chosen:
        target_obj = {
            "surfaceId": chosen["modelId"],
            "surfaceShort": chosen["shortName"],
            "weight": chosen["weight"],
            "weightPct": chosen["weightPct"],
            "gain1": chosen["gain1"],
            "answersNeeded": chosen["answersNeeded"],
            "projected1": chosen["projected1"],
            "projectedRank1": chosen["projectedRank1"],
            "rankGain1": chosen["rankGain1"],
            "beatsAt1": chosen["beatsAt1"],
            "gapAfter1": chosen["gapAfter1"],
            "efficiencyScore": chosen.get("comboEfficiency"),
            "channelType": chosen_combo.get("channelType"),
            "channelLabel": chosen_combo.get("channelLabel"),
            "channelColor": chosen_combo.get("channelColor"),
            "sharePct": chosen_combo.get("sharePct"),
            "count": chosen_combo.get("count"),
            "channelTotal": chosen_combo.get("channelTotal"),
            "topDomains": chosen_combo.get("topDomains") or [],
            "deficitPct": chosen.get("deficitPct"),
            "fallback": chosen_combo.get("fallback", False),
            "missingThisWeek": chosen.get("missingThisWeek"),
            "mentions4w": chosen.get("mentions4w"),
            "trials4w": chosen.get("trials4w"),
            "ratePct": chosen.get("ratePct"),
        }

    return {
        "planNo": diagnosis.get("prescriptionNo"),
        "target": target_obj,
        "targetSurfaceId": chosen["modelId"] if chosen else None,
        "options": options,
        "leverage": {
            "strongest": {"modelId": strongest["modelId"], "shortName": strongest["shortName"],
                          "weightPct": strongest["weightPct"], "gain1": strongest["gain1"],
                          "rankGain1": strongest["rankGain1"], "projected1": strongest["projected1"]} if strongest else None,
            "weakest": {"modelId": weakest["modelId"], "shortName": weakest["shortName"],
                        "weightPct": weakest["weightPct"], "gain1": weakest["gain1"],
                        "rankGain1": weakest["rankGain1"], "projected1": weakest["projected1"]} if weakest else None,
            "ratio": ratio,
            "minGain1": min(gains) if gains else None,
            "maxGain1": max(gains) if gains else None,
            "perMentionTarget": per_m,
        },
        "flipsWithOneAnswer": flips_with_1,
        "answersNeededCount": answers_needed_count,
        "surfaceCount": len(options),
        "anyAiFlipsWith1": bool(options) and flips_with_1 == len(options),
        "criterion": "① 뒤집는 데 필요한 답변 수 최소 → ② 역전 효율(가중치 × 언급 결손 × 채널 점유) 최고 → ③ 가중치 최고",
    }


def build_disagreement(snapshot: dict, diagnosis: dict) -> dict | None:
    """AI 6곳 불일치 인덱스 — 이번 주 응답의 브랜드 집합을 6개 AI 간에 비교한다."""
    surfaces = diagnosis.get("surfaces") or []
    our_id = diagnosis["brand"]["id"]
    rows = diagnosis.get("rankingRowsAll") or []
    top10_ids = {r["id"] for r in rows if r.get("rank") is not None and r["rank"] <= 10}
    name_by_id = {r["id"]: r.get("name") for r in rows}
    resp_map = {r.get("modelId"): r for r in (snapshot.get("responses") or []) if r.get("status") in (None, "ok")}

    appear: dict[str, int] = {}
    names: dict[str, str] = {}
    union: set[str] = set()
    per_ai: list[dict] = []
    for s in surfaces:
        r = resp_map.get(s["modelId"]) or {}
        ents = [e for e in (r.get("entities") or []) if e.get("id")]
        ids: set[str] = set()
        for e in ents:
            ids.add(e["id"])
            names.setdefault(e["id"], e.get("name") or name_by_id.get(e["id"]) or e["id"])
        union |= ids
        for i in ids:
            appear[i] = appear.get(i, 0) + 1
        in10 = [i for i in ids if i in top10_ids]
        out10 = [i for i in ids if i not in top10_ids]
        count = len(ents)
        outside_pct = _r1(len(out10) / count * 100) if count else None
        match_pct = _r1(len(in10) / count * 100) if count else None
        per_ai.append({
            "modelId": s["modelId"],
            "shortName": s.get("shortName") or s.get("name"),
            "count": count,
            "inTop10": len(in10),
            "outsideTop10": len(out10),
            "matchPct": match_pct,
            "outsidePct": outside_pct,
            "topOutside": [names.get(i, name_by_id.get(i, i)) for i in out10[:3]],
            "ourPresent": our_id in ids,
            "hasResponse": bool(r),
        })
    if not union:
        return None

    one_only = [i for i, c in appear.items() if c == 1]
    consensus3 = [i for i, c in appear.items() if c >= 3]
    consensus4 = [i for i, c in appear.items() if c >= 4]
    counted = [a for a in per_ai if a["count"]]
    avg_outside = _r1(mean([a["outsidePct"] for a in counted])) if counted else None
    avg_match = _r1(mean([a["matchPct"] for a in counted])) if counted else None
    most_biased = max(counted, key=lambda a: a["outsidePct"] or 0, default=None)
    most_aligned = min(counted, key=lambda a: a["outsidePct"] or 0, default=None)
    our_week = [a["shortName"] for a in per_ai if a["ourPresent"]]
    our_4w = [s.get("shortName") for s in surfaces if (s.get("mentions4w") or 0) > 0]

    return {
        "unionCount": len(union),
        "oneAiOnlyCount": len(one_only),
        "consensus3Count": len(consensus3),
        "consensus4Count": len(consensus4),
        "disagreementPct": int(round(len(one_only) / len(union) * 100)),
        "consensusPct": int(round(100 - len(one_only) / len(union) * 100)),
        "avgOutsidePct": avg_outside,
        "avgMatchPct": avg_match,
        "mostBiased": {"shortName": most_biased["shortName"], "outsidePct": most_biased["outsidePct"],
                       "count": most_biased["count"], "outsideTop10": most_biased["outsideTop10"]} if most_biased else None,
        "mostAligned": {"shortName": most_aligned["shortName"], "matchPct": most_aligned["matchPct"],
                        "count": most_aligned["count"]} if most_aligned else None,
        "perAi": per_ai,
        "ourWeekCount": len(our_week),
        "our4wAiCount": len(our_4w),
        "surfaceCount": len(surfaces),
        "formula": "불일치 지수 = (이번 주 6개 AI 중 단 1곳에서만 불린 브랜드 수) ÷ (6개 AI가 부른 전체 브랜드 수)",
    }


def _presence_for_top10(snapshot: dict, diagnosis: dict) -> list[dict]:
    surfaces = diagnosis.get("surfaces") or []
    resp_map = {r.get("modelId"): r for r in (snapshot.get("responses") or []) if r.get("status") in (None, "ok")}
    out = []
    for r in diagnosis.get("rankingRowsAll") or []:
        if r.get("rank") is None or r["rank"] > 10:
            continue
        ais = []
        for s in surfaces:
            ents = (resp_map.get(s["modelId"]) or {}).get("entities") or []
            if any(e.get("id") == r["id"] for e in ents):
                ais.append(s.get("shortName") or s.get("name"))
        out.append({"id": r["id"], "name": r["name"], "rank": r["rank"], "score": r.get("score"),
                    "mentions4w": r.get("mentions4w"), "ais": ais, "count": len(ais)})
    return out


def build_discoveries(snapshot: dict, diagnosis: dict) -> list[dict]:
    """데이터에서 바로 찾은 '놀라운 발견' 3가지 (모두 실제 스냅샷 계산값)."""
    battle = diagnosis.get("battle") or build_battle(diagnosis)
    surfaces = diagnosis.get("surfaces") or []
    our = diagnosis["brand"]
    top = max(surfaces, key=lambda s: s.get("weight") or 0, default=None)
    low = min(surfaces, key=lambda s: s.get("weight") or 0, default=None)
    n_ai = len(surfaces)
    out: list[dict] = []

    # ── 발견 1: 사각지대 브랜드 — 상위 10곳 중 1개 AI 이하에서만 불린 브랜드
    pres = _presence_for_top10(snapshot, diagnosis)
    if pres:
        solo = [p for p in pres if p["count"] <= 1]
        zero = [p for p in pres if p["count"] == 0]
        one = [p for p in pres if p["count"] == 1]
        multi = [p for p in pres if p["count"] >= 2]
        head = solo[0] if solo else None
        ev = []
        for p in (one + zero)[:4]:
            if p["ais"]:
                ev.append(f"#{p['rank']} {p['name']} — {', '.join(p['ais'])} 1곳에서만 (4주 {p['mentions4w'] if p['mentions4w'] is not None else DASH}답변)")
            else:
                ev.append(f"#{p['rank']} {p['name']} — 이번 주 {n_ai}곳 모두 0곳 (4주 {p['mentions4w'] if p['mentions4w'] is not None else DASH}답변)")
        title = f"상위 10곳 중 {len(solo)}곳은 AI 1곳 이하에서만 불림"
        body = (f"이번 주 {n_ai}개 AI가 부른 상위 10위 브랜드의 노출을 세면, "
                f"{len(multi)}곳만 2곳 이상에서 불렸고 {len(solo)}곳은 1곳 이하였습니다"
                + (f" — 그중 {len(zero)}곳({', '.join('#' + str(p['rank']) for p in zero)})은 이번 주 {n_ai}곳 모두 0곳인데도 4주 점수로 10위권을 지키고 있어요." if zero else "."))
        if head:
            body += f" 가장 눈에 띄는 사각지대는 #{head['rank']} {head['name']} — 이번 주 {head['ais'][0] if head['ais'] else '0곳'} 한 곳에서만 불렸습니다."
        out.append({
            "no": 1,
            "eyebrow": "사각지대 브랜드",
            "stat": f"{len(solo)}/{len(pres)}",
            "statLabel": "상위 10곳 중 AI 1곳 이하에서만 언급",
            "title": title,
            "body": body,
            "evidence": ev,
            "method": f"이번 주 6개 AI 응답의 entities와 지역 순위 10위권 교차 · GET /questions/{{slug}}/results",
        })
    else:
        # 대체: 전국 벤치마크의 1개 AI 집중 브랜드
        nb = diagnosis.get("nationalBenchmark") or {}
        conc = []
        for row in nb.get("rows") or []:
            bm = row.get("byModel") or {}
            nz = {k: v for k, v in bm.items() if v}
            if row.get("mentions") and len(nz) == 1:
                conc.append((row, next(iter(nz.items()))))
        title = "전국 상위권 중 단 1개 AI에서만 불리는 브랜드"
        out.append({
            "no": 1, "eyebrow": "사각지대 브랜드",
            "stat": f"{len(conc)}곳" if conc else DASH,
            "statLabel": "전국 상위 10곳 중 1개 AI에서만 언급",
            "title": title,
            "body": ("전국 벤치마크에서 4주 언급이 단 1개 AI에 집중된 브랜드입니다." if conc else "이번 주 응답에서 상위 10위권 노출 패턴을 계산할 수 없었어요."),
            "evidence": [f"{row['name']} (#{row.get('rank')}) — {v}회 · 나머지 AI 0회" for row, (k, v) in conc[:3]],
            "method": "POST /categories/{key}/matrix 4주 byModel 집계",
        })

    # ── 발견 2: 같은 언급 수인데 점수는 두 배 — 어느 AI에서 불렸는지의 차이
    rows10 = [r for r in (diagnosis.get("rankingRowsAll") or [])
              if r.get("rank") is not None and r["rank"] <= 10
              and r.get("score") is not None and r.get("mentions4w") is not None]
    pair = None
    diff = -1.0
    by_m: dict[int, list[dict]] = {}
    for r in rows10:
        by_m.setdefault(int(r["mentions4w"]), []).append(r)
    for m, group in by_m.items():
        if len(group) < 2:
            continue
        hi = max(group, key=lambda r: r["score"])
        lo = min(group, key=lambda r: r["score"])
        d = hi["score"] - lo["score"]
        if d > diff:
            diff = d
            pair = (hi, lo, m, True)
    if pair is None:
        for m, group in by_m.items():
            other = by_m.get(m + 1)
            if not other:
                continue
            hi = max(group + other, key=lambda r: r["score"])
            lo = min(group + other, key=lambda r: r["score"])
            d = hi["score"] - lo["score"]
            if d > diff:
                diff = d
                pair = (hi, lo, m, False)
    if pair is not None and diff > 0:
        hi, lo, m, same = pair
        pres_by_id = {p["id"]: p for p in pres}
        hi_ai = pres_by_id.get(hi["id"], {}).get("ais") or []
        lo_ai = pres_by_id.get(lo["id"], {}).get("ais") or []
        ev = [
            f"#{hi['rank']} {hi['name']} — {hi['mentions4w']}답변 · {hi['score']}점"
            + (f" (이번 주 {len(hi_ai)}곳: {', '.join(hi_ai)})" if hi_ai else f" (이번 주 0곳)"),
            f"#{lo['rank']} {lo['name']} — {lo['mentions4w']}답변 · {lo['score']}점"
            + (f" (이번 주 {len(lo_ai)}곳: {', '.join(lo_ai)})" if lo_ai else f" (이번 주 0곳)"),
        ]
        if top and low and top is not low:
            ev.append(f"가중치 1위 {top['shortName']} {top['weightPct']}% vs 최하위 {low['shortName']} {low['weightPct']}% — {(top.get('weight') or 0) / (low.get('weight') or 1):.1f}배 차이")
        same_note = f"둘 다 {m}답변인데" if same else f"답변 {abs(int(hi['mentions4w']) - int(lo['mentions4w']))}개 차이인데"
        # 우리 브랜드와 같은 언급 수의 브랜드
        our_same = next((r for r in rows10 if r["id"] != our["id"] and int(r["mentions4w"]) == int(our.get("mentions4w") or -1) and r["score"] is not None), None)
        if our_same is not None and our.get("score") is not None:
            delta = round(our_same["score"] - our["score"], 1)
            ev.append(f"우리 {our['name']} {our.get('mentions4w')}답변 · {our.get('scoreLabel')}점 ↔ #{our_same['rank']} {our_same['name']} {our_same['mentions4w']}답변 · {our_same['score']}점 ({delta:+.1f}점)")
        out.append({
            "no": 2,
            "eyebrow": "같은 언급, 다른 점수",
            "stat": f"{diff:.1f}점",
            "statLabel": f"{same_note} 점수 차",
            "title": f"#{hi['rank']} {hi['score']}점 vs #{lo['rank']} {lo['score']}점 — 언급 수만으론 순위가 안 정해져요",
            "body": (f"{same_note} 점수가 {diff:.1f}점 벌어집니다. 답변을 몇 번 받았는지보다 4주 동안 어느 AI에서 불렸는지·가중치가 순위를 가릅니다"
                     + (f" — 가중치 1위 {top['shortName']} {top['weightPct']}%와 최하위 {low['shortName']} {low['weightPct']}%의 가중치가 {top['weight'] / low['weight']:.1f}배 차이." if top and low and low.get('weight') else ".")),
            "evidence": ev,
            "method": "지역 순위 10위권의 4주 언급 수(mentions4w)·점수(score) 그룹핑 · GET /entities/{id}/overview",
        })
    else:
        out.append({
            "no": 2, "eyebrow": "같은 언급, 다른 점수", "stat": DASH,
            "statLabel": "점수 비교 표본 부족", "title": "점수 비교 표본이 부족해요",
            "body": "10위권 점수·언급 수가 함께 공개된 브랜드가 2곳 이상일 때 계산합니다.",
            "evidence": [], "method": "GET /entities/{id}/overview",
        })

    # ── 발견 3: 1답변 레버리지 — 가중치 1위 AI vs 최하위 AI
    lev = battle.get("leverage") or {}
    strong = lev.get("strongest")
    weak = lev.get("weakest")
    tgt = battle.get("target") or {}
    if strong and weak:
        gap_label = diagnosis.get("gapScoreLabel", DASH)
        ev = []
        for o in sorted([o for o in battle.get("options") or [] if o.get("gain1") is not None], key=lambda o: -o["gain1"]):
            line = f"{o['shortName']} ({o['weightPct']}%) 1답변 → +{o['gain1']}점"
            if o.get("projected1") is not None:
                line += f" · 예상 {o['projected1']}점"
            if o.get("projectedRank1") is not None:
                line += f" (#{our.get('rank') if our.get('rank') else '—'}→#{o['projectedRank1']}"
                line += f", {o['rankGain1']}계단)" if o.get("rankGain1") else ")"
            ev.append(line)
        tc = (next((o for o in battle.get("options") or [] if o["modelId"] == tgt.get("surfaceId")), None) or {}).get("topCombo") or {}
        doms = tc.get("topDomains") or []
        if doms:
            ev.append("1순위 통로: " + f"{tgt.get('surfaceShort')} × {tgt.get('channelLabel')} — 인용 {tc.get('count')}/{tc.get('channelTotal')}건, 상위 도메인 " + ", ".join(f"{d['domain']} ×{d['count']}" for d in doms[:2]))
        flip_note = ""
        if battle.get("anyAiFlipsWith1"):
            flip_note = f" 지금 격차 {gap_label}점은 가장 약한 AI의 1답변(+{weak['gain1']}점)보다도 작아, {battle.get('flipsWithOneAnswer')}/{battle.get('surfaceCount')}곳 어디서든 1답변이면 역전합니다."
        elif tgt.get("surfaceId"):
            flip_note = f" 가장 적은 답변으로 뒤집는 1곳은 {tgt.get('surfaceShort')} × {tgt.get('channelLabel')} ({tgt.get('answersNeeded') or '—'}답변 필요)."
        ratio = lev.get("ratio")
        out.append({
            "no": 3,
            "eyebrow": "1답변 레버리지",
            "stat": f"×{ratio}" if ratio is not None else DASH,
            "statLabel": "가중치 1위 vs 최하위 AI · 같은 1답변 점수 차",
            "title": f"같은 1답변이어도 {strong['shortName']} +{strong['gain1']}점, {weak['shortName']} +{weak['gain1']}점",
            "body": (f"10위 1답변 가치 {lev.get('perMentionTarget')}점 × AI 가중치(최고 {strong['weightPct']}% vs 최저 {weak['weightPct']}%)로 계산하면 "
                     f"1답변당 {weak['gain1']}~{strong['gain1']}점, 최대 {ratio}배 차이입니다.{flip_note}"),
            "evidence": ev,
            "method": "가중치 × (목표 점수 ÷ 목표 언급 답변) 역전 공식 · GET /models?scope=regional · /questions/{slug}/results",
        })
    else:
        out.append({
            "no": 3, "eyebrow": "1답변 레버리지", "stat": DASH,
            "statLabel": "점수 표본 부족", "title": "1답변 레버리지를 계산할 수 없어요",
            "body": "우리 점수와 목표 점수가 모두 공개돼야 계산합니다.",
            "evidence": [], "method": "simulate()",
        })

    return out


def next_check_datetime(now: datetime | None = None) -> tuple[datetime, str]:
    """다음 주 월요일 09:00 KST — 새 측정 주 공개·작전 점검 시각."""
    now = now or datetime.now(KST)
    days_ahead = (7 - now.weekday()) % 7 or 7
    nxt = (now + timedelta(days=days_ahead)).replace(hour=9, minute=0, second=0, microsecond=0)
    label = f"{nxt.month}월 {nxt.day}일 ({'월화수목금토일'[nxt.weekday()]}) 09:00 KST"
    return nxt, label


def build_weekly_brief(diagnosis: dict, surface_id: str | None = None, extra: int = 1,
                       now: datetime | None = None, channel_type: str | None = None) -> dict:
    """선택한 AI 1곳에 이번 주 바로 쓸 실행 브리프(문단·FAQ 3문항·확인 일정).

    v5: channel_type 을 지정하면 그 AI의 1순위 채널 대신 지정한 채널 유형(예: 'portal')의
    콤보로 '어디에'를 다시 계산한다(문진 — 쓸 수 있는 채널에 맞춘 처방).
    """
    from .derive import simulate  # 순환 임포트 방지

    battle = diagnosis.get("battle") or build_battle(diagnosis)
    options = battle.get("options") or []
    if not surface_id:
        surface_id = battle.get("targetSurfaceId") or (options[0]["modelId"] if options else "")
    opt = next((o for o in options if o["modelId"] == surface_id), None) or (options[0] if options else None)
    if opt is None:
        return {}
    surface_id = opt["modelId"]
    sim = simulate(None, diagnosis, surface_id, extra)
    combo = opt.get("topCombo") or {}
    if channel_type:
        cand = next((c for c in ((diagnosis.get("simulator") or {}).get("combosAll") or [])
                     if c.get("surfaceId") == surface_id and c.get("channelType") == channel_type), None)
        if cand:
            combo = cand
    doms = combo.get("topDomains") or []
    main_domain = doms[0]["domain"] if doms else (combo.get("channelLabel") or "해당 채널")
    domain_list = ", ".join(f"{d['domain']}(×{d['count']})" for d in doms[:3]) or main_domain
    region = diagnosis.get("region") or {}
    category = diagnosis.get("category") or {}
    question = diagnosis.get("question") or {}
    brand = diagnosis["brand"]
    target = diagnosis.get("target") or {}
    qtext = question.get("text") or f"{region.get('nameKo', '')} {category.get('nameKo', '')} 추천해 줘"
    region_full = region.get("fullName") or region.get("nameKo") or ""
    src = diagnosis.get("sourceTypes") or []
    src_top = src[0] if src else None
    src_line = ""
    if src_top:
        sd = src_top.get("topDomains") or []
        src_line = f"{src_top['label']} {src_top['pct']}%({', '.join(f'{d['domain']} ×{d['count']}' for d in sd[:2])})"
    _, check_label = next_check_datetime(now)
    nxt, _ = next_check_datetime(now)

    channel_label = combo.get("channelLabel") or "인용 채널"
    surf = opt.get("shortName") or sim.get("surfaceShort") or surface_id
    projected = sim.get("projectedScore")
    verdict = ("역전 예상" if sim.get("beatsTarget") else
               ("점수 미공개" if sim.get("beatsTarget") is None else f"격차 {sim.get('gapAfter')}점 남음"))
    proj_rank = _projected_rank(diagnosis, projected)
    rank_line = ""
    if proj_rank is not None and brand.get("rank") is not None and sim.get("beatsTarget"):
        rank_line = f" ({brand['rank']}위 → {proj_rank}위)"

    # ── 실행 문단 초안 (수치는 전부 이번 진단 실측값, [ ]만 사장님이 채움)
    cat_name = category.get('nameKo', '')
    top_surf = max(diagnosis.get('surfaces') or [], key=lambda s: s.get('weight') or 0, default=None)
    our_week = (diagnosis.get('disagreement') or {}).get('ourWeekCount')
    n_ai = len(diagnosis.get('surfaces') or [])
    paragraph_lines = [
        f"① {josa(brand['name'], '은는')} {region_full}에서 {josa(cat_name, '을를')} 운영하는 곳입니다.",
        f"② 최근 4주 AI {n_ai}곳 답변 {brand.get('trials4w')}개 중 {brand.get('mentions4w')}개에서 언급됐고({brand.get('mentionRatePct')}), "
        f"{diagnosis.get('weekLabel')} 기준 {region.get('nameKo', '')} {cat_name} 지역 순위는 {brand.get('rankLabel')}"
        + (f" · {brand.get('scoreLabel')}점" if brand.get("score") is not None else "") + "입니다.",
        f"③ 방문 전 {cat_name} 항목·위치·예약 방법은 {main_domain}에서 확인하세요.",
    ]
    paragraph = "\n".join(paragraph_lines)

    faq = [
        {
            "q": f"{qtext}",
            "a": (f"{josa(brand['name'], '은는')} {region_full}에서 {josa(cat_name, '을를')} 운영하는 곳입니다. "
                  f"최근 4주 AI {n_ai}곳 답변 {brand.get('trials4w')}개 중 {brand.get('mentions4w')}개에서 언급됐고, "
                  f"지역 순위는 {brand.get('rankLabel')}"
                  + (f"({brand.get('scoreLabel')}점)" if brand.get("score") is not None else "") + "입니다."),
        },
        {
            "q": f"{region.get('nameKo', '')} {cat_name} 고를 때 무엇을 확인해야 하나요?",
            "a": (f"이번 주 {region.get('nameKo', '')} {cat_name} AI 응답 인용 {diagnosis.get('sourceTypesTotal')}건 중 "
                  f"{src_line or '채널 유형별 분포'} 순입니다. "
                  + (f"AI 가중치는 {top_surf.get('shortName')} {top_surf.get('weightPct')}%가 가장 높습니다. " if top_surf else "")
                  + "선택 전 공식 홈페이지·지도 프로필의 최신 정보를 확인하세요."),
        },
        {
            "q": f"{josa(brand['name'], '은는')} 어떤 곳인가요?",
            "a": (f"{region_full}에서 {josa(cat_name, '을를')} 운영하며, 최근 4주 AI 언급 {brand.get('mentions4w')}/{brand.get('trials4w')}({brand.get('mentionRatePct')}), "
                  f"지역 순위 {brand.get('rankLabel')}"
                  + (f"({brand.get('scoreLabel')}점)" if brand.get("score") is not None else "")
                  + (f", 이번 주 AI {n_ai}곳 중 {our_week}곳 언급" if our_week is not None else "") + "입니다."),
        },
    ]
    faq_text = "\n".join(f"Q{i}. {f['q']}\nA{i}. {f['a']}" for i, f in enumerate(faq, 1))

    steps = [
        {"no": 1, "label": "어디에", "title": f"{channel_label} · {main_domain}",
         "text": (f"{surf}이(가) 이번 주 인용한 {combo.get('channelTotal', DASH)}건 중 {combo.get('count', DASH)}건({combo.get('sharePct', DASH)}%)이 "
                  f"{channel_label}입니다. 상위 도메인: {domain_list}")},
        {"no": 2, "label": "무엇을", "title": "아래 문단 3줄 + FAQ 3문항",
         "text": "그대로 붙여 넣어도 되는 완성 문안입니다. 4주 언급·순위 수치는 GenRank.com 실측값이라 지우지 않는 게 좋아요."},
        {"no": 3, "label": "언제 확인", "title": f"다음 측정 주 월요일 09:00 — {check_label}",
         "text": f"반영한 뒤 {nxt.isoformat()} 09:00 KST에 공개되는 다음 주 결과에서 '{surf}' 등장 여부를 확인하세요. 캘린더(.ics)로 알림을 받을 수 있어요."},
    ]

    brief_md_lines = [
        f"# GEO 닥터 주간 1답변 역전 작전서 — {brand['name']}",
        f"",
        f"- 측정 주: {diagnosis.get('weekLabel')} ({diagnosis.get('weekStart')}) · 출처: GenRank.com",
        f"- 대상: {region_full} {category.get('nameKo', '')} · {brand['name']} ({brand.get('rankLabel')}"
        + (f" · {brand.get('scoreLabel')}점" if brand.get("score") is not None else "") + ")",
        f"- 이번 주 뒤집을 1곳: **{surf} × {channel_label}** (역전 효율 {combo.get('efficiencyScore', DASH)})",
        f"- 근거: 가중치 {opt.get('weightPct')}% × 언급 결손 {opt.get('deficitPct')}% × 채널 점유 {combo.get('sharePct', DASH)}%",
        f"- 가정: {surf}에서 {sim.get('added')}답변 추가 확보 → 예상 {projected if projected is not None else '—'}점"
        + (f" · {target.get('label')} {sim.get('targetScore')}점 대비 {verdict}" if sim.get("targetScore") is not None else "") + rank_line,
        f"",
        f"## ① 어디에",
        f"{channel_label} — 상위 도메인: {domain_list}",
        f"",
        f"## ② 무엇을 — 추가할 문단 초안",
        paragraph,
        f"",
        f"## FAQ 3문항",
        faq_text,
        f"",
        f"## ③ 언제 확인",
        f"다음 측정 주 월요일 09:00 KST ({check_label}) · 처방전: /prescription/{region.get('id')}/{category.get('key')}/{brand['id']}",
        f"",
        f"> AI가 추천한 브랜드 순위입니다 (품질·판매 순위 아님). 예상 점수는 참고 추정치이며 GenRank.com 공식 점수가 아닙니다.",
    ]
    brief_markdown = "\n".join(brief_md_lines)
    brief_text = "\n".join([
        f"[GEO 닥터 주간 1답변 역전 작전 브리프] {brand['name']} · {diagnosis.get('weekLabel')}",
        f"이번 주 뒤집을 1곳: {surf} × {channel_label} (역전 효율 {combo.get('efficiencyScore', DASH)})",
        f"근거: 가중치 {opt.get('weightPct')}% × 언급 결손 {opt.get('deficitPct')}% × 채널 점유 {combo.get('sharePct', DASH)}%",
        f"가정: {surf} {sim.get('added')}답변 추가 → 예상 {projected if projected is not None else '—'}점 · {verdict}{rank_line}",
        "",
        "[어디에] " + f"{channel_label} · {domain_list}",
        "",
        "[추가할 문단 초안]",
        paragraph,
        "",
        "[FAQ 3문항]",
        faq_text,
        "",
        "[확인] " + check_label + " · 출처: GenRank.com",
    ])

    return {
        "surfaceId": surface_id,
        "surfaceShort": surf,
        "channelLabel": channel_label,
        "channelType": combo.get("channelType"),
        "channelColor": combo.get("channelColor"),
        "efficiencyScore": combo.get("efficiencyScore"),
        "domains": doms,
        "mainDomain": main_domain,
        "domainList": domain_list,
        "sharePct": combo.get("sharePct"),
        "count": combo.get("count"),
        "channelTotal": combo.get("channelTotal"),
        "weightPct": opt.get("weightPct"),
        "deficitPct": opt.get("deficitPct"),
        "answersNeeded": opt.get("answersNeeded"),
        "added": sim.get("added"),
        "extraRequested": sim.get("extraRequested"),
        "projectedScore": projected,
        "targetScore": sim.get("targetScore"),
        "targetRank": sim.get("targetRank"),
        "targetName": sim.get("targetName"),
        "verdict": verdict,
        "beatsTarget": sim.get("beatsTarget"),
        "gapAfter": sim.get("gapAfter"),
        "projectedRank": proj_rank,
        "rankLine": rank_line,
        "paragraph": paragraph,
        "paragraphLines": paragraph_lines,
        "faq": faq,
        "faqText": faq_text,
        "steps": steps,
        "checkLabel": check_label,
        "checkIso": nxt.isoformat(),
        "briefText": brief_text,
        "briefMarkdown": brief_markdown,
        "secondary": None,
        "disclaimer": (diagnosis.get("simulator") or {}).get("disclaimer", ""),
    }


def attach_strategy(snapshot: dict, diagnosis: dict) -> dict:
    """derive_diagnosis 끝에서 호출 — battle/disagreement/discoveries 를 진단 모델에 붙인다."""
    diagnosis["battle"] = build_battle(diagnosis)
    diagnosis["disagreement"] = build_disagreement(snapshot, diagnosis)
    diagnosis["discoveries"] = build_discoveries(snapshot, diagnosis)
    return diagnosis
