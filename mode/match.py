# -*- coding: utf-8 -*-
"""게임 모드 — 경기 한 판. [2026-12-12 신설, 신민용 확정]

  · 엔진: 본 게임 내 경기와 같은 포제션 체인 엔진(match_sim/chain_engine) 그대로(엔진 파일은 고치지 않음).
  · 카드: 모든 모드에서 실제 경기처럼 퇴장 — 퇴장 선수는 그 경기에서 빠지고(수적 열세) 페널티킥·승부차기도 못 찬다.
    [2026-12-12 변경, 신민용 리포트: "퇴장당한 선수가 어떻게 페널티킥을 찼나"] 처음엔 1대1 친선전만 카드를 표시만
    하고 퇴장 선수를 경기장에 남겼는데(_ExhibitionMatch), 그래서 퇴장 뒤에도 골·PK를 넣는 기록이 나왔다 — 없앴다.
    친선전은 단판이라 출전정지만 없다.
    [2026-12-12 신민용 확정: "게임 모드 안에서 열린 리그는 그 리그에서 진행되는 것 — 규칙도 적용, 1라운드에서
    레드를 받으면 2라운드에 못 나오게"] 리그·컵·챔스·월드컵은 실제 경기처럼 퇴장(수적 열세 — 본 게임 엔진 그대로)
    하고, 경고 누적·출전정지는 대회(mode/competition.py)가 그 대회 규칙으로 따로 관리한다(본 게임 카드와 무관).
  · 팀 전력 가산 없음: 명문·클럽 강도·감독 능력 가산 0 — 순수하게 "그 해 그 선수단 + 그 해 감독 전술 성향".
    스타 프리미엄 기본 전력 감쇠(chain_engine.STAR_PREM_BASE_*)는 본 게임이 "리그 평균 대비"로 쓰는 것을
    "이 대회 참가팀 평균 대비"로 바꿔 계산한다(prem_scale).
  · 홈 이점: 홈 경기면 호출부가 본 게임 리그와 같은 범위(1.5~4.5)에서 뽑아 넘긴다. 중립이면 0.
  · 승부차기: 본 게임 공통 시스템(shootout.run) — 경기 종료 때 그라운드 선수로 찬다.
  · 난수: 경기마다 시드 하나(대회 전용 난수에서 뽑음). 같은 시드·같은 선수단이면 결과가 비트 단위로 같아서,
    경기 상세는 저장하지 않고 클릭할 때 같은 시드로 다시 돌려 만든다(replay). 전역 random 상태는 경기마다
    저장했다가 되돌린다 — 본 게임 흐름을 건드리지 않는다.
"""
import random

from constants import FORMATION_SLOTS
from match_sim import chain_engine as _ce
from match_sim.match_recorder import LegacyRecordingMatch, RecordingMatch   # [2026-12-18] 엔진 그대로 + 경기 상세용 기록

BENCH_SIZE = 7


def prem_scale(ovr11, ref):
    """스타 프리미엄 기본 전력 감쇠 배율 — tactical_engine.star_prem_base_scale과 같은 식, 기준만 대회 평균."""
    if not (_ce.STAR_REL_ENABLED and _ce.STAR_PREM_BASE_DAMP):
        return 1.0
    rel = float(ovr11) - float(ref)
    span = max(0.01, _ce.STAR_PREM_BASE_FULL - _ce.STAR_PREM_BASE_FROM)
    g = min(1.0, max(0.0, (rel - _ce.STAR_PREM_BASE_FROM) / span))
    return 1.0 - (1.0 - _ce.STAR_PREM_BASE_FLOOR) * g


def bench_of(team):
    """후보 중 교체 명단 7명 — 본 게임 select_bench와 같은 규칙(GK 1명 + OVR 순)."""
    rest = list(team.bench)
    gks = [p for p in rest if p.get("position") == "GK"]
    others = [p for p in rest if p.get("position") != "GK"]
    out = gks[:1]
    out.extend(others[:max(0, BENCH_SIZE - len(out))])
    return out


