# -*- coding: utf-8 -*-
"""team_plan.py — 팀 경기 계획(포메이션·선발·전술)의 단일 창구.

[2026-10 신설, 신민용 확정 방향: "나중에 플레이어가 감독(→ 구단주)이 된다.
감독은 경기마다 포메이션 | 선수 선택 | 전술(공격 성향·빌드업·수비 라인·관리
성향)을 고르고, 그 선택에 따라 경기 결과가 달라져야 한다. 지금 당장 만들진
않지만 들어갈 자리는 미리 만들어 둔다."]

── 왜 이 모듈이 필요한가 ────────────────────────────────────────
지금까지 "이 팀이 이번 경기에 어떤 모양으로 나오는가"는 엔진마다 따로 정했다.
  · 포메이션    : teams.formation (AI가 시즌마다 _shuffle_formations로 재검토)
  · 선발 11명   : 전술엔진(내 경기)은 match_flow._select_lineup, 빠른 시뮬(AI
                  경기)은 선발 개념 없이 OVR 상위 11명 평균
  · 전술 성향   : 전술엔진이 database.get_team_manager로 직접 조회
결정 주체가 언제나 AI 하나라서 문제가 없었지만, 플레이어 감독이 들어오면
"누가 정했나"를 엔진마다 다시 물어야 한다. 그래서 결정을 이 모듈 하나로
모은다 — 엔진은 build_team_plan()이 돌려주는 계획만 받고, 그 계획을 AI가
짰는지 사용자가 짰는지는 몰라도 된다.

    결정 주체(controller) ─┬─ "AI"   : 감독 성향 + 기존 AI 로직(지금과 100% 동일)
                           └─ "USER" : 사용자가 저장한 선택(user_team_plans)
                                         ↓
                              build_team_plan(team_id) → 경기 엔진

── 저장 위치(중복 저장 없음) ───────────────────────────────────────
  · 포메이션    : teams.formation        — AI·사용자 공통. 사용자가 바꾸면 여기에 쓴다.
  · 전술 4축    : managers.style_attack / style_buildup / style_press / manager_type
                  — 사용자 감독도 감독 행 하나를 갖는다(managers.is_user=1). 그래서
                  세계 기록실·감독 검색·경질/계약 같은 기존 감독 화면·로직이 사용자
                  감독도 그대로 다룬다.
  · 선발/벤치   : user_team_plans(team_id PK) — 사용자 팀만. AI 팀은 저장하지 않고
                  매번 계산한다(지금과 동일).

── 지금(최소 조치) 범위 ──────────────────────────────────────────
  · 사용자 감독이 없으면(=지금 모든 게임) 모든 경로가 예전과 비트 단위로 같다.
  · 사용자 감독 부임/해임 진입점(appoint_user_manager / release_user_manager)만
    있고, 화면(UI)·감독 모드 게임 진행 루프는 아직 없다.
  · AI 결정부(포메이션 재검토, 감독 시장의 경질·재계약·이직·은퇴, 대표팀 후보,
    감독 능력 경기 보정)는 사용자 팀/감독을 건드리지 않는다 — 각 호출부 주석 참고.
  · 사용자 선택이 실제로 결과에 닿는 곳: 전술엔진(tactical_engine.simulate_my_match).
    포메이션·선발 11명·빌드업·수비 라인은 이미 경기 결과를 바꾸고, 공격 성향은
    자리만 연결돼 있다(constants.MANAGER_ATTACK_* — 전부 0). 관리 성향은 경기 중
    전술이 아니라 "선수 기용·컨디션"으로 작용해야 해서 이 계획에 실어 보내기만 한다.
  · 빠른 시뮬(AI끼리 경기): ⑦(constants.PLAN_STRENGTH_ENABLED)이 켜지면 전력 =
    이 계획의 선발 11명 유효 OVR 평균(quick_strength) + 클럽 강도 + 명문 보너스.
    사용자 감독 팀은 사용자가 고른 11명이 그대로 전력이 된다.
"""
import json
import sqlite3

CONTROLLER_AI = "AI"
CONTROLLER_USER = "USER"

# 계획에 실어 보내는 전술 키 — 감독 행의 컬럼 이름 그대로.
TACTIC_KEYS = ("style_attack", "style_buildup", "style_press", "manager_type")


# ════════════════════════════════════════════════════════════════
# 통제 주체
# ════════════════════════════════════════════════════════════════
def _with_conn(conn):
    if conn is not None:
        return conn, False
    from database import get_conn
    return get_conn(), True


def user_control(conn=None):
    """{team_id: manager_id} — 지금 사용자 감독이 맡고 있는 클럽.

    사용자 감독이 없으면 빈 dict다(지금 모든 게임). managers.is_user에는 부분 인덱스
    (is_user=1 행만)가 걸려 있어 감독 수와 무관하게 조회가 싸다. 컬럼이 아직 없는
    구세이브(init_db 이전)에서도 빈 dict."""
    conn, own = _with_conn(conn)
    try:
        rows = conn.execute(
            """SELECT tm.team_id, m.id FROM managers m
               JOIN team_managers tm ON tm.manager_id = m.id
               WHERE m.is_user = 1 AND tm.end_year IS NULL
                 AND COALESCE(tm.job_kind, 'club') = 'club'""").fetchall()
        return {int(r[0]): int(r[1]) for r in rows}
    except sqlite3.OperationalError:
        return {}
    finally:
        if own:
            conn.close()


def user_team_ids(conn=None):
    return set(user_control(conn))


def user_manager_ids(conn=None):
    """사용자 감독 행 전부(무직 상태 포함). AI 감독 시장 후보에서 뺄 때 쓴다."""
    conn, own = _with_conn(conn)
    try:
        return {int(r[0]) for r in conn.execute(
            "SELECT id FROM managers WHERE is_user = 1").fetchall()}
    except sqlite3.OperationalError:
        return set()
    finally:
        if own:
            conn.close()


def team_controller(team_id, conn=None):
    return CONTROLLER_USER if team_id in user_control(conn) else CONTROLLER_AI


# ════════════════════════════════════════════════════════════════
# 사용자 계획 저장/조회
# ════════════════════════════════════════════════════════════════
def _valid_tactic(key, value):
    from constants import (TACTIC_TENDENCIES, MANAGER_BUILDUP_STYLES,
                           MANAGER_PRESS_STYLES, MANAGER_TYPES)
    allowed = {"style_attack": TACTIC_TENDENCIES, "style_buildup": MANAGER_BUILDUP_STYLES,
               "style_press": MANAGER_PRESS_STYLES, "manager_type": list(MANAGER_TYPES)}[key]
    return value in allowed


def get_user_plan(team_id, conn=None):
    """사용자 팀의 저장된 선발/벤치 — {"lineup_ids": [...], "bench_ids": [...]} 또는 None."""
    conn, own = _with_conn(conn)
    try:
        row = conn.execute(
            "SELECT lineup_json, bench_json FROM user_team_plans WHERE team_id=?",
            (team_id,)).fetchone()
    except sqlite3.OperationalError:
        row = None
    finally:
        if own:
            conn.close()
    if not row:
        return None
    try:
        lineup = json.loads(row[0] or "[]")
        bench = json.loads(row[1] or "[]")
    except (TypeError, ValueError):
        return None
    return {"lineup_ids": lineup, "bench_ids": bench}


