# -*- coding: utf-8 -*-
"""게임 모드 — 부진한 선수를 감독이 덜 쓰는 기능(폼 기용). [2026-12-18 신설, 신민용 요청]

계산(폼·확률·평점 보정)은 본 게임과 같은 form_rule.py(맨 위 폴더)를 그대로 쓰고, 여기에는 게임 모드 선수단에서 누구를 빼고
누구를 넣을지만 있다. 대회 참가팀의 모든 선발(골키퍼 포함)이 대상이고 이 대회 경기만 본다.

  · 클럽 팀: 최근 폼이 팀 선발 평균보다 0.3 / 0.5 이상 낮으면 감독 성향에 따라 선발에서 빠질 수 있다.
  · 국가대표 팀: 어지간하면 주전 그대로 — 0.8 이상 낮을 때만.
  · 대신 뛸 선수는 그 자리를 볼 수 있는 후보(POSITION_COMPAT)만 — 없거나 OVR이 FORM_MAX_DROP보다 더 떨어지거나 그 후보도
    부진하면 그대로 쓴다. 빠진 선수는 후보에 앉아 교체로 나올 수 있다.
  · 난수: 경기 시드·선수 id로 만든 전용 난수 — 대회 난수(추첨·일정·경기 시드)는 한 개도 더 쓰지 않는다.
"""
import random

from squad.form_rule import FORM_MAX_DROP, bench_prob, form_of, match_diffs, mates_ovr as _mates_ovr   # noqa: F401


def _replacement(p, bench):
    """p 자리를 대신할 후보(자리 적합 순 → OVR 순) 또는 None."""
    from constants import POSITION_COMPAT
    s = p.get("slot") or p.get("position")
    ok = []
    for b in bench:
        comp = list(POSITION_COMPAT.get(b.get("position"), [b.get("position")]))
        if s in comp and (p.get("ovr") or 0) - (b.get("ovr") or 0) <= FORM_MAX_DROP:
            ok.append((comp.index(s), -(b.get("ovr") or 0), b["id"], b))
    return min(ok, key=lambda x: x[:3])[3] if ok else None


def status(team, history, pid, nat=False):
    """화면용 — 부진 중인 선발이면 {"gap": 폼 차이, "prob": 다음 경기 선발 제외 확률}, 아니면 None."""
    p = next((q for q in team.lineup if q and q["id"] == pid), None)
    add, gap = form_of(history, pid, nat)
    if p is None or add <= 0:
        return None
    if _replacement(p, [b for b in team.bench if form_of(history, b["id"], nat)[0] <= 0]) is None:
        return {"gap": gap, "prob": 0.0}                   # 대신 뛸 선수가 없다 — 그대로 쓴다
    return {"gap": gap, "prob": bench_prob(p, _mates_ovr(team.lineup, p), (team.style or {}).get("manager_type"), add)}


def pick_swaps(view, history, seed, nat=False):
    """이번 경기에서 부진으로 뺄 선발 — [(빠지는 선수 id, 들어가는 선수 id)]. view = 출전정지를 반영한 선수단."""
    bench = [b for b in view.bench if form_of(history, b["id"], nat)[0] <= 0]
    if not bench or not history:
        return []
    mt = (view.style or {}).get("manager_type")
    cand = []
    for p in view.lineup:
        if p is None:
            continue
        add, gap = form_of(history, p["id"], nat)
        if add > 0:
            cand.append((gap, p))
    cand.sort(key=lambda x: (x[0], x[1]["id"]))            # 더 부진한 선수부터 대체 선수를 고른다
    out = []
    for _gap, p in cand:
        add = form_of(history, p["id"], nat)[0]
        prob = bench_prob(p, _mates_ovr(view.lineup, p), mt, add)
        if random.Random(f"form:{int(seed)}:{p['id']}").random() >= prob:
            continue
        b = _replacement(p, bench)
        if b is None:
            continue
        bench.remove(b)
        out.append((p["id"], b["id"]))
    return out