def side_view(team, out_ids=(), swaps=()):
    """이번 경기 선수단 = 출전정지 반영(_ban_view) → 부진으로 뺀 선발 교체(swaps — mode/form.pick_swaps의 [(빠지는 id,
    들어가는 id)], 2026-12-18). 빠진 선수는 후보(OVR 순 자리)로 내려가 교체로 나올 수 있다. 결정적(난수 없음)."""
    v = _ban_view(team, out_ids)
    if not swaps:
        return v
    from types import SimpleNamespace
    lineup, bench = list(v.lineup), list(v.bench)
    for out_id, in_id in swaps:
        i = next((k for k, p in enumerate(lineup) if p and p["id"] == out_id), None)
        b = next((p for p in bench if p["id"] == in_id), None)
        if i is None or b is None:
            continue
        old = lineup[i]
        bench.remove(b)
        lineup[i] = dict(b, slot=old.get("slot") or old.get("position"))
        at = next((k for k, p in enumerate(bench) if (p.get("ovr") or 0) < (old.get("ovr") or 0)), len(bench))
        bench.insert(at, {k: x for k, x in old.items() if k != "slot"})
    return SimpleNamespace(formation=v.formation, style=v.style, lineup=lineup, bench=bench)


def _ban_view(team, out_ids=()):
    """[2026-12-12] 출전정지 선수(out_ids — 대회 안 id)를 뺀 이번 경기 선수단. 빠진 선발 자리는 후보 중 그 자리에
    가장 잘 맞는 선수(POSITION_COMPAT 순위 → OVR)로 채운다 — 나머지 선발은 자리 그대로. 결정적(난수 없음)."""
    out = set(out_ids or ())
    if not out:
        return team
    from types import SimpleNamespace
    from constants import POSITION_COMPAT
    bench = [p for p in team.bench if p["id"] not in out]
    lineup = []
    for p in team.lineup:
        lineup.append(None if (p is None or p["id"] in out) else p)
    slots = list(FORMATION_SLOTS.get(team.formation if team.formation in FORMATION_SLOTS else "4-4-2", []))
    for i, p in enumerate(lineup):
        if p is not None or i >= len(slots):
            continue
        orig = team.lineup[i]
        if orig is None:
            continue                      # 원래 빈 자리는 그대로
        s = orig.get("slot") or slots[i]

        def _rank(q, s=s):
            comp = POSITION_COMPAT.get(q.get("position"), [q.get("position")])
            return (list(comp).index(s) if s in comp else 99, -(q.get("ovr") or 0), q["id"])
        if not bench:
            continue
        best = min(bench, key=_rank)
        bench.remove(best)
        lineup[i] = dict(best, slot=s)
    return SimpleNamespace(formation=team.formation, style=team.style, lineup=lineup, bench=bench)


def play(home, away, seed, *, home_adv=0.0, extra_time=False, agg_home=0, agg_away=0,
         home_prem=1.0, away_prem=1.0, shootout_if_level=False, legacy=False):
    """home/away: 대회 참가팀(competition.Team — lineup·bench·formation·style 보유, 선수 id는 대회 안에서 고유).
    extra_time: 동점(2차전이면 합산 동점)일 때 연장. shootout_if_level: 연장 뒤에도 동점이면 승부차기.
    legacy: [2026-12-18] 예전 경기 규칙(chain_engine rules 1) — 그 전에 저장된 대회를 같은 결과로 되살릴 때.
    반환: (sim, pso) — pso는 shootout.run 결과 또는 None."""
    saved = random.getstate()
    try:
        hf = home.formation if home.formation in FORMATION_SLOTS else "4-4-2"
        af = away.formation if away.formation in FORMATION_SLOTS else "4-4-2"
        m = (LegacyRecordingMatch if legacy else RecordingMatch)(
            list(home.lineup), list(away.lineup), 0.0, 0.0, None, None, float(home_adv), int(seed), hf, af,
            bench_of(home), bench_of(away), bool(extra_time), int(agg_home), int(agg_away),
            home.style, away.style, None, 0.0, 0.0, 0.0, 0.0, 0.0, float(home_prem), float(away_prem), 1.0,
            scorer_conc=False)
        sim = m.run()
        pso = None
        if shootout_if_level:
            h = sim["home_score"] + int(agg_home)
            a = sim["away_score"] + int(agg_away)
            if h == a:
                from competition import shootout
                rng = random.Random((int(seed) * 2654435761 + 97) & 0xFFFFFFFF)
                hs = shootout.side_from_sim(sim, "home") or shootout.side_from_lineup(home.lineup, FORMATION_SLOTS[hf])
                as_ = shootout.side_from_sim(sim, "away") or shootout.side_from_lineup(away.lineup, FORMATION_SLOTS[af])
                pso = shootout.run(hs, as_, rng=rng)
        return sim, pso
    finally:
        random.setstate(saved)