def save_user_plan(team_id, formation=None, lineup_ids=None, bench_ids=None,
                   tactics=None, conn=None):
    """사용자 감독의 선택을 저장한다. 사용자 팀이 아니면 ValueError.

    formation : FORMATION_SLOTS 키. teams.formation에 쓰고 그 팀의 스쿼드 적합도
                (formation_fit_bonus)도 새 포메이션 기준으로 다시 계산한다 — 빠른 시뮬
                (_formation_bias)도 사용자가 고른 포메이션을 그대로 반영한다.
    lineup_ids: 슬롯 순서의 선수 id 11개(None 허용 = 그 자리는 AI가 채움).
    bench_ids : 교체 명단 선수 id 목록(없으면 AI가 채움).
    tactics   : {"style_attack"|"style_buildup"|"style_press"|"manager_type": 값} —
                사용자 감독 행에 쓴다. 허용되지 않는 값은 ValueError.
    """
    from constants import FORMATION_SLOTS
    conn, own = _with_conn(conn)
    try:
        mid = user_control(conn).get(team_id)
        if mid is None:
            raise ValueError(f"team {team_id}는 사용자 감독 팀이 아니다")
        if formation is not None:
            if formation not in FORMATION_SLOTS:
                raise ValueError(f"알 수 없는 포메이션: {formation}")
            _set_team_formation(conn, team_id, formation)
        if tactics:
            sets, vals = [], []
            for k, v in tactics.items():
                if k not in TACTIC_KEYS or not _valid_tactic(k, v):
                    raise ValueError(f"허용되지 않는 전술 값: {k}={v}")
                sets.append(f"{k}=?")
                vals.append(v)
            conn.execute(f"UPDATE managers SET {', '.join(sets)} WHERE id=?", vals + [mid])
            if "style_attack" in tactics:   # 레거시 컬럼도 같이(시장 hires 경로와 같은 원칙)
                conn.execute("UPDATE teams SET tactic_tendency=? WHERE id=?",
                             (tactics["style_attack"], team_id))
        if lineup_ids is not None or bench_ids is not None:
            old = get_user_plan(team_id, conn) or {}
            lu = list(lineup_ids) if lineup_ids is not None else old.get("lineup_ids", [])
            bn = list(bench_ids) if bench_ids is not None else old.get("bench_ids", [])
            conn.execute(
                """INSERT INTO user_team_plans(team_id, lineup_json, bench_json)
                   VALUES(?,?,?)
                   ON CONFLICT(team_id) DO UPDATE SET lineup_json=excluded.lineup_json,
                                                      bench_json=excluded.bench_json""",
                (team_id, json.dumps(lu), json.dumps(bn)))
        conn.commit()
    finally:
        if own:
            conn.close()


def clear_user_plan(team_id, conn=None):
    conn, own = _with_conn(conn)
    try:
        conn.execute("DELETE FROM user_team_plans WHERE team_id=?", (team_id,))
        conn.commit()
    finally:
        if own:
            conn.close()


def _set_team_formation(conn, team_id, formation):
    """포메이션 + 그 포메이션 기준 스쿼드 적합도를 같이 갱신하고 엔진 캐시를 그 팀만 비운다."""
    from constants import FORMATION_SLOTS
    from squad import formation_logic as _fl
    from subpos import sub_positions as _subp
    if _subp.active():          # [2026-10 주포·부포] 부포 보유자가 있을 때만 id까지 읽어 부포를 붙인다
        roster = _subp.attach([{"position": r[0], "ovr": r[1], "id": r[2]} for r in conn.execute(
            "SELECT position, ovr, id FROM ai_players WHERE team_id=?", (team_id,)).fetchall()])
    else:
        roster = [{"position": r[0], "ovr": r[1]} for r in conn.execute(
            "SELECT position, ovr FROM ai_players WHERE team_id=?", (team_id,)).fetchall()]
    fit = _fl.formation_fit_bonus(
        _fl.formation_fit_penalty(roster, FORMATION_SLOTS[formation])) if roster else 0.0
    conn.execute("UPDATE teams SET formation=?, formation_fit_bonus=? WHERE id=?",
                 (formation, fit, team_id))
    _drop_engine_cache(team_id)


def _drop_engine_cache(team_id):
    """game_engine 세션 캐시에서 이 팀 항목만 뺀다(전체를 비우면 시즌 중 다른 팀 값까지
    다시 계산돼 결과가 바뀔 수 있다)."""
    try:
        import game_engine as _ge
    except Exception:
        return
    for name in ("_team_formation_cache", "_team_formation_fit_cache", "_mgr_match_bonus_cache"):
        cache = getattr(_ge, name, None)
        if isinstance(cache, dict):
            cache.pop(team_id, None)


# ════════════════════════════════════════════════════════════════
# 계획 조립 — 경기 엔진이 부르는 곳
# ════════════════════════════════════════════════════════════════
def _style_of(team_id, conn=None):
    """감독 행에서 전술 4축만. 감독이 없으면 None(전술엔진이 예전처럼 보정 0)."""
    try:
        from database import get_team_manager
        m = get_team_manager(team_id, conn)
    except Exception:
        return None
    if not m:
        return None
    return {k: m.get(k) for k in TACTIC_KEYS}


def _resolve_lineup(team_id, formation, ids):
    """저장된 id 목록 → 슬롯 순서 선수 dict. 지금 그 팀에 없는 선수(이적·은퇴)나 빈
    자리는 AI 선발 로직이 남은 선수로 채운다 — 사용자 선택이 깨져도 경기는 열린다."""
    from match_sim.match_flow import _fetch_roster, _select_lineup
    by_id = {p.get("id"): p for p in _fetch_roster(team_id)}
    fixed, seen = [], set()
    for pid in list(ids or [])[:11]:
        p = by_id.get(pid)
        if p is None or pid in seen:
            fixed.append(None)
        else:
            fixed.append(p)
            seen.add(pid)
    return _select_lineup(team_id, formation, fixed=fixed)


def _resolve_bench(team_id, lineup, ids):
    from match_sim.match_flow import _fetch_roster, select_bench
    if not ids:
        return select_bench(team_id, lineup)
    used = {p.get("id") for p in lineup if p}
    by_id = {p.get("id"): p for p in _fetch_roster(team_id)}
    out = []
    for pid in ids:
        p = by_id.get(pid)
        if p is not None and pid not in used:
            out.append(p)
            used.add(pid)
    return out


