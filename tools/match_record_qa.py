"""match_record_qa.py — 경기 상세 1단계(기록 보강·선수별 통계) 검사 [2026-12-18 신설]

  A. 결과 불변: 엔진(chain_engine)과 기록 보강(match_recorder)을 같은 시드로 돌려, 새로 적은 키만 떼고 결과 전체
     (스코어·평점·평점 사건·교체·사건 기록·패스 기록)와 끝난 뒤 전역 난수 상태까지 똑같은지 비교한다.
  B. 기록 일치: 선수별 통계 합 = 엔진 팀 통계 = 선수 기록줄, 전반+후반+연장 = 전체, 카드·PK가 반칙과 이어지는지,
     코너 골의 도움 선수 = 적어 둔 키커인지.
  C. 예전 경기: 새 키가 없는 기록은 "-"/빈칸으로만 나오는지(지어내지 않음), 원본 dict가 안 바뀌는지.

DB·세이브를 쓰지 않는다(가상 팀).   python tools/match_record_qa.py [경기 수]
"""
import _path  # noqa: F401
import copy
import random
import sys
import time

from constants import FORMATION_SLOTS, ALL_STATS
from match_sim import chain_engine as ce
from match_sim import match_recorder as mr
from match_sim import match_events as me

R = random.Random(20261218)
_id = [0]
BASE = {"GK": {"shooting": -45, "tackling": -45}, "DEF": {"shooting": -30, "tackling": 5}, "ATT": {"tackling": -40, "shooting": 5}}


def _player(pos, ovr):
    _id[0] += 1
    g = "GK" if pos == "GK" else "DEF" if pos in ("CB", "LB", "RB", "LWB", "RWB") else \
        "ATT" if pos in ("ST", "CF", "LW", "RW") else "MID"
    p = {s: max(15, min(99, ovr + R.randint(-6, 6) + BASE.get(g, {}).get(s, 0))) for s in ALL_STATS}
    p.update(id=_id[0], name=f"선수{_id[0]}", position=pos, ovr=ovr, age=26, foot="R")
    return p


def _team(form, ovr):
    return ([_player(s, ovr + R.randint(-4, 4)) for s in FORMATION_SLOTS[form]],
            [_player(s, ovr - 4) for s in ("GK", "CB", "LB", "RB", "CDM", "CM", "CAM", "LW", "RW", "ST")])


def _args(i):
    forms = [f for f in FORMATION_SLOTS if len(FORMATION_SLOTS[f]) == 11]
    fh, fa = R.choice(forms), R.choice(forms)
    (h, hb), (a, ab) = _team(fh, R.randint(50, 98)), _team(fa, R.randint(50, 98))
    mods = None
    if i % 2:                                   # 절반은 "내 선수"(id -1) 포함 + 카드 성향
        h[-1]["id"], h[-1]["name"] = -1, "나"
        mods = {-1: {"yellow_add": 0.3, "red_add": 0.03}}
    return dict(home_lineup=h, away_lineup=a, home_adv=R.choice((0.0, 3.0)), seed=(None if i % 5 == 0 else i),
                home_formation=fh, away_formation=fa, home_bench=hb, away_bench=ab, extra_time=(i % 3 == 0),
                player_mods=mods, goal_mult=R.choice((0.9, 1.0, 1.1)), scorer_conc=bool(i % 4))


def strip(sim):
    """새로 적은 키를 뗀다 — 남은 것은 원래 엔진 결과와 같아야 한다."""
    s = copy.deepcopy(sim)
    for r in s["possession_log"]:
        for k in ("why", "dogso", "taker_id", "short"):
            r.pop(k, None)
    for side in ("home", "away"):
        s[side + "_stats_detail"].pop("halves", None)
        s[side + "_stats"].pop("halves", None)
    return s


def as_data(sim):
    return {"home_name": "홈", "away_name": "원정", "home_score": sim["home_score"], "away_score": sim["away_score"],
            "is_home": 1, "payload": {
                "played": any(e and e.get("id") == -1 for e in sim["home_player_ratings"]),
                "possession_log": sim["possession_log"], "went_extra_time": sim["went_extra_time"],
                "player_ratings": {"home": sim["home_player_ratings"], "away": sim["away_player_ratings"]},
                "subs": {"home": sim["home_subs"], "away": sim["away_subs"]},
                "team_stats": {"home": sim["home_stats"], "away": sim["away_stats"]},
                "team_stats_detail": {"home": sim["home_stats_detail"], "away": sim["away_stats_detail"]}}}