# [2026-12-18] 명단 창에만 보이는 선수 기록(자책골·차단 세부·파울) — 집계·표시 전용, 경기·폼·개인상 판단에 안 쓴다
SHOW_KEYS = ("own_goals", "tackles_ok", "interceptions", "blocks", "clearances", "aerials_won", "fouls")


def player_lines(sim, side):
    """경기 결과 → 선수별 한 줄(대회 집계용). 선발·교체 출전 선수만(안 뛴 후보는 없음).
    [2026-12-14] conceded: 그 선수가 GK로 서 있을 때 내준 골(득점 기록의 gk_id — 엔진이 실점 GK를 적어 둔다,
    승부차기 제외) — 명단 창 선방률(선방 ÷ (선방 + 실점))용."""
    conc = {}
    for r in sim.get("possession_log") or []:
        if isinstance(r, dict) and r.get("outcome") == "goal" and r.get("gk_id") is not None:
            conc[r["gk_id"]] = conc.get(r["gk_id"], 0) + 1
    out = []
    for e in sim.get(side + "_player_ratings") or []:
        if not e or e.get("id") is None:
            continue
        if not e.get("minutes") and not e.get("started"):
            continue
        out.append({"id": e["id"], "goals": e.get("goals", 0) or 0, "assists": e.get("assists", 0) or 0,
                    "rating": float(e.get("rating") or 0.0), "minutes": e.get("minutes", 0) or 0,
                    "saves": e.get("saves", 0) or 0, "is_gk": bool(e.get("is_gk")),
                    "conceded": conc.get(e["id"], 0),
                    "yellow": e.get("yellow_cards", 0) or 0, "red": e.get("red_cards", 0) or 0,
                    "started": bool(e.get("started")),
                    # [2026-12-18 신민용 요청] 명단 창 표시 전용 — 엔진 기록줄 그대로(없는 예전 기록은 0)
                    **{k: e.get(k, 0) or 0 for k in SHOW_KEYS}})
    return out


def goal_events(sim):
    """[(표시 분, "home"/"away", 득점자 id, 도움 id, 종류 — "pk"·"og"(자책골: 득점자 = 상대 팀 선수) 등)] — 경기 목록 요약용."""
    from match_sim.tactical_engine import timeline_minute
    out = []
    for r in sim.get("possession_log") or []:
        if r.get("outcome") == "goal":
            out.append((timeline_minute(r.get("min", 0)), r.get("team"), r.get("scorer_id"),
                        r.get("assist_id"), "og" if r.get("own_goal") else (r.get("kind") or "")))
    return out