def build_team_plan(team_id, formation, conn=None, with_lineup=True, match_ctx=None, opp_id=None):
    """이 팀이 이번 경기에 나오는 모양.

    반환: {"team_id", "controller", "formation", "lineup", "bench", "style"}
      formation : 호출부가 정한 포메이션(지금은 모든 호출부가 teams.formation을 넘긴다
                  — 사용자 팀은 save_user_plan이 그 값을 바꿔 둔다).
      lineup    : FORMATION_SLOTS 순서 선수 dict 11개(with_lineup=False면 None).
      bench     : 교체 명단(with_lineup=False면 None).
      style     : {style_attack, style_buildup, style_press, manager_type} 또는 None.

    AI 팀은 예전 tactical_engine.simulate_my_match 안에서 하던 호출과 똑같은 함수를
    똑같은 인자로 부른다(_select_lineup → select_bench, get_team_manager) — 난수를
    쓰지 않는 함수들이라 결과가 비트 단위로 같다.

    match_ctx / opp_id: [2026-12-11 신설 — AI 로테이션(B)] 내 소속팀이 나오는 클럽 경기(tactical_engine.
    simulate_my_match)와 [2026-12-12 확장] 내가 참가하는 대회의 AI끼리 엔진 경기(controlled_matches.sim_cover_match)만
    넘긴다. 넘어오면 AI 팀은 경기 중요도에 따라 선발 일부를 쉬게 하고(rotation_lineup), 결과를
    "rotation"에 싣는다. 안 넘어오면(league_live·전력 계산·화면 등 다른 모든 호출부) 예전과 비트 단위로 같다."""
    from match_sim.match_flow import select_bench
    ctrl = team_controller(team_id, conn)
    lineup = bench = None
    rot = None
    if with_lineup:
        up = get_user_plan(team_id, conn) if ctrl == CONTROLLER_USER else None
        if up and up.get("lineup_ids"):
            lineup = _resolve_lineup(team_id, formation, up["lineup_ids"])
            bench = _resolve_bench(team_id, lineup, up.get("bench_ids"))
        elif match_ctx is not None:
            lineup, bench, rot = rotation_lineup(team_id, formation, match_ctx, opp_id)
        else:
            lineup = ai_lineup(team_id, formation)
            bench = select_bench(team_id, lineup)
    out = {"team_id": team_id, "controller": ctrl, "formation": formation,
           "lineup": lineup, "bench": bench, "style": _style_of(team_id, conn)}
    if rot is not None:
        out["rotation"] = rot
    return out


# ════════════════════════════════════════════════════════════════
# [2026-12-11 신설, 신민용 확정 — AI 로테이션(B)] 경기 중요도에 따른 AI 선발 휴식
#
# 적용 범위: 내 소속팀이 나오는 클럽 경기(체인 엔진 경로)의 양 팀 AI 선수 — 상대 AI 팀 + 우리 팀 AI 동료.
#   내 선수 본인(벤치 판정은 game_engine._check_bench 그대로)·AI끼리 경기·league_live·전력 계산·화면 선발은 대상이 아니다.
# 흐름: 출전 가능 선수(player_available — 지금은 전원) → 기본 최적 선발 → 경기 성격·전력 우위·직전 경기 간격·감독
#   성향으로 휴식 인원 → GK·보호 선수 제외 후 해시 순서로 휴식 선수 → 남은 선수로 다시 최적 배치(전력외는 부족할 때만).
# 공용 난수를 쓰지 않는다(해시) · DB에 쓰지 않는다 · 휴식 0명이면 예전 선발·벤치와 비트 단위로 같다.
# ════════════════════════════════════════════════════════════════
_ROT_MATCH_TABLES = (   # (경기 표, 대회 표) — 직전 경기 조회용. 대회 표가 None이면 경기 표의 year 칸을 쓴다.
    ("match_results", None), ("cup_matches", "cup_tournaments"), ("lower_cup_matches", "lower_cup_tournaments"),
    ("cl_matches", "cl_tournaments"), ("el_matches", "el_tournaments"), ("ecl_matches", "ecl_tournaments"),
    ("cwc_matches", "cwc_tournaments"), ("sc_matches", "sc_tournaments"),
    ("domestic_sc_matches", "domestic_sc_tournaments"), ("po_matches", "po_tournaments"),
)


def match_ctx(kind, stage=None, table=None, match_id=None, tournament_id=None, day=None):
    """대회 엔진 호출부가 simulate_my_match(match_ctx=...)로 넘기는 경기 정보.
    kind: "league" / "cup" / "lower_cup" / "cont"(챔스·유로파·컨퍼런스) / "super_cup" / "dom_super" / "cwc" / "po".
    stage: 컵은 round_name, 대륙 대회는 stage. table·match_id: 이 경기의 행(직전 경기 조회에서 제외·해시 키).
    day: 경기 날짜(None이면 현재 날짜). 연도는 rotation_lineup이 현재 상태에서 읽는다."""
    return {"kind": kind, "stage": stage, "table": table, "match_id": match_id,
            "tournament_id": tournament_id, "day": day}


def rotation_category(ctx):
    """경기 성격 → constants.ROTATION_REST_TABLE 키."""
    kind = (ctx or {}).get("kind")
    stage = (ctx or {}).get("stage") or ""
    if kind == "league":
        return "league"
    if kind in ("cup", "lower_cup"):
        if stage in ("결승", "4강"):
            return "top"
        if stage == "3·4위전":
            return "cup_3rd"
        if stage == "8강":
            return "cup_qf"
        if stage == "16강":
            return "cup_r16"
        return "cup_early"
    if kind == "cont":
        return "cont_league" if stage == "league" else "top"
    return "top"        # super_cup / dom_super / cwc / po / 모르는 값 — 최상(휴식 없음)


def player_available(p, ctx=None):
    """[부상 확장 지점] 이 경기에 출전 가능한가. 지금은 전원 가능(부상 DB·회복일·발생 로직 없음) — 나중에 AI 부상이
    들어오면 여기서 출전 불가 선수만 False로 돌려 후보에서 뺀다."""
    return True


def _rot_hash(key):
    import hashlib
    return int.from_bytes(hashlib.md5(key.encode("utf-8")).digest()[:8], "big")


def _rot_top11_avg(c, team_id):
    rows = c.execute("SELECT ovr FROM ai_players WHERE team_id=? ORDER BY ovr DESC LIMIT 11", (team_id,)).fetchall()
    v = [r[0] or 0 for r in rows]
    return (sum(v) / len(v)) if v else 0.0


def _rot_prev_day(c, team_id, year, day, ctx):
    """[2026-12-12 B 확장, 신민용 확정 — 일정표 기준] 이 팀의 이번 시즌 일정(10개 경기 표) 중 경기일이 0 < 날짜 ≤ day인
    가장 최근 경기 날짜(없으면 None). 결과 기록 여부·처리 시각·DB 기록 순서는 보지 않는다 — AI끼리 경기는 주 단위로
    몰아서 늦게 계산되므로, 결과 기준이면 처리 순서에 따라 직전 경기를 놓칠 수 있었다. 현재 경기는 식별자(표·id)로 뺀다.
    같은 날 잡힌 다른 경기는 처리 순서와 관계없이 잡힌다(간격 0). 날짜 미배정 행(day=0·NULL — 컵·대륙 대회는 다음 주
    경기까지만 날짜를 배정하고, 슈퍼컵은 대진 확정 때 배정한다)은 뺀다. 직전 경기는 항상 이번 경기일 이하라 이미 배정돼 있다.
    이 게임에는 연기·취소·무효 상태가 없다 — 날짜가 배정된 일정 행 = 실제로 치를 경기."""
    best = None
    ex_t, ex_id = (ctx or {}).get("table"), (ctx or {}).get("match_id")
    for mt, tt in _ROT_MATCH_TABLES:
        ex = " AND m.id != ?" if (ex_t == mt and ex_id is not None) else ""
        args = [team_id, team_id, day]
        if tt is None:
            # +m.day / +m.year: 연도·날짜 인덱스를 타면 시즌 전 경기를 훑는다(11.8ms) — 팀 인덱스(OR)로만 찾게 한다(0.01ms).
            sql = (f"SELECT MAX(m.day) FROM {mt} m WHERE (m.home_team_id=? OR m.away_team_id=?) "
                   f"AND +m.day>0 AND +m.day<=? AND +m.year=?{ex}")
            args.append(year)
        else:
            sql = (f"SELECT MAX(m.day) FROM {mt} m JOIN {tt} t ON t.id=m.tournament_id WHERE (m.home_team_id=? OR "
                   f"m.away_team_id=?) AND m.day>0 AND m.day<=? AND t.year=?{ex}")
            args.append(year)
        if ex:
            args.append(ex_id)
        try:
            v = c.execute(sql, args).fetchone()[0]
        except sqlite3.OperationalError:
            v = None
        if v is not None and (best is None or v > best):
            best = v
    return best