def main(n):
    bad = []

    def chk(ok, what, i):
        if not ok:
            bad.append((what, i))
    cnt = dict.fromkeys(("골", "자책골", "코너", "파울", "카드", "PK", "코너 골", "연장"), 0)
    t_old = t_new = t_ev = 0.0
    for i in range(n):
        kw = _args(i)
        k1, k2 = copy.deepcopy(kw), copy.deepcopy(kw)
        random.seed(i * 7 + 1); t = time.perf_counter(); old = ce.simulate_chain_match(**k1); t_old += time.perf_counter() - t
        g1 = random.getstate()
        random.seed(i * 7 + 1); t = time.perf_counter(); new = mr.simulate_chain_match(**k2); t_new += time.perf_counter() - t
        chk(g1 == random.getstate(), "A 전역 난수 상태", i)
        chk(strip(new) == old, "A 결과 전체", i)
        # B
        d = as_data(new)
        keep = copy.deepcopy(d)
        t = time.perf_counter(); b = me.build(d); t_ev += time.perf_counter() - t
        chk(b["ok"], "B 사용 가능", i)
        chk(d == keep, "B 원본 불변", i)
        rate = {side: {e["id"]: e for e in new[side + "_player_ratings"] if e} for side in ("home", "away")}
        for side in ("home", "away"):
            st = new[side + "_stats"]
            chk(sum(e["goals"] for e in rate[side].values()) + st.get("own_goals_for", 0) == new[side + "_score"], "B 득점 합", i)
            chk(len(new[side + "_subs"]) <= 5 and len({u["out_id"] for u in new[side + "_subs"]}) == len(new[side + "_subs"]), "B 교체 5명·중복 없음", i)
            chk(all(u["out_id"] != -1 for u in new[side + "_subs"] if u["reason"] == "injury"), "B 내 선수 부상 교체 없음", i)
            for k, _lab in me.PLAYER_STATS:
                allv = b["stats"][me.ALL][k][side]
                want = new[("away" if side == "home" else "home") + "_stats"].get("own_goals_for", 0) if k == "own_goals" else st[k]
                chk(len(allv) == want, f"B 팀 통계 {k}", i)
                chk(len(allv) == sum(len(b["stats"][p][k][side]) for p in (me.H1, me.H2, me.ET)), f"B 구간 합 {k}", i)
                chk([x[0] for x in allv] == sorted(x[0] for x in allv), f"B 시간순 {k}", i)
                f = {"shots": "shots", "shots_on": "shots_on", "saves": "saves", "yellow_cards": "yellow_cards",
                     "red_cards": "red_cards", "fouls": "fouls", "offsides": "offsides",
                     "own_goals": "own_goals"}.get(k)
                if f:
                    for _n, pid, recs in me.by_player(allv):
                        e = rate[side].get(pid)
                        chk(e is not None and (f not in e or e[f] == len(recs)), f"B 선수 기록줄 {k}", i)
            hv = new[side + "_stats_detail"]["halves"]
            chk(sum(x[2] for x in hv) == new[side + "_stats_detail"]["passes"], "B 구간 패스 합", i)
            chk(sum(x[3] for x in hv) == new[side + "_stats_detail"]["passes_ok"], "B 구간 성공 패스 합", i)
        rs = me._order(new["possession_log"])
        card, pk = me.links(rs)
        for r in rs:
            o = r["outcome"]
            if o == "foul":
                cnt["파울"] += 1; chk(r.get("why") in mr.FOUL_WHY, "B 파울 이유", i)
            elif o == "corner":
                cnt["코너"] += 1; chk(r.get("taker_id") is not None, "B 코너 키커", i)
            elif o in ("yellow", "red"):
                cnt["카드"] += 1; chk(id(r) in card, "B 카드-파울 연결", i)
            elif r.get("kind") == "pk":
                cnt["PK"] += 1
                f = pk.get(id(r))
                chk(f is not None and f["team"] != r["team"] and 0 <= (r["half"], r["sec"])[1] - f["sec"] < 400
                    and f["half"] == r["half"], "B PK-파울 연결", i)
            if o == "goal":
                cnt["골"] += 1
                cnt["자책골"] += bool(r.get("own_goal"))
                opp_ = "away" if r["team"] == "home" else "home"
                chk(r["scorer_id"] in rate[opp_ if r.get("own_goal") else r["team"]], "B 득점자 소속 팀", i)
        cor = None
        for r in rs:
            if r["outcome"] == "corner":
                cor = r
            elif r.get("kind") == "corner" and r["outcome"] != "goal" and not kw["scorer_conc"]:
                chk(r.get("shooter_id") != cor["taker_id"], "B 키커가 자기 코너 헤딩", i)
            elif r["outcome"] == "goal" and r.get("kind") == "corner":
                cnt["코너 골"] += 1
                # 득점 분산(SCORER_CONC, 2골 이상 앞설 때)이 걸리면 처음 헤더를 딴 선수가 도움이 되므로 그 경기는 뺀다.
                chk(kw["scorer_conc"] or r.get("own_goal") or r.get("assist_id") in (None, cor["taker_id"]), "B 코너 골 도움=키커", i)
        n_goal = sum(1 for e in b["events"] if "[" in e[3] and "-" in e[3])
        chk(n_goal == new["home_score"] + new["away_score"], "B 전체 사건 골 수", i)
        cnt["연장"] += bool(new["went_extra_time"])
        # C 예전 저장분(새 키 없음)
        od = as_data(old); ob = me.build(od)
        chk(ob["ok"] and not ob["halves"], "C 예전 경기", i)
        chk(all(x[1] is None and not x[3] for s_ in ("home", "away") for x in ob["stats"][me.ALL]["corners"][s_]),
            "C 키커 안 지어냄", i)
        chk(me.stat_rows(od, me.H1)[0][2] == "-", "C 전반 점유율 안 지어냄", i)
        chk([len(ob["stats"][me.ALL][k][s_]) for k, _l in me.PLAYER_STATS for s_ in ("home", "away")] ==
            [len(b["stats"][me.ALL][k][s_]) for k, _l in me.PLAYER_STATS for s_ in ("home", "away")], "C 통계 동일", i)
    print(f"{n}경기  확인한 사건: {cnt}")
    print(f"경기당 시간  원래 엔진 {t_old / n * 1000:.2f}ms → 기록 보강 {t_new / n * 1000:.2f}ms, 사건 정리 {t_ev / n * 1000:.2f}ms")
    import collections
    c = collections.Counter(w for w, _i in bad)
    print("불일치 0건 — 통과" if not bad else f"불일치: {dict(c)} 예) {bad[:5]}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 300))