def entry_staff_info(entry):
    """[2026-12-13] 참가팀(roster entry)의 그 해 감독·수석코치 요약 — {"manager": brief 또는 None, "assistant": ...}.
    brief는 world_browser.get_manager_brief 모양(display_name·ability·age·nationality …) — 수석은 ability가 코치 능력
    (world_browser._assistant_brief). 클럽 = 그 해 그 팀, 국가대표 = 그 대회 그 나라, 베스트 11 팀(kind "best") = 그 해
    그 리그·대회 우승팀의 감독·수석([2026-12-18]). 조회 실패는 None."""
    out = {"manager": None, "assistant": None}
    if entry.get("kind") == "best":
        return entry_staff_info(entry["champion"]) if entry.get("champion") else out
    try:
        if entry.get("kind") == "custom":            # [2026-12-18] 나만의 팀 — 고른 감독, 수석코치 없음
            from mode.custom_team import staff_info
            return staff_info(entry)
        import world_browser as wb
        if entry.get("kind") == "club":
            out["manager"] = wb.get_team_manager_for_year(entry["team_id"], entry["year"])
            out["assistant"] = wb.get_team_assistant_for_year(entry["team_id"], entry["year"])
        else:
            out["manager"] = wb.get_national_manager_for_tournament(entry["tournament_id"], entry["country"])
            out["assistant"] = wb.get_national_assistant_for_tournament(entry["tournament_id"], entry["country"])
    except Exception as e:
        print(f"[게임 모드] 감독 조회 실패(빈 칸): {e}", flush=True)
    return out


def entry_staff(entry):
    """참가팀(roster entry)의 그 해 감독·수석코치 이름 — {"manager", "assistant"}(모르면 "")."""
    info = entry_staff_info(entry)
    return {"manager": (info["manager"] or {}).get("display_name") or "",
            "assistant": (info["assistant"] or {}).get("display_name") or "",
            "no_assistant": entry.get("kind") == "custom"}


def entry_nat_clubs(entry):
    """[2026-12-13 신설, 신민용 요청: "경기 기록 복사 — 팀이 국대면 선수 소속팀과 그 팀이 어느 나라 몇 부인지"]
    국가대표 참가팀이면 {실제 선수 id: 소속 dict} — 그 대회 소집 당시 소속(world_browser.get_intl_squad_clubs_at_
    selection — 세계 기록실 대회 명단과 같은 값). 클럽 팀이면 None."""
    if entry.get("kind") != "nat":
        return None
    ids = [p["src_id"] for p in list(entry.get("lineup") or []) + list(entry.get("bench") or [])
           if p and isinstance(p.get("src_id"), int)]
    try:
        import world_browser as wb
        return wb.get_intl_squad_clubs_at_selection(entry["tournament_id"], entry["country"], ids) or {}
    except Exception as e:
        print(f"[게임 모드] 국가대표 소속 조회 실패(빈 칸): {e}", flush=True)
        return {}