def rotation_rest_count(category, gap, congested, manager_type):
    """휴식 인원(정수). 표 → 혼잡 가산 → 상한 → 감독 성향 배율(내림)."""
    from constants import (ROTATION_REST_TABLE, ROTATION_CONGEST_ADD, ROTATION_MAX_REST, ROTATION_GAP_HI,
                           ROTATION_GAP_MID, ROTATION_MANAGER_MULT)
    hi, mid, lo = ROTATION_REST_TABLE.get(category, (0, 0, 0))
    n = hi if gap >= ROTATION_GAP_HI else (mid if gap >= ROTATION_GAP_MID else lo)
    if congested:
        n += ROTATION_CONGEST_ADD.get(category, 0)
    n = min(n, ROTATION_MAX_REST)
    mult = ROTATION_MANAGER_MULT.get(manager_type or "", 1.0)
    return int(n * mult + 1e-9)


def rotation_protected(xi, slots, roster):
    """보호 선수 id 집합 — 선발 필드 AI 선수 중 "같은 자리 최선 비선발 선수와의 유효 적합도 격차" 상위
    ROTATION_PROTECT_N명(동점: 유효 적합도 높은 순 → id 순). 내 선수(id 음수·비정수)는 후보가 아니다."""
    from squad import formation_logic as _fl
    from constants import ROTATION_PROTECT_N
    ids = {q.get("id") for q in xi if q}
    rest = [q for q in roster if q and q.get("id") not in ids and q.get("position") != "GK"]
    cands = []
    for q, s in zip(xi, slots):
        if not q or s == "GK" or q.get("position") == "GK":
            continue
        qid = q.get("id")
        if not isinstance(qid, int) or qid < 0:
            continue
        own = _fl._slot_value(q, s)
        best = max((_fl._slot_value(r, s) for r in rest), default=0.0)
        cands.append((-(own - best), -own, qid))
    cands.sort()
    return {t[2] for t in cands[:ROTATION_PROTECT_N]}


def _rot_pool(roster, rest_ids, base_ids, slots, keep=()):
    """휴식 선수를 뺀 후보. 전력외(역할)는 다른 선수로 GK 1명·필드 자리를 못 채울 때 부족한 수만큼만(OVR 순) 넣는다.
    keep: 항상 남길 선수(내 선수 등 — 로스터 밖이면 무시)."""
    from squad import formation_logic as _fl
    ai = [q for q in roster if q and q.get("id") not in rest_ids]
    roles = _fl.compute_squad_roles([(q["id"], q.get("position"), q.get("ovr"), q.get("age")) for q in roster
                                     if q and isinstance(q.get("id"), int) and q["id"] >= 0],
                                    {i for i in base_ids if isinstance(i, int) and i >= 0})
    main = [q for q in ai if roles.get(q.get("id")) != "전력외"]
    outs = sorted((q for q in ai if roles.get(q.get("id")) == "전력외"), key=lambda q: (-(q.get("ovr") or 0), q.get("id")))
    n_gk_slot = sum(1 for s in slots if s == "GK")
    n_field_slot = len(slots) - n_gk_slot
    need_gk = max(0, n_gk_slot - sum(1 for q in main if q.get("position") == "GK"))
    need_f = max(0, n_field_slot - len(keep) - sum(1 for q in main if q.get("position") != "GK"))
    add = [q for q in outs if q.get("position") == "GK"][:need_gk] + [q for q in outs if q.get("position") != "GK"][:need_f]
    return main + add, roles


def _rot_clean(q):
    return {k: v for k, v in q.items() if k != "_slot_idx"}


def rotation_decide(team_id, base_xi, slots, roster, ctx, opp_id, conn=None):
    """휴식 판단(선수 선정까지). 반환 dict: category, gap, prev_day, congested, manager_type, n_target, rest_ids,
    protected_ids, eligible_ids, key."""
    from database import get_conn, get_team_manager
    _own = conn is None
    c = conn or get_conn()
    try:
        return _rotation_decide(c, team_id, base_xi, slots, roster, ctx, opp_id, get_team_manager)
    finally:
        if _own:
            c.close()


def _rotation_decide(c, team_id, base_xi, slots, roster, ctx, opp_id, get_team_manager):
    try:
        from game_engine import get_state
        st = get_state()
    except Exception:
        st = {}
    year = (ctx or {}).get("year") or st.get("current_year")
    day = (ctx or {}).get("day")
    if day is None:
        day = st.get("current_day")
    cat = rotation_category(ctx)
    gap = (_rot_top11_avg(c, team_id) - _rot_top11_avg(c, opp_id)) if opp_id else 0.0
    from constants import ROTATION_CONGEST_DAYS
    prev = _rot_prev_day(c, team_id, year, day, ctx) if day is not None else None
    congested = (prev is not None and day - prev <= ROTATION_CONGEST_DAYS)
    _m = get_team_manager(team_id, conn=c)
    mt = (_m or {}).get("manager_type") or ""
    n = rotation_rest_count(cat, gap, congested, mt)
    prot = rotation_protected(base_xi, slots, roster) if n > 0 else set()
    elig = [q.get("id") for q, s in zip(base_xi, slots)
            if q and s != "GK" and q.get("position") != "GK" and isinstance(q.get("id"), int) and q["id"] >= 0
            and q["id"] not in prot]
    key = f"{team_id}|{year}|{day}|{(ctx or {}).get('kind')}:{(ctx or {}).get('tournament_id')}|" \
          f"{(ctx or {}).get('table')}:{(ctx or {}).get('match_id')}"
    order = sorted(elig, key=lambda i: (_rot_hash(f"{key}|{i}"), i))
    rest = order[:min(n, len(order))]
    return {"category": cat, "gap": gap, "prev_day": prev, "day": day, "year": year, "congested": congested,
            "manager_type": mt, "n_target": n, "rest_ids": rest, "protected_ids": sorted(prot),
            "eligible_ids": elig, "key": key}


def _form_outs(team_id, base, slots, roster, info):
    """[2026-12-18 신설, 신민용 요청 — 부진 기용] 최근 폼이 나쁜 선발(골키퍼 포함)을 감독 성향에 따라 뺀다(form_rule.pick_out).
    info(휴식 판정)에 "form_out" = [(빠지는 id, 이름)]를 싣고 뺀 id 집합을 돌려준다. 내 선수는 대상이 아니다
    (내 벤치 판정은 game_engine._check_bench). 경기 성격과 무관 — 결승이라도 부진하면 뺄 수 있다."""
    info["form_out"] = []
    try:
        from squad import form_rule as _fr
        from database import get_conn
        c = get_conn()
        try:
            hist = _fr.history(c, str(team_id), info.get("year"))
        finally:
            c.close()
        if not hist:
            return set()
        from squad import formation_logic as _fl
        base_ids = {q.get("id") for q in base if q}
        roles = _fl.compute_squad_roles([(q["id"], q.get("position"), q.get("ovr"), q.get("age")) for q in roster
                                         if q and isinstance(q.get("id"), int) and q["id"] >= 0],
                                        {i for i in base_ids if isinstance(i, int) and i >= 0})
        spare = [q for q in roster if q and q.get("id") not in base_ids and roles.get(q.get("id")) != "전력외"]
        outs = _fr.pick_out(base, slots, spare, hist, info.get("manager_type"), info["key"],
                            reserved=set(info["rest_ids"]))
    except Exception as e:
        print("부진 기용 판정 오류(건너뜀):", e)
        return set()
    info["form_out"] = [(q["id"], _fr.name_of(q)) for q, _b, _s in outs]
    return {q["id"] for q, _b, _s in outs}


