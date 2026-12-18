# -*- coding: utf-8 -*-
"""게임 모드 — 저장·불러오기. [2026-12-12 신설, 신민용 요청: "해 둔 게 나갔다 들어오면 다 사라진다 — 저장되게"]

게임 DB 옆 game_mode_state.json 한 파일(게임 DB는 읽기만 한다는 게임 모드 원칙 유지, 저장 즉시 디스크에 남는다).
  {"version": 1, "mode": 지금 모드,
   "modes": {모드: {"entries": [참가팀 entry 그대로], "opt": {설정 칸: 고른 값},
                   "comp": {"seed", "steps", "options", "keys": [대회 참가팀 key 순서]} 또는 null}}}
진행 중인 대회는 결과를 통째로 저장하지 않고 "같은 시드로 step()을 steps번" 다시 돌려 되살린다 — 대회 결과는
시드·참가팀·설정이 같으면 비트 단위로 같다(mode/competition 머리 주석). 경기당 0.02초 남짓이라 가볍다.
새 게임(database.reset_game_data)에서 파일을 지운다 — 참가팀이 이전 세계의 선수단이라서.

[2026-12-18 신설, 신민용 요청: "내가 짜둔 리그·컵을 이름 붙여 저장하고 불러오게 — 모드마다 따로"] 이름 붙여 저장한 팀
구성은 별도 파일 game_mode_presets.json — {"version": 1, "modes": {모드: [{"name", "entries", "opt"}]}}. 진행 상태
파일은 라운드마다 다시 쓰므로 섞지 않는다. 새 게임에서 같이 지운다.
"""
import json
import os

VERSION = 1
FILE_NAME = "game_mode_state.json"
PRESET_FILE = "game_mode_presets.json"
TEAMS_FILE = "game_mode_teams.json"      # [2026-12-18] 나만의 팀(custom_team.py) — {"version": 1, "teams": [...]}
# [2026-12-18] 새 게임(clear_state)마다 1씩 는다 — 그때 열려 있던 게임 모드 창이 이전 세계 팀을 다시 저장하지 못하게
# 창이 만들어질 때 값과 비교한다(ui/game_mode_window).
world_no = 0


def state_path():
    from database import DB_PATH
    return os.path.join(os.path.dirname(os.path.abspath(DB_PATH)), FILE_NAME)


def load_state():
    """저장된 상태 dict 또는 None(없음·손상·버전 다름)."""
    p = state_path()
    if not os.path.exists(p):
        return None
    try:
        with open(p, "r", encoding="utf-8") as f:
            st = json.load(f)
    except Exception as e:
        print(f"[게임 모드] 저장 파일을 읽지 못했습니다(새로 시작): {e}", flush=True)
        return None
    if not isinstance(st, dict) or st.get("version") != VERSION or not isinstance(st.get("modes"), dict):
        return None
    return st


def _write_json(p, obj):
    """임시 파일에 쓴 뒤 바꿔 끼운다(쓰다가 꺼져도 이전 파일은 남는다)."""
    tmp = p + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, p)
        return True
    except Exception as e:
        print(f"[게임 모드] 저장 실패(건너뜀): {e}", flush=True)
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass
        return False


def save_state(state):
    return _write_json(state_path(), dict(state, version=VERSION))


def preset_path():
    return os.path.join(os.path.dirname(state_path()), PRESET_FILE)


def load_presets():
    """이름 붙여 저장한 팀 구성 — {모드: [{"name", "entries", "opt"}]}. 없거나 못 읽으면 {}."""
    p = preset_path()
    if not os.path.exists(p):
        return {}
    try:
        with open(p, "r", encoding="utf-8") as f:
            d = json.load(f)
        if d.get("version") != VERSION:
            return {}
        return {m: [x for x in lst if isinstance(x, dict) and x.get("name") and isinstance(x.get("entries"), list)]
                for m, lst in (d.get("modes") or {}).items() if isinstance(lst, list)}
    except Exception as e:
        print(f"[게임 모드] 저장한 구성 파일을 읽지 못했습니다: {e}", flush=True)
        return {}


def save_presets(modes):
    return _write_json(preset_path(), {"version": VERSION, "modes": modes})


def teams_path():
    return os.path.join(os.path.dirname(state_path()), TEAMS_FILE)


def load_teams():
    """저장한 나만의 팀 목록 — 모든 모드가 같이 쓴다. 없거나 못 읽으면 []."""
    p = teams_path()
    if not os.path.exists(p):
        return []
    try:
        with open(p, "r", encoding="utf-8") as f:
            d = json.load(f)
        if d.get("version") != VERSION:
            return []
        from constants import FORMATION_SLOTS
        return [t for t in d.get("teams") or [] if isinstance(t, dict) and t.get("id") and t.get("name")
                and t.get("formation") in FORMATION_SLOTS and isinstance(t.get("bench"), list)
                and isinstance(t.get("lineup"), list) and len(t["lineup"]) == 11]
    except Exception as e:
        print(f"[게임 모드] 저장한 팀 파일을 읽지 못했습니다: {e}", flush=True)
        return []


def save_teams(teams):
    return _write_json(teams_path(), {"version": VERSION, "teams": teams})


def clear_state():
    """새 게임 — 저장 파일 삭제(진행 상태 + 이름 붙여 저장한 구성 + 나만의 팀: 모두 이전 세계의 선수라서)."""
    global world_no
    world_no += 1
    for p in (state_path(), state_path() + ".tmp", preset_path(), preset_path() + ".tmp",
              teams_path(), teams_path() + ".tmp"):
        try:
            if os.path.exists(p):
                os.remove(p)
        except Exception as e:
            print(f"[게임 모드] 저장 파일 삭제 실패: {e}", flush=True)