def detail_data(comp, match_no):
    """게임 모드 경기 → 기존 경기 상세 창(ui/match_detail_dialog.MatchDetailDialog)이 받는 dict.
    같은 시드로 다시 돌려 만든다(저장 안 함). 관전 경기(controlled_matches._save_spectator)와 같은 모양 — 홈 팀 기준.
    선수 id는 대회 안 임시 음수 id → 실제 선수 id(src_id)로 되돌려, 이름을 누르면 세계 기록실 선수 검색이 열린다."""
    rec = comp.matches[match_no - 1]
    sim, pso = comp.replay(match_no)
    th, ta = comp.teams[rec["home"]], comp.teams[rec["away"]]
    remap = {}
    for t in (th, ta):
        for sid, p in t.players.items():
            if p.get("src_id") is not None:
                remap[sid] = p["src_id"]

    def _rm_dict(d):
        return {k: (remap.get(v, v) if (k == "id" or k.endswith("_id")) and isinstance(v, int) else v)
                for k, v in d.items()}
    pr = {side: [_rm_dict(e) for e in (sim.get(side + "_player_ratings") or []) if e]
          for side in ("home", "away")}
    plog = [_rm_dict(r) if isinstance(r, dict) else r for r in (sim.get("possession_log") or [])]
    subs = {side: [_rm_dict(s) for s in (sim.get(side + "_subs") or [])] for side in ("home", "away")}
    hs, as_ = sim["home_score"], sim["away_score"]
    try:
        import game_engine as ge
        team_stats = ge._derive_match_stats(True, hs, as_, 0, 0, 0, "", {},
                                            engine_stats={"home": sim["home_stats"], "away": sim["away_stats"]})
    except Exception:
        team_stats = None
    pso_d = None
    if pso:
        from competition import shootout
        pso_d = {"won": bool(pso["winner_home"]), "score": pso["score"]}
        det = shootout.detail(pso) or {}
        det["kicks"] = [_rm_dict(k) for k in det.get("kicks", [])]
        pso_d.update(det)
    stage = rec["stage"] + (f" {rec['leg']}차전" if rec.get("leg") else "")
    title = comp.opt.get("label", "")
    payload = {
        "events": [], "verdict": "", "played": False, "benched": False, "absence_reason": "spectator",
        "spectator": True, "position": "", "pso": pso_d,
        "detail": {"shots": 0, "shots_on": 0, "key_passes": 0, "dribbles": 0, "blocks": 0, "pass_acc": 0.0},
        "team_stats": team_stats,
        "team_stats_detail": {"home": sim.get("home_stats_detail"), "away": sim.get("away_stats_detail")},
        "score_90": [sim.get("home_score_90", hs), sim.get("away_score_90", as_)],
        "went_extra_time": bool(sim.get("went_extra_time")), "subs": subs, "neutral": bool(rec["neutral"]),
        "possession_log": plog, "lineup_stats": {}, "player_ratings": pr,
        "header_text": f"🎮 게임 모드 · {title} · {stage}",
    }
    # [2026-12-12] 경기 기록 복사용 감독·수석코치(그 해 그 팀 / 그 대회 그 나라)
    payload["staff"] = {"home": entry_staff(th.entry), "away": entry_staff(ta.entry)}
    # [2026-12-13] 경기 기록 복사 — 국가대표 쪽은 선수마다 소속팀·리그(몇 부)·OVR(클럽 쪽은 None = 표시 안 함)
    payload["nat_clubs"] = {"home": entry_nat_clubs(th.entry), "away": entry_nat_clubs(ta.entry)}
    # [2026-12-18] 베스트 11·나만의 팀 — 선수마다 그 해 소속팀(경기 기록 복사 "이름 (당시 팀 · 국적)")
    from mode.roster import then_clubs as _then_clubs
    payload["then_clubs"] = {"home": _then_clubs(th.entry), "away": _then_clubs(ta.entry)}
    # [2026-12-18] 부진으로 선발에서 뺀 선수 — 경기 상세 화면·경기 기록 복사
    notes = []
    for t, sw in ((th, rec.get("form_home")), (ta, rec.get("form_away"))):
        if sw:
            notes.append(f"{t.label} 부진으로 선발 제외: " + ", ".join(
                f"{t.players[o]['name']} → {t.players[i]['name']}" for o, i in sw))
    if notes:
        payload["lineup_notes"] = notes
    result = "win" if hs > as_ else ("loss" if hs < as_ else "draw")
    # 결과 문구(홈 기준 승/패 대신) — 2레그 2차전은 합산, 승부차기·연장 포함
    agg = rec.get("agg") or (0, 0)
    if rec.get("leg") == 2:
        h_tot, a_tot = agg[0] + hs, agg[1] + as_
        rtxt = f"합산 {h_tot}-{a_tot}"
    else:
        h_tot, a_tot = hs, as_
        rtxt = ""
    if pso:
        w = th.label if pso["winner_home"] else ta.label
        rtxt = (rtxt + " · " if rtxt else "") + f"승부차기 {pso['score']} — {w} 승리"
    elif rec.get("leg") == 1:
        rtxt = "1차전"
    elif h_tot != a_tot:
        rtxt = (rtxt + " · " if rtxt else "") + f"{th.label if h_tot > a_tot else ta.label} 승리"
    else:
        rtxt = (rtxt + " · " if rtxt else "") + "무승부"
    payload["result_text"] = rtxt
    return {"home_name": th.label, "away_name": ta.label, "home_score": hs, "away_score": as_, "is_home": 1,
            "result": result, "rating": None, "goals": 0, "assists": 0, "saves": 0,
            "league_name": f"게임 모드 · {title}", "year": "", "week": "", "payload": payload}