def rotation_lineup(team_id, formation, ctx, opp_id):
    """AI 팀의 이번 경기 선발·벤치(로테이션 + [2026-12-18] 부진 기용 반영). 반환 (lineup, bench, rotation_info).
    휴식·부진 제외 0명이면 ai_lineup·select_bench와 같은 호출 그대로(비트 단위 동일)."""
    from constants import FORMATION_SLOTS
    from match_sim.match_flow import _fetch_roster, select_bench
    slots = FORMATION_SLOTS.get(formation, FORMATION_SLOTS["4-4-2"])
    roster = [q for q in _fetch_roster(team_id) if player_available(q, ctx)]
    base = optimal_lineup(roster, formation)
    info = rotation_decide(team_id, base, slots, roster, ctx, opp_id)
    out_ids = set(info["rest_ids"]) | _form_outs(team_id, base, slots, roster, info)
    if not out_ids:
        info["replaced"] = []
        lineup = ai_lineup(team_id, formation)
        return lineup, select_bench(team_id, lineup), info
    fresh = [_rot_clean(q) for q in roster]
    pool, roles = _rot_pool(fresh, out_ids, {q.get("id") for q in base if q}, slots)
    lineup = optimal_lineup(pool, formation)
    base_ids = {q.get("id") for q in base if q}
    info["replaced"] = [(q.get("id"), roles.get(q.get("id"), "")) for q in lineup if q and q.get("id") not in base_ids]
    info["strength_base"] = lineup_strength(base, formation)
    info["strength_rot"] = lineup_strength(lineup, formation)
    return lineup, select_bench(team_id, lineup, roster=fresh), info


def rotation_my_start_lineup(team_id, slots, me, ctx, opp_id):
    """내가 선발인 내 팀 경기 — club_lineup_with_me 경로에 로테이션을 건다(나는 휴식·보호 후보가 아니고 항상 선발).
    반환 (lineup, bench, rotation_info). 휴식·부진 제외 0명이면 예전 호출(club_lineup_with_me → select_bench(team_id, lineup))과 같다."""
    from match_sim.match_flow import _fetch_roster, select_bench
    roster = [q for q in _fetch_roster(team_id) if player_available(q, ctx)]
    placed, _, _ = club_lineup_with_me(roster, slots, me, "start")
    base = list(placed)
    info = rotation_decide(team_id, base, slots, roster, ctx, opp_id)
    out_ids = set(info["rest_ids"]) | _form_outs(team_id, base, slots, roster, info)
    if not out_ids:
        info["replaced"] = []
        return base, select_bench(team_id, base), info
    fresh = [_rot_clean(q) for q in roster]
    me2 = _rot_clean(me)
    pool, roles = _rot_pool(fresh, out_ids, {q.get("id") for q in base if q}, slots, keep=(me2,))
    placed2, _, _ = club_lineup_with_me(pool, slots, me2, "start")
    lineup = list(placed2)
    base_ids = {q.get("id") for q in base if q}
    info["replaced"] = [(q.get("id"), roles.get(q.get("id"), "")) for q in lineup if q and q.get("id") not in base_ids]
    info["strength_base"] = _strength_slots(base, slots)
    info["strength_rot"] = _strength_slots(lineup, slots)
    return lineup, select_bench(team_id, lineup, roster=fresh), info


def _strength_slots(lineup, slots):
    """lineup_strength와 같은 값(슬롯 목록을 직접 받는다 — 내 선수가 낀 선발용)."""
    from squad import formation_logic as _fl
    vals = [_fl._slot_value(p, s) for p, s in zip(lineup or [], slots) if p]
    return (sum(vals) / len(vals)) if vals else None


# ════════════════════════════════════════════════════════════════
# [⑦ 2026-10 신설, 신민용 확정] 포메이션 기준 선발 11명 전력
#
#   AI 포메이션 → 20개 슬롯 → 최적 배치(헝가리안) → 포지션 미스매치 + 주발
#   → 실제 선발 11명 유효 OVR 평균 → (+클럽 강도 + 명문 보너스, game_engine)
#   → AI 경기 전력
#
# · 선수-슬롯 점수 = formation_logic._slot_value(OVR × (1 − 포지션 미스매치) × 주발
#   배율) — 화면의 스쿼드 적합도와 같은 "유효 적합도"다. GK 슬롯엔 GK만, 필드 슬롯엔
#   필드 선수만(둘 다 후보가 없을 때만 큰 비용으로 넘나든다 — _select_lineup과 같은 원칙).
# · 나이는 넣지 않는다(신민용 확정) — 나이 선호는 관리 성향(유스 중시/베테랑 신뢰)을
#   AI 선발에 넣을 때 따로 다룬다. OVR이 곧 실력이므로 전력 계산에서 깎지 않는다.
# · 순차 배정(_greedy_fill_slots/_select_lineup)은 같은 선수단이라도 배정 순서 때문에
#   평균 0.4, 최대 3.2 손해를 봤다(정적 측정, 11,415팀). 최적 배치는 전 팀 3.5초.
# · 스위치 constants.PLAN_STRENGTH_ENABLED — 꺼져 있으면 아래 함수들은 아무 데서도
#   경기 결과에 쓰이지 않는다(예전과 비트 단위 동일).
# ════════════════════════════════════════════════════════════════
_INF = 1e18
_CROSS_GK_COST = 1e6     # GK↔필드 경계를 넘는 배치(후보가 없을 때만 일어나게)


def _hungarian(cost):
    """n행 ≤ m열 최소 비용 배정(헝가리안, O(n²m)). 반환: 행별 열 인덱스."""
    n, m = len(cost), len(cost[0])
    u = [0.0] * (n + 1)
    v = [0.0] * (m + 1)
    p = [0] * (m + 1)
    way = [0] * (m + 1)
    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = [_INF] * (m + 1)
        used = []                       # [2026-12-24 성능] 안 쓴 열만 돈다 — 비교·덧셈 순서가 같아 동점 처리까지 그대로
        free = list(range(1, m + 1))
        while True:
            used.append(j0)
            if j0:
                free.remove(j0)
            i0 = p[j0]
            delta = _INF
            j1 = 0
            ci = cost[i0 - 1]
            ui0 = u[i0]
            for j in free:
                cur = ci[j - 1] - ui0 - v[j]
                mj = minv[j]
                if cur < mj:
                    minv[j] = mj = cur
                    way[j] = j0
                if mj < delta:
                    delta = mj
                    j1 = j
            for j in used:
                u[p[j]] += delta
                v[j] -= delta
            for j in free:
                minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    res = [None] * n
    for j in range(1, m + 1):
        if p[j]:
            res[p[j] - 1] = j - 1
    return res


def optimal_lineup(roster, formation):
    """roster(선수 dict 목록)에서 formation 슬롯 순서대로 최적 11명. 선수가 모자라면
    남는 슬롯은 None. 같은 입력이면 항상 같은 결과(로스터를 id 순으로 정렬해서 푼다)."""
    from constants import FORMATION_SLOTS
    return optimal_lineup_slots(roster, FORMATION_SLOTS.get(formation, FORMATION_SLOTS["4-4-2"]))


def _roster_sort_key(p):
    """id 순 정렬 키 — 정수 id는 예전 키 (id is None, id or 0)와 같은 순서. 내 선수처럼
    정수가 아닌 id(시즌 기록의 "__ME__" 등)는 정수 뒤로 보낸다(섞여도 비교 오류 없음)."""
    i = p.get("id")
    if i is None:
        return (2, 0, "")
    if isinstance(i, int):
        return (0, i, "")
    return (1, 0, str(i))


# [2026-11 성능 2차, 신민용 확정: "동일한 계산을 여러 번 하는 부분을 찾아 제거"] 전 팀 선발 배치 재사용.
# 배치 결과(어느 슬롯에 로스터의 몇 번째 선수)는 "슬롯 목록 + id 순으로 정렬한 선수들의 _slot_value 키"만으로
# 정해진다 — 비용 행렬의 모든 칸이 그 값들에서만 나오고(formation_logic.slot_value_key 주석), 헝가리안은
# 행렬만 본다. 그래서
#   ① 같은 슬롯 이름(예: CB 둘, CM 둘)의 비용 행은 한 번만 만들고,
#   ② 칸 값은 (선수 키, 슬롯)으로 한 번 구한 _slot_value를 다시 쓰고,
#   ③ 슬롯 목록과 선수 키 열이 통째로 같은 팀은 헝가리안까지 건너뛰고 지난 배치(인덱스 열)를 다시 쓴다
#      (연도전환 때 포지션 스냅샷 직후의 전력 기록, 전력 캐시가 비워진 뒤의 재계산처럼 로스터가 그대로인 경우).
# 어느 경우든 예전과 같은 행렬 → 같은 헝가리안 → 같은 배치다(동률 처리 포함). 돌려주는 것도 예전처럼
# 이번 호출이 받은 선수 dict 그대로다.
_ASSIGN_MEMO: dict = {}          # (슬롯 튜플, 선수 키 튜플) → 헝가리안 결과(행별 열 인덱스 튜플)
_ASSIGN_MEMO_OLD: dict = {}      # 한 세대 전 — 크기 제한용(두 세대만 들고 있는다)
_ASSIGN_MEMO_MAX = 16000         # 전 세계 한 바퀴(11,411팀)가 한 세대에 들어가는 크기


def optimal_lineup_slots(roster, slots):
    """optimal_lineup과 같은 최적 배치를 슬롯 이름 목록(slots)으로 받는다."""
    global _ASSIGN_MEMO, _ASSIGN_MEMO_OLD
    from squad import formation_logic as _fl
    ro = sorted((p for p in roster if p), key=_roster_sort_key)
    if not ro:
        return [None] * len(slots)
    memo, _cleared = _fl.slot_value_memo()
    if not _cleared and len(memo) > 600000:      # 평소 10만 칸 안팎 — 혹시 커지면 버리고 다시 채운다
        memo.clear()
    if _cleared:
        _ASSIGN_MEMO = {}
        _ASSIGN_MEMO_OLD = {}
    _key_of = _fl.slot_value_key
    keys = tuple([_key_of(pl) for pl in ro])
    akey = (tuple(slots), keys)
    assign = _ASSIGN_MEMO.get(akey)
    if assign is None:
        assign = _ASSIGN_MEMO_OLD.get(akey)
        if assign is None:
            n_dummy = max(0, len(slots) - len(ro))
            _by_key = _fl.slot_value_by_key
            cost = []
            rows = {}
            for s in slots:
                row = rows.get(s)
                if row is None:
                    s_gk = (s == "GK")
                    row = []
                    for k in keys:
                        v = memo.get((k, s))
                        if v is None:
                            v = memo[(k, s)] = _by_key(k, s)
                        c = -v
                        if s_gk != (k[0] == "GK"):
                            c += _CROSS_GK_COST
                        row.append(c)
                    row.extend([0.0] * n_dummy)        # 선수 부족분 — 빈 자리
                    rows[s] = row
                cost.append(row)                       # 같은 슬롯 이름은 같은 행(헝가리안은 읽기만 한다)
            assign = tuple(_hungarian(cost))
        if len(_ASSIGN_MEMO) >= _ASSIGN_MEMO_MAX:
            _ASSIGN_MEMO_OLD = _ASSIGN_MEMO
            _ASSIGN_MEMO = {}
        _ASSIGN_MEMO[akey] = assign
    return [ro[j] if (j is not None and j < len(ro)) else None for j in assign]


def club_fill_slots(candidates, slots_only):
    """[⑦-c 2026-10, 신민용 확정 A안 — 채택] 클럽 시즌 기록·포메이션 화면의 선발 11명 배정.

    constants.LINEUP_UNIFY_ENABLED(와 ⑦ PLAN_STRENGTH_ENABLED)가 켜져 있으면 경기 전력과
    같은 최적 배치(optimal_lineup_slots — 나이 없음)로 고르고, 꺼져 있으면 예전
    formation_logic._greedy_fill_slots 그대로다(비트 단위 동일). 반환 형식도
    _greedy_fill_slots와 같다 — 슬롯 순서 리스트(빈 자리 None), 배정된 선수 dict에
    "_slot_idx" 태깅. 후보 dict에 실린 "role_age"는 최적 배치에서 쓰지 않는다(나이 선호는
    관리 성향 단계에서 감독별로). 주전 안의 "핵심"·주전 밖 티어 순서는 호출부의
    compute_squad_roles가 예전처럼 정한다."""
    from constants import LINEUP_UNIFY_ENABLED, PLAN_STRENGTH_ENABLED
    from squad import formation_logic as _fl
    if not (LINEUP_UNIFY_ENABLED and PLAN_STRENGTH_ENABLED):
        return _fl._greedy_fill_slots(candidates, slots_only)
    placed = optimal_lineup_slots(candidates, slots_only)
    for i, pl in enumerate(placed):
        if pl is not None:
            pl["_slot_idx"] = i
    return placed


MY_LINEUP_ID = -1   # 내 선수 후보 id(tactical_engine.MY_SIM_PLAYER_ID·game_engine._SIA_MY_PLAYER_ID와 같은 값)


def my_lineup_candidate(p, base=None):
    """[2026-11-17 신설, 신민용 확정 — 선발 경로 통일] 선발 배치에 넣을 내 선수 후보. 메인 화면과 실제 경기가
    반드시 이 함수로 만든다 — 배치 점수가 읽는 값(포지션·부포·OVR·주발·세부역할)이 두 경로에서 같아야 결과가 같다.
    base: 경기 엔진용 선수 dict(능력치 포함)처럼 이미 있는 dict에 값을 채워 넣을 때."""
    d = dict(base) if base else {}
    d["id"] = MY_LINEUP_ID
    d["position"] = p.get("position", "CM") or "CM"
    d["ovr"] = p.get("ovr", 40)
    d["foot"] = p.get("foot") or ""
    d["sub_role"] = p.get("sub_role") or ""
    d.pop("sub_pos", None)
    try:
        from subpos import my_subpos as _mysub
        _mysub.apply(d, with_pref=True)     # [2026-12-25] 부포·숙련도·기용 희망(내 선수 전용)
    except Exception:
        pass
    return d


def _forced_my_slot(me, slots):
    """선발 출전 판정인데 최적 배치에서 빠졌을 때 내가 설 자리: 주포와 같은 이름의 첫 자리, 없으면 내 점수가
    가장 높은 자리(GK는 GK 자리만, 필드 선수는 GK 자리 제외)."""
    from squad import formation_logic as _fl
    pos = me.get("position")
    for i, s in enumerate(slots):
        if s == pos:
            return i
    is_gk = (pos == "GK")
    cand = [i for i, s in enumerate(slots) if (s == "GK") == is_gk] or list(range(len(slots)))
    return max(cand, key=lambda i: (_fl._slot_value(me, slots[i]), -i))


# [2026-11-19 신민용 확정 — 내 선수 주포 우선 배치] 최적 배치가 나를 선발로 고르더라도 내 주포와 이름이 같은 자리가
# 포메이션에 있으면 그 자리에 세운다(나머지 10자리는 AI 선수로 다시 최적 배치). 예전엔 배치 점수 합만 보고
# 105 LB를 CB 자리(팰리스)나 반대쪽 RB 자리(맨시티)에 세웠다. 주포 자리가 없는 포메이션(예: 4-4-2의 LW)이면 예전
# 최적 배치 그대로. 나를 뽑지 않은 경우(선발 강제)·AI 선발은 바뀌지 않는다. False면 예전과 비트 단위로 같다.
MY_LINEUP_MAIN_POS_FIRST = True


def _relocate_me_to_main_pos(ai, slots, me, cur_idx):
    """최적 배치에서 내가 cur_idx 자리에 섰을 때, 주포 이름과 같은 자리로 옮긴 배치를 돌려준다 (placed, idx).
    이미 주포 자리거나 포메이션에 주포 자리가 없으면 None(예전 배치 유지). 주포 자리가 여럿이면(CB·CB, ST·ST)
    나머지 10명의 배치 점수 합이 가장 큰 자리(같으면 앞 자리)."""
    from squad import formation_logic as _fl
    pos = me.get("position")
    if not pos or slots[cur_idx] == pos:
        return None
    cands = [j for j, s in enumerate(slots) if s == pos]
    if not cands:
        return None
    best = None
    for idx in cands:
        rest_slots = [s for j, s in enumerate(slots) if j != idx]
        rest = club_fill_slots(ai, rest_slots)
        score = sum(_fl._slot_value(q, s) for q, s in zip(rest, rest_slots) if q is not None)
        if best is None or score > best[0]:
            best = (score, idx, rest)
    _, idx, rest = best
    for q in ai:                      # 앞선 배치 호출이 남긴 자리 표시 정리(최종 배치에서 다시 붙인다)
        q.pop("_slot_idx", None)
    out, k = [], 0
    for j in range(len(slots)):
        if j == idx:
            me["_slot_idx"] = j
            out.append(me)
        else:
            q = rest[k] if k < len(rest) else None
            k += 1
            if q is not None:
                q["_slot_idx"] = j
            out.append(q)
    return out, idx


def club_lineup_with_me(ai_roster, slots, me=None, status="out"):
    """[2026-11-17 신설, 신민용 확정 — 선발 경로 통일] 내 소속팀 선발 11명. 메인 화면 포메이션과 실제 내 경기가
    같이 쓴다. 반환 (placed, my_idx, forced) — placed는 슬롯 순서 리스트(빈 자리 None, 배정 선수에 _slot_idx 태깅).
      · status != "start"(벤치·결장) 또는 me 없음: AI 선수만 최적 배치(예전 경기 선발과 같다).
      · "start"이고 최적 배치(나 포함)가 나를 고르면: 그 배치 그대로(forced=False). 단 MY_LINEUP_MAIN_POS_FIRST면
        내 주포 이름의 자리로 옮긴다(_relocate_me_to_main_pos — 주포 자리가 없으면 그대로, forced는 여전히 False).
      · "start"인데 최적 배치에서 빠지면: 나를 주포 자리에 고정하고 나머지 10자리를 AI 선수로 다시 최적 배치(forced=True).
      · [2026-12-25] 기용 희망(부포도 가능·부포 우선)이 있으면 위 결과와 부포 자리에 세운 배치의 전력을 비교해 감독이
        정한다(my_subpos.choose_slot). "주포만"이면 위 결과 그대로."""
    ai = [q for q in (ai_roster or []) if q]
    if me is None or status != "start":
        return club_fill_slots(ai, slots), None, False
    cur = _club_lineup_main_rule(ai, slots, me)
    if me.get("my_pref"):
        from subpos.my_subpos import choose_slot
        from squad import formation_logic as _fl
        cur = choose_slot(ai, slots, me, cur, club_fill_slots, _fl._slot_value)
    return cur


def _club_lineup_main_rule(ai, slots, me):
    """club_lineup_with_me의 기본 규칙(주포 우선) — 기용 희망을 보기 전의 배치."""
    placed = club_fill_slots(ai + [me], slots)
    for i, q in enumerate(placed):
        if q is me:
            if MY_LINEUP_MAIN_POS_FIRST:
                moved = _relocate_me_to_main_pos(ai, slots, me, i)
                if moved is not None:
                    return moved[0], moved[1], False
            return placed, i, False
    idx = _forced_my_slot(me, slots)
    rest_slots = [s for j, s in enumerate(slots) if j != idx]
    rest = club_fill_slots(ai, rest_slots)
    out, k = [], 0
    for j in range(len(slots)):
        if j == idx:
            me["_slot_idx"] = j
            out.append(me)
        else:
            q = rest[k] if k < len(rest) else None
            k += 1
            if q is not None:
                q["_slot_idx"] = j
            out.append(q)
    return out, idx, True


def my_team_lineup(team_id, formation, p, status, me_base=None):
    """[2026-11-17 신설] team_id(내 소속팀) 로스터를 경기 엔진과 같은 방식(match_flow._fetch_roster — 부포 포함)으로
    읽어 club_lineup_with_me를 부른다. 반환 (placed, my_idx, forced, roster)."""
    from constants import FORMATION_SLOTS
    from match_sim.match_flow import _fetch_roster
    slots = FORMATION_SLOTS.get(formation, FORMATION_SLOTS["4-4-2"])
    roster = _fetch_roster(team_id)
    me = my_lineup_candidate(p, me_base) if p else None
    placed, idx, forced = club_lineup_with_me(roster, slots, me, status)
    return placed, idx, forced, roster


def lineup_strength(lineup, formation):
    """선발 11명의 유효 OVR 평균(빈 자리는 제외). 선수가 하나도 없으면 None."""
    from constants import FORMATION_SLOTS
    from squad import formation_logic as _fl
    slots = FORMATION_SLOTS.get(formation, FORMATION_SLOTS["4-4-2"])
    vals = [_fl._slot_value(p, s) for p, s in zip(lineup or [], slots) if p]
    return (sum(vals) / len(vals)) if vals else None


def plan_strength(plan):
    """계획(build_team_plan 결과)의 선발 11명 전력 — 클럽 강도·명문 보너스 제외."""
    return lineup_strength(plan.get("lineup"), plan.get("formation"))


def ai_lineup(team_id, formation):
    """AI 감독의 선발 11명. ⑦ 스위치가 켜지면 최적 배치, 꺼져 있으면 예전 _select_lineup."""
    from constants import PLAN_STRENGTH_ENABLED
    from match_sim.match_flow import _fetch_roster, _select_lineup
    if PLAN_STRENGTH_ENABLED:
        return optimal_lineup(_fetch_roster(team_id), formation)
    return _select_lineup(team_id, formation)


def quick_strength(c, team_id, formation):
    """빠른 시뮬용 선발 11명 전력(game_engine._team_avg_ovr가 스위치 켬일 때 부른다).
    사용자 감독 팀이 선발을 저장해 뒀으면 그 11명, 아니면 AI 최적 배치. 호출부 커서 c로
    로스터를 읽는다(_team_avg_ovr의 기존 질의와 같은 방식). 선수가 없으면 None."""
    if team_id in user_control():
        up = get_user_plan(team_id)
        if up and up.get("lineup_ids"):
            return lineup_strength(_resolve_lineup(team_id, formation, up["lineup_ids"]),
                                   formation)
    # [2026-11 성능 2차] 예전엔 SELECT *로 48개 컬럼을 전부 dict로 만들었다(전 세계 한 바퀴 27만 행). 선발 배치와
    # 전력 계산이 읽는 것은 id(정렬·부포 조회)·position·ovr·foot·sub_role뿐이라 그 다섯 개만 읽는다 —
    # ai_players에는 sub_pos 컬럼이 없고(부포는 아래 attach가 붙인다), 배치는 id 순으로 정렬한 뒤 풀기 때문에
    # 읽는 순서와도 무관하다. 컬럼이 없는 구세이브에서는 예전 조회 그대로.
    try:
        roster = [{"id": r[0], "position": r[1], "ovr": r[2], "foot": r[3], "sub_role": r[4]}
                  for r in c.execute(
                      "SELECT id, position, ovr, foot, sub_role FROM ai_players WHERE team_id=?",
                      (team_id,)).fetchall()]
    except sqlite3.OperationalError:
        roster = [dict(r) for r in c.execute(
            "SELECT * FROM ai_players WHERE team_id=?", (team_id,)).fetchall()]
    from subpos import sub_positions as _subp
    _subp.attach(roster)        # [2026-10 주포·부포] 부포 슬롯은 미스매치 0 — 부포가 없으면 무동작
    return lineup_strength(optimal_lineup(roster, formation), formation)


# ════════════════════════════════════════════════════════════════
# 사용자 감독 부임 / 해임 — "플레이어가 감독이 될 때 들어가는" 진입점
# ════════════════════════════════════════════════════════════════
def appoint_user_manager(team_id, year, name=None, nationality=None, birth_year=None,
                         manager_id=None, tactics=None, contract_years=3, conn=None):
    """사용자를 team_id 클럽의 감독으로 앉힌다. 반환: 사용자 감독 id.

    manager_id를 주면 그 감독 행을 사용자 감독으로 바꾼다(예: 은퇴한 내 선수가 이미
    선수 출신 감독 행을 갖고 있는 경우). 없으면 새 행을 만든다(name·nationality·
    birth_year 필요).

    기존 현직 감독은 이번 해 "replaced"로 재임을 닫고 무직이 된다 — 그 뒤로는 일반
    감독과 똑같이 시장에서 움직인다. 사용자 감독은 AI 시장(경질·재계약·이직·은퇴)과
    대표팀 후보에서 빠진다(ai_lifecycle._manager_turnover, national_manager 주석).
    경질·제의·계약 만료 같은 사용자 감독 커리어 이벤트는 감독 모드를 만들 때 붙인다."""
    from constants import (TACTIC_TENDENCIES, MANAGER_BUILDUP_STYLES,
                           MANAGER_PRESS_STYLES)
    conn, own = _with_conn(conn)
    try:
        year = int(year)
        if team_id in user_control(conn):
            raise ValueError(f"team {team_id}는 이미 사용자 감독 팀이다")
        # 사용자 감독은 한 번에 한 팀만.
        if manager_id is None:
            if not name or not nationality or not birth_year:
                raise ValueError("새 사용자 감독에는 name/nationality/birth_year가 필요하다")
            conn.execute(
                """INSERT INTO managers(name, nationality, birth_year, retired, from_player_id,
                                         style_attack, style_buildup, style_press, manager_type)
                   VALUES(?,?,?,0,NULL,?,?,?,?)""",
                (name, nationality, int(birth_year), TACTIC_TENDENCIES[2],
                 MANAGER_BUILDUP_STYLES[1], MANAGER_PRESS_STYLES[1], "뚝심형"))
            manager_id = conn.execute("SELECT MAX(id) FROM managers").fetchone()[0]
        else:
            row = conn.execute("SELECT retired FROM managers WHERE id=?",
                               (manager_id,)).fetchone()
            if not row:
                raise ValueError(f"감독 {manager_id} 없음")
            busy = conn.execute(
                "SELECT team_id FROM team_managers WHERE manager_id=? AND end_year IS NULL",
                (manager_id,)).fetchone()
            if busy and int(busy[0]) != team_id:
                raise ValueError(f"감독 {manager_id}는 다른 팀(team {busy[0]}) 재임 중")
        # 기존 현직 감독 → 무직
        for lk in conn.execute(
                """SELECT id, manager_id FROM team_managers
                   WHERE team_id=? AND end_year IS NULL AND COALESCE(job_kind,'club')='club'""",
                (team_id,)).fetchall():
            if int(lk[1]) == int(manager_id):
                continue
            conn.execute("UPDATE team_managers SET end_year=?, end_reason='replaced' WHERE id=?",
                         (year, lk[0]))
            conn.execute(
                "UPDATE managers SET status='free', contract_until=0, "
                "jobless_since=COALESCE(jobless_since, ?) WHERE id=? AND retired=0",
                (year, lk[1]))
        until = year + max(1, int(contract_years))
        if not conn.execute(
                "SELECT 1 FROM team_managers WHERE team_id=? AND manager_id=? AND end_year IS NULL",
                (team_id, manager_id)).fetchone():
            conn.execute(
                """INSERT INTO team_managers(team_id, manager_id, start_year, end_year,
                                              job_kind, country_id, job_level, contract_log)
                   VALUES(?,?,?,NULL,'club',NULL,0,?)""",
                (team_id, manager_id, year, f"{year}:{until}"))
        conn.execute(
            "UPDATE managers SET is_user=1, retired=0, status='club', contract_until=?, "
            "jobless_since=NULL, clubs_managed=COALESCE(clubs_managed,0)+1 WHERE id=?",
            (until, manager_id))
        conn.commit()
        if tactics:
            save_user_plan(team_id, tactics=tactics, conn=conn)
        _drop_engine_cache(team_id)
        return int(manager_id)
    finally:
        if own:
            conn.close()


def release_user_manager(team_id, year, reason="resigned", conn=None):
    """사용자 감독이 team_id를 떠난다(사임 등). 팀은 다음 시즌 시장에서 AI가 공석으로
    채운다(현직 재임 행이 없는 팀 = 공석 — _manager_turnover). 사용자 감독 행은
    is_user=1인 채 무직으로 남는다. 반환: 떠난 감독 id 또는 None."""
    conn, own = _with_conn(conn)
    try:
        mid = user_control(conn).get(team_id)
        if mid is None:
            return None
        conn.execute(
            """UPDATE team_managers SET end_year=?, end_reason=?
               WHERE team_id=? AND manager_id=? AND end_year IS NULL""",
            (int(year), reason, team_id, mid))
        conn.execute("UPDATE managers SET status='free', contract_until=0, jobless_since=? "
                     "WHERE id=?", (int(year), mid))
        conn.execute("DELETE FROM user_team_plans WHERE team_id=?", (team_id,))
        conn.commit()
        _drop_engine_cache(team_id)
        return mid
    finally:
        if own:
            conn.close()