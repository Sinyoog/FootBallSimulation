"""
ui/formation_widget.py
좌측: 내 팀 포메이션 캔버스
우측: 상대팀 선택 + 포메이션 캔버스
"""
from PyQt6.QtWidgets import (
    QWidget, QLabel, QVBoxLayout, QHBoxLayout, QDialog,
    QTableWidget, QTableWidgetItem, QPushButton, QComboBox,
    QSizePolicy, QFrame, QScrollArea, QGridLayout, QLineEdit,
    QPlainTextEdit, QSpinBox, QCompleter
)
from PyQt6.QtCore import Qt, QObject, QEvent
from PyQt6.QtGui import (QColor, QPainter, QBrush, QPen, QFont, QFontMetrics,
                          QShortcut, QKeySequence, QGuiApplication)

from database import get_conn
from constants import FORMATION_SLOTS, STAT_KO, ALL_STATS, POSITION_COMPAT
from game_engine import is_hard_mode, is_easy_mode

# 승강/리스케일 후 OVR 캐시 무효화 플래그 (game_engine._invalidate_team_ovr_cache가 세팅)
_ovr_cache_invalidated: bool = False

# [2026-08 신설, 최적화] 지금 살아 있는 _TeamPanel들의 약한 참조 집합 —
# apply_custom_name_live가 예전엔 QApplication.allWidgets()로 앱 안의 모든
# 위젯(수천 개)을 훑어서 _TeamPanel만 골라냈다. 이름을 여러 명 바꾸면 그
# 전수 스캔이 매번 반복된다. 패널은 화면당 2개뿐이므로 생성 시 여기 등록해
# 두고 바로 꺼내 쓴다. 약한 참조라 창이 닫히면 알아서 빠진다.
import weakref as _weakref
import pitch_names as _pn   # [2026-10] 피치 이름 축약 표기(T. 몬테이루) + 폭 맞춤 그리기
from ui.roster_row import install_player_columns, set_player_columns, set_column_color   # [2026-11] 명단 줄 칸 나누기
_LIVE_TEAM_PANELS: "_weakref.WeakSet" = _weakref.WeakSet()


# ─────────────────────────────────────────────
# 상대팀 데이터 조회
# ─────────────────────────────────────────────

def _players_for_team(team_id):
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM ai_players WHERE team_id=? ORDER BY ovr DESC LIMIT 11",
        (team_id,)).fetchall()
    conn.close()
    return _mask_ai_names([dict(r) for r in rows])

def _full_squad_for_team(team_id):
    """[2026-08 신설] 포메이션 화면 아래 "전체 명단" 패널 전용 — 기존
    _players_for_team은 평균 OVR·포메이션 배치용으로 상위 11명만
    (LIMIT 11) 가져오는데, 이건 그 팀의 스쿼드 전체(벤치 포함)가
    필요하다. 다른 곳에서 쓰는 평균 OVR/시작 라인업 계산 로직은 전혀
    건드리지 않기 위해 별도 함수로 분리했다. team_id가 없으면(국제대회
    가상 국가대표팀처럼 실제 스쿼드 자체가 없는 경우) None을 반환해
    호출부가 "명단 없음"으로 처리하게 한다."""
    if not team_id:
        return None
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM ai_players WHERE team_id=? ORDER BY ovr DESC",
        (team_id,)).fetchall()
    conn.close()
    if not rows:
        return None
    return _mask_ai_names([dict(r) for r in rows])

def _fetch_single_ai_player(player_id):
    """[2026-08 신설] 쉬움 난이도 스탯 편집 저장 직후, 이 팝업 자신을
    최신 값(재계산된 15개 스탯 + 새 OVR)으로 즉시 갱신하기 위한 단건
    조회. _players_for_team과 동일하게 표시용 이름 마스킹을 거친다.
    선수가 없으면(이미 이적/은퇴 등으로 사라진 경우) None."""
    conn = get_conn()
    row = conn.execute("SELECT * FROM ai_players WHERE id=?", (player_id,)).fetchone()
    conn.close()
    if not row:
        return None
    return _mask_ai_names([dict(row)])[0]


def _mask_ai_names(rows):
    """[2026-07] 포메이션 화면에 실제 개인 이름 대신 'AI'만 표시한다 — 이미
    국제대회(월드컵) 포메이션에서 상대/동료를 가상 선수로 만들 때 쓰던
    "name":"AI" 표기를 클럽팀 포메이션에도 동일하게 적용한 것. 실제 이름
    생성(data/names.py → player_names 테이블)은 계속 그대로 두고 다른
    화면(스쿼드/이적시장/월드브라우저 등)에는 영향 없음 — 여기 포메이션
    캔버스에 넘기기 직전에만 표시용으로 name을 덮어쓴다.

    [2026-08 재작업, 신민용 리포트: "포메이션 화면에서 AI 1이 두 자리에
    겹쳐 뜬다 + 전체 몇만 명 규모면 식별 코드를 달라"] 예전엔 이 함수가
    한 번에 받은 rows 안에서만 통하는 임시 순번(1,2,3...)을 매겼다 —
    문제가 두 가지였다. (1) 같은 선수라도 호출마다(포메이션 캔버스 vs
    전체 명단 패널처럼 서로 다른 rows 묶음) 번호가 달라져 화면 간
    식별자가 안 맞았다. (2) 두 자릿수 이상 번호("AI 10", "AI 11")가
    필드 원 라벨의 4자 잘림([:4])에 걸려 앞자리만 남으면서 진짜 "AI 1"과
    화면에 똑같이 겹쳐 보였다(직접 목격된 버그). 이제 순번 대신
    constants.ai_player_code()로 ai_players.id(전세계 유일 PK)를 직접
    변환해 "AI"+코드(항상 정확히 6자, 예: "AI0007")를 이름으로 쓴다 —
    조회 범위·화면과 무관하게 같은 선수는 항상 같은 코드이고, 길이가
    고정이라 어디서도 잘려서 다른 코드와 겹칠 일이 없다.

    [2026-08 추가 수정, 신민용 리포트: "좌측(이적 로그)엔 AI (331454)로
    뜨는데 포메이션엔 AI 73QU로 따로 뜬다"] 이 코드 변환 로직을
    constants.ai_player_code()로 옮겨 ai_lifecycle.py의 이적 로그 표시와
    공유한다 — 이제 어느 화면에서든 같은 선수는 항상 같은 코드로 보인다.

    [2026-08 확장, 신민용 요청: "AICD8C 이 식별코드로 뜨는 선수의 이름을
    내가 직접 입력할 수 있게 — 포메이션에도 내가 지은 이름으로 뜨지만
    코드로도 계속 검색은 가능해야 한다"] 사용자가 이름을 지어준 선수는
    (world_browser.py "선수 검색"의 이름 헤더 클릭 → 이름 변경) 코드
    대신 그 이름을 쓴다. rows 전체 id를 한 번에 모아 배치 조회하므로
    (get_ai_player_custom_names) 포메이션에 11~23명이 한 번에 뜨는
    상황에서도 선수마다 따로 쿼리하지 않는다 — 이름이 없는 선수만
    기존처럼 ai_player_code로 폴백.
    """
    from constants import ai_player_code
    from database import get_ai_player_custom_names
    ids = [r.get("id") for r in rows if r.get("id") is not None]
    custom_names = get_ai_player_custom_names(ids)
    for r in rows:
        pid = r.get("id")
        if pid is None:
            r["name"] = "AI"
        else:
            r["name"] = custom_names.get(pid) or ai_player_code(pid)
    return rows

def _avg_ovr(players):
    """[2026-08 수정, 신민용 리포트: "우리팀은 0.1단위인데 상대는 45처럼
    정수로 뜬다"] 예전엔 round()로 정수까지만 남겼는데, 내 팀 쪽
    (_FormationCanvas._calc_avg_ovr)은 이미 소수 1자리까지 보여주도록
    고쳐놔서 좌우 표시 정밀도가 어긋나 있었다. 이 함수의 결과는 상대팀
    목록(리그/컵/챔스/유로파/컨퍼런스/슈퍼컵/클럽월드컵 전부 이 함수
    하나를 공유)의 avg_ovr로 그대로 쓰이므로, 여기서 소수 1자리를
    유지하면 모든 대회의 상대팀 표시가 한 번에 통일된다."""
    if not players: return 0
    return round(sum(p["ovr"] for p in players) / len(players), 1)

def _fetch_league_opponents(my_team_id, league_id):
    conn = get_conn()
    teams = [dict(r) for r in conn.execute(
        "SELECT t.id, t.name, t.formation FROM teams t "
        "WHERE t.league_id=? AND t.id!=?", (league_id, my_team_id)).fetchall()]
    conn.close()
    result = []
    for t in teams:
        players = _players_for_team(t["id"])
        result.append({
            "team_id":   t["id"],
            "name":      t["name"],
            "flag":      "",
            "avg_ovr":   _avg_ovr(players),
            "formation": t.get("formation") or "4-4-2",
            "players":   players,
        })
    return result

def _make_intl_virtual_players(avg_ovr: float) -> list:
    """[폴백 전용] 실제 국적 선수 풀이 얇을 때만 쓰는 가상 선수 11명."""
    import random
    pos_list = ["GK", "CB", "CB", "LB", "RB", "CM", "CM", "CAM", "LW", "RW", "ST"]
    result = []
    for i, pos in enumerate(pos_list):
        ovr_v = max(30, min(99, round(avg_ovr) + random.randint(-5, 5)))
        result.append({"id": -(i+100), "name": f"AI {i+1}", "position": pos,
                        "ovr": ovr_v, "is_me": False, "club": "",
                        **{s: ovr_v for s in ALL_STATS}})
    return result


# [2026-08 신설, 신민용 리포트: "월드컵도 주전/후보가 있어야 하는데 왜
# 11명만 뽑히냐"] 4-4-2 주전 11명(GK1/DF4/MF4/FW2) 기준으로, 대표팀
# 23인(INTL_SQUAD_QUOTA: GK3/DF8/MF8/FW4) 규정을 채우는 데 부족한
# 후보 12명(GK2/DF4/MF4/FW2)의 포지션 목록. get_country_squad_players가
# 받는 positions 리스트 뒤에 그대로 이어붙여서 한 번에 23명을 뽑는다.
# [2026-08 버그수정, 신민용 리포트: "쿠바 국대 후보가 9명뿐이다"] 여기
# "RM"을 넣어뒀는데, 실제로 이 게임의 club 선수 생성 코드(TEAM_POSITIONS/
# _build_squad_positions)는 애초에 좌우 미드필더를 "LW"/"RW"로만 만들고
# "LM"/"RM" 포지션 자체를 절대 생성하지 않는다(실측: ai_players.position
# 값 전체를 세어보면 LM/RM이 0명 — CB 33987, ST/RB/LW/GK/CM/CAM 각
# 22658, RW/LB/CDM 각 11329뿐). 그래서 "RM" 후보 자리는 이 세상 어떤
# 나라로도 100% 항상 채워질 수 없는 슬롯이었다 — 나라가 약해서가
# 아니라 애초에 존재하지 않는 포지션을 요청한 게 원인. 실제 생성되는
# 포지션인 "CM"으로 교체한다.
# [2026-08 확장, 신민용 요청: "26명 엔트리 기준 GK3/DF8~9/MF8~9/FW5~6"]
# 예전 23명(GK3/DF8/MF9/FW3)은 GK·DF·MF는 이미 요청 범위 안이었지만
# FW가 크게 부족했다(3명) — 후보 쪽 FW를 2명→5명으로 늘려서 최종
# 스쿼드가 GK3/DF8/MF9/FW6=26명이 되게 한다.
_INTL_BENCH_POSITIONS = ["GK", "GK", "CB", "CB", "LB", "RB",
                         "CDM", "CM", "CAM", "CM", "ST", "ST", "ST", "ST", "ST"]
# [2026-08 신설, 신민용 요청: "예선 때 뽑은 26명 그대로 본선까지"] 대회
# 전체(주전+후보 26명)를 한 번에 뽑을 때 쓰는 포지션 리스트 — 아래
# get_or_create_intl_squad 계열 함수와 기존 _make_intl_real_players(폴백
# 경로용으로 계속 남겨둠)가 공유한다.
_INTL_STARTER_POSITIONS = ["GK", "CB", "CB", "LB", "RB", "CM", "CM", "CAM", "LW", "RW", "ST"]
_INTL_FULL_SQUAD_POSITIONS = _INTL_STARTER_POSITIONS + _INTL_BENCH_POSITIONS


def _intl_players_from_rows(picked):
    """[2026-08 신설] get_country_squad_players/get_or_create_intl_squad가
    돌려준 raw row들을 포메이션 화면이 쓰는 선수 dict 형태로 통일 변환
    (이름 커스텀 적용 포함) — _make_intl_real_players/_make_intl_persistent_
    players가 공유."""
    from database import get_ai_player_custom_names
    from constants import ai_player_code
    custom_names = get_ai_player_custom_names([r["id"] for r in picked])
    result = []
    for r in picked:
        result.append({"id": r["id"], "name": custom_names.get(r["id"]) or ai_player_code(r["id"]),
                        "position": r["position"],
                        "ovr": r["ovr"], "is_me": False, "club": r["club"],
                        "club_tier": r.get("club_tier"), "club_country": r.get("club_country"),
                        "age": r.get("age"), "appearances": r.get("appearances", 0),
                        **{s: r.get(s, r["ovr"]) for s in ALL_STATS}})
    return result


def _make_intl_persistent_players(tournament_id, country: str, avg_ovr: float):
    """[2026-08 신설, 신민용 요청: "예선전 때 뽑은 애들 그대로 본선까지
    가는거야 — 지금은 경기할 때마다 국대 26명이 매번 새로 뽑힌다, 이러면
    안돼"] database.get_or_create_intl_squad로 이 대회(tournament_id)의
    이 나라(country) 26인을 (있으면) 그대로 재사용, (없으면) 처음 한 번
    뽑아서 고정한다 — _make_intl_real_players(매번 새로 뽑음)를 국제대회
    문맥이 있는 모든 호출부에서 대체한다. tournament_id가 없는 예외적인
    경우(문맥 없이 단독 호출 등)에는 기존 _make_intl_real_players로
    자동 폴백."""
    if not tournament_id:
        return _make_intl_real_players(country, avg_ovr)
    from database import get_or_create_intl_squad
    picked = get_or_create_intl_squad(tournament_id, country, avg_ovr, _INTL_FULL_SQUAD_POSITIONS)
    if len(picked) < 8:
        return None
    return _intl_players_from_rows(picked)


def _make_intl_persistent_team(tournament_id, country: str, avg_ovr: float):
    """[2026-11-13 신설, 신민용 리포트: "국대 포메이션이 화면마다 다르다"] _make_intl_persistent_players와 같은
    26인에, 실제 경기에서 쓰는 대회 포메이션과 선발 11명(intl_engine.preview_intl_lineup — DB에 쓰지 않는
    미리보기)을 같이 돌려준다 — 우측 상대국 포메이션도 4-4-2 고정이 아니라 경기 상세와 같은 모양이 되게.
    반환: (players 또는 None, 포메이션 이름 또는 None, 자리 순서 선수 id 목록 또는 None)."""
    if not tournament_id:
        return _make_intl_real_players(country, avg_ovr), None, None
    from database import get_or_create_intl_squad
    picked = get_or_create_intl_squad(tournament_id, country, avg_ovr, _INTL_FULL_SQUAD_POSITIONS)
    if len(picked) < 8:
        return None, None, None
    form, lineup = None, None
    try:
        from intl_engine import preview_intl_lineup
        form, lineup = preview_intl_lineup(tournament_id, country, picked)
    except Exception:
        form, lineup = None, None
    if lineup is None or form not in FORMATION_SLOTS:
        return _intl_players_from_rows(picked), None, None
    return (_intl_players_from_rows(picked), form,
            [(r["id"] if r is not None else None) for r in lineup])


def _intl_lineup_avg(players, slot_ids):
    """[2026-11-13] 자리 순서 선발(slot_ids)이 있으면 그 11명 평균 — 없으면 None(호출부가 예전 4-4-2 평균)."""
    if not slot_ids:
        return None
    by_id = {pl.get("id"): pl for pl in (players or [])}
    filled = [by_id[i] for i in slot_ids if i is not None and i in by_id]
    return _avg_ovr(filled) if filled else None


def _make_intl_real_players(country: str, avg_ovr: float):
    """[2026-07 재조정, 신민용 지적: "8명 미만 나라는 자국 1부나 남의 나라
    2부에서도 채울 수 있다"] database.get_country_squad_players()의
    3단계 폴백(국적태그→자국리그→해외 하위리그 대륙우선)을 그대로
    쓴다 — 클릭 시 재쿼리하는 구조가 아니라 화면 로드 시 1회만 조회.

    [2026-08 버그수정, 신민용 리포트: "리그 선수는 스탯이 들쭉날쭉한데
    국제대회 선수는 전 스탯이 OVR과 똑같이 뜬다"] get_country_squad_players
    가 이제 개별 스탯 컬럼을 실제로 SELECT해서 주므로(예전엔 ovr 하나뿐이라
    아래서 전 스탯을 ovr로 채워 넣었었다), 그 실제 값을 그대로 쓴다.

    [2026-08 신설, 신민용 리포트: "월드컵도 주전/후보가 있어야 하는데
    11명만 뽑힌다"] 4-4-2 주전 11명 자리에 _INTL_BENCH_POSITIONS(15명)를
    이어붙여 한 번에 26명(GK3/DF8/MF9/FW6)을 뽑는다 — 앞 11개가
    주전, 나머지가 후보로 반환된다(호출부가 순서 그대로 나눠 씀).
    min_count는 여전히 8 그대로(주전 자리 최소 보장 기준) — 후보 자리는
    부족해도 그냥 그만큼만 덜 채워져서 반환되며, 이 경우 라도 주전
    11명은 이미 확보돼 있으므로 화면이 깨지지 않는다.

    [2026-08 신설] tournament_id가 있는 문맥에서는 이제 이 함수 대신
    _make_intl_persistent_players(대회 내내 26인 고정)를 쓴다 — 이
    함수는 그 폴백 경로 및 tournament_id 없는 예외적 단독 호출용으로만
    남는다."""
    from database import get_country_squad_players
    picked = get_country_squad_players(country, positions=_INTL_FULL_SQUAD_POSITIONS,
                                        min_count=8, target_ovr=round(avg_ovr))
    if len(picked) < 8:
        return None
    return _intl_players_from_rows(picked)


def _intl_starters_avg(players):
    """[2026-09 신설, 신민용 확정: "OVR은 선수들 합으로 떠야 한다"] 국가대표
    상대팀 헤더/콤보의 OVR을 intl_entries.ovr(대회 등록값) 대신, 상대
    캔버스(load_opp_team)가 실제로 필드에 올리는 선발 11명 — 같은
    4-4-2 그리디 배정(_greedy_fill_slots) 결과 — 의 평균으로 계산한다.
    배정 함수는 결정적이라 load_opp_team이 다시 돌려도 같은 11명이 나온다.
    선수가 없으면 0(호출부가 등록값으로 폴백)."""
    if not players:
        return 0
    filled = [pl for pl in _greedy_fill_slots(list(players), FORMATION_SLOTS["4-4-2"]) if pl]
    return _avg_ovr(filled)


def _fetch_intl_opponents(tournament_id, my_nat, grp=None):
    """국제대회 상대팀 목록.
    grp 지정 시 내 조(grp) 팀만 반환 (조별리그).
    grp 없으면 대회 전체 참가국 반환 (fallback).
    [2026-07 수정] players는 이제 실제 국적 선수(_make_intl_real_players)를
    우선 쓰고, 실제 선수 풀이 얇은 나라만 가상 선수로 폴백한다.
    """
    conn = get_conn()
    if grp:
        rows = conn.execute(
            "SELECT country, flag, ovr FROM intl_entries "
            "WHERE tournament_id=? AND country!=? AND grp=?",
            (tournament_id, my_nat, grp)).fetchall()
    else:
        rows = conn.execute(
            "SELECT country, flag, ovr FROM intl_entries "
            "WHERE tournament_id=? AND country!=?",
            (tournament_id, my_nat)).fetchall()
    conn.close()
    result = []
    for r in rows:
        avg = r["ovr"] or 50
        # [2026-11-13] 상대국도 실제 경기의 대회 포메이션·선발 11명(_make_intl_persistent_team).
        players, _form, _slot_ids = _make_intl_persistent_team(tournament_id, r["country"], avg)
        if not players:
            players, _form, _slot_ids = _make_intl_virtual_players(avg), None, None
        avg = _intl_lineup_avg(players, _slot_ids) or _intl_starters_avg(players) or avg
        # [2026-08 재수정, 신민용 명확화: "국대는 합을 맞춰본 선수들이
        # 아니니 팀 전체 OVR은 계산치(포메이션/케미 반영)로 가는 게
        # 맞고, 대신 실제 11명은 각자 소속팀에서 잘하는 진짜 선수여야
        # 한다 — 내가 뽑히면 거기에 보너스가 붙는 개념"] 바로 전 수정에서
        # 헤더를 실제 명단 평균으로 바꿨었는데, 그건 이 설계 의도와
        # 반대 방향이었다 — 국가대표 헤더의 "평균 OVR"은 원래도 개인
        # 능력의 단순 평균이 아니라 팀 전체 완성도(케미) 개념이라, 실제
        # 개별 선수가 그보다 강해도(잘하는 선수를 뽑아왔으니) 문제가
        # 아니다. 헤더는 다시 intl_entries.ovr(계산치) 그대로 쓰고, 지난
        # 수정에서 손댄 "명단 자체가 국적과 안 맞고 아무 OVR나 뽑히는"
        # 문제만 target_ovr 매칭(get_country_squad_players)으로 계속
        # 잡는다 — 그건 여전히 유효한 수정이다.
        result.append({
            "team_id":   None,
            "name":      r["country"],
            "flag":      r["flag"] or "",
            "avg_ovr":   round(avg, 1),
            "formation": _form or "4-4-2",
            "players":   players,
            "slot_lineup": _slot_ids,
        })
    return result

def _fetch_intl_ko_opp(tournament_id, my_nat, week):
    conn = get_conn()
    m = conn.execute(
        "SELECT * FROM intl_matches WHERE tournament_id=? AND week=? "
        "AND home_score=-1 AND (home=? OR away=?)",
        (tournament_id, week, my_nat, my_nat)).fetchone()
    if not m:
        conn.close(); return None
    opp = m["away"] if m["home"] == my_nat else m["home"]
    fr = conn.execute(
        "SELECT flag, ovr FROM intl_entries WHERE tournament_id=? AND country=?",
        (tournament_id, opp)).fetchone()
    conn.close()
    avg = fr["ovr"] if fr and fr["ovr"] else 50
    # [2026-08 버그수정, 신민용 리포트: "토너먼트(1대1)일 때 상대 국가
    # 선수단이 전부 AI 1~11 가짜 선수로만 뜬다 — 실제 존재하는 AI가
    # 아니고 스탯도 전부 OVR 그대로(예: OVR90이면 전 스탯 90), 후보도
    # 없다"] 조별리그용 _fetch_intl_opponents는 진작에 "실제 국적
    # 선수 우선, 얇은 나라만 가상 폴백"(_make_intl_real_players(...) or
    # _make_intl_virtual_players(...))으로 고쳐져 있었는데, 토너먼트(1대1)
    # 대진용인 이 함수만 그 수정이 안 들어가 있어서 항상 가상 선수
    # (_make_intl_virtual_players, 정확히 11명만·후보 없음·전 스탯이
    # OVR과 동일)로 직행하고 있었다 — 같은 패턴으로 통일한다.
    players, _form, _slot_ids = _make_intl_persistent_team(tournament_id, opp, avg)
    if not players:
        players, _form, _slot_ids = _make_intl_virtual_players(avg), None, None
    avg = _intl_lineup_avg(players, _slot_ids) or _intl_starters_avg(players) or avg
    return [{"team_id": None, "name": opp,
             "flag": fr["flag"] if fr else "",
             "avg_ovr": round(avg, 1),
             "formation": _form or "4-4-2",
             "players": players,
             "slot_lineup": _slot_ids}]

# [2026-08 신설, 신민용 리포트: "우측 상대팀 포메이션 확인 기능이 월드컵
# 외 국제대회(클럽 월드컵)에서는 안 뜬다"] _resolve_opponents가 intl/cl만
# 처리하고 cwc는 분기 자체가 없어서 else(리그 상대팀) 폴백으로 빠져
# 엉뚱한(내 리그) 상대팀 목록이 뜨고 있었다 — cl_entries/cl_matches와
# 완전히 동일한 패턴으로 cwc_entries/cwc_matches용을 추가한다.
# [2026-08 v3.3 신설, 신민용 리포트: "챔스랑 리그가 겹치면 우측 포메이션이
# 바뀌는 것처럼, 유로파/컨퍼런스/슈퍼컵/국내컵도 똑같이 대회 일정에 맞춰
# 상대팀 선택지가 나와야 한다"] cl/el/ecl/cwc 4개 대회는 entries 테이블
# 스키마가 완전히 동일(team_id, team_name, flag, ovr, grp)해서 조별리그
# 상대 목록도 테이블 접두사만 바꾸는 공용 함수로 처리할 수 있다. 슈퍼컵은
# sc_entries에 grp 컬럼이 아예 없어(4팀·준결승부터 시작이라 조별리그
# 자체가 없음) 이 그룹 목록 함수는 안 쓰고 KO 조회만 쓴다.
_CLUB_COMP_PREFIX = {"champions": "cl", "europa": "el", "conference": "ecl", "super_cup": "sc"}


def _fetch_club_group_opponents(prefix, tournament_id, my_team_id, grp=None):
    """cl/el/ecl/cwc 공용 — 조별(리그페이즈) 상대 목록. grp 지정 시 내 조만."""
    conn = get_conn()
    table = f"{prefix}_entries"
    if grp:
        rows = conn.execute(
            f"SELECT team_id, team_name, flag, ovr FROM {table} "
            f"WHERE tournament_id=? AND team_id!=? AND grp=?",
            (tournament_id, my_team_id, grp)).fetchall()
    else:
        rows = conn.execute(
            f"SELECT team_id, team_name, flag, ovr FROM {table} "
            f"WHERE tournament_id=? AND team_id!=?",
            (tournament_id, my_team_id)).fetchall()
    conn.close()
    result = []
    for r in rows:
        players = _players_for_team(r["team_id"])
        avg = _avg_ovr(players) or round(r["ovr"] or 0)
        result.append({
            "team_id":   r["team_id"],
            "name":      r["team_name"],
            "flag":      r["flag"] or "",
            "avg_ovr":   avg,
            "formation": "4-4-2",
            "players":   players,
        })
    return result


def _fetch_club_ko_opp(prefix, tournament_id, my_team_id, week):
    """cl/el/ecl/cwc/sc 공용 — 이번 주(토너먼트/스위스리그 페이즈 등)
    상대 1팀만. 스키마가 전부 동일(team_id/team_name/flag/ovr)해서
    슈퍼컵(sc)도 그대로 쓸 수 있다."""
    conn = get_conn()
    mtable, etable = f"{prefix}_matches", f"{prefix}_entries"
    m = conn.execute(
        f"SELECT * FROM {mtable} WHERE tournament_id=? AND week=? "
        f"AND home_score=-1 AND (home_team_id=? OR away_team_id=?)",
        (tournament_id, week, my_team_id, my_team_id)).fetchone()
    if not m:
        conn.close(); return None
    opp_id = m["away_team_id"] if m["home_team_id"] == my_team_id else m["home_team_id"]
    e = conn.execute(
        f"SELECT team_name, flag, ovr FROM {etable} WHERE tournament_id=? AND team_id=?",
        (tournament_id, opp_id)).fetchone()
    conn.close()
    if not e: return None
    players = _players_for_team(opp_id)
    avg = _avg_ovr(players) or round(e["ovr"] or 0)
    return [{"team_id": opp_id, "name": e["team_name"],
             "flag": e["flag"] or "", "avg_ovr": avg,
             "formation": "4-4-2", "players": players}]


def _fetch_cup_ko_opp(tournament_id, my_team_id, week):
    """[2026-08 v3.3 신설] 국내컵 — 조별리그 자체가 없는 순수 토너먼트라
    항상 이번 주 상대 1팀만. cup_entries엔 flag 컬럼이 없다(국내컵이라
    전부 같은 나라라 애초에 불필요)."""
    conn = get_conn()
    m = conn.execute(
        "SELECT * FROM cup_matches WHERE tournament_id=? AND week=? "
        "AND home_score=-1 AND (home_team_id=? OR away_team_id=?)",
        (tournament_id, week, my_team_id, my_team_id)).fetchone()
    if not m:
        conn.close(); return None
    opp_id = m["away_team_id"] if m["home_team_id"] == my_team_id else m["home_team_id"]
    e = conn.execute(
        "SELECT team_name, ovr FROM cup_entries WHERE tournament_id=? AND team_id=?",
        (tournament_id, opp_id)).fetchone()
    conn.close()
    if not e: return None
    players = _players_for_team(opp_id)
    avg = _avg_ovr(players) or round(e["ovr"] or 0)
    return [{"team_id": opp_id, "name": e["team_name"],
             "flag": "", "avg_ovr": avg,
             "formation": "4-4-2", "players": players}]


def _fetch_lower_cup_ko_opp(tournament_id, my_team_id, week):
    """3부/4부 국내컵 — _fetch_cup_ko_opp과 완전히 같은 패턴(조별리그
    없는 순수 토너먼트, 항상 이번 주 상대 1팀만), 대상 테이블만
    lower_cup_matches/lower_cup_entries로 교체."""
    conn = get_conn()
    m = conn.execute(
        "SELECT * FROM lower_cup_matches WHERE tournament_id=? AND week=? "
        "AND home_score=-1 AND (home_team_id=? OR away_team_id=?)",
        (tournament_id, week, my_team_id, my_team_id)).fetchone()
    if not m:
        conn.close(); return None
    opp_id = m["away_team_id"] if m["home_team_id"] == my_team_id else m["home_team_id"]
    e = conn.execute(
        "SELECT team_name, ovr FROM lower_cup_entries WHERE tournament_id=? AND team_id=?",
        (tournament_id, opp_id)).fetchone()
    conn.close()
    if not e: return None
    players = _players_for_team(opp_id)
    avg = _avg_ovr(players) or round(e["ovr"] or 0)
    return [{"team_id": opp_id, "name": e["team_name"],
             "flag": "", "avg_ovr": avg,
             "formation": "4-4-2", "players": players}]


def _fetch_cwc_opponents(tournament_id, my_team_id, grp=None):
    """클럽 월드컵 상대팀 목록. grp 지정 시 내 조 팀만 반환(조별리그)."""
    conn = get_conn()
    if grp:
        rows = conn.execute(
            "SELECT team_id, team_name, flag, ovr FROM cwc_entries "
            "WHERE tournament_id=? AND team_id!=? AND grp=?",
            (tournament_id, my_team_id, grp)).fetchall()
    else:
        rows = conn.execute(
            "SELECT team_id, team_name, flag, ovr FROM cwc_entries "
            "WHERE tournament_id=? AND team_id!=?",
            (tournament_id, my_team_id)).fetchall()
    conn.close()
    result = []
    for r in rows:
        players = _players_for_team(r["team_id"])
        avg = _avg_ovr(players) or round(r["ovr"] or 0)
        result.append({
            "team_id":   r["team_id"],
            "name":      r["team_name"],
            "flag":      r["flag"] or "",
            "avg_ovr":   avg,
            "formation": "4-4-2",
            "players":   players,
        })
    return result

def _fetch_cwc_ko_opp(tournament_id, my_team_id, week):
    conn = get_conn()
    m = conn.execute(
        "SELECT * FROM cwc_matches WHERE tournament_id=? AND week=? "
        "AND home_score=-1 AND (home_team_id=? OR away_team_id=?)",
        (tournament_id, week, my_team_id, my_team_id)).fetchone()
    if not m:
        conn.close(); return None
    opp_id = m["away_team_id"] if m["home_team_id"] == my_team_id else m["home_team_id"]
    e = conn.execute(
        "SELECT team_name, flag, ovr FROM cwc_entries WHERE tournament_id=? AND team_id=?",
        (tournament_id, opp_id)).fetchone()
    conn.close()
    if not e: return None
    players = _players_for_team(opp_id)
    avg = _avg_ovr(players) or round(e["ovr"] or 0)
    return [{"team_id": opp_id, "name": e["team_name"],
             "flag": e["flag"] or "", "avg_ovr": avg,
             "formation": "4-4-2", "players": players}]


# ─────────────────────────────────────────────
# 포메이션 캔버스 (내 팀 / 상대팀 공용)
# ─────────────────────────────────────────────

def _is_player_foreign(pl: dict, team_country: str) -> bool:
    """[2026-09 신설, 신민용 요청: "메인 화면 포메이션에서도 외국인 용병은
    겉부분을 #FF7F00으로 강조해달라 — 내가 클릭한 것이 파란색으로 빛나는
    게 우선"] pl(선수 dict — AI는 ai_players SELECT * 결과, 나는
    load_my_team이 만든 me dict)의 국적이 team_country(그 팀이 속한
    나라, load_my_team이 teams/leagues/countries에서 미리 구해 캔버스에
    보관해둔 값)와 다르면 True. team_country가 비어있으면(국제전 등
    "외국인" 개념이 없는 경우) 항상 False. 파란 선택 하이라이트는 이
    함수가 그리는 기본 테두리 위에 별도 링/스타일로 덧그려지므로(캔버스는
    _selected_id용 헤일로 오버레이, 명단 패널은 선택 시 border를 다시
    덮어씀), 우선순위는 저절로 지켜진다 — 이 함수는 순서를 신경 쓸
    필요 없이 "그냥 지금 이 선수가 외국인인가"만 답하면 된다."""
    if not team_country or not pl:
        return False
    # [2026-10 버그수정, 신민용 리포트: "군대 보면 선수들이 다 외국인으로 표시된다 — 군대는
    # 포메이션이든 팀 검색이든 다 자국 선수"] 군팀 리그의 나라는 가상 국가 "군대"라 선수 국적
    # (대한민국)과 늘 달랐다. 감독 국적 판정(military_service.manager_nationality_for)과 같은
    # 규칙으로 "군대"를 대한민국으로 바꿔서 비교한다 — 이 함수 하나가 메인 포메이션 캔버스·
    # 명단 패널·상대팀 표시 전부의 판정 지점이다.
    try:
        from military_service import manager_nationality_for as _home_of
        team_country = _home_of(team_country)
    except Exception:
        pass
    if pl.get("is_me"):
        nats = {(pl.get(k) or "") for k in
                ("nationality", "nationality2", "nationality3", "nationality4")}
        nats.discard("")
        return bool(nats) and team_country not in nats
    nat = pl.get("nationality") or ""
    return bool(nat) and nat != team_country


class _FormationCanvas(QWidget):
    def __init__(self, is_opponent=False):
        super().__init__()
        self._is_opp  = is_opponent
        self.formation = "4-4-2"
        self.players   = []
        self._player_at: dict = {}
        self._positions_xy: list = []
        self._hovered_slot = -1
        # [2026-08 신설] 명단 패널 추가로 캔버스 자체는 절반 크기로
        # 줄어들 수 있으므로, 최소 높이도 그에 맞춰 낮춘다(기존 300 →
        # 160). 원/글자 크기는 paintEvent에서 실제 폭·높이에 맞춰
        # 동적으로 계산한다(_calc_positions가 self._circle_d에 저장).
        self.setMinimumHeight(160)
        self.setMinimumWidth(260)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setStyleSheet("background-color:#1a3a1a;border-radius:6px;")
        self.setMouseTracking(True)
        self._circle_d = 48          # paintEvent가 실제 크기에 맞춰 갱신
        self._roster: list = []      # [2026-08 신설] 전체 스쿼드(명단 패널용)
        self._starter_ids: set = set()  # 그 중 지금 포메이션에 들어간 선수 id
        # [2026-08 신설, 신민용 요청: "포메이션에서 선수 클릭했을 때 지금
        # 누구를 보고 있는지 표시하기 위해 그 선수 가장자리만 파란색으로
        # 빛나게"] 팝업이 열려 있는 동안만 채워지는 선택 표시용 — 실제
        # 스탯 팝업 상태와 별개로 캔버스는 이 id 하나만 보고 그린다.
        self._selected_id = None
        # [2026-08 신설] 국제전일 때만 채워지는 "팀 전체 계산치(케미 반영)"
        # OVR — 헤더 표시용. club 매치 땐 None(그때는 실제 로스터 평균 사용).
        self._intl_formula_ovr = None
        # [2026-09 신설, 신민용 요청: "메인 화면 포메이션도 외국인 용병은
        # 겉부분을 #FF7F00으로 강조해달라"] load_my_team의 클럽팀 분기가
        # 채운다 — 국제전(intl_nat)은 대표팀 전원이 같은 국적이라 "외국인"
        # 개념 자체가 없으므로 빈 문자열로 둔다(paintEvent가 team_country가
        # 없으면 조용히 강조를 건너뛴다).
        self._team_country = ""

    def _calc_avg_ovr(self, ndigits=0):
        """현재 로드된 선수들의 평균 OVR.
        [2026-07 재수정, 신민용 지적] "나"를 다시 평균에 포함시킨다.
        이전엔 나를 제외했는데(약한 내가 무조건 라인업에 꽂히던 옛 버그
        때문에 그렇게 했었음), 이제 load_my_team()이 "내가 그 자리 기존
        선수보다 나을 때만" 나를 넣도록 바뀌었으므로 — 내가 리스트에
        있다는 것 자체가 이미 "그 자리 최선의 선택"이라는 뜻이라 평균에
        넣어도 더 이상 실제 팀 수준을 왜곡하지 않는다(오히려 빼면 내
        업그레이드 효과가 화면에 전혀 반영되지 않는 문제가 생김).
        ndigits: 반환 소수 자릿수. 계산 자체는 항상 2자리까지 유지하고,
        표시용으로 호출하는 쪽에서 반올림 자릿수를 지정한다(기본 0=정수 표시)."""
        if not self.players: return 0
        ovrs = []
        for p in self.players:
            v = p.get("ovr", 0)
            try:
                v = float(v)
            except (TypeError, ValueError):
                v = 0
            if 1 <= v <= 100:   # 비정상값 제외
                # [2026-11 신민용 요청: "내 팀 평균 OVR도 깎인 OVR로"] 그 자리 유효 OVR(경기 팀 전력과 같은 값).
                # 자리가 없는(배치 전) 선수만 원래 OVR.
                _e = _effective_ovr(p)
                ovrs.append(_e if _e is not None else v)
        if not ovrs: return 0
        precise = round(sum(ovrs) / len(ovrs), 2)   # 내부 계산은 항상 소수 2자리
        return round(precise, ndigits) if ndigits else round(precise)

    def load_my_team(self, team_id, intl_nat: str = "", tournament_id=None):
        """리그팀 또는 국가대표팀 로드.
        intl_nat이 있으면 그 국가 intl_entries 기준으로 포메이션을 그린다.
        [최적화] (team_id, intl_nat, tournament_id) 키로 캐시 — refresh()마다
        동일 팀 재쿼리 방지. 캐시는 FormationWidget 레벨(_my_team_cache)에서 관리.

        [2026-08 신설, 신민용 요청: "상대팀(AI 국가)은 대회 내내 26인이
        고정되는데, 내 대표팀 나머지 25명은 여전히 화면 열 때마다 새로
        뽑힌다 — 이것도 고정해야 한다"] tournament_id가 있으면(국제대회
        문맥) database.get_or_create_intl_squad로 이 대회에서 이미 고정된
        (또는 처음이면 새로 고정하는) 26인 풀에서 내 슬롯을 뺀 나머지를
        채운다 — 상대팀이 쓰는 것과 완전히 동일한 영구 명단 소스라, 나를
        뺀 25명은 이 대회가 끝날 때까지 항상 같다. tournament_id가 없는
        예외적인 경우(문맥 없이 단독 호출 등)에는 기존처럼 매번 새로
        뽑는 get_country_squad_players로 폴백한다.
        """
        from game_engine import get_player
        p = get_player()

        # 캐시 키: 내 선수 OVR/포지션/부상 상태도 반영 (레벨업·부상/회복 시 캐시 무효화)
        # [2026-08 버그수정, 신민용 리포트: "부상 한번 걸리고 나면 부상이
        # 없어도 포메이션이 빨갛게 뜰 때가 있다"] 예전엔 (ovr, position)만
        # 서명에 들어가 있었다 — 부상이 생기거나 나아도 보통 OVR·포지션은
        # 그대로라서, 부상 상태(빨간색)로 한 번 캐싱된 화면이 회복 이후에도
        # 캐시 키가 안 바뀌어 그대로 재사용됐다(회복해도 계속 빨간 화면).
        # injured를 서명에 포함시켜 부상/회복 전환마다 캐시가 갈리게 한다.
        _p_sig = (p.get("ovr", 0), p.get("position", ""), bool(p.get("injured"))) if p else (0, "", False)
        _cache_key = (team_id, intl_nat, tournament_id, _p_sig)
        # 부모(FormationWidget)의 캐시에 접근
        _widget = self.parent()
        while _widget and not hasattr(_widget, "_my_team_cache"):
            _widget = _widget.parent() if hasattr(_widget, "parent") else None
        _cache = getattr(_widget, "_my_team_cache", None)

        # [최적화] 승강/리스케일 후 OVR이 바뀌면 캐시 전체 무효화
        import ui.formation_widget as _self_mod
        if _self_mod._ovr_cache_invalidated:
            if _cache is not None:
                _cache.clear()
            _self_mod._ovr_cache_invalidated = False

        if _cache is not None and _cache_key in _cache:
            (self.formation, self.players, self._roster, self._starter_ids,
             self._intl_formula_ovr, self._team_country) = _cache[_cache_key]
            self._player_at = {}; self._positions_xy = []
            self.update()
            return

        if intl_nat:
            # ── 국제전: 내 국가대표팀 선수 구성 ──
            # [2026-09 신설] 대표팀은 전원 같은 국적이라 "외국인" 개념이
            # 없다 — 이 캔버스가 이전에 클럽팀을 그리다 재사용된 경우를
            # 대비해 명시적으로 비워둔다(안 비우면 옛 클럽 국가가 남아있는
            # 채로 재사용될 수 있음, 아래서 실제로 쓰이진 않지만 방어적으로).
            self._team_country = ""
            # [2026-08 수정] 예전엔 "nationality1 기준으로 ai_players를
            # 국가별로 뽑을 수 없다"는 이유로 무조건 가상 11명을 만들었는데,
            # 지금은 get_country_squad_players로 실제 그 국적(또는 폴백)
            # 선수를 뽑는다 — 아래 실제 채움 로직 참고. 나(my_player)는
            # 항상 실제 스탯 사용.
            self.formation = "4-4-2"
            import random

            conn = get_conn()
            # [2026-09 버그수정] 예전엔 tournament_id 없이 "WHERE country=?
            # LIMIT 1"이라, intl_entries가 대회마다 계속 쌓이는 구조에서
            # 정렬 없이 아무 행(보통 게임 초반의 옛 대회)이나 집혔다 — 몇
            # 년 전 전력값이 명단 선발 기준(target_ovr)으로 쓰이고 있었다.
            # 이번 대회 행을 쓰고, 문맥이 없으면 가장 최근 대회 행을 쓴다.
            if tournament_id:
                entry = conn.execute(
                    "SELECT ovr FROM intl_entries WHERE tournament_id=? AND country=?",
                    (tournament_id, intl_nat)).fetchone()
            else:
                entry = None
            if not entry:
                entry = conn.execute(
                    "SELECT ovr FROM intl_entries WHERE country=? "
                    "ORDER BY tournament_id DESC LIMIT 1",
                    (intl_nat,)).fetchone()
            conn.close()
            avg_ovr = round(entry["ovr"]) if entry and entry["ovr"] else (p.get("ovr", 50) if p else 50)
            # [2026-08 신설, 신민용 요청: "국대 팀 전체 OVR은 합을 맞춰본
            # 적 없는 임시 소집이니 계산치(케미 반영)로, 내가 뽑히면 거기에
            # 보너스"] 헤더에 뜨는 "평균 OVR"은 아래에서 채우는 실제 선수
            # 명단의 단순 평균이 아니라 이 계산치를 그대로 써야 하므로,
            # FormationWidget._apply_context가 헤더 텍스트를 만들 때 쓸 수
            # 있도록 캔버스에 보관해둔다(club 매치 땐 None — 그때는 기존대로
            # _calc_avg_ovr()의 실제 로스터 평균을 쓴다).
            self._intl_formula_ovr = avg_ovr

            # [2026-08 버그수정, 신민용 리포트: "ST → AI [GK]"처럼 포메이션
            # 슬롯과 실제 선수 표시가 어긋난다] 예전엔 "GK 항상 포함 + 나머지
            # 고정 순서(others)" 리스트를 그냥 만들어서 paintEvent가 화면
            # 순서대로 대충 짝짓게 맡겼다 — 그 리스트가 실제 4-4-2 슬롯
            # 순서/구성과 일치한다는 보장이 없었다(게다가 paintEvent가 쓰는
            # 화면 표시 순서와도 다시 어긋남). 이제 실제 FORMATION_SLOTS의
            # "4-4-2"를 그대로 순회하며, 내 슬롯(_best_slot_for_player로
            # 결정)만 비우고 나머지 슬롯 각각에 그 슬롯의 실제 포지션을
            # 가진 AI를 만든다 — 슬롯 인덱스(_slot_idx)를 그대로 태그해서
            # paintEvent가 순서에 의존하지 않고 원본 슬롯으로 직접 매칭한다.
            # [2026-11-13 버그수정, 신민용 리포트: "메인 화면 좌측 국대 포메이션은 4-4-2인데, 경기 상세·세계 축구
            # 기록실은 4-3-3(감독 설명의 대회 포메이션)으로 뜬다"] 여기만 포메이션을 "4-4-2"로 고정하고 선발도
            # 따로 뽑았다. 대회 문맥이 있으면 26인을 먼저 받아, 실제 경기와 같은 대회 포메이션·같은 선발 11명
            # (intl_engine.preview_intl_lineup — DB에 쓰지 않는 미리보기)을 쓴다. 미리보기가 안 되는 경우
            # (문맥 없음·풀 8명 미만 등)만 예전처럼 4-4-2.
            from database import get_country_squad_players, get_or_create_intl_squad, get_ai_player_custom_names
            from constants import ai_player_code
            _pre_picked = None
            _nt_lineup = None
            if intl_nat and tournament_id:
                _pre_picked = get_or_create_intl_squad(
                    tournament_id, intl_nat, avg_ovr, _INTL_FULL_SQUAD_POSITIONS)
                try:
                    from intl_engine import preview_intl_lineup
                    _nt_form, _nt_lineup = preview_intl_lineup(tournament_id, intl_nat, _pre_picked)
                except Exception:
                    _nt_form, _nt_lineup = None, None
                if _nt_lineup is not None and _nt_form in FORMATION_SLOTS:
                    self.formation = _nt_form
                else:
                    _nt_lineup = None
            slots_only = FORMATION_SLOTS.get(self.formation, FORMATION_SLOTS["4-4-2"])
            my_pos = p.get("position", "CM") if p else "CM"
            my_slot_idx, my_field_pos, _mismatch = _best_slot_for_player(my_pos, slots_only)

            players = []
            if p:
                me = {"id": -1, "name": p.get("name", "나"),
                      "position": my_pos, "_slot_idx": my_slot_idx,
                      "field_pos": my_field_pos,
                      "ovr": p.get("ovr", 40), "is_me": True,
                      "injured": bool(p.get("injured")),
                      "age": p.get("age", 0), "nationality": p.get("nationality", ""),
                      # [2026-11] 유효 OVR(_effective_ovr)이 경기와 같은 입력을 쓰도록(team_plan.my_lineup_candidate)
                      "foot": p.get("foot") or "", "sub_role": p.get("sub_role") or "",
                      **{s: p.get(s, 0) for s in ALL_STATS}}
                players.append(me)

            # [2026-08 버그수정, 신민용 리포트: "국대 가면 가상의 선수를
            # 새로 창조하는데, 현실은 다른 팀에 나가있는 우리나라 선수들
            # 중 잘하는 사람들이 뽑혀야 한다 — 전체 OVR(팀 케미 반영,
            # 오래 손발 안 맞춰본 임시 소집이라는 의미)은 계산치를 그대로
            # 쓰고, 대신 실제로 보여주는 11명은 진짜 그 나라 선수여야
            # 한다"] 예전엔 이 자리에 "ai_players를 국가별로 뽑을 방법이
            # 없다"는 이유로 순수 가상 생성만 있었는데, 지난 국제대회
            # 상대팀 수정 때 만든 get_country_squad_players(국적 태그 →
            # 자국 리그 → 해외 하위리그 순 폴백, target_ovr로 팀 평균과
            # 동떨어지지 않게 매칭)가 지금은 있다 — 상대팀에만 쓰고 내
            # 팀에는 안 옮겨놨던 게 이 버그였다. 이제 내 슬롯을 뺀 나머지
            # 포지션들을 그 함수로 채우고, 부족할 때만(8명 미만) 예전
            # 가상 생성으로 폴백한다.
            # [2026-08 신설, 신민용 리포트: "월드컵도 주전/후보가 있어야
            # 하는데 11명만 뽑힌다"] remaining_slots(주전 자리) 뒤에
            # _INTL_BENCH_POSITIONS(후보 12명 자리)를 이어붙여 한 번에
            # 조회한다 — 앞부분은 주전(포메이션에 배치), 뒷부분은 후보
            # (명단 패널에만 표시, 필드엔 안 나감)로 나눠서 쓴다.
            remaining_slots = [(i, sp) for i, sp in enumerate(slots_only)
                                if not (p and i == my_slot_idx)]
            if _pre_picked is not None:
                # [2026-11-13] 위에서 대회 포메이션을 정하느라 이미 받아 둔 같은 26인 풀.
                picked = _pre_picked
            elif intl_nat and tournament_id:
                # [2026-08 신설] 대회 내내 고정되는 26인 풀(상대팀과 동일
                # 소스) — 나(me)는 이 풀에 아예 없으므로(ai_players가
                # 아니라 별도 존재) 그대로 써도 "나를 뺀 25명 고정"이
                # 자연히 성립한다. 아래 매칭 로직은 이 26명 중 내 슬롯
                # 포지션을 요구하지 않으므로(remaining_slots가 이미 내
                # 자리를 뺐음) 그 자리에 맞는 선수는 그냥 후보로 남는다.
                picked = get_or_create_intl_squad(
                    tournament_id, intl_nat, avg_ovr, _INTL_FULL_SQUAD_POSITIONS)
            else:
                picked = get_country_squad_players(
                    intl_nat, positions=[sp for _, sp in remaining_slots] + _INTL_BENCH_POSITIONS,
                    min_count=8, target_ovr=avg_ovr) if intl_nat else []
            bench_players = []
            if len(picked) >= 8:
                # [2026-08 버그수정, 신민용 리포트: "국대 후보가 10명인데
                # 12명이어야 한다 — 상대팀(프랑스)은 12명 다 맞는데 내
                # 나라(조지아)만 부족하다"] get_country_squad_players는
                # 못 채운 자리를 조용히 건너뛰고 반환한다([None 제거]) —
                # 그래서 반환된 리스트는 "요청한 순서 그대로"가 아니라
                # "채워진 것만 압축"된 상태다. 예전엔 이걸 모르고
                # picked[:주전수]/picked[주전수:]로 단순히 앞/뒤를 잘랐는데,
                # 조지아처럼 약한 나라라 중간에 한두 자리가 못 채워지면
                # (자국 풀이 얇아 특정 포지션 후보가 소진됨) 뒤쪽 항목들이
                # 전부 한 칸씩 당겨져서 원래 "후보"였을 선수가 "주전"
                # 칸으로 잘못 들어가고, 그만큼 후보 목록에서 통째로 사라졌다
                # — 프랑스처럼 풀이 넉넉한 나라는 애초에 다 채워지니 이
                # 어긋남이 안 보였을 뿐, 실제로는 어느 나라든 하나라도
                # 못 채우면 발생하는 구조적 버그였다. 이제 순서에 의존하지
                # 않고, "포지션이 일치하는 선수를 하나씩 꺼내 쓰는" 방식으로
                # 주전/후보를 나눈다 — 못 채운 자리가 있어도 나머지가
                # 밀리지 않는다.
                pool = list(picked)
                # [2026-08 신설, 신민용 요청: "여기도 내가 지은 이름으로
                # 뜨게"] 배치 조회로 N+1 방지(_mask_ai_names와 동일 원칙).
                custom_names = get_ai_player_custom_names([r["id"] for r in pool])
                # [2026-08 버그수정, 신민용 리포트+스크린샷: "국대가 주전 9명
                # 후보 17명으로 뜬다 — 주전은 11명이어야 하고 후보도 정해진
                # 숫자가 있는데, 상대팀은 멀쩡하다"]
                # 원인: 여기서 r["position"] == sp 로 "포지션 문자열이 정확히
                # 같은지"만 봤다. 그런데 26인 풀은 _INTL_FULL_SQUAD_POSITIONS
                # (…, "LW", "RW", …) 기준으로 뽑히는 반면, 화면에 그려지는
                # 슬롯(slots_only)은 그 팀의 포메이션에서 나오므로 4-4-2면
                # "LM"/"RM"을 요구한다. LW는 LM과 같은 자리인데도 문자열이
                # 다르다는 이유로 매치에 실패해 그 두 자리가 빈 채로 남고
                # (스크린샷의 이름 없는 LM/RM 동그라미), 정작 그 LW/RW
                # 선수들은 통째로 후보로 밀려났다 — 주전 9 / 후보 17의 정체가
                # 이것이다. 상대팀이 멀쩡했던 건 그쪽은 이 경로를 타지 않고
                # intl_engine._pick_intl_starters로 별도 선발하기 때문.
                #
                # 고침: 이 앱의 다른 모든 포메이션 배치와 동일하게
                # formation_logic._greedy_fill_slots에 맡긴다. 이 함수는
                # POSITION_COMPAT(호환 포지션표)로 LW↔LM 같은 관계를 이미
                # 알고 있고, ①정확/호환 매치 → ②카테고리(GK/DEF/MID/ATK)
                # 매치 → ③남는 자리 순으로 3단계 배정하므로 후보가 충분한
                # 한 슬롯이 비지 않는다. 덤으로 OVR 내림차순으로 배정하기
                # 때문에, 예전처럼 "DB가 돌려준 임의 순서에서 먼저 걸린
                # 선수"가 아니라 실제로 잘하는 선수가 주전이 된다.
                # [주의] 여기서 `from formation_logic import _greedy_fill_slots`를
                # 하면 안 된다. 함수 안에서 이름을 대입하는 순간 그 이름이
                # 이 함수 전체의 지역 변수가 되어버려서, 이 분기(국가대표)를
                # 타지 않는 평소 경로에서는 아래쪽 slot_filled = _greedy_fill_slots(...)
                # 가 UnboundLocalError로 죽는다. 이 파일 맨 아래에 이미
                # 모듈 수준 import가 있으므로 그대로 쓰면 된다.
                if _nt_lineup is not None:
                    # [2026-11-13] 실제 경기 라인업(대회 포메이션 자리 순서) 그대로 — 내 자리에 서 있던
                    # AI 한 명만 빠져 후보로 간다(경기에서도 그 자리를 내가 대신 맡는다).
                    _k_of = {r["id"]: k for k, r in enumerate(pool)}
                    _placed = [({"_i": _k_of[_nt_lineup[i]["id"]]}
                                if (_nt_lineup[i] is not None and _nt_lineup[i]["id"] in _k_of) else None)
                               for i, _sp in remaining_slots]
                else:
                    _cand = [{"_i": k, "position": r["position"], "ovr": r["ovr"] or 0}
                             for k, r in enumerate(pool)]
                    _placed = _greedy_fill_slots(_cand, [sp for _, sp in remaining_slots])
                starter_picked = [pool[c["_i"]] if c is not None else None for c in _placed]
                _used_idx = {c["_i"] for c in _placed if c is not None}
                # 주전 배정에 안 쓰인 나머지 전부가 후보(원래 풀 순서 유지)
                bench_picked = [r for k, r in enumerate(pool) if k not in _used_idx]

                # [2026-08 신설, 신민용 확정: "내가 뽑히면 나를 포함해서
                # 인원을 뽑는 거고, 내가 없으면 날 제외하고 인원을 뽑아야지"]
                # 대표팀 엔트리는 _INTL_FULL_SQUAD_POSITIONS 길이(26명)로
                # 고정이다. 그런데 내 선수는 ai_players가 아니라 별도
                # 존재라 26인 풀에 애초에 들어있지 않다 — 그래서 내가
                # 발탁되면 "풀 26 + 나 = 27명"이 되어 엔트리가 한 명
                # 늘어나 있었다(내가 없을 때는 26명 그대로라 정상).
                # 내가 주전 한 자리를 차지한 만큼 후보 끝자리 한 명이
                # 밀려나야 앞뒤가 맞으므로, 총원이 26이 되도록 후보에서
                # OVR이 가장 낮은 선수부터 덜어낸다(주전은 건드리지 않는다 —
                # 실제로 뛰는 11명이 바뀌면 안 되므로).
                # 이건 화면에 보이는 엔트리만의 조정이다. DB의 intl_squad
                # (대회 내내 고정되는 26인, 상대팀 시뮬과 공유)는 그대로
                # 두어야 예선→본선 명단 승계가 깨지지 않는다.
                _squad_size = len(_INTL_FULL_SQUAD_POSITIONS)
                _me_count = sum(1 for pl in players if pl.get("is_me"))
                _starter_from_pool = sum(1 for c in _placed if c is not None)
                _bench_target = _squad_size - _me_count - _starter_from_pool
                if _me_count and 0 <= _bench_target < len(bench_picked):
                    _drop = sorted(range(len(bench_picked)),
                                   key=lambda k: (bench_picked[k]["ovr"] or 0,
                                                  -(bench_picked[k].get("age") or 0)))
                    _drop = set(_drop[:len(bench_picked) - _bench_target])
                    bench_picked = [r for k, r in enumerate(bench_picked) if k not in _drop]
                for (i, sp), r in zip(remaining_slots, starter_picked):
                    if r is None:
                        continue
                    players.append({"id": r["id"], "name": custom_names.get(r["id"]) or ai_player_code(r["id"]),
                                     "position": sp, "_slot_idx": i, "field_pos": sp,
                                     # [2026-11] 원래 주포·주발·세부역할 — 유효 OVR·팝업 '포지션(주포)'용
                                     # (position은 예전부터 자리 이름이라 그대로 둔다)
                                     "main_pos": r.get("position") or sp,
                                     "foot": r.get("foot") or "", "sub_role": r.get("sub_role") or "",
                                     "ovr": r["ovr"], "is_me": False,
                                     "club": r["club"], "club_tier": r.get("club_tier"),
                                     "club_country": r.get("club_country"),
                                     "age": r.get("age"),
                                     **{s: r.get(s, r["ovr"]) for s in ALL_STATS}})
                for r in bench_picked:
                    bench_players.append({"id": r["id"], "name": custom_names.get(r["id"]) or ai_player_code(r["id"]),
                                     "position": r["position"], "ovr": r["ovr"], "is_me": False,
                                     "club": r["club"], "club_tier": r.get("club_tier"),
                                     "club_country": r.get("club_country"),
                                     "age": r.get("age"),
                                     **{s: r.get(s, r["ovr"]) for s in ALL_STATS}})
            else:
                for i, sp in remaining_slots:
                    ovr_v = max(30, min(99, avg_ovr + random.randint(-4, 4)))
                    base = {s: ovr_v for s in ALL_STATS}
                    players.append({"id": -(i+2), "name": f"AI {i+1}", "position": sp,
                                     "_slot_idx": i, "field_pos": sp,
                                     "ovr": ovr_v, "is_me": False, **base})
            self.players = players
            # [2026-08 신설] 명단 패널용 — 주전(players) + 후보(bench_players).
            # bench_players는 실제 선수 풀이 8명 미만이라 가상 폴백을 탄
            # 경우엔 비어있다(가상 필러는 벤치 데이터 자체가 없다는 뜻).
            self._roster = players + bench_players
            self._starter_ids = {pl.get("id") for pl in players}
        else:
            # ── 리그팀 ──
            conn = get_conn()
            # [2026-09 확장, 신민용 요청: "메인 화면 포메이션도 외국인
            # 용병은 겉부분을 #FF7F00으로 강조해달라"] formation과 같이
            # 이 팀이 속한 나라 이름도 한 번에 구해둔다 — paintEvent/
            # 명단 패널이 선수 국적과 비교할 기준.
            row = conn.execute(
                """SELECT t.formation AS formation, cn.name AS country
                   FROM teams t JOIN leagues l ON t.league_id = l.id
                   JOIN countries cn ON l.country_id = cn.id
                   WHERE t.id=?""", (team_id,)).fetchone()
            self.formation = row["formation"] if row else "4-4-2"
            self._team_country = row["country"] if row else ""
            self._intl_formula_ovr = None
            my_tid = p.get("current_team_id", 0) if p else 0
            if my_tid == team_id and p:
                # [2026-07 수정] "나를 빼고 베스트11을 먼저 짠 뒤, 내 자리에 있던
                # 선수와 비교해서 내가 더 나을 때만 들어간다"는 원칙으로 재설계.
                # 기존엔 내 실력과 무관하게 무조건 [나]+AI10명으로 라인업을 짰음.
                slots_only = FORMATION_SLOTS.get(self.formation, FORMATION_SLOTS["4-4-2"])
                all_ai = _mask_ai_names([dict(r) for r in conn.execute(
                    "SELECT * FROM ai_players WHERE team_id=? ORDER BY ovr DESC",
                    (team_id,)).fetchall()])

                # 1) 나를 제외한 베스트11: 포지션 호환 우선순위로 그리디 배정
                #    (OVR 높은 순으로 훑으며 자신에게 가장 잘 맞는 빈 슬롯을 차지)
                # [2026-08 버그수정] AI 11명 슬롯 배정은 _greedy_fill_slots가
                # 담당한다 — 포지션이 몰린 스쿼드(예: GK 2명)에서도 진짜
                # 맞는 선수가 먼저 자기 자리를 차지하고, 잉여만 마지막에
                # 남는 자리로 밀리게 한다(자세한 설명은 그 함수 주석 참고).
                # [⑦-c 2026-10, 신민용 확정 A안] 통일 스위치가 켜지면 나도 다른 선수와 똑같이
                # 후보로 넣어 경기 전력과 같은 최적 배치(team_plan.club_fill_slots)로 고른다 —
                # 시즌 주전 기록(_snapshot_season_positions)과 같은 기준. 꺼져 있으면 예전 그대로.
                # [2026-11-17 신민용 확정 — 선발 경로 통일] 실제 내 경기와 같은 함수(team_plan.my_team_lineup — 경기
                # 엔진과 같은 로스터 조회·부포 포함, 같은 내 후보 값)로 고른다. 예전엔 여기만 AI 부포를 빼고 배치했고,
                # 경기는 AI 11명을 먼저 뽑은 뒤 내 자리의 최저 OVR AI를 밀어내서 두 화면의 선발이 달라질 수 있었다.
                # 화면은 다음 경기 선발 여부를 미리 알 수 없으므로: 최적 배치(나 포함)가 나를 고르면 그 배치, 고르지
                # 않으면 이번 시즌 실제 출전율이 과반일 때만(아래 _actual_starter, 예전과 같은 기준) 경기와 같은 "선발"
                # 규칙(주포 자리 고정 + 나머지 10자리 재배치), 그 외에는 AI만 배치하고 나는 벤치.
                # [2026-08 신설, 신민용 리포트: "39/44경기 뛰었는데 화면엔 벤치로 나온다"] 출전율 과반 규칙의 근거는
                # 예전 주석 그대로 — 화면은 "지금 이 순간의 가정"이 아니라 "실제로 뛰고 있는 선수"를 보여준다.
                _played = p.get("season_matches", 0)
                _total_sn = (_played + p.get("season_bench_matches_missed", 0)
                             + p.get("season_injury_matches_missed", 0)
                             + p.get("season_suspension_matches_missed", 0))
                _actual_starter = _total_sn >= 5 and (_played / _total_sn) >= 0.5
                from squad.team_plan import my_team_lineup as _my_team_lineup
                _placed, _me_slot, _forced, _ = _my_team_lineup(team_id, self.formation, p, "start")
                if _forced and not _actual_starter:
                    _placed, _me_slot, _forced, _ = _my_team_lineup(team_id, self.formation, p, "bench")
                _by_id = {r.get("id"): r for r in all_ai}
                slot_filled = []
                for _i, _q in enumerate(_placed):
                    _r = None if (_q is None or _q.get("id") == -1) else _by_id.get(_q.get("id"))
                    if _r is not None:
                        _r["_slot_idx"] = _i
                        _r["field_pos"] = slots_only[_i]
                    slot_filled.append(_r)

                my_slot_idx, field_pos, mismatch_rank = _best_slot_for_player(
                    p.get("position", "MF"), slots_only)
                if _me_slot is not None:
                    my_slot_idx, field_pos = _me_slot, slots_only[_me_slot]

                me = {"id": -1, "name": p.get("name", "나"),
                      "position": p.get("position", "MF"), "_slot_idx": my_slot_idx,
                      "field_pos": field_pos,
                      "ovr": p.get("ovr", 40), "is_me": True,
                      "injured": bool(p.get("injured")),
                      "age": p.get("age", 0), "nationality": p.get("nationality", ""),
                      # [2026-09 신설] 귀화 등으로 최대 4개 국적을 가질 수
                      # 있다(my_player.nationality2~4) — is_foreign 판정 시
                      # 그 중 하나라도 이 팀의 나라와 같으면 자국 선수로
                      # 취급한다(_is_player_foreign 참고).
                      "nationality2": p.get("nationality2", ""),
                      "nationality3": p.get("nationality3", ""),
                      "nationality4": p.get("nationality4", ""),
                      # [2026-11] 유효 OVR(_effective_ovr)이 경기와 같은 입력을 쓰도록(team_plan.my_lineup_candidate)
                      "foot": p.get("foot") or "", "sub_role": p.get("sub_role") or "",
                      **{s: p.get(s, 0) for s in ALL_STATS}}

                if _me_slot is not None:
                    self.players = [me] + [pl for pl in slot_filled if pl is not None]
                else:
                    self.players = [pl for pl in slot_filled if pl is not None]
                # [2026-08 신설] 명단 패널용 — 전체 스쿼드(all_ai) + 나(me)를
                # 합친 게 "우리 팀 전체 명단"이다. 주전 여부는 self.players
                # (방금 확정된 최종 출전 11명)의 id 집합으로 판정한다 —
                # 내가 벤치든 선발이든 이 집합엔 항상 정확히 반영돼 있다.
                self._roster = all_ai + [me]
                self._starter_ids = {pl.get("id") for pl in self.players}
            else:
                self.players = _mask_ai_names([dict(r) for r in conn.execute(
                    "SELECT * FROM ai_players WHERE team_id=? ORDER BY ovr DESC LIMIT 11",
                    (team_id,)).fetchall()])
                self._roster = list(self.players)
                self._starter_ids = {pl.get("id") for pl in self.players}
            conn.close()

        if intl_nat and not self._roster:
            # [2026-08 수정] 위 intl_nat 분기에서 이미 주전+후보로 _roster를
            # 채워뒀다 — 여기서 무조건 self.players로 덮어쓰면 후보가
            # 사라진다. 혹시 위에서 못 채워진 예외적인 경우(가상 폴백 등)만
            # 최후 안전장치로 채운다.
            self._roster = list(self.players)
            self._starter_ids = {pl.get("id") for pl in self.players}

        # 캐시 저장
        if _cache is not None:
            _cache[_cache_key] = (self.formation, list(self.players),
                                   list(self._roster), set(self._starter_ids),
                                   self._intl_formula_ovr, self._team_country)
            # 캐시 크기 제한 (오래된 항목 제거)
            if len(_cache) > 30:
                oldest = next(iter(_cache))
                del _cache[oldest]

        self._player_at = {}; self._positions_xy = []
        self.update()

    def load_opp_team(self, team: dict):
        """상대팀 dict ({formation, players}) 로드.
        [2026-08 버그수정, 신민용 리포트: "다른 곳에도 문제 있는거 아니냐"]
        확인해보니 있었다 — 상대팀 쪽(_fetch_league_opponents/_fetch_intl_
        opponents/_fetch_cl_opponents 등)은 애초에 선수를 포메이션 슬롯에
        맞춰 배정하는 로직 자체가 없었다. _players_for_team은 그냥
        OVR 내림차순 top11이고, _make_intl_virtual_players의 포지션
        목록조차 실제 FORMATION_SLOTS["4-4-2"] 구성과 다르다(CAM/LW/RW
        vs 실제 LM/RM/ST/ST) — 즉 내 팀 쪽 버그를 고치기 전부터도
        상대팀 포메이션 화면은 슬롯-선수가 맞을 가능성이 낮았다.
        load_my_team의 그리디 슬롯 배정(_best_slot_for_player 기반)을
        여기서도 그대로 적용해 각 선수에 _slot_idx를 태깅한다 — 이러면
        _fetch_* 쪽 함수들을 하나씩 안 고쳐도 이 한 곳에서 상대팀 전체
        경로가 다 같이 고쳐진다(paintEvent는 _slot_idx가 있으면 그걸로
        직접 매칭하므로).

        [2026-08 후속 버그수정, 신민용 리포트: "주포가 GK인 애가 왜 LW를
        하고 있냐 — 단순히 ovr가 높아서 GK를 LW로 둔거 같다"] 위 수정으로
        _greedy_fill_slots 자체는 도입됐지만, 여기 넘기는 후보 풀
        (raw_players = team["players"])이 여전히 _players_for_team의
        "OVR 내림차순 top11"이었다 — 즉 그리디 배정 이전에 이미 후보가
        11명으로 잘려 있었다. 스쿼드에 고OVR GK가 2명 있으면(흔함 —
        주전+백업 GK 둘 다 다른 포지션보다 OVR이 높을 수 있음) top11에
        그 둘이 다 들어오면서 정작 LW 같은 포지션 선수는 애초에 후보에도
        없는 경우가 생긴다. _greedy_fill_slots는 "포지션 안 맞아도 일단
        받은 후보는 어떻게든 빈 자리에" 배정하는 3단계 최후수단이 있어서
        (그 자체는 정상 설계 — 함수 주석 참고), 후보 풀 자체가 이미
        한쪽으로 쏠려 있으면 최후수단이 발동해 잉여 GK가 LW 같은 엉뚱한
        빈 자리로 떠밀린다. load_my_team(all_ai, LIMIT 없음)은 애초에
        전체 스쿼드를 후보로 넘겨서 이 문제가 없었다 — 여기서도 동일하게,
        아래서 어차피 명단 패널용으로 조회하는 full_squad(전체 스쿼드,
        team_id 있는 실제 클럽팀만 존재)가 있으면 그걸 그리디 배정
        후보로 쓴다(전체 스쿼드 중 실제로 각 자리에 가장 잘 맞는 11명이
        자연스럽게 뽑히고, 나머지는 그냥 후보로 남아 필드엔 안 나감).
        team_id가 없는 국제대회 쪽(full_squad=None)은 raw_players가
        이미 포지션별로 구성된 대표팀 명단이라 기존 그대로 둔다."""
        self.formation = team.get("formation") or "4-4-2"
        # [2026-09 신설, 신민용 요청: "외국인 용병 강조가 좌측 우리팀만
        # 아니라 우측 상대팀에도 떠야 한다"] load_my_team의 클럽팀 분기와
        # 같은 방식으로, 이 상대팀의 team_id 하나만으로 나라를 구한다 —
        # _fetch_league_opponents/_fetch_club_group_opponents/_fetch_cwc_
        # opponents 등 상대팀을 만드는 함수가 8곳 넘게 흩어져 있어(전부
        # team_id는 공통으로 담아 넘김) 그쪽을 하나하나 고치는 대신 여기
        # 한 곳에서만 처리한다. team_id가 없으면(국제대회 상대 "국가",
        # intl_opponents — 국가대표는 전원 같은 국적이라 애초에 "외국인"
        # 개념이 없음) team_country가 빈 문자열로 남아 강조가 자연히
        # 꺼진다.
        _opp_tid = team.get("team_id")
        self._team_country = ""
        if _opp_tid:
            _conn_c = get_conn()
            _row_c = _conn_c.execute(
                """SELECT cn.name AS country FROM teams t
                   JOIN leagues l ON t.league_id = l.id
                   JOIN countries cn ON l.country_id = cn.id
                   WHERE t.id=?""", (_opp_tid,)).fetchone()
            _conn_c.close()
            self._team_country = _row_c["country"] if _row_c else ""
        raw_players = team.get("players") or []
        slots_only = FORMATION_SLOTS.get(self.formation, FORMATION_SLOTS["4-4-2"])
        # [2026-08 신설] 명단 패널용 — 상대팀도 전체 스쿼드를 따로 가져온다
        # (team_id가 있는 실제 클럽팀만 가능했었다). 필드 슬롯 배정에도
        # 이 전체 스쿼드를 후보로 쓴다(바로 아래 참고) — 명단 패널·필드
        # 배정 둘 다 같은 조회 결과를 공유하므로 추가 쿼리 비용 없음.
        full_squad = _full_squad_for_team(team.get("team_id"))
        # 필드 슬롯 배정 후보: 전체 스쿼드가 있으면(실제 클럽팀) 그걸로
        # 포지션에 맞는 진짜 베스트11을 뽑고, 없으면(국제대회 등 team_id
        # 없음) 기존처럼 raw_players를 그대로 쓴다.
        _fill_candidates = full_squad if full_squad else raw_players
        # [2026-08 버그수정] 배정은 _greedy_fill_slots가 담당 — 자세한 설명은
        # 그 함수 주석 참고(포지션 몰린 스쿼드에서의 연쇄 오배치 수정).
        _slot_ids = team.get("slot_lineup")
        if full_squad:
            # [⑦-c] 실제 클럽팀 — 통일 스위치가 켜지면 경기 전력과 같은 최적 배치(꺼져 있으면
            # club_fill_slots가 예전 _greedy_fill_slots를 그대로 부른다).
            from squad.team_plan import club_fill_slots as _club_fill_o
            slot_filled = _club_fill_o(_fill_candidates, slots_only)
        elif _slot_ids and len(_slot_ids) == len(slots_only):
            # [2026-11-13] 국가대표 상대국 — 실제 경기 선발(대회 포메이션 자리 순서, _make_intl_persistent_team).
            _by_id = {pl.get("id"): pl for pl in raw_players}
            slot_filled = []
            for _si, _pid in enumerate(_slot_ids):
                _pl = _by_id.get(_pid) if _pid is not None else None
                if _pl is not None:
                    _pl["_slot_idx"] = _si    # _greedy_fill_slots와 같이 그 dict에 바로 태깅(명단 패널이 같이 봄)
                slot_filled.append(_pl)
        else:
            slot_filled = _greedy_fill_slots(_fill_candidates, slots_only)
        # [2026-08 버그수정, 신민용 리포트: "주전 명단에 GK가 2명 뜬다"]
        # load_my_team과 동일한 이유 — 슬롯 배정 직후 실제 배정 자리를
        # field_pos로 태깅해서 명단 패널이 등록 포지션 대신 이걸 쓰게 한다.
        for _pl in slot_filled:
            if _pl is not None:
                _pl["field_pos"] = slots_only[_pl["_slot_idx"]]
        self.players = [pl for pl in slot_filled if pl is not None]
        # [2026-08 버그수정, 신민용 리포트: "월드컵도 주전/후보가 있어야
        # 하는데 11명만 뽑힌다"] team_id가 없는 국제대회 쪽은 이제
        # _make_intl_real_players가 raw_players 자체에 23명(주전11+후보12)을
        # 담아서 준다 — 예전엔 이 경우 "벤치 데이터 자체가 없다"고 보고
        # 화면에 보이는 11명을 곧 전체 명단으로 취급했는데, 이제 그 폴백보다
        # raw_players 쪽이 더 크면(23명 vs 11명) raw_players 전체를 명단
        # 패널에 쓴다 — 화면에 안 뜨는 나머지 12명이 "후보"로 표시된다.
        if full_squad:
            self._roster = full_squad
        elif len(raw_players) > len(self.players):
            self._roster = raw_players
        else:
            self._roster = list(self.players)
        self._starter_ids = {pl.get("id") for pl in self.players}
        self._player_at = {}; self._positions_xy = []
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width(); h = self.height()

        painter.fillRect(0, 0, w, h, QBrush(QColor("#1a3a1a")))
        painter.setPen(QPen(QColor("#2a5a2a"), 1))
        painter.drawRect(12, 8, w-24, h-16)
        painter.drawLine(12, h//2, w-12, h//2)
        _cc_d = max(20, min(48, min(w, h)//7))
        painter.drawEllipse(w//2-_cc_d//2, h//2-_cc_d//2, _cc_d, _cc_d)

        slots = FORMATION_SLOTS.get(self.formation, FORMATION_SLOTS["4-4-2"])
        positions_xy = self._calc_positions(slots, w, h)
        self._positions_xy = positions_xy

        # 슬롯→선수 매핑
        # [2026-08 버그수정, 신민용 리포트: "ST → AI [GK]"처럼 슬롯과 선수가
        # 뒤섞여 표시된다] 예전엔 "내 슬롯을 뺀 나머지를 배열 순서대로
        # positions_xy에 순서대로 채운다"는 방식이었는데, self.players의
        # 순서(load_my_team이 배정한 원본 FORMATION_SLOTS 순서)와
        # positions_xy의 순서(화면 표시용으로 행/좌우 재정렬된 순서)가
        # 서로 다르다 — 그래서 배열 인덱스로 그냥 짝지으면 슬롯과 선수가
        # 뒤섞인다. load_my_team()이 각 선수에 실제로 배정된 원본 슬롯
        # 인덱스를 "_slot_idx"로 함께 저장해두므로, 그 값으로 직접
        # 찾아가면 순서와 무관하게 항상 맞는 슬롯에 배치된다.
        player_at = {}
        me = None
        if self.players and self.players[0].get("is_me"):
            me = self.players[0]
            primary_pos = me.get("position", "CM")
            # POSITION_COMPAT 기반으로 가장 자연스러운 슬롯 결정
            slots_only = [sp for (_, _, sp, _) in positions_xy]
            my_slot, field_pos, mismatch_rank = _best_slot_for_player(primary_pos, slots_only)
            # [2026-10 버그수정, 신민용 리포트: "첫 입단 때 메인 화면 포메이션에 내 자리가 이름 없이
            # 떠 있다 — 후보에 RW가 없어서 내가 주전"] load_my_team이 최적 배치(⑦-c club_fill_slots)로
            # 정한 내 자리(_slot_idx, 예: RW)를 여기서 주포 기준 자리(예: ST)로 덮어써서, 나는 그 자리
            # AI에게 덮여 사라지고 원래 내 자리(RW)는 빈 원으로 남았다. 이미 정해진 자리가 있으면 그대로 쓴다.
            _pre_sidx = me.get("_slot_idx")
            _pre_vis = next((vi for vi, (_, _, _, sidx) in enumerate(positions_xy)
                             if sidx == _pre_sidx), None) if _pre_sidx is not None else None
            if _pre_vis is not None:
                my_slot = _pre_vis
                field_pos = positions_xy[_pre_vis][2]
                _compat = POSITION_COMPAT.get(primary_pos, [primary_pos])
                mismatch_rank = _compat.index(field_pos) if field_pos in _compat else 4
            # field_pos를 me에 저장 → 경기 퍼포먼스·커리어 기록에 활용
            me["field_pos"] = field_pos
            me["mismatch_rank"] = mismatch_rank
            # field_pos·mismatch_rank를 DB에 저장 (경기 퍼포먼스·커리어 기록에 활용)
            try:
                from game_engine import update_player
                update_player(field_pos=field_pos, mismatch_rank=mismatch_rank)
            except Exception:
                pass
            # my_slot은 positions_xy(행 재정렬) 기준 인덱스이므로, 그 슬롯의
            # 원본 slot_idx로 변환해서 저장한다 — 아래 매칭 기준을 하나로 통일.
            me["_slot_idx"] = positions_xy[my_slot][3]

        _have_slot_idx = bool(self.players) and all(
            pl.get("_slot_idx") is not None for pl in self.players)
        if _have_slot_idx:
            by_slot = {pl["_slot_idx"]: pl for pl in self.players}
            for i, (px, py, pos, slot_idx) in enumerate(positions_xy):
                if slot_idx in by_slot:
                    player_at[i] = by_slot[slot_idx]
        elif me is not None:
            # [폴백] _slot_idx가 없는 예전 경로(캐시된 옛 데이터 등) 전용 —
            # 슬롯 매칭 없이 순서대로 채운다. 정상 경로에서는 위 분기로 빠진다.
            my_slot_visual = next(i for i, (_, _, _, sidx) in enumerate(positions_xy)
                                   if sidx == me["_slot_idx"])
            player_at[my_slot_visual] = me
            ai_idx = 0
            for si in range(len(positions_xy)):
                if si == my_slot_visual: continue
                if ai_idx + 1 < len(self.players):
                    player_at[si] = self.players[ai_idx + 1]; ai_idx += 1
        else:
            for i, p in enumerate(self.players[:len(positions_xy)]):
                player_at[i] = p
        self._player_at = player_at

        # [2026-10 신설, 신민용 확정] 피치 원 아래 이름만 "이니셜. 성"으로 줄인다
        # (오른쪽 명단·스탯 창은 원래 이름 그대로, 내 선수도 같은 규칙).
        # 국적은 dict에 있으면 그대로, 없으면 id로 한 번에 조회해 위젯에 캐시.
        if getattr(self, "_pn_nat_cache", None) is None:
            self._pn_nat_cache = _pn.NationalityCache()
        _pls = [player_at.get(k) for k in range(len(positions_xy))]
        _nats = self._pn_nat_cache.get([p_.get("id") for p_ in _pls
                                        if p_ and not p_.get("nationality")])
        _short = _pn.short_names([
            ((p_.get("name"), p_.get("nationality") or _nats.get(p_.get("id"), "")) if p_ else None)
            for p_ in _pls])
        _name_ws = _pn.row_name_widths([(x_, y_) for (x_, y_, _p, _si) in positions_xy],
                                       default_w=max(48, self._circle_d + 16), min_w=40)

        for i, (px, py, pos, _slot_idx) in enumerate(positions_xy):
            pl = player_at.get(i)
            is_me = pl.get("is_me", False) if pl else False
            # [2026-08 신설, 신민용 요청: "부상당해서 못 나갈 때는 금색
            # 말고 빨간색으로"] 부상 여부는 load_my_team()에서 me dict에
            # "injured"로 태깅해둔다.
            is_injured_me = is_me and bool(pl and pl.get("injured"))
            is_hov = (i == self._hovered_slot)
            d = self._circle_d
            r = d // 2
            if is_injured_me:
                color = "#cc2222"
            elif is_me:
                color = "#ffcc00"
            else:
                color = _pos_color(pos)
            painter.setBrush(QBrush(QColor(color)))
            # [2026-09 신설, 신민용 요청: "메인 화면 포메이션도 외국인
            # 용병은 겉부분을 #FF7F00으로 강조 — 내가 클릭한 파란 하이라이트가
            # 우선"] 파란 선택 표시는 이 원 바깥에 별도 헤일로 링으로
            # 덧그려지므로(아래 self._selected_id 분기), 여기서 기본
            # 테두리 색만 정해도 선택 시엔 자동으로 파란 링이 위에 겹쳐져
            # 우선순위가 지켜진다.
            is_foreign = _is_player_foreign(pl, self._team_country)
            pen_color = "#00ff88" if is_hov else ("#FF7F00" if is_foreign else "#000")
            pen_w = 3 if is_hov else (2 if (is_me or is_foreign) else 1)
            painter.setPen(QPen(QColor(pen_color), pen_w))
            painter.drawEllipse(px-r, py-r, d, d)
            if is_hov:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor("#00ff8860"), 4))
                painter.drawEllipse(px-r-4, py-r-4, d+8, d+8)
            # [2026-08 신설, 신민용 요청] 지금 스탯 팝업이 열려 있는
            # 선수는 가장자리에 파란 링을 추가로 그린다 — 호버 링(초록,
            # 마우스 올릴 때만)과 달리 팝업이 떠 있는 동안 계속 유지된다.
            # 둘 다 해당하면(호버+선택) 살짝 더 굵게 겹쳐 그려 구분한다.
            if pl and pl.get("id") == self._selected_id:
                # [2026-08 수정, 신민용 리포트: "파란색으로 표시는 되는데
                # 너무 미세해"] 얇은 링 하나(4px)로는 어두운 초록 필드
                # 위에서 눈에 잘 안 띄었다 — 바깥쪽에 옅고 두꺼운 헤일로,
                # 안쪽에 선명한 링을 겹쳐 그려 2중으로 강조한다.
                painter.setBrush(Qt.BrushStyle.NoBrush)
                _sel_pad = 10 if is_hov else 6
                painter.setPen(QPen(QColor("#2ec2ff55"), 10))
                painter.drawEllipse(px-r-_sel_pad-3, py-r-_sel_pad-3, d+(_sel_pad+3)*2, d+(_sel_pad+3)*2)
                painter.setPen(QPen(QColor("#2ec2ffff"), 5))
                painter.drawEllipse(px-r-_sel_pad, py-r-_sel_pad, d+_sel_pad*2, d+_sel_pad*2)
            painter.setPen(QPen(QColor("#000" if is_me else "#fff")))
            # 내 선수는 배치 포지션(field_pos) 표시, AI는 슬롯 포지션
            _disp_pos = pl.get("field_pos", pos) if (pl and is_me) else pos
            # [2026-10 버그수정, 신민용 리포트] [:2](CAM→CA)·[:6](맥레오드→맥레오) 글자 수
            # 자르기 대신 실제 폭에 맞춰 글씨를 줄인다(넘칠 때만 말줄임).
            _pn.draw_fitted_text(painter, px - r + 2, py - r, d - 4, d, _disp_pos or "",
                                 Qt.AlignmentFlag.AlignCenter, max(6, min(10, d // 5)), bold=True)
            if pl:
                _name_color = "#ff6666" if is_injured_me else ("#ffff00" if is_me else "#ddd")
                painter.setPen(QPen(QColor(_name_color)))
                _name_w = _name_ws[i]
                _pn.draw_fitted_text(painter, px - _name_w // 2, py + r + 2, _name_w, 16,
                                     _short[i] or pl.get("name") or "",
                                     Qt.AlignmentFlag.AlignCenter, max(6, min(9, d // 6)), bold=is_me)
        painter.end()

    def _calc_positions(self, slots, w, h):
        """[2026-08 버그수정, 신민용 리포트: "ST → AI [GK]", "GK → AI [LW]"처럼
        슬롯과 선수가 완전히 뒤섞여 표시된다"] 반환 튜플에 slot_idx(=원본
        FORMATION_SLOTS 리스트에서의 인덱스)를 추가한다. 이 함수는 화면
        표시용으로 슬롯을 행(GK/DEF/MID/MID2/ATK)별로 묶고 각 행 안에서
        좌→우로 재정렬하므로, 반환 순서는 원본 slots 리스트 순서와 다르다
        (예: 4-4-2 원본은 [GK,CB,CB,LB,RB,LM,CM,CM,RM,ST,ST]인데 여기서는
        ATK행이 맨 앞으로 옴). load_my_team()이 선수를 배정할 때 쓰는
        슬롯 인덱스는 원본 순서 기준이라, 두 순서를 슬롯 라벨만 보고
        같은 것으로 착각해 배열 인덱스로 그냥 zip하면(과거 paintEvent가
        하던 방식) 완전히 다른 슬롯끼리 짝지어진다 — slot_idx를 함께
        내려줘서 어느 코드도 순서에 의존하지 않고 원본 인덱스로 직접
        찾아가게 한다.

        [2026-08 신설] 명단 패널이 추가되면서 캔버스 자체가 절반 크기로
        줄어들 수 있는데, 원 지름이 예전처럼 48px 고정이면 세로(행 간격)
        든 가로(한 행 안에 5명 붙는 백파이브 등)든 좁아진 자리에 원이
        겹칠 수 있다 — 세로/가로 두 제약 중 더 빡빡한 쪽에 맞춰 지름을
        동적으로 정하고(self._circle_d), paintEvent/마우스 히트박스가
        전부 이 값을 그대로 따라간다. 원래 크기(축소 전)에서는 여전히
        48px 그대로 나오도록 상한을 48로 고정 — 기존 화면은 완전히 동일.

        [2026-09 버그수정, 신민용 리포트 26번: "포메이션이 4-4-1-1이라 뜨는데
        그림은 4-2-3-1 모양이다 — 포메이션 표시가 오류가 있네"] 행 분류를
        포지션 라벨 기준(_row_key)에서 포메이션 이름 기준
        (formation_logic.formation_row_bands)으로 바꿨다 — 같은 LW/RW가
        4-3-3에서는 최전방 3명이고 4-2-3-1에서는 CAM과 같은 "3" 밴드라
        라벨만으로는 구분이 불가능하다(20개 포메이션 중 13개가 자기 이름과
        다른 모양으로 그려지고 있었다). 자세한 근거는 그 함수 주석 참고."""
        bands = formation_row_bands(getattr(self, "formation", None), slots)
        total = len(bands); result = []
        max_row_cnt = max((len(b) for b in bands), default=1)
        row_h = (h - 32) / max(1, total)
        col_w = w / (max_row_cnt + 1)
        self._circle_d = int(max(16, min(48, row_h * 0.82, col_w * 0.78)))
        # formation_row_bands는 뒤(GK)→앞(공격) 순서로 주는데 화면은
        # 위=공격이므로 역순으로 그린다(기존 _row_priority와 동일한 결과).
        for ri, band in enumerate(reversed(bands)):
            # 같은 행 안에서 _pos_x_order 기준 좌→우 정렬 (원본 인덱스는 유지)
            poss = sorted(band, key=lambda t: _pos_x_order(t[1]))
            cnt = len(poss)
            ry = 16 + int((ri + 0.5) * (h - 32) / total)
            for ci, (idx, pos) in enumerate(poss):
                result.append((int((ci+1)*w/(cnt+1)), ry, pos, idx))
        return result

    def set_selected_id(self, player_id):
        """[2026-08 신설] 팝업이 열린 선수를 파란 링으로 표시하기 위한
        진입점 — FormationWidget.open_player_popup()만 호출한다."""
        if self._selected_id != player_id:
            self._selected_id = player_id
            self.update()

    def clear_selected(self):
        if self._selected_id is not None:
            self._selected_id = None
            self.update()

    def mouseMoveEvent(self, event):
        mx, my = event.pos().x(), event.pos().y()
        hit_r2 = max(144, int(self._circle_d * 0.42) ** 2)
        new = next((i for i, (px, py, _, _s) in enumerate(self._positions_xy)
                    if (mx-px)**2+(my-py)**2 < hit_r2), -1)
        if new != self._hovered_slot:
            self._hovered_slot = new
            self.setCursor(Qt.CursorShape.PointingHandCursor if new >= 0
                           else Qt.CursorShape.ArrowCursor)
            self.update()

    def mousePressEvent(self, event):
        # [2026-08 수정, 신민용 요청: "어려움 모드일 때는 포메이션에서
        # 선수 상세 설정이 아예 안 뜨잖아 — 이름/국적/포지션/나이는
        # 뜨게 해줘"] 예전엔 어려움 난이도에서 클릭 자체를 막아 팝업이
        # 아예 안 떴다 — 이제 클릭은 항상 허용하고, PlayerStatPopup
        # 내부에서 어려움 모드일 때 OVR·스탯·소속팀 표시만 숨긴다(신원
        # 식별용 4개 항목만 남김).
        mx, my = event.pos().x(), event.pos().y()
        hit_r2 = max(144, int(self._circle_d * 0.42) ** 2)
        for i, (px, py, _, _s) in enumerate(self._positions_xy):
            if (mx-px)**2+(my-py)**2 < hit_r2:
                pl = self._player_at.get(i)
                if pl:
                    # [2026-08 수정, 신민용 요청: "클릭한 선수 가장자리를
                    # 파란색으로 표시 + 팝업에서 WASD로 다른 선수 이동"]
                    # 예전엔 여기서 바로 팝업을 만들어 모달로 띄웠는데(exec),
                    # 그러면 팝업이 닫히기 전까지 이 코드 자체가 멈춰있어서
                    # "팝업 열어둔 채로 다른 선수 하이라이트/전환" 자체가
                    # 불가능했다. team_panel(=_TeamPanel)이 갖고 있는 공용
                    # 진입점(FormationWidget.open_player_popup)을 거치도록
                    # 바꿔서, 팝업 생성·이전 팝업 정리·하이라이트 표시를
                    #전부 그 한 곳에서만 관리한다(중복 진입점이 있으면
                    # 언젠가 팝업이 안 닫히고 계속 쌓이는 사고가 나기 쉬움).
                    nav = getattr(getattr(self, "team_panel", None), "nav", None)
                    if nav is not None:
                        nav.open_player_popup(pl, self.team_panel)
                    else:
                        # 방어적 폴백(정상 경로에선 항상 nav가 있음) — 예전 동작 유지.
                        _popup = PlayerStatPopup(pl, self)
                        _popup.exec()
                        _popup.deleteLater()
                break


# ─────────────────────────────────────────────
# 전체 명단 패널 (2026-08 신설)
# ─────────────────────────────────────────────

def _player_button_label(pl: dict, hard: bool) -> str:
    """[2026-08 리팩터] 명단 패널 버튼에 찍히는 글자 — _make_player_button과
    update_player_name(이름만 바뀐 경우)이 공유한다. 내용은 예전
    _make_player_button 안에 인라인으로 있던 것을 그대로 옮긴 것이라
    표시 결과는 100% 동일하다.

    [2026-08 버그수정 이력, 신민용 리포트: "주전 명단에 GK가 2명 뜬다"]
    슬롯 배정이 끝난 선수는 실제로 뛰는 자리(field_pos)를, 슬롯 배정이
    없는 후보는 등록 포지션을 보여준다.
    [2026-08 수정 이력, 신민용 리포트: "어려움 난이도인데 OVR 숫자가
    그대로 뜬다"] 어려움에서는 OVR 대신 포지션/나이/국적을 보여준다."""
    _pos_label = _shown_pos(pl)
    if hard:
        _age = pl.get("age") or 0
        _nat = pl.get("nationality") or ""
        _detail = f"{_pos_label}" + (f", {_age}세" if _age else "") + (f", {_nat}" if _nat else "")
        return f"{pl.get('name','')[:6]} ({_detail})"
    return f"{pl.get('name','')[:6]} ({_pos_label} {pl.get('ovr',0)})"


# ── [2026-11 신설, 신민용 요청: "포지션에 따라 깎인 OVR을 명단에 빨간색으로, 클릭하면 '원래 OVR - 깎인 수치',
# 내 팀 평균 OVR도 깎인 OVR로"] ─────────────────────────────────────────────────────────────
# "깎인 OVR" = 경기 엔진이 팀 전력으로 쓰는 바로 그 값 — formation_logic._slot_value(선수, 그 자리).
#   · AI 선발 전력(team_plan.lineup_strength)과 체인 엔진 팀 전력(chain_engine.slot_fit)이 같은 함수다.
#   · 포지션 거리 단계 감점(같은 자리 0 / 3·8·15·25%) + 부포 경로(부포 자리 = OVR −1) + 주발(풀백·윙백 반대발).
#   · 입력도 경기와 같게: 주포·부포(AI는 sub_positions, 나는 team_plan.my_lineup_candidate와 같은 subpos/my_subpos)·주발·세부역할.
# 선발(그 자리에 배치된 선수)만 대상 — 후보는 자리가 없으니 원래 OVR 그대로다.
def _effective_ovr(pl: dict, slot=None):
    """선수의 그 자리 유효 OVR(float). slot을 안 주면 선발 자리(field_pos). 자리가 없거나 계산할 수 없으면 None."""
    slot = slot or pl.get("field_pos")
    if not slot:
        return None
    try:
        base = float(pl.get("ovr") or 0)
    except (TypeError, ValueError):
        return None
    if base <= 0:
        return None
    try:
        from subpos import sub_positions as _subp
        from squad import formation_logic as _fl
        _pid = pl.get("id")
        if pl.get("is_me"):
            _sub = None
        else:
            _sub = pl.get("sub_pos") or (_subp.get(_pid) if isinstance(_pid, int) and _pid > 0 else None)
        d = {"position": pl.get("main_pos") or pl.get("position") or "CM", "ovr": base,
             "foot": pl.get("foot") or "", "sub_role": pl.get("sub_role") or ""}
        if pl.get("is_me"):
            from subpos import my_subpos as _mysub      # [2026-12-25] 내 부포·숙련도 — 경기와 같은 값
            _mysub.apply(d)
        elif _sub:
            d["sub_pos"] = _sub
        return _fl._slot_value(d, slot)
    except Exception:
        return None


def _ovr_delta(pl: dict, is_starter: bool):
    """(원래 OVR 정수, 화면 OVR 정수, 차이) — 차이 = 화면 − 원래(음수면 깎임).
    선발은 배치된 자리, 후보는 명단에 찍힌 당시 포지션(_shown_pos — 팀이 요구한 자리, 없으면 등록 포지션) 기준.
    [2026-11 신민용 요청: "주포 LW·부포 없는 후보가 LM으로 들어가 있으면 후보도 깎인 숫자를 빨간색으로"]"""
    try:
        base = int(round(float(pl.get("ovr") or 0)))
    except (TypeError, ValueError):
        base = 0
    eff = _effective_ovr(pl) if is_starter else _effective_ovr(pl, _shown_pos(pl))
    if eff is None:
        return base, base, 0
    shown = int(round(eff))
    return base, shown, shown - base


OVR_DOWN_COLOR = "#ff5a5a"     # 깎인 OVR(빨강)
OVR_UP_COLOR = "#5fd38a"       # 인버티드 보너스 등으로 오른 OVR(초록)


def _player_button_parts(pl: dict, hard: bool, is_starter: bool = False):
    """[2026-11 신민용 요청: "포지션 | 이름 | OVR 3칸"] 명단 줄 칸 글자 (포지션, 이름, OVR, OVR 글자색).
    포지션은 _player_button_label과 같은 규칙(슬롯 배정된 자리 우선). 어려움 난이도는 OVR 칸을
    비우고, 예전처럼 나이·국적을 이름 칸 뒤에 붙인다(이름 칸이 모자라면 …로 줄어든다).
    이름은 예전 6글자 자르기 대신 칸 폭만큼 보인다.
    [2026-11] 선발은 OVR 칸에 그 자리 유효 OVR(_effective_ovr)을 보이고, 깎였으면 빨간색."""
    _pos_label = _shown_pos(pl) or "-"
    _name = pl.get("name", "") or ""
    if hard:
        _age = pl.get("age") or 0
        _nat = pl.get("nationality") or ""
        _extra = ", ".join(x for x in ((f"{_age}세" if _age else ""), _nat) if x)
        return _pos_label, (f"{_name} ({_extra})" if _extra else _name), "", None
    _base, _shown, _d = _ovr_delta(pl, is_starter)
    _color = OVR_DOWN_COLOR if _d < 0 else (OVR_UP_COLOR if _d > 0 else None)
    return _pos_label, _name, (_shown if _d else pl.get("ovr", 0)), _color


class _RosterPanel(QScrollArea):
    """[2026-08 신설, 신민용 요청: "본선 11명 말고 각 팀 전체 선수가
    누구누구인지 떠야하잖아 — 주전은 상자 녹색, 이름 클릭하면 스탯"]
    _FormationCanvas 오른쪽에 붙는 스크롤 가능한 전체 스쿼드 명단(2026-08
    수정: 아래가 아니라 오른쪽 배치로 변경 — 세로 공간이 좁아 열을 2개로
    줄임). 이름 자체는(포메이션 화면 전체가 이미 그렇듯) 나 자신만
    실명이고 나머지는 전부 "AI"로 표시되므로, 포지션+OVR을 이름 옆에
    같이 붙여서 서로 구분되게 한다."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setMinimumWidth(150)
        self.setStyleSheet(
            "QScrollArea{background:#161616;border:1px solid #2a2a2a;border-radius:4px;}")
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._body = QWidget()
        self._body.setStyleSheet("background:transparent;")
        self._grid = QGridLayout(self._body)
        self._grid.setContentsMargins(4, 4, 4, 4)
        self._grid.setSpacing(3)
        self.setWidget(self._body)
        self._cols = 1
        # [2026-08 신설, 신민용 요청: "우측 명단에도 지금 켠 선수 겉부분이
        # 표시되어야 해"] 캔버스의 파란 링과 짝을 맞춰 명단 패널 쪽도
        # 선택된 선수의 버튼에 파란 테두리를 준다. id→버튼 매핑은
        # set_roster()가 다시 그릴 때마다 새로 만든다(예전 버튼은 이미
        # deleteLater 예약됨).
        self._selected_id = None
        self._btn_by_id: dict = {}
        self._pl_by_id: dict = {}   # [2026-08 신설] id → 그 버튼이 보여주는 선수 dict
        # [2026-09 신설] set_roster가 채운다 — _make_player_button의
        # is_foreign 판정 기준(_FormationCanvas._team_country와 동일 개념).
        self._team_country = ""
        # [2026-10 신설 — 감독 표시 ③단계] 명단 맨 위 감독 줄(없으면 None).
        self._mgr_btn = None
        self._manager = None
        self._assistant = None   # [2026-12 수석코치 3단계 UI] 감독 아래 수석코치 줄(없으면 None)

    def _make_manager_button(self, mgr: dict) -> QPushButton:
        """[2026-10 신설 — 감독 표시 ③단계, 신민용 요청: "메인 화면 팀 명단도
        감독 → 주전 → 후보 순"] 세계 기록실 팀/국가 스쿼드의 감독 줄과 같은 모양
        (보라색, 외국인 감독이면 주황 테두리, 글자 "이름 · 국적"). 누르면
        FormationWidget.open_manager_popup — 기록실과 같은 간단 변경 팝업(이름 |
        국적 | 스타일)을 연다."""
        from ui.world_browser_window import _MGR_ROW_QSS, install_manager_row
        # [2026-11] 감독 줄도 이름 | OVR | 국적 칸(ui/roster_row.py) — 클릭은 버튼 하나.
        btn = QPushButton()
        install_manager_row(btn, mgr, 10)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        btn.setMinimumHeight(29)
        style = _MGR_ROW_QSS.replace("font-size:11px", "font-size:10px").replace("padding:5px 8px;", "padding:0px;")
        if mgr.get("is_foreign"):
            style += "border:1px solid #FF7F00;"
        btn.setStyleSheet(style + "text-align:left;")
        btn._base_qss = style
        from ui.world_browser_window import _manager_style_line
        btn.setToolTip(_manager_style_line(mgr))

        def _open(_=False):
            nav = getattr(getattr(self, "team_panel", None), "nav", None)
            if nav is not None and hasattr(nav, "open_manager_popup"):
                nav.open_manager_popup(self._manager or mgr, self.team_panel)
        btn.clicked.connect(_open)
        return btn

    def _make_assistant_row(self, asst: dict) -> QLabel:
        """[2026-12 수석코치 3단계 UI] 수석코치 줄 — 감독 줄과 같은 칸(이름 | 능력 | 국적), 색만 청록.
        능력 칸은 코치 능력(감독 능력은 감독이 되기 전까지 숨김), 어려움 난이도에선 숨긴다."""
        from ui.world_browser_window import _ASST_ROW_QSS, install_manager_row, assistant_tooltip
        lbl = QLabel()
        install_manager_row(lbl, asst, 10)
        lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        lbl.setMinimumHeight(29)
        style = _ASST_ROW_QSS.replace("font-size:11px", "font-size:10px").replace("padding:5px 8px;", "padding:0px;")
        if asst.get("is_foreign"):
            style += "border:1px solid #FF7F00;"
        lbl.setStyleSheet(style)
        lbl.setToolTip(assistant_tooltip(asst))
        return lbl

    def set_manager_highlight(self, on: bool):
        btn = self._mgr_btn
        if btn is None:
            return
        try:
            btn.setStyleSheet(btn._base_qss + "text-align:left;" + (
                "border:3px solid #2ec2ff;background:#173a5e;color:#eaf6ff;" if on else ""))
            if on:
                self.ensureWidgetVisible(btn)
        except RuntimeError:
            self._mgr_btn = None

    def update_manager(self, mgr: dict) -> bool:
        """감독 이름/국적을 바꾼 직후 그 줄 글자·테두리만 다시 쓴다."""
        btn = self._mgr_btn
        if btn is None or not self._manager or self._manager.get("id") != (mgr or {}).get("id"):
            return False
        from ui.world_browser_window import _MGR_ROW_QSS, update_manager_row
        self._manager.update({k: mgr[k] for k in ("display_name", "custom_name",
                                                  "nationality", "is_foreign", "ability")
                              if k in mgr})
        try:
            update_manager_row(btn, self._manager)        # [2026-11] 칸 나눈 감독 줄
            style = _MGR_ROW_QSS.replace("font-size:11px", "font-size:10px").replace("padding:5px 8px;", "padding:0px;")
            if self._manager.get("is_foreign"):
                style += "border:1px solid #FF7F00;"
            btn._base_qss = style
            btn.setStyleSheet(style + "text-align:left;")
        except RuntimeError:
            self._mgr_btn = None
            return False
        return True

    def _make_group_header(self, text: str, count: int) -> QLabel:
        """[2026-08 신설, 신민용 요청: "이름 표시하는 곳을 파란색으로"]
        "주전"/"후보" 구분 라벨 — 개별 선수 행이 아니라 이 헤더 텍스트
        자체가 파란색이다. 개별 선수 행 색상과는 완전히 별개.
        [2026-08 수정, 신민용 요청: "파란 글자 크기 키우고 옆에 몇 명
        있는지 숫자로 표시"] 글자 크기 10px→13px, 텍스트 뒤에 인원수를
        괄호로 붙인다(예: "주전 (11)")."""
        lbl = QLabel(f"{text} ({count})")
        lbl.setStyleSheet(
            "color:#5aa9ff;font-size:13px;font-weight:bold;"
            "padding:4px 2px 2px 2px;border-bottom:1px solid #2a2a2a;")
        return lbl

    def _make_player_button(self, pl: dict, is_starter: bool, hard=None) -> QPushButton:
        # [2026-08 최적화] hard(어려움 난이도 여부)는 예전엔 버튼마다
        # is_hard_mode()를 불렀다 — 그때마다 my_player 테이블을 다시
        # 조회하므로 명단 한 번 그릴 때 22번(양쪽 패널이면 44번) 왕복했다.
        # 난이도는 한 게임 안에서 바뀌지 않으므로 set_roster가 한 번만
        # 구해서 넘겨준다(값이 안 넘어오면 예전처럼 직접 조회 — 다른
        # 호출부가 생겨도 동작이 달라지지 않게).
        if hard is None:
            hard = is_hard_mode()
        is_me = bool(pl.get("is_me"))
        is_injured_me = is_me and bool(pl.get("injured"))
        # [2026-08 수정, 신민용 리포트: "어려움 난이도인데 이름 옆에 OVR
        # 숫자가 그대로 뜬다"] 포메이션 캔버스(클릭 시 스탯 팝업 차단)·
        # 상대팀 선택 콤보(OVR 수치 제거)는 이미 어려움 난이도에서 OVR을
        # 숨기고 있었는데, 이 명단 패널 버튼 라벨만 빠져 있었다. 어려움
        # 난이도에서는 OVR 대신 포지션/나이/국적을 보여준다(신민용 확정
        # 요청 포맷).
        # [2026-08 버그수정, 신민용 리포트: "주전 명단에 GK가 2명 뜬다"]
        # 예전엔 이 라벨이 항상 pl["position"](등록된 "주포", 안 바뀌는
        # 값)을 보여줬다 — 그런데 포메이션 슬롯은 GK 등 일부 포지션이
        # 팀당 정확히 하나뿐이라, 주포가 같은(예: GK) 선수가 둘 이상이면
        # 실제로는 한 명만 그 슬롯을 차지하고 나머지는 다른 자리로 밀려서
        # 배정된다(_greedy_fill_slots). 그런데 라벨은 여전히 "주포"만
        # 보여주니 화면상 "주전에 GK가 2명"처럼 보였다 — 실제 배치는
        # 정상이고 표시만 틀렸던 것. 슬롯 배정이 끝난 선수는 그 자리에서
        # 실제로 뛰는 포지션(field_pos, load_my_team/load_opp_team이 슬롯
        # 배정 직후 태깅)을 우선 보여주고, 슬롯 배정 자체가 없는 후보
        # 선수만 기존처럼 등록 포지션을 보여준다.
        # [2026-11] 버튼 글자는 비우고 포지션 | 이름 | OVR 칸을 얹는다(ui/roster_row.py) — 클릭·선택은
        # 예전처럼 버튼 하나. 툴팁엔 예전 한 줄 글자를 둔다.
        btn = QPushButton()
        _pp = _player_button_parts(pl, hard, is_starter)
        install_player_columns(btn, *_pp[:3], 10)
        set_column_color(btn, "ovr", _pp[3])
        btn.setToolTip(_player_button_label(pl, hard))
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        # [2026-08 신설, 신민용 요청: "우측 상자들 크기를 최대한 우측
        # 크기에 맞춰서 키우고 세로 길이도 1.2배 정도"] 가로는 부모
        # 컨테이너(스크롤영역) 폭에 맞춰 늘어나도록 Expanding, 세로는
        # 기존(~24px) 대비 약 1.2배(29px)로 명시 지정.
        btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        btn.setMinimumHeight(29)
        if is_injured_me:
            # [2026-08 신설, 신민용 요청: "부상당해서 못 나갈 때는
            # 금색 말고 빨간색으로"] 포메이션 캔버스와 동일한 규칙.
            style = ("background:#4a1414;color:#ffb0b0;border:1px solid #cc2222;"
                     "border-radius:4px;padding:0px;font-size:10px;font-weight:bold;")
        elif is_me:
            # 나는 주전/벤치와 무관하게 항상 노란색으로 — 포메이션
            # 캔버스에서 "나"를 표시하는 색과 통일.
            style = ("background:#4a3a00;color:#ffe066;border:1px solid #ffcc00;"
                     "border-radius:4px;padding:0px;font-size:10px;font-weight:bold;")
        elif is_starter:
            # 주전 — 상자를 녹색으로.
            style = ("background:#1e4a1e;color:#eaffea;border:1px solid #3fae3f;"
                     "border-radius:4px;padding:0px;font-size:10px;font-weight:bold;")
        else:
            # [2026-08 수정, 신민용 요청: "후보 선수는 색 없이"] 그룹 구분은
            # 위 "후보" 헤더가 이미 담당하므로, 개별 벤치 선수 행은 주전
            # (녹색)과 구분되는 무채색 스타일로 — 파란 글자로 강조하던
            # 기존 스타일을 폐기.
            style = ("background:#1c1c1c;color:#aaa;border:1px solid #333;"
                     "border-radius:4px;padding:0px;font-size:10px;")
        # [2026-09 신설, 신민용 요청: "메인 화면 포메이션(우측 명단)도
        # 외국인 용병은 겉부분을 #FF7F00으로 강조 — 파란 선택 하이라이트가
        # 우선"] 배경/글자색은 그대로 두고 테두리 선언만 뒤에 덧붙인다 —
        # 같은 속성은 나중 값이 이기므로 배경은 안 바뀌고 테두리만 바뀐다.
        # set_selected_id가 선택 시 이 style(_base_qss) 뒤에 파란
        # border를 한 번 더 이어붙이므로, 선택되면 자동으로 파란색이 이
        # 주황 테두리 위에 덮어써진다(우선순위 자동 보장).
        if _is_player_foreign(pl, self._team_country):
            style += "border:1px solid #FF7F00;"
        btn.setStyleSheet(style + "text-align:left;")
        # [2026-08 신설] 선택 하이라이트 토글 시 이 "선택 안 됐을 때"
        # 스타일로 되돌아가야 하므로 버튼 자체에 저장해둔다. id가 있는
        # 버튼만 등록(국제대회 가상 선수 등 id 없는 폴백은 애초에 W/S
        # 이동 대상도 아니므로 하이라이트 대상에서도 자연히 빠진다).
        btn._base_qss = style
        _pid = pl.get("id")
        if _pid is not None:
            self._btn_by_id[_pid] = btn
            self._pl_by_id[_pid] = pl
        # [2026-08 수정, 신민용 요청: "포메이션에서 좌측(캔버스)뿐 아니라
        # 우측 주전/후보 버튼들 눌러도 (이름/포지션/나이/국적) 떠야 해"]
        # 예전엔 어려움 난이도에서 이 버튼들만 클릭 자체를 막았다(캔버스는
        # 이미 클릭 허용 + 팝업 내부에서 정보 제한으로 바뀌었는데, 이
        # 패널만 그 수정이 안 들어가 있었다) — 이제 항상 클릭 가능하고,
        # PlayerStatPopup 내부가 어려움 난이도일 때 신원 4개 항목만
        # 보여주는 건 이미 처리돼 있으므로 여기서는 그냥 항상 연결한다.
        def _open_popup(_=False, p=pl):
            # [2026-08 수정, 신민용 요청: 파란 하이라이트 + WASD 이동]
            # 캔버스 클릭(mousePressEvent)과 동일하게 공용 진입점을 거친다
            # — 두 경로가 각자 팝업을 만들면 하이라이트/닫힘 관리가
            # 어긋나기 쉽다.
            nav = getattr(getattr(self, "team_panel", None), "nav", None)
            if nav is not None:
                nav.open_player_popup(p, self.team_panel)
            else:
                _popup = PlayerStatPopup(p, self)
                _popup.exec()
                _popup.deleteLater()
        btn.clicked.connect(_open_popup)
        return btn

    def set_roster(self, players: list, starter_ids: set, team_country: str = "",
                   manager: dict = None, assistant: dict = None):
        # [2026-09 신설] 이후 _make_player_button 호출들이 참조할 수
        # 있도록 인스턴스에 보관해둔다 — update_player_name처럼 버튼을
        # 새로 만들지 않고 재사용하는 경로에서도 값이 남아있어야 하므로.
        self._team_country = team_country
        # [2026-08 신설] 버튼을 통째로 새로 그리므로(바로 아래) 이전
        # id→버튼 매핑은 전부 무효 — 선택 상태도 같이 초기화한다(팀을
        # 새로 불러오는 시점엔 팝업도 정리되는 게 자연스럽다).
        self._btn_by_id = {}
        self._pl_by_id = {}   # [2026-08 신설] 이름만 바뀐 경우 버튼 하나만 다시 그리기 위한 역참조
        self._selected_id = None
        self._mgr_btn = None
        self._manager = dict(manager) if manager else None
        self._assistant = dict(assistant) if assistant else None   # [2026-12 수석코치 3단계 UI]
        self._starter_set = set(starter_ids or ())   # [2026-11] 이름만 다시 쓸 때 선발 여부(유효 OVR) 판정용
        _hard = is_hard_mode()   # [2026-08 최적화] 버튼마다 DB 재조회하지 않도록 한 번만
        # 기존 버튼/라벨 정리
        while self._grid.count():
            item = self._grid.takeAt(0)
            w = item.widget()
            if w:
                # [2026-08] setParent(None)은 그 찰나 위젯을 최상위 창으로
                # 만든다(_build_filter_row 주석 참고) — 부모를 떼지 않고
                # 숨긴 뒤 삭제 예약만 한다. 결과는 동일하게 "제거"다.
                w.hide(); w.deleteLater()
        if not players:
            empty = QLabel("명단 없음")
            empty.setStyleSheet("color:#666;font-size:10px;")
            self._grid.addWidget(empty, 0, 0)
            return
        # [2026-08 수정, 신민용 요청: "주전들 위에, 그런 식으로" → 이후
        # "주전"/"후보" 구분 헤더로 재요청] 정렬 우선순위는 그대로 "주전
        # 여부 먼저, 그 안에서 포지션·OVR"이지만, 이제 그 경계에 실제
        # 헤더 라벨 행을 끼워 넣는다(스케치 참고: 주전 헤더 → 주전 목록
        # → 후보 헤더 → 후보 목록).
        # [2026-08 리팩터] 정렬 기준을 모듈 함수 _starter_sort_key로
        # 뽑아서 _TeamPanel.get_starters_ordered()와 공유한다(동작은
        # 기존과 100% 동일 — 값만 그대로 옮김).
        starters = sorted((pl for pl in players if pl.get("id") in starter_ids), key=_starter_sort_key)
        bench = sorted((pl for pl in players if pl.get("id") not in starter_ids), key=_starter_sort_key)

        row = 0
        if self._manager:
            # [2026-10 ③단계] 감독 → 주전 → 후보. 감독은 W/S 이동 대상이 아니다
            # (get_full_roster_ordered는 선수만 — 이름 일괄변경도 선수만).
            _mh = QLabel("감독")
            _mh.setStyleSheet(
                "color:#5aa9ff;font-size:13px;font-weight:bold;"
                "padding:4px 2px 2px 2px;border-bottom:1px solid #2a2a2a;")
            self._grid.addWidget(_mh, row, 0); row += 1
            self._mgr_btn = self._make_manager_button(self._manager)
            self._grid.addWidget(self._mgr_btn, row, 0); row += 1
        if self._assistant:
            # [2026-12 수석코치 3단계 UI] 감독 → 수석코치 → 주전 → 후보. 수석은 선수단 자리가 아니라 감독
            # 아래 스태프 정보 — W/S 이동·이름 일괄변경(get_full_roster_ordered) 대상이 아니고, 클릭 동작도 없다.
            _ah = QLabel("수석코치")
            _ah.setStyleSheet(
                "color:#5aa9ff;font-size:13px;font-weight:bold;"
                "padding:4px 2px 2px 2px;border-bottom:1px solid #2a2a2a;")
            self._grid.addWidget(_ah, row, 0); row += 1
            self._grid.addWidget(self._make_assistant_row(self._assistant), row, 0); row += 1
        if starters:
            self._grid.addWidget(self._make_group_header("주전", len(starters)), row, 0); row += 1
            for pl in starters:
                self._grid.addWidget(self._make_player_button(pl, is_starter=True, hard=_hard), row, 0)
                row += 1
        if bench:
            self._grid.addWidget(self._make_group_header("후보", len(bench)), row, 0); row += 1
            for pl in bench:
                self._grid.addWidget(self._make_player_button(pl, is_starter=False, hard=_hard), row, 0)
                row += 1

    def update_player_name(self, player_id) -> bool:
        """[2026-08 신설, 최적화] 선수 "이름만" 바뀌었을 때(사용자가 AI
        선수 이름을 지어줬을 때) 그 버튼 하나의 글자만 다시 만든다.
        예전엔 이름 한 명 바꿀 때마다 set_roster로 명단 22개 버튼을
        전부 지우고 새로 만들었다 — 이름을 100명 넘게 바꾸면 그 비용이
        그대로 100번 반복됐다. 선택 하이라이트(_selected_id) 상태도
        그대로 유지된다(버튼을 안 부수므로)."""
        btn = self._btn_by_id.get(player_id)
        pl = self._pl_by_id.get(player_id)
        if btn is None or pl is None:
            return False
        try:
            _hard = is_hard_mode()
            _pp = _player_button_parts(pl, _hard, player_id in getattr(self, "_starter_set", ()))
            set_player_columns(btn, *_pp[:3])   # [2026-11] 칸 나눈 줄
            set_column_color(btn, "ovr", _pp[3])
            btn.setToolTip(_player_button_label(pl, _hard))
        except RuntimeError:
            return False   # 이미 삭제된 버튼(방어적 처리)
        return True

    def set_selected_id(self, player_id):
        """[2026-08 신설, 신민용 요청: "우측에도 똑같이 내가 킨 선수의
        겉부분이 표시되어야 해"] 캔버스 원의 파란 링과 짝을 맞춰 이
        명단에서도 선택된 선수의 버튼에 파란 테두리를 준다.
        FormationWidget.open_player_popup()만 호출한다(캔버스와 동일한
        진입점 원칙)."""
        if self._selected_id == player_id:
            return
        self.clear_selected()
        self._selected_id = player_id
        btn = self._btn_by_id.get(player_id)
        if btn is not None:
            # [2026-08 수정, 신민용 리포트: "상자가 파란색으로 표시는
            # 되는데 너무 미세해"] 얇은 테두리(2px)만으론 옆 항목들과
            # 잘 구분이 안 됐다 — 테두리를 굵게(3px, 더 밝은 색)하고
            # 배경 자체도 파란 톤으로 바꿔서 줄 전체가 눈에 띄게 한다
            # (기존 주전/후보/나 색상 스타일은 선택된 동안만 덮어씀).
            btn.setStyleSheet(btn._base_qss + "text-align:left;border:3px solid #2ec2ff;background:#173a5e;color:#eaf6ff;")
            # W/S로 스크롤 밖에 있던 선수로 넘어갈 수 있으므로 항상 보이게 스크롤.
            self.ensureWidgetVisible(btn)

    def clear_selected(self):
        if self._selected_id is None:
            return
        btn = self._btn_by_id.get(self._selected_id)
        if btn is not None:
            btn.setStyleSheet(btn._base_qss + "text-align:left;")
        self._selected_id = None


class _TeamPanel(QWidget):
    """[2026-08 신설] 포메이션 캔버스 + 전체 명단 패널을 가로로 묶는
    컨테이너(좌: 캔버스, 우: 명단). FormationWidget이 좌/우 각각 하나씩
    가진다.
    [2026-08 수정, 신민용 요청: "위아래가 아니라 좌측 포메이션/우측
    선수들로"] 세로(QVBoxLayout, 캔버스 위·명단 아래)에서 가로
    (QHBoxLayout, 캔버스 좌·명단 우)로 변경. 캔버스 쪽은 이제 세로로는
    안 눌리고 가로로만 좁아지므로, _FormationCanvas._calc_positions의
    원 지름 계산(세로/가로 두 제약 중 더 빡빡한 쪽)이 자동으로 가로
    제약(col_w) 쪽을 따라간다 — 별도 수정 없이 그대로 작동."""
    def __init__(self, is_opponent=False, parent=None):
        super().__init__(parent)
        # [2026-08 신설, 신민용 요청: WASD 선수 전환/A·D 좌우 패널 전환]
        # is_opponent: 이 패널이 상대팀(우측)인지 — PlayerStatPopup의
        # A/D 키가 "지금 우측이면 A로 좌측 내 팀으로" 같은 판정에 쓴다.
        # nav: FormationWidget이 자기 자신을 생성 직후 심어준다(둘 다
        # 만들어진 뒤에야 서로를 가리킬 수 있어서 여기서 미리 못 넣음).
        self.is_opponent = is_opponent
        self.nav = None
        self.manager = None   # [2026-10 ③단계] FormationWidget이 팀을 불러올 때 채운다
        self.assistant = None   # [2026-12 수석코치 3단계 UI] 감독 아래 수석코치(없으면 None)
        _LIVE_TEAM_PANELS.add(self)   # [2026-08 신설] apply_custom_name_live용 등록
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.canvas = _FormationCanvas(is_opponent=is_opponent)
        self.roster = _RosterPanel(self)
        # [2026-08 신설] 캔버스/명단 패널 클릭 핸들러가 이 패널을 거쳐
        # nav(FormationWidget)의 공용 팝업 진입점을 찾아가게 하기 위한
        # 명시적 역참조. Qt의 parent() 체인에 기대는 대신 직접 심어둔다
        # — 레이아웃 중첩 구조가 나중에 바뀌어도 이 참조는 안전하다.
        self.canvas.team_panel = self
        self.roster.team_panel = self
        lay.addWidget(self.canvas, 3)
        lay.addWidget(self.roster, 2)

    def refresh_roster(self):
        # [2026-09 신설] 캔버스가 이미 구해둔 team_country를 그대로
        # 넘긴다 — 명단 패널 쪽 테두리 강조가 캔버스와 항상 같은 기준을
        # 쓰게 하기 위함(둘이 각자 조회하면 어긋날 위험이 있음).
        _apply_bench_ctx_positions(self.canvas)   # [2026-11] 후보도 팀이 요구한 자리(당시 포지션)로
        self.roster.set_roster(self.canvas._roster, self.canvas._starter_ids,
                                team_country=self.canvas._team_country,
                                manager=self.manager, assistant=self.assistant)

    def get_starters_ordered(self) -> list:
        """[2026-08 신설, 신민용 요청: "W/S로 우측 포메이션 기준 위/아래
        선수로 이동"] 명단 패널의 "주전(N)" 목록과 정확히 같은 순서를
        반환한다(_RosterPanel.set_roster와 동일한 정렬 기준 재사용) —
        화면에 보이는 순서와 키보드 이동 순서가 어긋나면 안 되므로."""
        ids = self.canvas._starter_ids
        return sorted((pl for pl in self.canvas._roster if pl.get("id") in ids),
                      key=_starter_sort_key)

    def get_full_roster_ordered(self) -> list:
        """[2026-08 수정, 신민용 재요청: "우측에서 w/s로 움직이는 건
        주전만이 아니라 후보까지고, 맨 위에서 w 누르면 후보 맨 아래
        선수로 넘어가야 해"] 명단 패널이 화면에 그대로 보여주는 순서
        (주전 그룹 전체 → 후보 그룹 전체, 각각 _starter_sort_key)를
        이어붙인 전체 로스터 — get_starters_ordered()는 주전만 담아
        A/D(반대쪽 패널 맨 위 주전으로 점프)용으로 그대로 남겨두고,
        W/S 이동은 이제 이 전체 목록을 쓴다."""
        ids = self.canvas._starter_ids
        starters = sorted((pl for pl in self.canvas._roster if pl.get("id") in ids),
                          key=_starter_sort_key)
        bench = sorted((pl for pl in self.canvas._roster if pl.get("id") not in ids),
                       key=_starter_sort_key)
        return starters + bench


def apply_custom_name_live(player_id: int, new_name: str):
    """[2026-08 신설, 신민용 요청: "이름 변경했는데 나갔다 들어와야
    바뀐다 — 실시간으로 안 되나? 한 번에 하나씩만 바꾸는 건데"]
    _ovr_cache_invalidated 플래그는 "다음에 이 팀을 다시 불러올 때"만
    적용되는 예약이라, 지금 이미 화면에 떠 있는 포메이션(내 팀/상대팀
    양쪽 다)은 그 시점이 올 때까지(주 진행, 팀 재선택 등) 안 바뀐다.
    한 번에 선수 한 명만 바꾸는 가벼운 작업이므로, 그 대신 지금 열려
    있는 모든 _TeamPanel(내 팀·상대팀 캔버스+명단 패널 둘 다 이
    클래스 하나를 씀)을 뒤져서 이 선수 id가 보이면 그 자리에서 바로
    이름을 바꾸고 다시 그린다 — DB 재조회 없이 화면만 즉시 갱신되는
    가벼운 패치라, 몇 명이 떠 있든 순식간에 끝난다."""
    for w in list(_LIVE_TEAM_PANELS):
        try:
            changed = False
            for pl in w.canvas.players:
                if pl.get("id") == player_id:
                    pl["name"] = new_name
                    changed = True
            for pl in w.canvas._roster:
                if pl.get("id") == player_id:
                    pl["name"] = new_name
                    changed = True
            if changed:
                w.canvas.update()
                # [2026-08 최적화] 예전엔 refresh_roster()로 명단 22개
                # 버튼을 전부 지우고 새로 만들었다 — 바뀐 건 글자 하나
                # 뿐인데도. 해당 버튼의 글자만 갈아끼우고, 그 경로가
                # 어떤 이유로든 실패하면(목록에 없는 선수 등) 예전처럼
                # 전체 재구성으로 폴백한다.
                if not w.roster.update_player_name(player_id):
                    w.refresh_roster()
        except RuntimeError:
            _LIVE_TEAM_PANELS.discard(w)   # 이미 닫혀 C++ 객체가 사라진 패널
    # [2026-12-12 신민용 요청] 열려 있는 게임 모드 창에도 바로 반영(창을 연 적이 없으면 모듈이 없어 건너뜀)
    import sys as _sys
    _gm = _sys.modules.get("ui.game_mode_window")
    if _gm is not None:
        try:
            _gm.apply_name_live(player_id, new_name)
        except Exception as _e:
            print("[게임 모드] 이름 반영 실패(건너뜀):", _e, flush=True)


def apply_ovr_edit_live(player_id: int):
    """[2026-09 신설, 신민용 요청: "OVR도 이름처럼 선수 검색에서 바꿀 수
    있게" — OVR을 조정한 뒤(이 화면의 PlayerStatPopup이든 세계 축구
    기록실 "선수 검색"이든) 지금 열려 있는 모든 포메이션 화면에 즉시
    반영한다. 이름 변경(apply_custom_name_live)과 달리 캔버스 자체엔
    OVR이 안 그려져도 헤더의 "평균 OVR" 텍스트까지 다시 계산해야
    하므로, 개별 위젯 패치 대신 각 화면이 이미 갖고 있는
    refresh_now()로 통째로 다시 그린다. 같은 nav(내 팀·상대팀 패널
    둘 다 이 클래스를 씀)가 _LIVE_TEAM_PANELS에 중복 등록돼 있어도
    한 번만 새로고침한다."""
    seen_navs = set()
    for w in list(_LIVE_TEAM_PANELS):
        try:
            has_player = any(pl.get("id") == player_id for pl in w.canvas._roster)
            if not has_player or w.nav is None or id(w.nav) in seen_navs:
                continue
            seen_navs.add(id(w.nav))
            w.nav.refresh_now()
        except RuntimeError:
            _LIVE_TEAM_PANELS.discard(w)


def apply_nationality_edit_live(player_id: int, new_nationality: str):
    """[2026-09 신설] 국적 변경 실시간 반영 — apply_custom_name_live와
    같은 구조. 라이브 포메이션 캔버스 자체엔 국적이 그려지지 않으므로
    다시 그릴 필요는 없지만, 로스터 dict의 nationality 값은 갱신해둔다
    (같은 팀을 다시 조회하지 않고 이 dict를 그대로 재사용하는 경로가
    나중에 생기더라도 낡은 국적이 뜨지 않도록 하는 안전장치)."""
    for w in list(_LIVE_TEAM_PANELS):
        try:
            for pl in w.canvas.players:
                if pl.get("id") == player_id:
                    pl["nationality"] = new_nationality
            for pl in w.canvas._roster:
                if pl.get("id") == player_id:
                    pl["nationality"] = new_nationality
        except RuntimeError:
            _LIVE_TEAM_PANELS.discard(w)
    # [2026-12-18 신민용 리포트: "기록실에서 국적을 바꿔도 게임 모드는 그대로"] 열려 있는 게임 모드 창에도 바로 반영
    import sys as _sys
    _gm = _sys.modules.get("ui.game_mode_window")
    if _gm is not None:
        try:
            _gm.apply_nationality_live(player_id, new_nationality)
        except Exception as _e:
            print("[게임 모드] 국적 반영 실패(건너뜀):", _e, flush=True)


def open_ovr_edit_dialog(parent, player_id: int, cur_ovr: int):
    """[2026-09 신설, 신민용 요청: "OVR도 이름처럼 선수 검색에서 바꿀 수
    있게 만들고, 변경칸에 숫자 적고 엔터 누르면 적용 버튼을 누른 것과
    동일하게"] "한계 스탯(OVR) 조정" 창 — 포메이션 팝업
    (PlayerStatPopup._open_stat_edit_dialog)과 세계 축구 기록실 "선수
    검색" 상세 패널이 함께 쓰는 공용 창(open_bulk_rename_dialog와 같은
    공유 방식). DB 반영 + 지금 열려 있는 모든 포메이션 화면 실시간
    반영까지 여기서 전부 처리하고, 호출부는 반환값으로 자기 자신의
    화면(팝업 자신, 또는 선수 검색 상세 표)만 새로 그리면 된다.
    반환: 실제로 저장했으면 (delta, before_ovr, after_ovr), 취소/변경없음이면 None."""
    from database import rescale_ai_player_to_target_ovr
    dlg = QDialog(parent)
    dlg.setWindowTitle("한계 스탯(OVR) 조정 — 쉬움 난이도")
    dlg.setStyleSheet("QDialog{background:#1e1e1e;color:#ccc;}")
    dlg.setMinimumWidth(300)
    v = QVBoxLayout(dlg)

    info_lbl = QLabel(
        f"현재 OVR: {cur_ovr}\n"
        "새 목표 OVR을 정하면 세부 스탯 15개가 전부 같은 폭으로\n"
        "함께 오르내립니다(이 선수만의 강약 분포는 그대로 유지).\n"
        "30세 이상(노화기) 선수는 입력한 값이 \"전성기 한계\"로 저장되고,\n"
        "실제 반영되는 현재 OVR은 그 나이에 맞게 자연스럽게 낮아진 값입니다.")
    info_lbl.setStyleSheet("color:#888;font-size:11px;")
    v.addWidget(info_lbl)

    row = QHBoxLayout()
    row.addWidget(QLabel("목표 OVR:"))
    spin = QSpinBox()
    # [2026-09 버그수정, 신민용 리포트: "선수 OVR 입력 최대치를 100으로
    # 할 수 있게 해줘"] database.calc_ovr의 기본 상한(cap=100)과
    # 맞춰 99→100으로 상향 — rescale_ai_player_to_target_ovr 쪽도
    # 같이 100까지 받도록 고쳐야 실제로 100이 반영된다.
    spin.setRange(1, 100)
    spin.setValue(cur_ovr)
    spin.setStyleSheet(
        "QSpinBox{background:#161616;color:#eee;font-size:13px;"
        "border:1px solid #333;border-radius:4px;padding:4px 6px;}")
    row.addWidget(spin, 1)
    v.addLayout(row)

    btn_row = QHBoxLayout()
    save_btn = QPushButton("적용")
    save_btn.setStyleSheet(
        "background:#2d4a6b;color:#eee;border:1px solid #4a7ab0;"
        "border-radius:4px;padding:6px 14px;")
    cancel_btn = QPushButton("취소")
    cancel_btn.setStyleSheet(
        "background:#2a2a2a;color:#ccc;border:1px solid #444;"
        "border-radius:4px;padding:6px 14px;")
    btn_row.addStretch(1)
    btn_row.addWidget(cancel_btn)
    btn_row.addWidget(save_btn)
    v.addLayout(btn_row)

    save_btn.clicked.connect(dlg.accept)
    cancel_btn.clicked.connect(dlg.reject)
    # [2026-09 신설, 신민용 요청: "변경칸에 숫자를 적고 엔터를 누르면
    # 적용 버튼을 누른 기능을 넣어야 해"] QSpinBox 내부 QLineEdit의
    # 엔터를 "적용" 버튼 클릭과 동일하게 연결한다.
    spin.lineEdit().returnPressed.connect(dlg.accept)

    _accepted = dlg.exec() == QDialog.DialogCode.Accepted
    _target = spin.value()
    dlg.deleteLater()
    if not _accepted or _target == cur_ovr:
        return None

    delta, before_ovr, after_ovr = rescale_ai_player_to_target_ovr(
        player_id, _target, user_initiated=True)

    # [2026-09 신설, 신민용 요청: "쉬움모드 OVR 편집이 국가대표/클럽
    # 경기 시뮬레이션에 즉시 반영되게 해달라"] rescale_ai_player_to_target_ovr는
    # ai_players.ovr을 DB에 바로 반영하지만, 실제 매치 시뮬레이션이 쓰는
    # game_engine._team_ovr_cache·intl_engine._real_squad_ovr_cache는
    # 세션 캐시라(원래 "ai_players.ovr은 시즌 중 안 바뀐다"는 전제 —
    # 시즌전환에서만 무효화) 이 편집 직후엔 여전히 옛 값을 돌려줬다.
    # 아래 한 줄은 게임 정상 진행 중에도 매 시즌전환마다 호출되는
    # 캐시함수라 여기서 한 번 더 불러도 안전하다(클럽 OVR 캐시·리그
    # 캐시·intl 국가대표 캐시·cup_engine 캐시까지 한 번에 비움).
    from game_engine import _invalidate_team_ovr_cache
    _invalidate_team_ovr_cache()

    global _ovr_cache_invalidated
    _ovr_cache_invalidated = True
    apply_ovr_edit_live(player_id)
    try:
        from ui.world_browser_window import refresh_ai_player_detail_in_browsers
        refresh_ai_player_detail_in_browsers(player_id)
    except Exception:
        pass
    return (delta, before_ovr, after_ovr)


def open_nationality_edit_dialog(parent, player_id: int, current_nationality: str):
    """[2026-09 신설, 신민용 요청: "국적은 내가 입력하면 변하게 하고,
    잉글 이렇게 치고 엔터를 누르면 자동완성 되는 기능"] "국적 변경" 창 —
    포메이션 팝업과 세계 축구 기록실 "선수 검색" 상세 패널이 함께
    쓰는 공용 창. world_browser_window.py의 "국적" 필터 콤보
    (_make_combo_typable/_resolve_typed_combo)와 동일한 "타이핑 후
    엔터 자동완성" 동작을 재현하되, 값은 항상 countries 테이블에 실제
    존재하는 국가명 중 하나로만 확정된다(InsertPolicy.NoInsert — 목록에
    없는 임의 문자열은 저장되지 않는다).
    반환: 실제로 저장했으면 새 국적 문자열, 취소/변경없음/저장실패면 None."""
    import world_browser as wb
    from database import set_ai_player_nationality, get_ai_player_intl_caps

    # [2026-10 신설, 신민용 확정: "국대를 나가면 국적 변경 불가, 안 나갔으면
    # 변경 가능"] 포메이션 팝업·선수 검색·간단 변경 팝업이 모두 이 함수를
    # 거치므로 여기 한 곳에서 막는다 — 창을 열기 전에 안내만 하고 끝낸다.
    _caps = get_ai_player_intl_caps(player_id)
    if _caps:
        from PyQt6.QtWidgets import QMessageBox
        _desc = ", ".join(f"{_c} {_n}경기" for _c, _n in
                          sorted(_caps.items(), key=lambda kv: -kv[1]))
        QMessageBox.information(
            parent, "국적 변경 불가",
            f"국가대표 출전 기록이 있는 선수는 국적을 바꿀 수 없습니다.\n"
            f"(출전 기록: {_desc})")
        return None

    # [2026-12-18] 은퇴 후 대표팀 감독이 된 선수 — 감독 국적과 같은 사람이라 감독 쪽 규칙(현직 대표팀 감독 잠금)을 따른다.
    from database import get_player_manager_ids, is_current_national_manager
    _mgr = get_player_manager_ids([player_id]).get(player_id)
    if _mgr and is_current_national_manager(_mgr):
        from PyQt6.QtWidgets import QMessageBox
        QMessageBox.information(parent, "국적 변경 불가", "현직 대표팀 감독은 국적을 바꿀 수 없습니다.")
        return None

    dlg = QDialog(parent)
    dlg.setWindowTitle("국적 변경 — 쉬움 난이도")
    dlg.setStyleSheet("QDialog{background:#1e1e1e;color:#ccc;}")
    dlg.setMinimumWidth(300)
    v = QVBoxLayout(dlg)

    info_lbl = QLabel(
        f"현재 국적: {current_nationality or '없음'}\n"
        "국가명을 입력하세요 — 몇 글자만 쳐도 엔터를 누르면\n"
        "일치하는 국가명으로 자동완성됩니다.")
    info_lbl.setStyleSheet("color:#888;font-size:11px;")
    v.addWidget(info_lbl)

    combo = QComboBox()
    combo.addItem("")
    for c in wb.list_countries():
        combo.addItem(c["name"])
    combo.setEditable(True)
    combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
    completer = QCompleter(combo.model(), combo)
    completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
    completer.setFilterMode(Qt.MatchFlag.MatchContains)
    completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
    combo.setCompleter(completer)
    combo.setStyleSheet(
        "QComboBox{background:#161616;color:#eee;font-size:13px;"
        "border:1px solid #333;border-radius:4px;padding:4px 6px;}"
        "QComboBox:focus{border:1px solid #4da6ff;}"
        "QComboBox::drop-down{border:none;width:20px;}"
        "QComboBox::down-arrow{image:none;width:0;height:0;"
        "border-left:4px solid transparent;border-right:4px solid transparent;"
        "border-top:6px solid #4da6ff;margin-right:6px;}")

    def _resolve_typed(*_a):
        typed = combo.currentText().strip()
        if not typed or combo.findText(typed) >= 0:
            return
        needle = typed.lower()
        for i in range(combo.count()):
            item_text = combo.itemText(i)
            if item_text and needle in item_text.lower():
                combo.setCurrentIndex(i)
                combo.setEditText(item_text)
                break
    combo.lineEdit().returnPressed.connect(_resolve_typed)

    idx = combo.findText(current_nationality or "")
    combo.setCurrentIndex(idx if idx >= 0 else 0)
    if current_nationality and idx < 0:
        combo.setEditText(current_nationality)
    v.addWidget(combo)

    btn_row = QHBoxLayout()
    save_btn = QPushButton("저장")
    save_btn.setStyleSheet(
        "background:#2d4a6b;color:#eee;border:1px solid #4a7ab0;"
        "border-radius:4px;padding:6px 14px;")
    cancel_btn = QPushButton("취소")
    cancel_btn.setStyleSheet(
        "background:#2a2a2a;color:#ccc;border:1px solid #444;"
        "border-radius:4px;padding:6px 14px;")
    btn_row.addStretch(1)
    btn_row.addWidget(cancel_btn)
    btn_row.addWidget(save_btn)
    v.addLayout(btn_row)

    save_btn.clicked.connect(dlg.accept)
    cancel_btn.clicked.connect(dlg.reject)

    _accepted = dlg.exec() == QDialog.DialogCode.Accepted
    _new_nat = combo.currentText().strip()
    dlg.deleteLater()
    if not _accepted or _new_nat == (current_nationality or ""):
        return None
    if not set_ai_player_nationality(player_id, _new_nat):
        return None

    global _ovr_cache_invalidated
    _ovr_cache_invalidated = True
    apply_nationality_edit_live(player_id, _new_nat)
    try:
        from ui.world_browser_window import refresh_ai_player_detail_in_browsers
        refresh_ai_player_detail_in_browsers(player_id)
    except Exception:
        pass
    return _new_nat


_RENAME_SCOPE_BTN_STYLE = (
    "QPushButton{background:#2a2a2a;color:#888888;border:1px solid #444444;"
    "padding:4px 12px;border-radius:4px;font-size:11px;}"
    "QPushButton:disabled{color:#444444;border:1px solid #333333;}"
    "QPushButton:checked{background:#2d5a2d;color:#ffffff;border:1px solid "
    "#4caf50;font-weight:bold;}")


def open_bulk_rename_dialog(parent, starters: list, bench: list, team_country: str = None,
                            keep_open: bool = False, on_saved=None, defer_browser: bool = False) -> list:
    """[2026-08 신설, 신민용 요청: "이름 일괄변경 — 리그명 표시줄 좌우/
    세계기록실 대회명 옆에 버튼을 만들어서, 쉼표로 구분한 이름을 위에서
    부터 순서대로 배정하고 싶다"] 메인 포메이션 화면(FormationWidget)과
    세계 축구 기록실(world_browser_window.py의 대회 스쿼드 카드)이 이
    함수 하나를 공유한다 — 두 화면 다 "주전 목록 + 후보 목록"이라는
    같은 모양의 데이터를 다루고, 규칙도 동일해서 따로 만들 이유가 없다.

    starters/bench: 각 원소가 최소 {"id": ...}를 가진 dict 리스트, 화면에
    보이는 순서 그대로(주전 1번→N번, 후보 1번→M번). 이름 표시용 키는
    호출부마다 달라서("name" 또는 "display_name") 여기선 안 쓴다.

    - 위쪽 전체/주전/후보/미변경 버튼으로 적용 범위를 고른다 — 전체=
      주전부터 시작해 후보까지 이어서, 주전만 선택=주전만, 후보만
      선택=후보 1번부터 별도로 새로 시작, 미변경만 선택=지금
      custom_name이 아예 없는(화면에 식별코드 그대로 뜨는) 선수만
      주전→후보 순서로 골라서 그 안에서 1번부터 새로 시작(이적/신인
      영입으로 새로 들어온 선수만 마저 지어주고 싶을 때 이미 지어둔
      선수까지 다시 훑지 않아도 되게).
    - 입력한 이름은 쉼표(,)로 나눠 그 범위의 위에서부터 순서대로
      배정한다. 이름 개수가 대상 인원보다 적으면 그만큼만 바뀌고
      나머지는 원래 이름을 그대로 둔다(입력 안 된 뒷사람은 미적용).
      많으면 초과분은 그냥 버린다.
    - 실제 ai_players 레코드가 있는 선수(id>=0, world_browser.
      MY_PLAYER_ID인 나 자신(-1)과 국제대회 스쿼드가 부족할 때 채워
      넣는 가상 폴백 선수(id<-1)는 이름을 저장할 DB 행 자체가 없어
      대상에서 제외)만 대상으로 한다.

    - [2026-11 신설, 신민용 요청] team_country(그 팀이 속한 나라)를 넘기면 범위 위에
      "전체 | 내국인 | 외국인 | 외국국가" 줄이 생긴다 — 국적 범위와 위의 전체/주전/후보/미변경을
      조합해 대상을 고른다(예: 외국인 + 후보 = 후보 중 외국인만, 화면 순서 그대로). "외국국가"는
      누르면 바로 클립보드에 지금 범위의 외국인 국적을 같은 순서로 띄어쓰기로 이어 복사한다(요약 복사처럼
      버튼이 1.2초간 "✅ 복사됨"). 국가대표·베스트11처럼
      팀 단위가 아닌 화면은 team_country를 안 넘겨 이 줄이 없다(대표팀은 전원 같은 국적).
      외국인 판정은 포메이션 화면 주황 테두리와 같은 규칙(_is_player_foreign — 군팀은 대한민국).
      국적은 넘어온 dict의 nationality를 쓰고, 없는 선수만 한 번에 조회한다(쿼리 최대 2번).
    반환값: 실제로 바뀐 (player_id, new_name) 쌍 리스트(취소했거나
    아무도 안 바뀌면 빈 리스트) — 호출부가 자기 화면을 어떻게 다시
    그릴지는 스스로 판단해야 하므로(포메이션 화면은 apply_custom_name_live
    로 충분하지만, 세계 기록실의 대회 스쿼드 카드는 그 카드 자체를
    다시 그려야 해서) 새로고침은 각 호출부 책임으로 남긴다."""
    from database import set_ai_player_custom_name, get_ai_player_custom_names

    def _nameable(lst):
        return [p for p in lst if p.get("id") is not None and p.get("id") >= 0]

    starter_targets = _nameable(starters)
    bench_targets = _nameable(bench)
    all_targets = starter_targets + bench_targets
    if not all_targets:
        return []
    # [2026-08 신설, 신민용 요청: "전체/주전/후보 말고 이름 변경 안 된
    # 애들만 대상으로 하는 범위도 추가해달라"] 이적/신인영입 등으로
    # 새로 들어온 선수만 마저 이름 지어주고 싶을 때, 이미 지어준
    # 선수까지 다시 훑을 필요 없게 — 지금 custom_name이 아예 없는
    # (=화면에 식별코드 그대로 뜨는) 선수만 골라 all_targets와 같은
    # 순서(주전→후보)로 별도 범위를 만든다.
    # [2026-11 성능] 선수마다 따로 조회하던 것을 한 번의 쿼리로(get_ai_player_custom_names).
    _named = get_ai_player_custom_names([p.get("id") for p in all_targets]) or {}
    unnamed_targets = [p for p in all_targets if not _named.get(p.get("id"))]

    # [2026-11 신설] 국적 범위(전체/내국인/외국인) — docstring 참고. team_country가 없으면 끈다.
    _nat_on = bool(team_country)
    _nat_of = {}
    _foreign_ids = set()
    if _nat_on:
        for p in all_targets:
            if p.get("nationality"):
                _nat_of[p.get("id")] = p.get("nationality")
        _need = [p.get("id") for p in all_targets if p.get("id") not in _nat_of]
        if _need:
            from database import get_conn as _gc_nat
            _cn = _gc_nat()
            try:
                _ph = ",".join("?" * len(_need))
                for _r in _cn.execute(f"SELECT id, nationality FROM ai_players WHERE id IN ({_ph})", _need):
                    _nat_of[_r[0]] = _r[1] or ""
                _left = [i for i in _need if i not in _nat_of]
                if _left:
                    _ph2 = ",".join("?" * len(_left))
                    for _r in _cn.execute(
                            f"SELECT id, nationality FROM ai_players_retired WHERE id IN ({_ph2})", _left):
                        _nat_of[_r[0]] = _r[1] or ""
            finally:
                _cn.close()
        for p in all_targets:
            _pid = p.get("id")
            if _is_player_foreign({"nationality": _nat_of.get(_pid, "")}, team_country):
                _foreign_ids.add(_pid)
            elif not _nat_of.get(_pid) and p.get("is_foreign"):
                _foreign_ids.add(_pid)   # 국적을 못 찾았지만 호출부가 외국인으로 표시한 경우
    _role_lists = {"all": all_targets, "starter": starter_targets,
                   "bench": bench_targets, "unnamed": unnamed_targets}

    def _filter_nat(lst, nat_key):
        if nat_key == "dom":
            return [p for p in lst if p.get("id") not in _foreign_ids]
        if nat_key == "for":
            return [p for p in lst if p.get("id") in _foreign_ids]
        return lst

    dlg = QDialog(parent)
    dlg.setWindowTitle("이름 일괄변경")
    dlg.setStyleSheet("QDialog{background:#1e1e1e;color:#ccc;}")
    dlg.setMinimumWidth(420)
    v = QVBoxLayout(dlg)

    info_lbl = QLabel(
        "쉼표(,)로 구분해 위에서부터 순서대로 이름을 지어주세요.\n"
        "예: 김병지,이을용,황선홍")
    info_lbl.setStyleSheet("color:#888;font-size:11px;")
    v.addWidget(info_lbl)

    # ── [2026-11] 국적 범위(전체/내국인/외국인) + 외국국가 — 팀 단위 화면에서만
    nat_btns = {}
    nat_list_btn = None
    if _nat_on:
        nat_row = QHBoxLayout()
        for key, label in (("all", "전체"), ("dom", "내국인"), ("for", "외국인")):
            b = QPushButton(label)
            b.setCheckable(True)
            b.setStyleSheet(_RENAME_SCOPE_BTN_STYLE)
            nat_row.addWidget(b)
            nat_btns[key] = b
        # 요약 복사처럼 누르면 바로 클립보드로 — 지금 범위의 외국인 국적을 화면 순서대로 띄어쓰기로 잇는다.
        nat_list_btn = QPushButton("📋 외국국가")
        nat_list_btn.setStyleSheet(_RENAME_SCOPE_BTN_STYLE)
        nat_list_btn.setEnabled(bool(_foreign_ids))
        nat_row.addWidget(nat_list_btn)
        nat_row.addStretch(1)
        v.addLayout(nat_row)
        nat_btns["all"].setChecked(True)

    def _cur_nat():
        return next((k for k, b in nat_btns.items() if b.isChecked()), "all")

    # ── 적용 범위(전체/주전/후보/미변경) 선택 행
    scope_row = QHBoxLayout()
    scope_btns = {}
    _scope_labels = {}
    for key, label, targets in (
        ("all", "전체", all_targets),
        ("starter", "주전", starter_targets),
        ("bench", "후보", bench_targets),
        ("unnamed", "미변경", unnamed_targets),
    ):
        _scope_labels[key] = label
        b = QPushButton(f"{label} ({len(targets)}명)")
        b.setCheckable(True)
        b.setStyleSheet(_RENAME_SCOPE_BTN_STYLE)
        b.setEnabled(bool(targets))
        scope_row.addWidget(b)
        scope_btns[key] = b
    scope_row.addStretch(1)
    v.addLayout(scope_row)

    # 기본 선택: 주전/후보가 둘 다 있으면 전체, 하나만 있으면 그쪽.
    _default_scope = ("all" if (starter_targets and bench_targets)
                       else ("starter" if starter_targets else "bench"))
    scope_btns[_default_scope].setChecked(True)

    def _pick_scope(chosen_key):
        for k, b in scope_btns.items():
            b.setChecked(k == chosen_key)
    for k, b in scope_btns.items():
        if b.isEnabled():
            b.clicked.connect(lambda _checked, kk=k: _pick_scope(kk))

    edit = QPlainTextEdit()
    edit.setPlaceholderText("김병지,이을용,황선홍, ...")
    edit.setStyleSheet(
        "QPlainTextEdit{background:#161616;color:#eee;font-size:12px;"
        "border:1px solid #333;border-radius:4px;padding:6px 8px;}"
        "QPlainTextEdit:focus{border:1px solid #4da6ff;}")
    edit.setFixedHeight(90)
    v.addWidget(edit)

    # [2026-10 신설, 신민용 리포트: "플레이어가 위에 있으면 25명 이름을 넣어도 마지막 선수가 안 바뀐다"]
    # 이름이 실제로 누구에게 들어가는지 저장 전에 보이게 — 화면 순서 그대로(플레이어 줄은 "건너뜀"으로
    # 표시만 하고 이름을 쓰지 않는다), 입력 개수와 대상 인원이 다르면 맨 위에 경고.
    _all_rows = list(starters) + list(bench)

    def _row_name(p):
        from constants import ai_player_code
        _pid = p.get("id")
        return (p.get("name") or p.get("display_name")
                or (ai_player_code(_pid) if isinstance(_pid, int) and _pid >= 0 else "-"))

    def _is_me_row(p):
        _pid = p.get("id")
        return bool(p.get("is_me")) or _pid == -1

    preview_lbl = QLabel()
    preview_lbl.setStyleSheet("color:#bbb;font-size:11px;")
    preview_lbl.setTextFormat(Qt.TextFormat.RichText)
    preview_lbl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
    preview_scroll = QScrollArea()
    preview_scroll.setWidgetResizable(True)
    preview_scroll.setFixedHeight(220)
    preview_scroll.setStyleSheet("QScrollArea{background:#161616;border:1px solid #333;border-radius:4px;}")
    preview_scroll.setWidget(preview_lbl)
    v.addWidget(preview_scroll)

    def _refresh_labels():
        _nk = _cur_nat()
        _rk = next((k for k, b in scope_btns.items() if b.isChecked()), "all")
        for k, b in scope_btns.items():
            b.setText(f"{_scope_labels[k]} ({len(_filter_nat(_role_lists[k], _nk))}명)")
        for k, b in nat_btns.items():
            _lbl = {"all": "전체", "dom": "내국인", "for": "외국인"}[k]
            b.setText(f"{_lbl} ({len(_filter_nat(_role_lists[_rk], k))}명)")

    def _refresh_preview(*_a):
        import html as _h
        _key = next((k for k, b in scope_btns.items() if b.isChecked()), "all")
        _targets = _filter_nat(_role_lists[_key], _cur_nat())
        _refresh_labels()
        _tid = [p.get("id") for p in _targets]
        _names = [n.strip() for n in edit.toPlainText().split(",") if n.strip()]
        _assign = dict(zip(_tid, _names))
        _scope_rows = {"all": _all_rows, "starter": list(starters), "bench": list(bench),
                       "unnamed": _all_rows}[_key]
        lines = []
        if _names and len(_names) != len(_targets):
            lines.append(f"<span style='color:#ffb74d;'>⚠ 이름 {len(_names)}개 / 대상 {len(_targets)}명"
                         + (f" — 뒤의 {len(_targets) - len(_names)}명은 그대로" if len(_names) < len(_targets)
                            else f" — 남는 {len(_names) - len(_targets)}개는 버림") + "</span>")
        n = 0
        for p in _scope_rows:
            if _is_me_row(p):
                lines.append(f"<span style='color:#ffe27a;'>⭐ {_h.escape(str(_row_name(p)))} — 플레이어(건너뜀)</span>")
                continue
            if p.get("id") not in _assign and p.get("id") not in _tid:
                continue          # 이 범위 대상이 아님(미변경 범위의 이미 지은 선수, 가상 선수 등)
            n += 1
            _new = _assign.get(p.get("id"))
            _arrow = (f" → <b style='color:#8fd18f;'>{_h.escape(_new)}</b>" if _new
                      else " <span style='color:#666;'>(그대로)</span>")
            _ntag = (f" <span style='color:#FF7F00;'>[{_h.escape(_nat_of.get(p.get('id'), '') or '외국인')}]</span>"
                     if p.get("id") in _foreign_ids else "")
            lines.append(f"{n}. {_h.escape(str(_row_name(p)))}{_ntag}{_arrow}")
        preview_lbl.setText("<br>".join(lines) if lines else "<span style='color:#666;'>대상 없음</span>")

    edit.textChanged.connect(_refresh_preview)
    for _b in scope_btns.values():
        _b.clicked.connect(_refresh_preview)

    def _pick_nat(chosen_key):
        for k, b in nat_btns.items():
            b.setChecked(k == chosen_key)
        _refresh_preview()
    for k, b in nat_btns.items():
        b.clicked.connect(lambda _checked, kk=k: _pick_nat(kk))
    if nat_list_btn is not None:
        def _copy_nat_list():
            _rk = next((k for k, b in scope_btns.items() if b.isChecked()), "all")
            _txt = " ".join(_nat_of.get(p.get("id"), "") or "?"
                            for p in _filter_nat(_role_lists[_rk], "for"))
            if not _txt:
                return
            QGuiApplication.clipboard().setText(_txt)
            nat_list_btn.setText("✅ 복사됨")
            from PyQt6.QtCore import QTimer

            def _reset():
                try:
                    nat_list_btn.setText("📋 외국국가")
                except RuntimeError:      # 1.2초 안에 창을 닫아 버튼이 지워진 경우
                    pass
            QTimer.singleShot(1200, _reset)
        nat_list_btn.clicked.connect(_copy_nat_list)
    _refresh_preview()

    btn_row = QHBoxLayout()
    save_btn = QPushButton("저장")
    save_btn.setStyleSheet(
        "background:#2d4a6b;color:#eee;border:1px solid #4a7ab0;"
        "border-radius:4px;padding:6px 14px;")
    cancel_btn = QPushButton("취소")
    cancel_btn.setStyleSheet(
        "background:#2a2a2a;color:#ccc;border:1px solid #444;"
        "border-radius:4px;padding:6px 14px;")
    btn_row.addStretch(1)
    btn_row.addWidget(cancel_btn)
    btn_row.addWidget(save_btn)
    v.addLayout(btn_row)
    # [2026-12-12] defer_browser: 세계 축구 기록실은 지금 다시 그리지 않고 그 창으로 돌아갈 때(게임 모드 명단에서 부를 때)
    _apply = (lambda _t, _n: _bulk_rename_apply(_t, _n, defer_browser=True)) if defer_browser else _bulk_rename_apply

    # [2026-12-12 신민용 요청: "세계 축구 기록실 이름 일괄변경에서 이름을 바꾸면 창이 꺼지는데, 닫기 전까진
    # 안 꺼지게"] keep_open이면 저장해도 창이 남는다 — 저장할 때마다 DB 저장·다른 화면 반영(_apply)을
    # 바로 하고 on_saved(이번에 바뀐 쌍)로 호출부 화면도 다시 그린다. 입력칸은 비우고 미리보기·범위 인원은
    # 새 이름 기준으로 다시 계산. 반환값은 창을 닫을 때까지 바뀐 쌍 전부.
    _all_changed = []
    status_lbl = None
    if keep_open:
        cancel_btn.setText("닫기")
        status_lbl = QLabel("")
        status_lbl.setStyleSheet("color:#8fd18f;font-size:11px;")
        btn_row.insertWidget(0, status_lbl)

        def _save_keep():
            nonlocal unnamed_targets
            _rk = next((k for k, b in scope_btns.items() if b.isChecked()), "all")
            _names = [n.strip() for n in edit.toPlainText().split(",") if n.strip()]
            _batch = _apply(_filter_nat(_role_lists[_rk], _cur_nat()), _names)
            if not _batch:
                status_lbl.setText("바뀐 이름이 없습니다")
                return
            _all_changed.extend(_batch)
            _new = dict(_batch)
            for p in _all_rows:
                if p.get("id") in _new:
                    p["name"] = _new[p.get("id")]
                    if "display_name" in p:
                        p["display_name"] = _new[p.get("id")]
                    _named[p.get("id")] = _new[p.get("id")]
            unnamed_targets = [p for p in all_targets if not _named.get(p.get("id"))]
            _role_lists["unnamed"] = unnamed_targets
            scope_btns["unnamed"].setEnabled(bool(unnamed_targets))
            edit.blockSignals(True)
            edit.clear()
            edit.blockSignals(False)
            _refresh_preview()
            status_lbl.setText(f"✅ {len(_batch)}명 저장됨")
            if on_saved is not None:
                try:
                    on_saved(_batch)
                except Exception as _e:
                    print("[이름 일괄변경] 화면 갱신 실패(건너뜀):", _e, flush=True)
        save_btn.clicked.connect(_save_keep)
        cancel_btn.clicked.connect(dlg.accept)
    else:
        save_btn.clicked.connect(dlg.accept)
        cancel_btn.clicked.connect(dlg.reject)

    # [2026-09 신설, 신민용 리포트: "이름 짓고 엔터 누르면 지금은 한 칸
    # 아래로 가는데, 엔터 누르면 저장하기가 눌린 것처럼 만들어줘"]
    # QPlainTextEdit는 Enter를 기본적으로 줄바꿈으로 먹어버려서(위
    # 개별 이름변경 QLineEdit 다이얼로그들과 달리) 다이얼로그 기본
    # accept 단축키가 안 먹는다 — installEventFilter로 Enter/Return을
    # 가로채 save_btn을 직접 누른 것처럼 만든다(Shift+Enter는 예외로
    # 남겨둬, 혹시 여러 줄로 나눠 적고 싶을 때는 그대로 줄바꿈되게).
    class _EnterClicksSave(QObject):
        def __init__(self, btn, parent=None):
            super().__init__(parent)
            self._btn = btn

        def eventFilter(self, obj, ev):
            if ev.type() == QEvent.Type.KeyPress:
                if ev.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (
                        ev.modifiers() & Qt.KeyboardModifier.ShiftModifier):
                    if self._btn.isEnabled():
                        self._btn.click()
                    return True
            return False

    _enter_to_save_filter = _EnterClicksSave(save_btn, dlg)
    edit.installEventFilter(_enter_to_save_filter)

    _accepted = dlg.exec() == QDialog.DialogCode.Accepted
    _text = edit.toPlainText()
    # [누수수정, 기존 개별 이름변경 다이얼로그와 동일한 이유] 부모(parent)가
    # 있는 QDialog는 파이썬 참조가 사라져도 C++ 객체가 부모에 매달려
    # 계속 살아남는다 — 다 쓴 즉시 삭제 예약.
    dlg.deleteLater()
    if keep_open:
        return _all_changed
    if not _accepted:
        return []

    scope_key = next((k for k, b in scope_btns.items() if b.isChecked()), "all")
    target_list = _filter_nat(_role_lists[scope_key], _cur_nat())
    names = [n.strip() for n in _text.split(",") if n.strip()]
    return _apply(target_list, names)


def _bulk_rename_apply(target_list, names, defer_browser=False):
    """이름 일괄변경 저장 + 열린 화면 반영 — 바뀐 (player_id, new_name) 쌍 리스트.
    defer_browser: 열린 세계 축구 기록실은 지금 다시 그리지 않고 그 창이 다시 활성화될 때 반영."""
    from database import set_ai_player_custom_name
    changed = []
    for pl, new_name in zip(target_list, names):
        pid = pl.get("id")
        set_ai_player_custom_name(pid, new_name)
        changed.append((pid, new_name))

    if changed:
        global _ovr_cache_invalidated
        _ovr_cache_invalidated = True
        for pid, new_name in changed:
            apply_custom_name_live(pid, new_name)
        # [2026-08 신설] 세계 축구 기록실이 지금 열려 있으면 그쪽 목록/
        # 상세 패널도 즉시 반영 — _open_rename_dialog(개별 이름변경)가
        # 이미 쓰는 것과 같은 경로. 여러 명이라 순환import 우려 없이
        # 함수 지역 import로 한 번만 가져온다.
        # [2026-10 성능] 사람마다 기록실 창을 갱신하던 것(26명이면 역대 개인상 26번 재조회)을 마지막에 한 번만.
        try:
            from ui.world_browser_window import apply_custom_names_live_to_browser, queue_renames_for_browser
            (queue_renames_for_browser if defer_browser else apply_custom_names_live_to_browser)(
                [pid for pid, _new_name in changed])
        except Exception:
            pass
    return changed


# ─────────────────────────────────────────────
# 메인 위젯
# ─────────────────────────────────────────────

_CTX_STYLE = {
    "league":    ("color:#66ff99;", "⚽"),
    "intl_main": ("color:#ffaa33;", "🌍"),   # 월드컵/대륙컵 본선
    "intl_qual": ("color:#ff6666;", "🌍"),   # 그 외 국대(예선 등)
    # [2026-08 v3.3 수정, 신민용 리포트: "챔스/유로파/컨퍼런스/슈퍼컵이
    # 다 'cl'로 뭉뚱그려져서 챔스 색만 나온다"] center_panel.py 주간
    # 일정 카드에 이미 적용된 cl_kind별 배색(챔피언스=블루/유로파=오렌지/
    # 컨퍼런스=진초록+연두/슈퍼컵=골드)과 동일하게 맞춘다.
    "champions": ("color:#4466ff;", "🏆"),
    "europa":    ("color:#ff7700;", "🥈"),
    "conference":("color:#215131;", "🥉"),
    "super_cup": ("color:#ffd700;", "⭐"),
    "cwc":       ("color:#66d9ff;", "🌐"),
    "cup":       ("color:#c48aff;", "🎖️"),
    "lower_cup": ("color:#00A6A6;", "🎗️"),
}

# actBtn과 동일한 다크 박스 스타일
_BOX_STYLE  = "background:#2a2a2a;border:1px solid #444;border-radius:4px;padding:4px 8px;"
_LABEL_STYLE = f"color:#cccccc;font-size:11px;{_BOX_STYLE}"
_HINT_STYLE  = "color:#555;font-size:9px;"
# [2026-08 신설] 리그명 표시줄 좌우 "이름 일괄변경" 버튼 — 기존 다크 박스
# 계열(_BOX_STYLE)과 톤은 맞추되 버튼임을 알 수 있게 hover를 추가한다.
_RENAME_BTN_STYLE = (
    "QPushButton{background:#2a2a2a;color:#cccccc;border:1px solid #444444;"
    "border-radius:4px;padding:4px 8px;font-size:10px;}"
    "QPushButton:hover{background:#383838;border:1px solid #777777;}")

class FormationWidget(QWidget):
    def __init__(self):
        super().__init__()
        self._last_ctx = None
        self._opp_teams = []
        # [최적화] load_my_team 캐시: (team_id, intl_nat) → (formation, players)
        # refresh()마다 동일 팀을 재쿼리하지 않도록 캐시. team_id/intl_nat 변경 시 자동 갱신.
        self._my_team_cache: dict = {}   # {(team_id, intl_nat, sig): (formation, players, roster, starter_ids)}
        self._my_team_cache_key = None   # 마지막으로 로드한 캐시 키

        self.setStyleSheet("background:transparent;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 0)
        lay.setSpacing(4)

        # ── 0행: 대회 필터 버튼(2026-08 v3.3 신설, 신민용 요청: "리그랑
        # 챔스가 겹치는 주엔 리그를 보고 싶을 때도 있는데, 1주 단위로
        # 돌리면 챔스 처리하는 동안 리그를 확인할 방법이 없다 — 우측에
        # 필터를 만들어서 필터에 따라 다른 게 뜨게 해달라") 이번 주 내가
        # 동시에 걸쳐 있는 대회가 여러 개면(예: 리그+챔스) 이 줄에 버튼이
        # 여러 개 뜨고, 하나뿐이면(겹치는 대회가 없으면) 아예 숨겨서 예전과
        # 화면이 동일하게 유지된다. center_panel.py가 넘겨주는 options
        # (label, context) 목록 그대로 버튼화 — 실제 대회 판정/그날 상대가
        # 누구인지는 여전히 center_panel이 계산해서 넘겨주고, 여긴 그 중
        # "지금 화면에 보여줄 것"만 고르는 순수 표시 필터다(경기 진행 자체엔
        # 영향 없음 — 어떤 대회 경기를 실제로 뛰는지는 일정이 그대로 정함).
        self._filter_row_w = QWidget()
        self._filter_row = QHBoxLayout(self._filter_row_w)
        self._filter_row.setContentsMargins(0, 0, 0, 0)
        self._filter_row.setSpacing(4)
        self._filter_row.addStretch()   # 버튼들을 우측으로 몰아서 배치
        self._filter_row_w.setVisible(False)
        lay.addWidget(self._filter_row_w)
        self._filter_btns = []   # [(QPushButton, context_dict), ...]
        self._filter_team_id = None
        self._filter_manager_rel = 50
        self._filter_context = None
        self._filter_year = None

        # ── 1행: 대회명 구분선 (에이전트/은퇴 버튼과 캔버스 사이)
        # [2026-08 신설, 신민용 요청: "이 리그명 줄 좌우에 이름 일괄변경
        # 버튼을 만들어서 좌측은 우리팀, 우측은 상대팀 이름을 쉼표로
        # 구분해 한 번에 바꾸고 싶다"] 이전엔 lay에 lbl_ctx 하나만 바로
        # 얹었는데, 그 좌우에 버튼을 하나씩 놓으려면 가로 레이아웃으로
        # 감싸야 한다. lbl_ctx 자체의 폭/정렬/스타일은 그대로 유지.
        ctx_row = QHBoxLayout()
        ctx_row.setSpacing(4)

        self.btn_rename_my = QPushButton("✏ 우리팀 이름")
        self.btn_rename_my.setStyleSheet(_RENAME_BTN_STYLE)
        self.btn_rename_my.clicked.connect(lambda: self._open_bulk_rename_for_panel(self._my_panel))
        ctx_row.addWidget(self.btn_rename_my)

        self.lbl_ctx = QLabel()
        self.lbl_ctx.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_ctx.setStyleSheet(
            f"color:#aaffaa;font-size:11px;font-weight:bold;{_BOX_STYLE}")
        self.lbl_ctx.setFixedHeight(26)
        ctx_row.addWidget(self.lbl_ctx, 1)

        self.btn_rename_opp = QPushButton("✏ 상대팀 이름")
        self.btn_rename_opp.setStyleSheet(_RENAME_BTN_STYLE)
        self.btn_rename_opp.clicked.connect(lambda: self._open_bulk_rename_for_panel(self._opp_panel))
        ctx_row.addWidget(self.btn_rename_opp)

        lay.addLayout(ctx_row)

        # ── 2행: 내 팀 정보(좌) + 상대팀 콤보+복사버튼(우)
        # [2026-08 버그수정, 신민용 리포트: "타팀 선택지 UI가 중간을 넘어가
        # 지저분해 보인다"] 예전엔 lbl_my(5) / combo(5) / copy_squad_btn(0)를
        # 한 줄에 나란히 놓았다. 문제는 바로 아래 3행(split)이 my_panel(5) /
        # 구분선 / opp_panel(5) 딱 2칸으로 절반씩 나뉘는데, 이 정보 줄은
        # 폭을 차지하는 위젯이 3개(copy_squad_btn까지)라 5:5:0 스트레치로
        # 나눠도 "5 스트레치 몫"의 절대폭이 copy_squad_btn 폭만큼 줄어든다.
        # 그 결과 lbl_my/combo 경계가 실제 화면 중앙(=my_panel/opp_panel
        # 경계)보다 왼쪽으로 밀리고, combo 오른쪽엔 copy_squad_btn 앞까지
        # 붕 뜬 빈 공간이 생겨 "선택 상자가 중앙을 넘어와 있고 그 옆은
        # 텅 비어 지저분한" 모양이 됐다.
        # 수정: copy_squad_btn을 lbl_my와 같은 줄의 "5 스트레치" 경쟁에서
        # 아예 빼고, combo와 한 묶음(sub-layout)으로 오른쪽 5칸 안에
        # 같이 넣는다. 이러면 lbl_my(5) : [combo+버튼](5) 비율이 정확히
        # my_panel(5) : opp_panel(5)과 같아져 아래 캔버스와 폭이 그대로
        # 맞물리고, combo는 그 5칸 안에서 남는 공간을 전부 채워 늘어나며
        # 버튼은 그 오른쪽 끝에 딱 붙는다.
        info_row = QHBoxLayout()
        info_row.setSpacing(6)
        lay.addLayout(info_row)

        self.lbl_my = QLabel("내 팀")
        self.lbl_my.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_my.setStyleSheet(
            f"color:#ffcc00;font-size:11px;font-weight:bold;{_BOX_STYLE}")
        self.lbl_my.setFixedHeight(26)
        info_row.addWidget(self.lbl_my, 5)

        self.combo = QComboBox()
        self.combo.setFixedHeight(26)
        self.combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.combo.setStyleSheet(
            "QComboBox{background:#2a2a2a;color:#cccccc;border:1px solid #444;"
            "border-radius:4px;padding:2px 8px;font-size:11px;}"
            "QComboBox:hover{border:1px solid #888;background:#383838;}"
            "QComboBox::drop-down{border:none;width:18px;}"
            "QComboBox QAbstractItemView{background:#1e1e1e;color:#ccc;"
            "selection-background-color:#3a6a3a;border:1px solid #444;outline:none;}")
        self.combo.currentIndexChanged.connect(self._on_opp_select)

        # [2026-08 신설, 신민용 요청: "포메이션 우측 위에 복사하기 버튼을
        # 만들건데, 누르면 이 당시 주전/후보 선수 기록들을 위에서부터
        # 순서대로 한 번에 복사할 수 있어야 한다"] 세계 기록실 선수 검색의
        # "📋 기록 복사"(_format_player_history_text)와 완전히 같은 포맷을
        # 선수마다 반복 적용해 이어붙인다 — _on_copy_squad_clicked 참고.
        self.copy_squad_btn = QPushButton("📋 스쿼드 기록 복사")
        self.copy_squad_btn.setFixedHeight(26)
        self.copy_squad_btn.setToolTip(
            "지금 내 팀 스쿼드(주전→후보 순) 전원의 선수 기록을 세계 기록실과 같은 포맷으로 한 번에 복사합니다")
        self.copy_squad_btn.setStyleSheet(
            "QPushButton{background:#2a2a2a;color:#cccccc;border:1px solid #444;"
            "border-radius:4px;padding:2px 10px;font-size:11px;}"
            "QPushButton:hover{border:1px solid #888;background:#383838;}")
        self.copy_squad_btn.clicked.connect(self._on_copy_squad_clicked)

        opp_box = QHBoxLayout()
        opp_box.setSpacing(6)
        opp_box.addWidget(self.combo, 1)
        opp_box.addWidget(self.copy_squad_btn, 0)
        info_row.addLayout(opp_box, 5)

        # ── 3행: 캔버스(절반 크기) + 전체 명단 패널, 좌우
        # [2026-08 신설, 신민용 요청: "본선 11명 말고 전체 선수 명단도
        # 봐야 하고, 그러려면 포메이션 캔버스 크기를 절반으로 줄여야
        # 한다"] 캔버스를 직접 넣는 대신 _TeamPanel(캔버스+명단 세로 묶음)
        # 을 넣는다 — 기존에 self._my_canvas/self._opp_canvas를 참조하던
        # 코드는 그대로 두기 위해 별칭(alias)으로 canvas를 그대로 연결.
        split = QHBoxLayout()
        split.setSpacing(4)
        lay.addLayout(split)

        self._my_panel  = _TeamPanel(is_opponent=False)
        self._my_canvas = self._my_panel.canvas
        split.addWidget(self._my_panel, 5)

        div = QFrame()
        div.setFrameShape(QFrame.Shape.VLine)
        div.setStyleSheet("QFrame{color:#333;}")
        split.addWidget(div)

        self._opp_panel  = _TeamPanel(is_opponent=True)
        self._opp_canvas = self._opp_panel.canvas
        split.addWidget(self._opp_panel, 5)

        # [2026-08 신설, 신민용 요청: 선수 팝업 파란 하이라이트 + WASD
        # 선수/팀 전환] 양쪽 패널이 서로를 찾아갈 수 있게(A/D 키) 이제야
        # 둘 다 만들어졌으니 서로 참조를 심어준다. my_panel/opp_panel은
        # 기존 _my_panel/_opp_panel과 같은 객체를 가리키는 공개 별칭 —
        # PlayerStatPopup 등 다른 클래스에서 "private" 언더스코어 속성에
        # 직접 접근하지 않도록 이름만 하나 더 둔다.
        self._my_panel.nav = self
        self._opp_panel.nav = self
        self.my_panel = self._my_panel
        self.opp_panel = self._opp_panel
        self._active_popup = None   # 지금 열려 있는 PlayerStatPopup(없으면 None)
        self._active_panel = None   # 그 팝업이 속한 _TeamPanel(하이라이트 정리용)
        self._world_browser_win = None  # [2026-08 신설] 선수 클릭 시 여는 세계 기록실 창(재사용용)

        # 힌트 바
        # [2026-08 신설, 난이도 시스템] 어려움 난이도에선 클릭해도 스탯이
        # 안 뜨므로("그냥 포메이션만 표시") 안내 문구도 그에 맞게 바꾼다
        # — 안 그러면 "클릭 → 스탯"이라고 해놓고 아무 반응이 없어 버그처럼
        # 보일 수 있다.
        # [2026-08 수정, 신민용 요청] 어려움 모드에서도 이제 클릭하면
        # 신원(이름/포지션/나이/국적)은 뜬다 — 힌트 문구도 그에 맞춰 수정.
        _hint_text = "클릭 → 신원만 표시" if is_hard_mode() else "클릭 → 스탯"
        hint_bar = QHBoxLayout()
        lh = QLabel(_hint_text); lh.setStyleSheet(_HINT_STYLE)
        rh = QLabel(_hint_text); rh.setStyleSheet(_HINT_STYLE)
        rh.setAlignment(Qt.AlignmentFlag.AlignRight)
        hint_bar.addWidget(lh); hint_bar.addStretch(); hint_bar.addWidget(rh)
        lay.addLayout(hint_bar)

    def load_team(self, team_id, context: dict = None, options: list = None, manager_rel: int = 50,
                  year=None):
        """options: [(label, context_dict_or_None), ...] — center_panel.py가
        "이번 주 내가 걸쳐 있는 모든 대회"를 순서대로 넘겨준다(예: 리그+챔스가
        겹치는 주엔 [("리그", None), ("챔피언스", {...})]). 2개 이상이면
        필터 버튼을 보여주고, context는 그 중 "지금 자동으로 골라진 기본
        선택"(예전 동작과 동일하게 우선순위상 가장 중요한 대회)이다."""
        self._filter_team_id = team_id
        self._filter_manager_rel = manager_rel
        self._filter_context = context
        self._filter_year = year
        self._build_filter_row(options or [], context)
        self._apply_context(team_id, context, manager_rel, year)

    def refresh_now(self):
        """[2026-08 신설, 신민용 요청: "이름 변경했는데 실시간으로 반영이
        안 되고 나갔다 들어와야 바뀐다"] _ovr_cache_invalidated 플래그를
        세워두는 것만으로는 부족하다 — 이 플래그는 "다음에 누가
        load_my_team()을 부르면 그때 캐시를 비워라"는 예약일 뿐이라,
        포메이션 화면이 이미 화면에 떠 있는 동안엔 아무도 다시 그
        메서드를 안 불러서(주 진행 등 다른 트리거가 있어야 함) 반영이
        미뤄졌다. 지금 로드돼 있던 team_id/context/manager_rel 그대로
        _apply_context를 즉시 재호출해서(캐시는 호출부가 이미 무효화해둔
        상태이므로 자동으로 DB에서 새로 읽는다) 화면에 바로 반영한다."""
        if self._filter_team_id is not None:
            self._apply_context(self._filter_team_id, self._filter_context,
                                self._filter_manager_rel, self._filter_year)

    def _build_filter_row(self, options: list, active_context: dict):
        # 기존 버튼 정리
        # [2026-08 버그수정, 신민용 리포트+스크린샷: "국가대표 나라 선택에서
        # 선택하면 흰색 작은 창이 여러 개 와라락 떴다가 사라진다"]
        # 예전엔 여기서 btn.setParent(None)만 하고 끝냈다. Qt에서 부모가
        # 없는 위젯은 그 자체로 "최상위 창"이라, 이 버튼들이 삭제되지 않고
        # 화면 밖에 창 후보로 계속 살아남았다(재사용하지도 않으므로 누수이기도
        # 했다). 그리고 이 함수는 대표팀 관련 컨텍스트가 늘어날 때 —
        # 즉 국가대표를 선택한 직후 refresh 흐름에서 — 옵션이 2개 이상이
        # 되면서 바로 호출된다. 그때 모달이 닫히며 Qt가 최상위 창 목록을
        # 다시 훑는 타이밍과 겹쳐, 이 유령 버튼들이 잠깐 진짜 창으로 그려진
        # 것으로 보인다(스크린샷의 작은 흰 창 크기·개수가 이 필터 버튼과
        # 일치한다 — QPushButton 기본 크기에 타이틀바만 붙은 모습).
        # 부모를 떼지 않고(=한순간도 최상위 창이 되지 않게) 숨긴 뒤 바로
        # 삭제 예약한다. 어차피 아래에서 전부 새로 만들므로 재사용 대상이
        # 아니다.
        for btn, _ctx in self._filter_btns:
            btn.hide()
            btn.deleteLater()
        self._filter_btns = []
        if len(options) < 2:
            self._filter_row_w.setVisible(False)
            return
        self._filter_row_w.setVisible(True)
        for label, ctx in options:
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setObjectName("fmFilterBtn")
            btn.setStyleSheet("""
                QPushButton#fmFilterBtn {
                    background-color:#2a2a2a; color:#888888; border:1px solid #444444;
                    padding:3px 10px; border-radius:4px; font-size:11px;
                }
                QPushButton#fmFilterBtn:hover { border:1px solid #777777; color:#bbbbbb; }
                QPushButton#fmFilterBtn:checked {
                    background-color:#2d5a2d; color:#ffffff; border:1px solid #4caf50;
                    font-weight:bold;
                }
            """)
            btn.setChecked(repr(ctx) == repr(active_context))
            btn.clicked.connect(lambda _checked, c=ctx: self._on_filter_clicked(c))
            self._filter_row.addWidget(btn)
            self._filter_btns.append((btn, ctx))

    def _on_filter_clicked(self, context):
        for btn, ctx in self._filter_btns:
            btn.setChecked(ctx is context or repr(ctx) == repr(context))
        self._apply_context(self._filter_team_id, context, self._filter_manager_rel, self._filter_year)

    def _apply_context(self, team_id, context: dict = None, manager_rel: int = 50, year=None):
        is_intl = bool(context and context.get("intl"))
        my_nat  = context.get("my_nat", "") if is_intl else ""

        # ── 내 팀 캔버스 (국제전이면 국가대표 모드)
        # [2026-08 신설] context["tournament_id"]를 그대로 실어 보내서
        # load_my_team이 나를 뺀 25명도 대회 내내 고정된 명단을 쓰게 한다.
        _tid = context.get("tournament_id") if is_intl and context else None
        self._my_canvas.load_my_team(team_id, intl_nat=my_nat, tournament_id=_tid)
        self._ctx_tournament_id = _tid
        self._my_panel.manager = (self._resolve_manager(country=my_nat, tournament_id=_tid)
                                  if is_intl else self._resolve_manager(team_id=team_id))
        self._my_panel.assistant = (self._resolve_assistant(country=my_nat, tournament_id=_tid)
                                    if is_intl else self._resolve_assistant(team_id=team_id))
        self._my_panel.refresh_roster()

        # ── 좌측 레이블: 국제전 → 국가명+OVR / 리그 → 팀명+OVR
        # [2026-08 신설, 난이도 시스템] 어려움 난이도는 "평균 OVR 76" 같은
        # 수치를 아예 안 붙인다(신민용 확정).
        # [2026-08 수정, 신민용 요청: "국대 팀 전체 OVR은 계산치(케미
        # 반영)로 가고 실제 명단은 진짜 잘하는 선수들로"] 국제전이면
        # load_my_team이 채워둔 _intl_formula_ovr(계산치)을 쓰고, club
        # 매치면 기존대로 실제 로스터 평균(_calc_avg_ovr)을 쓴다.
        # [2026-09 재수정, 신민용 확정: "메인 화면 아래 OVR도 이제 선수들
        # 합으로 떠야 한다 — 저런 식으로 정하면 안 된다"] 위 2026-08
        # "계산치(케미)" 방침을 되돌린다. 국대 전력값 자체가 이미 선수
        # OVR 기반(database.get_country_best_xi_ovr)으로 바뀌어 별도
        # 계산치를 둘 이유가 없어졌고, 화면에 그려진 선발 11명과 헤더
        # 숫자가 달라 보이는 게 오히려 혼란이었다 — 클럽과 똑같이 지금
        # 캔버스에 올라간 선발(나 포함) 평균을 쓴다.
        my_avg = self._my_canvas._calc_avg_ovr(ndigits=1)
        _ovr_suffix = "" if is_hard_mode() else f"  |  평균 OVR {my_avg:.1f}"
        if is_intl:
            # 국가 flag + 국가명 표시
            conn = get_conn()
            crow = conn.execute(
                "SELECT flag FROM countries WHERE name=?", (my_nat,)).fetchone()
            conn.close()
            flag = (crow["flag"] + " ") if crow and crow["flag"] else ""
            self.lbl_my.setText(f"{flag}{my_nat}{_ovr_suffix}")
            self.lbl_my.setStyleSheet("color:#ffd700;font-weight:bold;")  # 금색으로 강조
        else:
            conn = get_conn()
            trow = conn.execute("SELECT name FROM teams WHERE id=?", (team_id,)).fetchone()
            conn.close()
            team_name = trow["name"] if trow else ""
            self.lbl_my.setText(f"내 팀: {team_name}{_ovr_suffix}")
            self.lbl_my.setStyleSheet("color:#ffd700;font-weight:bold;")

        # ── 컨텍스트 레이블 (대회명 표시줄)
        if context:
            if context.get("intl"):
                # [2026-07 색상 규칙 개편] 국대 경기도 월드컵/대륙컵 본선(주황)과
                # 그 외(예선 등, 빨강)를 구분한다 — center_panel/schedule_window와
                # 동일한 규칙.
                kind = "intl_main" if context.get("kind") in ("world", "continent") else "intl_qual"
            elif context.get("cl"):
                # [2026-08 v3.3 수정] cl_kind(champions/europa/conference/
                # super_cup)별로 색을 분리 — center_panel 주간 일정 카드와
                # 동일한 배색 기준.
                kind = context.get("cl_kind", "champions")
            elif context.get("cwc"):
                kind = "cwc"
            elif context.get("cup"):
                kind = "cup"
            elif context.get("lower_cup"):
                kind = "lower_cup"
            else:
                kind = "league"
        else:
            kind = "league"
        style, icon = _CTX_STYLE.get(kind, _CTX_STYLE["league"])
        lname = context.get("league_name", "") if context else ""
        stage = context.get("stage_ko", "") if context else ""
        if not lname:
            conn = get_conn()
            row = conn.execute(
                "SELECT l.name FROM teams t JOIN leagues l ON t.league_id=l.id WHERE t.id=?",
                (team_id,)).fetchone()
            conn.close()
            lname = row["name"] if row else "리그"
        # [2026-10 신설, 신민용 요청: "프리미어리그 (잉글랜드 1부) 이런 식으로"]
        # 리그 경기 표시줄에만 국가·부를 덧붙인다(컵·대륙대회·국대는 그대로).
        # 지금 내 팀이 속한 리그와 이름이 같을 때만 붙여 다른 대회 이름에
        # 엉뚱한 국가·부가 붙지 않게 한다.
        if kind == "league" and team_id:
            conn = get_conn()
            lrow = conn.execute(
                "SELECT l.name AS lname, l.tier AS tier, c.name AS cname "
                "FROM teams t JOIN leagues l ON t.league_id=l.id "
                "JOIN countries c ON c.id=l.country_id WHERE t.id=?",
                (team_id,)).fetchone()
            conn.close()
            if lrow and lrow["lname"] == lname and lrow["cname"] and lrow["tier"]:
                lname = f"{lname} ({lrow['cname']} {lrow['tier']}부)"
        txt = f"{icon} {lname}"
        if stage: txt += f"  {stage}"
        self.lbl_ctx.setText(txt)
        self.lbl_ctx.setStyleSheet(
            f"{style}font-size:11px;font-weight:bold;{_BOX_STYLE}")

        # ── 상대팀 목록 (캐시)
        # [버그수정] 캐시 키에 league_id 포함: 승강 후 같은 team_id라도
        #   리그가 바뀌면 상대팀 목록을 새로 조회한다.
        # [2026-08 버그수정, 신민용 리포트: "52→1주 승강전이 반영 안 되고
        # 나갔다 들어와야 한다 — 인천이 강등됐는데 상대팀 목록에 그대로
        # 남아있고 주전 6명/후보 17명처럼 깨져 보인다"] 위 league_id
        # 캐시키는 "내 팀"의 리그가 바뀔 때만 걸린다 — 상대팀 목록에 있는
        # '다른' 팀(예: 인천)이 승강했을 땐 내 team_id/league_id는 그대로
        # 라 캐시가 전혀 안 깨졌다. 그 결과 _opp_teams가 승강 이전 스냅샷
        # 그대로 남고, 그 안의 선수 명단(players)도 예전 것이라 새로
        # 강등된 팀의 실제(라이브) 스쿼드와 어긋나 슬롯 배정이 깨졌다
        # (starter 산정에 쓰는 raw_players는 이 스냅샷, 명단 패널은
        # _full_squad_for_team으로 매번 라이브 조회라 서로 안 맞음).
        # year를 캐시키에 추가하면, 52→1주 전환(연도가 바뀌는) 시점의
        # 첫 refresh에서 무조건 캐시가 깨져 상대팀 목록 전체를 다시
        # 조회한다 — 매주 바뀌는 값이 아니라 딱 그 전환 시점 한 번만
        # 걸리므로 불필요한 재조회도 없다. _fill_combo()가 재조회 후
        # setCurrentIndex(0)으로 항상 첫 팀을 선택하므로, 강등된 팀이
        # 선택돼 있었다면 자동으로 새 목록의 맨 위 팀으로 바뀐다(요청한
        # 동작 그대로 — 별도 코드 불필요).
        _cur_league_id = 0
        if not (context and (context.get("intl") or context.get("cl") or context.get("cwc"))):
            try:
                _cl = get_conn()
                _lr = _cl.execute("SELECT league_id FROM teams WHERE id=?", (team_id,)).fetchone()
                _cl.close()
                _cur_league_id = _lr["league_id"] if _lr else 0
            except Exception:
                _cur_league_id = 0
        ctx_key = (team_id, repr(context), _cur_league_id, year)
        if ctx_key != self._last_ctx:
            self._last_ctx = ctx_key
            self._opp_teams = self._resolve_opponents(team_id, context)
            self._fill_combo()

    def _resolve_opponents(self, team_id, context):
        if context and context.get("intl"):
            tid   = context["tournament_id"]
            nat   = context.get("my_nat", "")
            stage = context.get("stage", "group")
            week  = context.get("week", 0)
            grp   = context.get("grp", "")
            if stage != "group":
                # 플레이오프/토너먼트: 이번 주 상대 1팀만
                res = _fetch_intl_ko_opp(tid, nat, week)
                if res: return res
            # 조별리그: 내 그룹(grp)에 있는 팀만
            return _fetch_intl_opponents(tid, nat, grp=grp or None)
        elif context and context.get("cl"):
            # [2026-08 v3.3 버그수정, 신민용 리포트: "챔스랑 리그가 겹치면
            # 우측 포메이션이 바뀌는데, 유로파/컨퍼런스/슈퍼컵도 마찬가지로
            # 일정에 맞게 상대가 떠야 한다"] 예전엔 cl_kind와 무관하게
            # 무조건 챔피언스리그 테이블(cl_entries/cl_matches)만 조회해서,
            # 실제로는 유로파/컨퍼런스/슈퍼컵 경기인데도 챔스 데이터를
            # 잘못 보여주거나(우연히 tournament_id가 겹치면) 빈 목록이
            # 떴다. cl_kind로 올바른 테이블 접두사를 골라서 조회한다.
            cl_kind = context.get("cl_kind", "champions")
            prefix  = _CLUB_COMP_PREFIX.get(cl_kind, "cl")
            tid   = context["tournament_id"]
            stage = context.get("stage", "group")
            week  = context.get("week", 0)
            grp   = context.get("grp", "")
            if stage != "group" or prefix == "sc":
                # 토너먼트/스위스리그 페이즈(유로파·컨퍼런스는 애초에
                # "group"이 아니라 "league"로 넘어옴)나 슈퍼컵(조별리그
                # 자체가 없음): 이번 주 상대 1팀만.
                res = _fetch_club_ko_opp(prefix, tid, team_id, week)
                if res: return res
            # 챔피언스리그의 실제 조별리그 단계: 내 조에 있는 팀만.
            return _fetch_club_group_opponents(prefix, tid, team_id, grp=grp or None)
        elif context and context.get("cwc"):
            tid   = context["tournament_id"]
            stage = context.get("stage", "group")
            week  = context.get("week", 0)
            grp   = context.get("grp", "")
            if stage != "group":
                res = _fetch_cwc_ko_opp(tid, team_id, week)
                if res: return res
            return _fetch_cwc_opponents(tid, team_id, grp=grp or None)
        elif context and context.get("cup"):
            # [2026-08 v3.3 신설] 예전엔 국내컵 context 분기 자체가 없어서
            # else(리그 상대팀) 폴백으로 빠져 엉뚱한(내 리그) 상대팀 목록이
            # 떴다 — 국내컵은 조별리그가 없는 순수 토너먼트라 항상 이번 주
            # 상대 1팀만 보여준다.
            tid  = context["tournament_id"]
            week = context.get("week", 0)
            return _fetch_cup_ko_opp(tid, team_id, week) or []
        elif context and context.get("lower_cup"):
            # 3부/4부 국내컵도 국내컵과 동일하게 조별리그 없는 순수
            # 토너먼트라 항상 이번 주 상대 1팀만 보여준다.
            tid  = context["tournament_id"]
            week = context.get("week", 0)
            return _fetch_lower_cup_ko_opp(tid, team_id, week) or []
        else:
            conn = get_conn()
            row = conn.execute("SELECT league_id FROM teams WHERE id=?", (team_id,)).fetchone()
            conn.close()
            if not row: return []
            return _fetch_league_opponents(team_id, row["league_id"])

    def _fill_combo(self):
        self.combo.blockSignals(True)
        self.combo.clear()
        # [2026-08 신설, 난이도 시스템] 상대팀 선택 목록도 "OVR 77" 같은
        # 수치를 어려움 난이도에서는 빼서, 상대팀 콤보만 보고 강팀을
        # 골라내는 걸 막는다.
        _hard = is_hard_mode()
        for t in self._opp_teams:
            flag = t["flag"] + " " if t["flag"] else ""
            suffix = "" if _hard else f"  OVR {t['avg_ovr']:.1f}"
            self.combo.addItem(f"{flag}{t['name']}{suffix}")
        self.combo.blockSignals(False)
        self.combo.setCurrentIndex(0)
        # [2026-08 신설] 위 setCurrentIndex(0)은 clear() 직후라 이미 0번이
        # 현재 항목인 경우 currentIndexChanged가 안 뜬다 — 그러면 파란
        # 표시가 안 걸리므로 여기서 직접 한 번 칠해준다.
        self._mark_current_opp_item()
        self._render_opp(0)

    def _mark_current_opp_item(self):
        """[2026-08 신설, 신민용 요청: "우측 팀 이름을 눌러 목록이 열렸을
        때, 지금 내가 켜 놓은 팀이 파란 상자로 보여야 그게 열려 있다는
        의미가 된다"] 콤보 목록에서 현재 선택된 항목만 파란 배경+파란
        글자로 칠한다. 색은 명단 패널의 선택 하이라이트(_RosterPanel.
        set_selected_id)와 같은 톤(#173a5e / #eaf6ff)으로 맞춰서 화면
        전체가 "지금 보고 있는 것 = 파란색"으로 일관되게 읽히도록 했다.

        마우스를 올린 항목의 초록 하이라이트(selection-background-color)와
        섞여도 구분이 되도록 글자를 굵게 같이 준다. 목록을 다시 채울
        때(_fill_combo)와 선택이 바뀔 때마다 호출되며, 이전에 칠해둔
        항목은 여기서 같이 원상복구한다(setItemData에 빈 QVariant를
        넣으면 그 역할의 지정이 사라져 기본 스타일로 돌아간다)."""
        cur = self.combo.currentIndex()
        for i in range(self.combo.count()):
            if i == cur:
                self.combo.setItemData(i, QColor("#173a5e"), Qt.ItemDataRole.BackgroundRole)
                self.combo.setItemData(i, QColor("#eaf6ff"), Qt.ItemDataRole.ForegroundRole)
                f = self.combo.font(); f.setBold(True)
                self.combo.setItemData(i, f, Qt.ItemDataRole.FontRole)
            else:
                self.combo.setItemData(i, None, Qt.ItemDataRole.BackgroundRole)
                self.combo.setItemData(i, None, Qt.ItemDataRole.ForegroundRole)
                self.combo.setItemData(i, None, Qt.ItemDataRole.FontRole)

    def _on_opp_select(self, idx):
        self._mark_current_opp_item()
        self._render_opp(idx)

    def _render_opp(self, idx):
        if not self._opp_teams or idx < 0 or idx >= len(self._opp_teams):
            return
        t = self._opp_teams[idx]
        self._opp_canvas.load_opp_team(t)
        if t.get("team_id"):
            self._opp_panel.manager = self._resolve_manager(team_id=t["team_id"])
            self._opp_panel.assistant = self._resolve_assistant(team_id=t["team_id"])
        else:
            # 국제대회 상대(나라) — team_id 없이 나라 이름만 온다.
            self._opp_panel.manager = self._resolve_manager(
                country=t.get("name") or "",
                tournament_id=getattr(self, "_ctx_tournament_id", None))
            self._opp_panel.assistant = self._resolve_assistant(
                country=t.get("name") or "",
                tournament_id=getattr(self, "_ctx_tournament_id", None))
        self._opp_panel.refresh_roster()

    # ── [2026-10 신설 — 감독 표시 ③단계] ─────────────────────────────
    def _resolve_manager(self, team_id=None, country="", tournament_id=None):
        """지금 이 화면 팀의 감독 요약(world_browser.get_manager_brief 계열) 또는
        None. 클럽은 올해 지휘 감독(기록실 팀 연도 포메이션과 같은 연도 규칙),
        대표팀은 이 대회를 맡은 감독(대회 문맥이 없으면 현재 재임 감독)."""
        try:
            import world_browser as wb
            if team_id:
                return wb.get_team_manager_for_year(team_id, wb.get_current_game_year())
            if not country:
                return None
            if tournament_id:
                m = wb.get_national_manager_for_tournament(tournament_id, country)
                if m:
                    return m
            conn = get_conn()
            try:
                r = conn.execute(
                    """SELECT n.manager_id FROM national_team_managers n
                       JOIN countries c ON c.id = n.country_id
                       WHERE c.name = ? AND n.end_year IS NULL
                       ORDER BY n.id DESC LIMIT 1""", (country,)).fetchone()
            finally:
                conn.close()
            b = wb.get_manager_brief(r[0], country) if r else None
            if b:
                b["job_kind"] = "nation"
            return b
        except Exception:
            return None   # 감독 표가 없는 구세이브 등 — 감독 줄 없이 예전 모양

    def _resolve_assistant(self, team_id=None, country="", tournament_id=None):
        """[2026-12 수석코치 3단계 UI] 지금 이 화면 팀의 수석코치 요약 또는 None — 감독과 같은 연도 규칙.
        클럽은 올해 수석, 대표팀은 이 대회 연도의 수석(올림픽이면 U-23 수석, 대회 문맥이 없으면 올해 성인 대표팀)."""
        try:
            import world_browser as wb
            if team_id:
                return wb.get_team_assistant_for_year(team_id, wb.get_current_game_year())
            if not country:
                return None
            if tournament_id:
                return wb.get_national_assistant_for_tournament(tournament_id, country)
            return wb.get_national_assistant_for_year(country, wb.get_current_game_year(), "nation")
        except Exception:
            return None   # 수석 표가 없는 세이브 — 수석 줄 없이 예전 모양

    def open_manager_popup(self, manager: dict, panel: "_TeamPanel" = None):
        """명단 감독 줄 클릭 — 기록실과 같은 간단 변경 팝업(QuickManagerEditPopup).
        창은 하나만 두고 내용만 갈아끼운다(선수 팝업과 같은 원칙)."""
        if not manager or not manager.get("id"):
            return
        import world_browser as wb
        from ui.world_browser_window import QuickManagerEditPopup
        fresh = wb.get_manager_brief(manager["id"], manager.get("ctx_country") or None,
                                     manager.get("ctx_year"))
        if fresh:
            # 직책 문맥(클럽/대표팀)은 유지 — 대표팀이면 관리 성향을 대표팀 이름으로 보여준다.
            for _k in ("tenure_start", "tenure_end", "end_reason", "job_kind"):
                if _k in manager:
                    fresh[_k] = manager[_k]
            manager = fresh
        popup = getattr(self, "_quick_mgr_popup", None)
        if popup is not None:
            try:
                popup.load_manager(manager)
            except RuntimeError:
                popup = None
        if popup is None:
            popup = QuickManagerEditPopup(self)
            popup.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            popup.destroyed.connect(lambda *_a: setattr(self, "_quick_mgr_popup", None))
            self._quick_mgr_popup = popup
            popup.load_manager(manager)
        self._set_quick_manager_highlight(manager["id"])
        popup.show()
        popup.raise_()
        popup.activateWindow()

    # QuickManagerEditPopup이 owner에게 부르는 4개 — 기록실 창과 같은 이름.
    def _set_quick_manager_highlight(self, manager_id):
        for _p in (self._my_panel, self._opp_panel):
            _m = _p.roster._manager
            _p.roster.set_manager_highlight(
                manager_id is not None and bool(_m) and _m.get("id") == manager_id)

    def apply_quick_manager_change(self, manager):
        for _p in (self._my_panel, self._opp_panel):
            if _p.roster.update_manager(manager):
                _p.manager = dict(_p.roster._manager)
        win = self._world_browser_win
        if win is not None:
            try:
                win.apply_quick_manager_change(manager)
            except (RuntimeError, AttributeError):
                pass

    def _refresh_manager_views_after_edit(self, manager_id):
        win = self._world_browser_win
        if win is not None:
            try:
                win._refresh_manager_views_after_edit(manager_id)
            except (RuntimeError, AttributeError):
                pass

    def open_to_manager(self, manager_id):
        """팝업의 "감독 검색에서 보기" — 세계 기록실 창(이 화면에서 연 창이
        있으면 그 창)을 띄워 감독 검색 탭의 그 감독 상세로 간다."""
        win = self._world_browser_win
        if win is not None:
            try:
                win.isVisible()
            except RuntimeError:
                win = None
                self._world_browser_win = None
        if win is None:
            from ui.world_browser_window import WorldBrowserWindow
            win = WorldBrowserWindow(self)
            win.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            win.finished.connect(self._on_world_browser_closed)
            self._world_browser_win = win
            win.show()
        win.open_to_manager(manager_id)
        win.raise_()
        win.activateWindow()

    def _open_bulk_rename_for_panel(self, panel: "_TeamPanel"):
        """[2026-08 신설, 신민용 요청] 리그명 줄 좌/우 버튼이 부르는
        진입점 — 그 패널(내 팀/상대팀)의 주전/후보 순서 그대로
        open_bulk_rename_dialog에 넘긴다. 이름이 바뀌면 그 함수 안에서
        apply_custom_name_live가 이미 이 패널(포함해 지금 열려 있는 모든
        포메이션 화면)을 즉시 갱신하므로 여기서 추가로 할 일은 없다."""
        starters = panel.get_starters_ordered()
        full = panel.get_full_roster_ordered()
        bench = full[len(starters):]
        # [2026-11] 클럽 화면이면 팀 나라를 넘겨 내국인/외국인 범위를 켠다(국제전은 빈 문자열 → 꺼짐).
        open_bulk_rename_dialog(self, starters, bench,
                                team_country=getattr(panel.canvas, "_team_country", "") or None)

    def open_player_popup(self, pl: dict, panel: "_TeamPanel"):
        """[2026-08 신설, 신민용 요청: "선수 클릭 시 파란 하이라이트 +
        팝업에서 WASD로 다른 선수/팀으로 이동"] 선수 클릭(캔버스 클릭,
        명단 패널 버튼 클릭, 팝업 안의 WASD 이동)이 전부 이 메서드
        하나만 거친다 — 진입점을 하나로 모아야 "이전 팝업을 닫고 새
        팝업 하나만 연다"는 규칙과 "지금 어느 선수가 하이라이트됐는지"
        상태가 서로 어긋나지 않는다(진입점이 여러 개면 언젠가 하나를
        빠뜨려서 팝업이 계속 쌓이는 사고가 나기 쉽다 — 신민용이 먼저
        지적한 "무한으로 창이 열리면 안 된다"는 우려가 정확히 이 지점).
        """
        # [2026-08 재수정, 신민용 리포트: "메인화면은 원래 저 스탯
        # 팝업이 눌렀을 때 바로 떠야 하는데 왜 사라졌냐"] 바로 위
        # [2026-08 변경] 이력대로 한때 실제 AI 레코드는 클릭 시 무조건
        # 세계 기록실 창이 뜨도록 바뀌었었는데, 그 결과 메인화면 클릭의
        # 핵심 가치였던 "가볍고 빠른 팝업 + WASD로 옆 선수 훑어보기"가
        # 사라져 버렸다는 리포트를 받았다. 클릭 시 기본 동작은 다시
        # PlayerStatPopup으로 되돌리고, 세계 기록실(연도별 기록/국가대표
        # 기록/기록 복사/이름 변경)이 필요할 때는 아래 PlayerStatPopup
        # 안의 "🌍 세계기록실에서 상세 보기" 버튼으로 필요할 때만 연다
        # (_open_world_browser_for_player는 그대로 남겨 그 버튼과
        # WorldBrowserWindow의 WASD 전환에 계속 쓰인다).

        # [2026-08 최적화, 신민용 리포트: "포메이션에서 WASD로 움직일 때
        # 끊긴다"] 예전엔 키를 누를 때마다 팝업을 close()로 부수고 새
        # PlayerStatPopup을 만들어 show()+activateWindow()까지 했다 —
        # 창 하나를 통째로 만들고 없애는 건 OS 창 관리자까지 왕복하는
        # 작업이라, 표시할 내용(선수 15개 스탯)에 비해 압도적으로 비싸고
        # 연타할수록 눈에 띄게 끊긴다. 이제 이미 떠 있는 팝업이 있으면
        # 그 창을 그대로 두고 load_player()로 내용만 갈아끼운다 — 화면에
        # 보이는 결과(같은 자리에 한 개의 팝업, 같은 항목들)는 동일하다.
        popup = self._active_popup
        if popup is not None:
            try:
                popup.isVisible()   # C++ 객체가 이미 지워졌는지 확인용
            except RuntimeError:
                popup = None
                self._active_popup = None
                self._active_panel = None

        # 이전에 하이라이트돼 있던 패널이 이번 대상과 다르면(A/D로 반대편
        # 팀으로 넘어간 경우) 그쪽 하이라이트를 먼저 정리한다. 같은
        # 패널이면 set_selected_id가 내부에서 알아서 이전 선택을 지운다.
        if self._active_panel is not None and self._active_panel is not panel:
            self._active_panel.canvas.clear_selected()
            self._active_panel.roster.clear_selected()

        if popup is not None:
            popup.load_player(pl, panel)
        else:
            popup = PlayerStatPopup(pl, self, nav=self, panel=panel)
            popup.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            # [2026-08 수정] 예전엔 생성 시점의 panel을 람다에 묶어뒀는데,
            # 이제 팝업 하나가 A/D로 좌우 패널을 오가며 재사용되므로
            # "닫힐 때의 패널"은 그때그때 _active_panel을 봐야 맞다.
            popup.finished.connect(self._on_popup_closed)
            self._active_popup = popup

        panel.canvas.set_selected_id(pl.get("id"))
        panel.roster.set_selected_id(pl.get("id"))   # [2026-08 신설] 명단 쪽도 파란 테두리로 표시
        self._active_panel = panel
        # [2026-07 기존 관례] 이 화면의 팝업은 원래 모달(exec)이었다 —
        # WASD로 팝업을 유지한 채 하이라이트/전환을 하려면 이제 비모달
        # (show)이어야 한다. NonModal이라 게임의 나머지 조작(주 진행 등)을
        # 막지 않는다는 점은 기존과 동일.
        if not popup.isVisible():
            popup.show()
        # [2026-08 최적화] 이미 이 팝업이 활성 창이면(= WASD 전환처럼
        # 키 입력이 바로 이 창에서 온 경우) raise/activate를 건너뛴다 —
        # 창 활성화 요청도 창 관리자 왕복이라 연타 시 끊김의 주범이다.
        # 캔버스/명단 클릭으로 들어온 경우엔 활성 창이 본체 창이므로
        # 예전과 똑같이 팝업을 앞으로 올리고 활성화한다.
        if not popup.isActiveWindow():
            popup.raise_()
            popup.activateWindow()
            # [2026-08 버그수정, 신민용 리포트: "WASD를 눌러도 아무 반응이
            # 없다"] show()가 끝나면 Qt가 다이얼로그 안의 첫 포커스 가능한
            # 자식(위 info_tbl/tbl은 이제 NoFocus라 제외되지만, 혹시 다른
            # 자식이나 이전 포커스 상태가 남아있는 경우까지 방어) 쪽으로
            # 포커스를 줄 수 있다 — 여기서 다이얼로그 자신에게 명시적으로
            # 포커스를 못박아, 키 입력이 확실히 PlayerStatPopup.keyPressEvent로
            # 오게 한다.
            popup.setFocus(Qt.FocusReason.OtherFocusReason)

    def _open_world_browser_for_player(self, player_id, panel: "_TeamPanel" = None):
        """[2026-08 신설] 세계 기록실 창을 player_id로 바로 연다. 이미
        이 화면에서 연 창이 떠 있으면(닫지 않고 다른 선수를 또 클릭한
        경우) 새 창을 또 띄우지 않고 그 창의 내용만 갈아끼운다 —
        PlayerStatPopup 재사용과 같은 원칙(창을 계속 쌓지 않는다).

        [2026-08 재추가, 신민용 요청: "포메이션에서 선수 클릭하면 세계
        기록실이 뜨는 건 유지하되, WASD로 옆 선수/반대팀으로 빠르게
        넘어가는 건 되살려달라"] panel을 world_browser_window.
        WorldBrowserWindow에 nav(=self)/panel과 함께 넘겨주면, 그 창이
        떠 있는 동안 PlayerStatPopup.keyPressEvent와 완전히 같은 규칙
        으로 W/A/S/D를 직접 처리한다(구현은 WorldBrowserWindow.
        keyPressEvent 참고) — 다음 선수도 실제 AI 레코드(id>=-1)면 이
        메서드를 다시 타고 이 창이 그대로 재사용되고, 국제대회 가상
        폴백 선수(id<-1)면 open_player_popup의 기존 분기대로 자연스럽게
        PlayerStatPopup으로 넘어간다(직접 클릭했을 때와 동일한 동작이라
        여기서 별도로 처리할 필요가 없다)."""
        win = self._world_browser_win
        if win is not None:
            try:
                win.isVisible()   # C++ 객체가 이미 지워졌는지 확인용
            except RuntimeError:
                win = None
                self._world_browser_win = None
        if win is not None:
            win._fm_nav = self
            win._fm_panel = panel
            win.open_to_player(player_id)
            win.raise_()
            win.activateWindow()
            win.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        from ui.world_browser_window import WorldBrowserWindow
        win = WorldBrowserWindow(self, open_player_id=player_id, nav=self, panel=panel)
        win.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        win.finished.connect(self._on_world_browser_closed)
        self._world_browser_win = win
        win.show()
        win.raise_()
        win.activateWindow()
        win.setFocus(Qt.FocusReason.OtherFocusReason)

    def _on_world_browser_closed(self, *_a):
        self._world_browser_win = None

    def _on_copy_squad_clicked(self):
        """[2026-08 신설, 신민용 요청] 지금 내 팀 스쿼드(주전→후보 순,
        _TeamPanel.get_full_roster_ordered와 동일한 순서)를 순회하며 각
        선수를 세계 기록실 선수 검색과 똑같은 "[이름 선수 기록]" 포맷
        (연도별 기록 + 국가대표 기록, 은퇴 선수 포맷 포함)으로 뽑아
        전부 이어붙여 클립보드에 복사한다.

        새 포맷 코드를 따로 만들지 않고, world_browser_window.
        WorldBrowserWindow(_show_player_detail이 이미 채워두는
        _player_copy_*  값 + _format_player_history_text)를 그대로
        재사용한다 — 화면과 다른 계산을 하면 둘이 어긋날 위험이 있어서,
        기존 "선수 하나 복사" 버튼과 완전히 같은 경로를 선수 수만큼
        반복한다. 이 창은 화면에 띄우지 않고(show() 호출 없음) 데이터만
        뽑아내는 용도로만 잠깐 쓰고 버린다."""
        roster = self._my_panel.get_full_roster_ordered()
        ids = [pl.get("id") for pl in roster
               if pl.get("id") is not None and pl.get("id") >= -1]
        if not ids:
            return
        from ui.world_browser_window import WorldBrowserWindow
        harvester = WorldBrowserWindow(self)
        texts = []
        try:
            # [2026-10 ③단계, 신민용 확정: "복사에 감독 포함"] 감독 → 주전 → 후보.
            _mgr = self._my_panel.manager
            if _mgr and _mgr.get("id"):
                try:
                    import world_browser as wb
                    _mdata = wb.get_manager_career(_mgr["id"])
                    if _mdata.get("brief"):
                        texts.append(harvester._format_manager_history_text(_mdata, True))
                except Exception:
                    pass
            for pid in ids:
                try:
                    harvester.open_to_player(pid)
                except Exception:
                    continue
                name = getattr(harvester, "_player_copy_name", None)
                d = getattr(harvester, "_player_copy_d", None)
                if not name or not d:
                    continue
                team_hist = getattr(harvester, "_player_copy_team_hist", None)
                rows = getattr(harvester, "_player_copy_rows", [])
                intl_records = getattr(harvester, "_player_copy_intl_records", [])
                texts.append(harvester._format_player_history_text(
                    name, d, team_hist, rows, intl_records))
        finally:
            harvester.deleteLater()
        if not texts:
            return
        QGuiApplication.clipboard().setText("\n".join(texts))

        self.copy_squad_btn.setText("✅ 복사됨")
        from PyQt6.QtCore import QTimer
        # [2026-12-13] 1.2초 안에 창이 닫혀 버튼이 지워져도 예외 없이 넘어간다(world_browser_window._reset_btn_text_later와 같은 이유)
        def _reset(_b=self.copy_squad_btn):
            try:
                _b.setText("📋 스쿼드 기록 복사")
            except RuntimeError:
                pass
        QTimer.singleShot(1200, _reset)

    def _on_popup_closed(self, *_a):
        """팝업이 닫기 버튼/ESC/창닫기로 실제로 닫혔을 때 하이라이트와
        활성 상태를 정리한다. [2026-08 수정] 팝업이 재사용되면서 WASD
        전환 때는 이제 close()가 아예 호출되지 않으므로, 이 콜백은 진짜
        "닫힘"에서만 실행된다."""
        panel = self._active_panel
        if panel is not None:
            try:
                panel.canvas.clear_selected()
                panel.roster.clear_selected()   # [2026-08 신설]
            except RuntimeError:
                pass   # 화면이 통째로 사라진 뒤 닫힘 신호가 온 경우
        self._active_popup = None
        self._active_panel = None


# ─────────────────────────────────────────────
# 헬퍼
# ─────────────────────────────────────────────

# 같은 행 안에서 포지션의 좌→우 정렬 순서 (낮을수록 왼쪽)
_POS_X_ORDER = {
    # 공격 라인
    "LW": 0, "CF": 1, "ST": 2, "SS": 2, "RW": 4,
    # 공격형 미드
    "LM": 0, "CAM": 2, "RM": 4,
    # 중앙 미드
    "CM": 2, "CDM": 2, "DM": 2,
    # 수비 라인
    "LWB": 0, "LB": 1, "CB": 2, "RB": 3, "RWB": 4, "SW": 2,
    # GK
    "GK": 2,
}

def _pos_x_order(pos):
    return _POS_X_ORDER.get(pos, 2)

def _row_key(pos):
    if pos == "GK": return "GK"
    if pos in ("CB","LB","RB","LWB","RWB","SW"): return "DEF"
    if pos in ("CDM","CM","DM"): return "MID"
    if pos in ("CAM","LM","RM"): return "MID2"  # 공격형 미드/윙미드 = 별도 행
    return "ATK"

# [2026-08 리팩터, 신민용 요청건("이 시즌에 얘가 어디 포지션을 갔는지가
# 중요한거야")으로 ai_lifecycle.py도 이 슬롯 배정 알고리즘이 필요해짐]
# _pos_category/_best_slot_for_player/_greedy_fill_slots는 원래 여기
# 정의돼 있었는데, ai_lifecycle.py(헤드리스 실행에서도 도는 백엔드
# 생애주기 로직)가 이 파일을 그냥 import하면 위쪽의 PyQt6 의존성이
# 통째로 딸려 들어와 PyQt6 없는 헤드리스 환경(headless_runner.py 등)을
# 깨뜨린다 — 그래서 Qt 의존성 없는 formation_logic.py로 옮기고 여기서는
# 그걸 import해서 쓴다(로직/동작 완전히 동일, 위치만 이동).
from squad.formation_logic import (_pos_category, _best_slot_for_player, _greedy_fill_slots, formation_row_bands,
                             roster_line_sort_key)

# [2026-08 신설, 신민용 요청: "W/S로 우측 포메이션 기준 위/아래 선수로
# 이동"] _RosterPanel.set_roster가 "주전(N)" 목록을 그릴 때 쓰는 정렬
# 기준(GK→DEF→MID→ATK, 같은 카테고리 안에서는 OVR 내림차순)을 모듈
# 함수로 뽑아둔다 — _TeamPanel.get_starters_ordered()도 똑같은 기준을
# 써야 화면에 보이는 순서와 키보드 이동 순서가 어긋나지 않는다(따로
# 두면 나중에 한쪽만 고치고 잊어버리기 쉬움).
# [2026-10-30 수정, 신민용 리포트: "CB LB RB ST CAM CM CDM ST 이런 식으로 뜬다"] 줄(GK/DF/MF/FW)을 등록
# 포지션(position)으로 갈랐는데, 주전 버튼에 찍히는 글자는 실제로 뛰는 자리(field_pos)라 다른 자리로
# 밀려 배정된 선수가 엉뚱한 줄 사이에 끼어 보였다. 이제 화면에 찍힌 그 글자로 줄을 가르고, 같은 줄은 OVR
# 내림차순, 같으면 고정 난수(formation_logic.roster_line_sort_key — 세계 축구 기록실 명단과 같은 기준).
def _starter_sort_key(pl: dict):
    # [2026-11] 후보는 당시 포지션(ctx_pos)으로 줄을 가른다 — 세계 기록실 명단과 같은 기준(화면 글자 = 정렬 기준)
    return roster_line_sort_key(_shown_pos(pl), pl.get("ovr"), pl.get("id"))


def _shown_pos(pl: dict) -> str:
    """명단·팝업 '포지션(당시)'에 찍히는 자리 — 선발은 배치된 자리(field_pos), 후보는 팀이 요구한 자리(ctx_pos,
    _apply_bench_ctx_positions), 둘 다 없으면 등록 포지션."""
    return pl.get("field_pos") or pl.get("ctx_pos") or pl.get("position", "") or ""


def _apply_bench_ctx_positions(canvas):
    """[2026-11 신설, 신민용 리포트: "메인 화면 주전은 LW가 LM처럼 자리에 맞춰 뜨는데 후보는 안 된다"]
    세계 기록실 팀 연도 포메이션과 같은 함수(world_browser._bench_ctx_positions)로 후보마다 "팀이 요구한 자리"를
    구해 ctx_pos에 둔다 — 예: LM·RM만 쓰는 포메이션이면 LW·RW 후보는 LM·RM, 부포로 쓰이는 후보는 부포.
    등록 포지션(position)은 건드리지 않는다(팝업 '포지션(주포)'는 그대로). 표시 전용 — 선발·경기와 무관."""
    roster = getattr(canvas, "_roster", None) or []
    ids = getattr(canvas, "_starter_ids", None) or set()
    for pl in roster:
        pl.pop("ctx_pos", None)
    bench = [pl for pl in roster if pl.get("id") not in ids and pl.get("id") is not None]
    if not bench or not getattr(canvas, "formation", ""):
        return
    try:
        import world_browser as _wb
        from game_engine import get_state
        _yr = (get_state() or {}).get("current_year")
        st = [{"id": pl.get("id"), "slot": pl.get("field_pos") or pl.get("position")}
              for pl in roster if pl.get("id") in ids]
        bn = [{"id": pl.get("id"), "position": pl.get("main_pos") or pl.get("position", "")} for pl in bench]
        ctx = _wb._bench_ctx_positions(_yr, canvas.formation, st, bn)
    except Exception as _e:
        print(f"[포메이션] 후보 당시 포지션 계산 실패(등록 포지션 그대로 표시): {_e}")
        return
    for pl in bench:
        if pl.get("id") in ctx:
            pl["ctx_pos"] = ctx[pl["id"]]


def _row_priority(k):
    # 위(공격)→아래(GK) 순서: ATK=0, MID2=1, MID=2, DEF=3, GK=4
    return {"ATK":0,"MID2":1,"MID":2,"DEF":3,"GK":4}.get(k,2)

def _pos_color(pos):
    if pos == "GK": return "#2244aa"
    if pos in ("CB","LB","RB","LWB","RWB"): return "#22aa44"
    if pos in ("CDM","CM","CAM","LM","RM"): return "#8844aa"
    return "#cc2222"


class _CopyableField(QLineEdit):
    """[2026-08 신설, 신민용 요청: "선수 클릭했을 때 뜨는 팀명, 클릭하면
    복붙할 수 있는 상자로"] 읽기 전용 QLineEdit — 클릭(포커스)하면 전체
    텍스트가 자동 선택돼 바로 Ctrl+C로 복사할 수 있다. 라벨과 달리
    박스 테두리가 있어 "복사 가능한 상자"라는 게 시각적으로도 드러난다."""
    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setReadOnly(True)
        self.setCursorPosition(0)
        self.setStyleSheet(
            "QLineEdit{background:#161616;color:#888;font-size:11px;"
            "border:1px solid #333;border-radius:3px;padding:3px 6px;}"
            "QLineEdit:focus{color:#ccc;border:1px solid #555;}")

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.selectAll()

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        self.selectAll()


def _sized_copyable_field(text: str, stylesheet: str) -> _CopyableField:
    """[2026-08 신설] _CopyableField는 QLineEdit 기본 sizeHint를 그대로
    쓰면 실제 글자 수와 무관하게 폭이 너무 넓게 잡힌다(원래는 club_field
    처럼 한 줄에 하나만 두고 stretch=1로 늘려서 이 문제가 안 보였음) —
    이름/포지션/OVR 세 개를 한 줄에 나란히 붙일 땐 내용 길이만큼만
    차지해야 자연스럽다. QFontMetrics로 실제 텍스트 폭을 재서 고정폭으로
    맞춘다(패딩+커서 여유분 포함)."""
    field = _CopyableField(text)
    field.setStyleSheet(stylesheet)
    fm = QFontMetrics(field.font())
    field.setFixedWidth(fm.horizontalAdvance(text) + 24)
    return field


class PlayerStatPopup(QDialog):
    def __init__(self, pl: dict, parent=None, nav=None, panel=None):
        super().__init__(parent)
        # [2026-08 버그수정, 신민용 리포트: "WASD를 눌러도 아무 반응이
        # 없다"] 이 다이얼로그가 확실히 키보드 포커스를 받을 수 있게
        # 정책을 명시한다(내부 표들의 NoFocus와 짝) — open_player_popup()이
        # show() 직후 setFocus()로 실제 포커스를 여기로 못박는다.
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        # [2026-08 신설, 신민용 요청: WASD로 다른 선수/팀 전환]
        # nav(=FormationWidget)/panel(=이 선수가 속한 _TeamPanel)이
        # 있으면 keyPressEvent가 이걸로 이동한다. 둘 다 없으면(예전
        # 방식으로 직접 생성된 경우) 기존처럼 그냥 평범한 팝업으로
        # 동작 — 새 기능이 없어도 죽지 않는다.
        self._nav = nav
        self._panel = panel
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setWindowTitle(f"{pl.get('name','')}  [{pl.get('position','')}]")
        self.setMinimumWidth(260)
        self.setStyleSheet("QDialog{background:#1e1e1e;color:#ccc;}")
        # [2026-08 최적화] 레이아웃/Ctrl+C 단축키는 팝업 하나당 한 번만
        # 만들고, 실제 내용은 load_player()가 채운다 — W/A/S/D로 다른
        # 선수로 넘어갈 때 팝업 창 자체를 매번 부수고 새로 만들면(창
        # 생성·표시·활성화가 OS 창 관리자까지 왕복하는 무거운 작업)
        # 키를 연타할 때 눈에 띄게 끊긴다. 이제 open_player_popup()이
        # 같은 창을 그대로 두고 load_player()로 내용만 갈아끼운다.
        self._lay = QVBoxLayout(self)
        self._copy_fns = []
        # [2026-08 버그수정] 아래 두 표(info_tbl/tbl)는 W/A/S/D 포커스
        # 가로채기를 막으려고 NoFocus라, 표 자신에 걸린 Ctrl+C
        # (WidgetShortcut)는 작동하지 않는다 — 이 다이얼로그(StrongFocus,
        # 표를 클릭해도 포커스가 여기 그대로 남음) 레벨에 하나만 걸고,
        # 지금 셀이 선택된 표를 찾아 그 표의 복사 함수(_enable_plain_copy가
        # 반환한 것 — 우클릭 메뉴와 완전히 같은 로직)를 그대로 부른다.
        _copy_sc = QShortcut(QKeySequence.StandardKey.Copy, self)
        _copy_sc.activated.connect(self._copy_from_selected_table)
        self.load_player(pl)

    def _copy_from_selected_table(self):
        for _t, _copy_fn in self._copy_fns:
            try:
                if _t.selectedItems():
                    _copy_fn()
                    return
            except RuntimeError:
                continue   # 내용 교체로 이미 삭제된 표(방어적 처리)

    @staticmethod
    def _clear_layout(lay):
        """[2026-08 신설] load_player()가 내용을 갈아끼우기 전에 기존
        위젯/중첩 레이아웃(소속팀 줄 등)을 비운다. setParent(None)은 그
        찰나 위젯을 최상위 창으로 만들어 흰 빈 창이 깜빡이는 원인이
        되므로(_RosterPanel.set_roster와 동일한 이유) 부모를 떼지 않고
        숨긴 뒤 삭제만 예약한다."""
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide(); w.deleteLater()
                continue
            sub = item.layout()
            if sub is not None:
                PlayerStatPopup._clear_layout(sub)
                sub.deleteLater()

    def load_player(self, pl: dict, panel=None):
        """[2026-08 신설, 최적화] 이 팝업이 보여줄 선수를 교체한다 —
        표시되는 내용은 예전(선수마다 팝업을 새로 만들던 때)과 100%
        동일하고, 창 자체만 재사용한다. panel을 같이 넘기면 A/D로
        반대쪽 팀으로 넘어갈 때 기준 패널도 같이 바뀐다."""
        if panel is not None:
            self._panel = panel
        self.setWindowTitle(f"{pl.get('name','')}  [{pl.get('position','')}]")
        self._clear_layout(self._lay)
        self._copy_fns = []

        # [2026-08 수정, 신민용 요청: "이름/포지션/OVR가 테두리 있는 상자
        # (필드 위젯)로 되어 있는데, 아래 스탯처럼 일반 테이블 뷰(텍스트/
        # 그리드)로 통일해달라 — 나이/국적도 '항목 : 값' 형태로 같은
        # 표 안에 나열"] 예전엔 이름/포지션/OVR을 _CopyableField(테두리
        # 있는 QLineEdit 상자) 세 개로, 나이/국적은 또 별개의 QLabel
        # 줄로 따로 보여줬다 — 이제 아래 스탯 표(tbl, "스탯"/"수치" 2열
        # QTableWidget)와 완전히 같은 스타일의 작은 표 하나로 통일해서
        # 이름/포지션/OVR/나이/국적을 전부 "항목 | 값" 행으로 나열한다.
        # age/nationality는 기존과 동일하게 값이 있을 때만 행을 추가한다
        # (국제대회 가상 AI처럼 age 자체가 없는 경우가 있어서).
        # [2026-08 확장, 신민용 요청: "어려움 모드일 때 포메이션에서 선수
        # 상세 설정이 아예 안 뜨는데, 이름/국적/포지션/나이는 뜨게 해줘"]
        # 어려움 난이도는 OVR 행 자체를 아예 안 넣는다(신원 식별용 4개
        # 항목 — 이름/포지션/나이/국적 — 만 남긴다).
        _hard = is_hard_mode()
        # [2026-11 변경, 신민용 요청: "메인 화면 선수 클릭 시 순서가 이름 | OVR | 포지션(당시) | 포지션(주포) |
        # 포지션(부포) | 나이 | 국적이어야"] 예전엔 이름 → 주포 → (부포) → OVR → 나이 → 국적. 항목 이름도 세계 기록실
        # 간단 변경 창과 같은 "포지션(…)"으로 맞춘다. 포지션(당시) = 지금 이 포메이션에서 맡은 자리 — 명단 줄의 포지션
        # 칸과 같은 값(슬롯 배정된 자리 field_pos, 후보는 등록 포지션). 부포가 없으면 "-"(기록실과 같다).
        # 어려움 난이도는 예전처럼 OVR 줄 자체를 뺀다. 이름·OVR·국적 줄의 클릭 편집은 라벨로 찾으므로 그대로 동작한다.
        info_rows = [("이름", pl.get('name', ''))]
        # [2026-11 신민용 요청: "클릭하면 OVR에 '원래 OVR - 깎인 수치'"] 선발이 자리 때문에 깎였으면 "97 - 5"
        # (명단 OVR 칸의 빨간 숫자 = 97 − 5 = 92). 오른 경우(인버티드 보너스)는 "97 + 1". 후보·안 깎인 선발은 숫자 하나.
        _starters = getattr(getattr(panel or self._panel, "canvas", None), "_starter_ids", None) or set()
        _ob, _os, _od = _ovr_delta(pl, pl.get("id") in _starters)
        self._ovr_delta = _od
        if not _hard:
            info_rows.append(("OVR", f"{_ob} - {-_od}" if _od < 0 else (f"{_ob} + {_od}" if _od > 0
                                                                         else str(pl.get('ovr', 0)))))
        info_rows += [
            ("포지션(당시)", _shown_pos(pl) or "-"),
            ("포지션(주포)", pl.get("main_pos") or pl.get('position', '') or "-"),
        ]
        # [2026-10 주포·부포, 신민용 요청: "포메이션에서 ai선수 클릭할 때 주포 부포 이렇게 떠야"]
        # 부포가 있으면 "포지션" 줄을 "주포 | 부포"(예: ST | LW)로(내 선수는 id -1 또는 is_me로 조회).
        # [2026-11-26 신민용 요청: "부포 표시하는 상자를 절반으로 나눠서 좌측부터 채우고"] 부포 최대 2개를 한 줄
        # "포지션(부포)"의 값 칸 반반(왼쪽 부포 1·오른쪽 부포 2)으로 — 아래 표 그릴 때 ui.sub_split이 그린다.
        # 부포 2개(SUB_POS_V2) 게임 코드가 없으면 예전처럼 부포 1개(왼쪽만 참).
        try:
            from subpos import sub_positions as _subp
            from ui import sub_split as _ssplit
            _pid = pl.get("id")
            _is_me = bool(pl.get("is_me") or _pid == _subp.MY_ID)
            _subs_disp = _ssplit.subs_of(_pid, pl.get("main_pos") or pl.get("position") or "", me=_is_me,
                                         fallback=pl.get("sub_pos"))
        except Exception:
            _subs_disp = [(pl.get("sub_pos"), None)] if pl.get("sub_pos") else []
        # [2026-11-17 변경, 신민용 요청: "RB | LWB 한 줄 말고 주포 RB, 그 아래 줄에 부포 LWB로"] 주포·부포를 두 줄로 나눈다.
        # (행 위치는 아래 표를 그릴 때 라벨로 찾으므로 줄이 늘어도 편집 동작은 그대로.)
        info_rows.append(("포지션(부포)", " | ".join(p for p, _k in _subs_disp[:2] if p) or "-"))
        age = pl.get("age")
        if age:
            info_rows.append(("나이", f"{age}세"))
        nat = pl.get("nationality", "")
        if nat:
            info_rows.append(("국적", nat))
        # [2026-08 수정, 신민용 요청: "국대일 때 뜨는 현재 소속팀/리그
        # 표시가 다른 항목들과 형태가 달라서 어색하다 — 저것도 좌우 2개로
        # 나눠서 그리드 형태로"] 예전엔 이 둘만 아이콘+_CopyableField로
        # 된 별도 줄(club_row/league_row, 아래 참고)이었는데, 이제 위
        # 이름/포지션/OVR/나이/국적과 완전히 같은 info_tbl 행("현재 팀"/
        # "소속 리그" | 값)으로 통일한다. 어려움 난이도는 club 자체가
        # 아래에서 이미 ""로 비워지므로(클럽 정보 숨김 원칙) 자동으로
        # 두 행 다 안 생긴다.
        _club_for_rows = pl.get("club", "") if not _hard else ""
        if _club_for_rows:
            info_rows.append(("현재 팀", _club_for_rows))
            _club_country = pl.get("club_country", "")
            _club_tier = pl.get("club_tier")
            if _club_country and _club_tier:
                info_rows.append(("소속 리그", f"{_club_country} ({_club_tier}부)"))

        # [2026-08 신설, 신민용 요청: "포메이션에서 선수 클릭했을 때도
        # 세계 축구 기록실 선수 검색처럼 이름을 눌러서 바로 지어줄 수
        # 있게, 바뀐 이름이 포메이션·선수 검색에 실시간으로 반영되게"]
        # world_browser_window.py의 "이름" 헤더(파란색, 클릭→이름변경)와
        # 같은 대상 판정을 쓴다 — 실제 ai_players 레코드(id 있음)이고
        # 본인(is_me)이 아닌 경우에만 이름 변경 가능. 국제대회 가상
        # 상대(id 없는 폴백 선수)나 나 자신은 기존처럼 초록색 그대로.
        self._pl = pl
        # [2026-08 신설] 본인(is_me)은 물론, 실제 ai_players 레코드가
        # 없는 가상/폴백 선수(_make_intl_virtual_players 등이 부여하는
        # 음수 id — constants.ai_player_code가 pid<0을 이미 "가상
        # 선수"로 취급하는 것과 동일한 판정)도 이름 변경 대상에서
        # 제외한다. 그런 id로 set_ai_player_custom_name을 부르면 DB에
        # 존재하지 않는 선수에게 이름을 지어주는 꼴이 된다.
        _rename_pid = pl.get("id")
        if pl.get("is_me") or _rename_pid is None or _rename_pid < 0:
            _rename_pid = None
        self._rename_pid = _rename_pid
        self._name_row_idx = None
        self._name_value_item = None
        self._ovr_row_idx = None
        self._ovr_value_item = None
        # [2026-08 신설, 신민용 요청: "쉬움 난이도에서 상대팀이든 우리팀이든
        # 나 빼고 선수들의 한계 스탯(OVR)을 조정할 수 있게"] 이름 변경과
        # 같은 대상 판정(_rename_pid — 나 자신·id 없는/가상 선수 제외)에
        # 난이도 조건만 추가한다. '보통' 난이도는 OVR 숫자는 보여도 편집은
        # 안 되고(쉬움만 편집 가능), '어려움'은 OVR 행 자체가 info_rows에
        # 없으므로 이 값이 있어도 그릴 자리가 없다.
        self._ovr_edit_pid = _rename_pid if is_easy_mode() else None
        self._nat_row_idx = None
        self._nat_value_item = None
        # [2026-09 신설, 신민용 요청: "국적도 내가 입력하면 변하게"] OVR과
        # 완전히 동일한 대상 판정·난이도 조건(쉬움 난이도 전용).
        self._nat_edit_pid = _rename_pid if is_easy_mode() else None
        # [2026-10 신설, 신민용 요청: "국적 변경 불가능한 애들은 흰색으로"]
        # 국대 출전 기록이 있으면 편집 불가 — 라벨을 파란색 대신 다른 일반
        # 라벨과 같은 색으로 두고 클릭도 무시한다.
        if self._nat_edit_pid is not None:
            from database import get_ai_player_intl_caps
            if get_ai_player_intl_caps(self._nat_edit_pid):
                self._nat_edit_pid = None

        info_tbl = QTableWidget(len(info_rows), 2)
        info_tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        # [2026-08 버그수정, 신민용 리포트: "WASD를 눌러도 아무 반응이
        # 없다"] QTableWidget(QAbstractItemView 계열)은 기본 포커스
        # 정책이 StrongFocus라, 팝업이 뜨면 Qt가 자동으로 이 표(맨 먼저
        # addWidget되는 위젯) 쪽에 키보드 포커스를 준다 — 그러면 W/A/S/D
        # 같은 글자 키는 이 표의 내장 "타이핑해서 셀 찾기" 기능이 먼저
        # 가로채 소비해버려서(이벤트 accept) 부모인 PlayerStatPopup.
        # keyPressEvent까지 아예 전달되지 않는다. 이 표는 클릭(cellClicked,
        # 이름 변경용)만 쓰고 키보드 포커스가 필요 없으므로 포커스 정책
        # 자체를 꺼서 애초에 포커스를 받지 않게 한다.
        info_tbl.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        info_tbl.horizontalHeader().setVisible(False)
        info_tbl.verticalHeader().setVisible(False)
        info_tbl.verticalHeader().setDefaultSectionSize(22)
        info_tbl.setStyleSheet(
            "QTableWidget{background:#1e1e1e;color:#ccc;gridline-color:#2a2a2a;border:none;}")
        for i, (label, value) in enumerate(info_rows):
            label_item = QTableWidgetItem(label)
            value_item = QTableWidgetItem(value)
            if label == "이름":
                self._name_row_idx = i
                self._name_value_item = value_item
                f = value_item.font(); f.setBold(True); value_item.setFont(f)
                value_item.setForeground(QColor("#00cc44"))
                if _rename_pid is not None:
                    # world_browser.py "선수 검색"에서 파란색으로 표시되는
                    # 건 값이 아니라 "이름" 라벨 쪽이었다 — 여기서도 값
                    # (AI75DH 등)은 기존 초록색 그대로 두고, 라벨 칸("이름"
                    # 글자 자체)만 파란색(#4da6ff)+굵게 바꿔서 그게 클릭
                    # 대상이라는 걸 알려준다.
                    lf = label_item.font(); lf.setBold(True); label_item.setFont(lf)
                    label_item.setForeground(QColor("#4da6ff"))
                    label_item.setToolTip("클릭하면 이 선수의 이름을 직접 지을 수 있습니다")
                else:
                    label_item.setForeground(QColor("#888"))
            elif label == "OVR":
                # [2026-08 신설] "이름" 행과 같은 방식 — 편집 가능할 때만
                # 라벨 칸을 파란색+굵게로 눈에 띄게 하고, 아니면 평범하게.
                self._ovr_row_idx = i
                self._ovr_value_item = value_item
                # [2026-11] 자리 때문에 깎였으면 빨강(명단 OVR 칸과 같은 색), 올랐으면 초록
                value_item.setForeground(QColor(OVR_DOWN_COLOR if self._ovr_delta < 0
                                                else (OVR_UP_COLOR if self._ovr_delta > 0 else "#ccc")))
                if self._ovr_edit_pid is not None:
                    lf = label_item.font(); lf.setBold(True); label_item.setFont(lf)
                    label_item.setForeground(QColor("#4da6ff"))
                    label_item.setToolTip(
                        "클릭하면 이 선수의 한계 스탯(OVR)을 조정할 수 있습니다 (쉬움 난이도 전용)")
                else:
                    label_item.setForeground(QColor("#888"))
            elif label == "국적":
                # [2026-09 신설] "OVR" 행과 완전히 같은 방식 — 편집
                # 가능할 때만 라벨 칸을 파란색+굵게로 눈에 띄게 하고,
                # 아니면 평범하게.
                self._nat_row_idx = i
                self._nat_value_item = value_item
                value_item.setForeground(QColor("#ccc"))
                if self._nat_edit_pid is not None:
                    lf = label_item.font(); lf.setBold(True); label_item.setFont(lf)
                    label_item.setForeground(QColor("#4da6ff"))
                    label_item.setToolTip(
                        "클릭하면 이 선수의 국적을 직접 지정할 수 있습니다 (쉬움 난이도 전용)")
                else:
                    label_item.setForeground(QColor("#888"))
            else:
                label_item.setForeground(QColor("#888"))
                value_item.setForeground(QColor("#ccc"))
                if label == "포지션(부포)":
                    # [2026-11-26] 부포 반반 칸 — 같은 칸 부포는 "LM*", 칸 절반에 마우스를 올리면 설명
                    try:
                        from ui import sub_split as _ssplit
                        _ssplit.apply(value_item, _subs_disp, color="#cccccc", empty_color="#777777")
                        label_item.setToolTip("왼쪽 = 부포 1, 오른쪽 = 부포 2 (* = 같은 칸 부포, 전술 활용)")
                    except Exception:
                        pass
            info_tbl.setItem(i, 0, label_item)
            info_tbl.setItem(i, 1, value_item)
        try:   # [2026-11-26] 부포 반반 칸 그리기(SPLIT 값이 없는 칸은 기본 그리기 그대로)
            from ui import sub_split as _ssplit
            info_tbl.setItemDelegateForColumn(1, _ssplit.SubSplitDelegate(info_tbl))
        except Exception:
            pass
        info_tbl.horizontalHeader().setStretchLastSection(True)
        info_tbl.setFixedHeight(22 * len(info_rows) + 4)
        # [2026-11-29 신민용 요청: "현재 팀이 FC 인테르나치오날레 밀라노처럼 길면 'FC 인테르나치오날레...'로
        # 잘린다 — 가장 긴 글씨에 맞춰 창 가로가 길어지게"] 표의 기본 크기 힌트는 글자 길이와 무관해서 값 칸이
        # 창 최소폭(260)에 맞춰 잘렸다. 항목 칸은 내용 폭으로, 값 칸은 가장 긴 값(굵은 이름 포함)의 실제 글자 폭으로
        # 재서 표 최소폭을 정한다 — 창(adjustSize/WASD 전환 때의 키우기)이 이 폭을 따라 넓어진다.
        try:
            info_tbl.resizeColumnToContents(0)
            _val_w = 0
            for _r in range(info_tbl.rowCount()):
                _it = info_tbl.item(_r, 1)
                if _it is not None and _it.text():
                    _val_w = max(_val_w, QFontMetrics(_it.font()).horizontalAdvance(_it.text()))
            info_tbl.setMinimumWidth(info_tbl.columnWidth(0) + _val_w + 24)
        except Exception:
            pass
        if (_rename_pid is not None or self._ovr_edit_pid is not None
                or self._nat_edit_pid is not None):
            info_tbl.setCursor(Qt.CursorShape.PointingHandCursor)
            info_tbl.cellClicked.connect(self._on_info_cell_clicked)
        self._lay.addWidget(info_tbl)
        # [2026-08 버그수정, 신민용 리포트: "포메이션에서 이름 옆 표를
        # 클릭하고 Ctrl+C 해도 복사가 안 된다 — 세계 축구 기록실은 같은
        # 그리드도 복사되는데"] world_browser_window._enable_plain_copy가
        # 우클릭 "복사" 메뉴와 Ctrl+C 단축키를 같이 걸어주지만, 그 Ctrl+C는
        # WidgetShortcut(그 표 자신이 포커스를 가지고 있을 때만 작동)라
        # 이 표엔 안 먹힌다 — 바로 위 info_tbl은 WASD가 표의 내장 "타이핑해서
        # 셀 찾기"에 가로채이지 않도록 이미 setFocusPolicy(NoFocus)가
        # 걸려 있어서, 표 자신은 절대 포커스를 못 받기 때문(그래서 사용자가
        # 클릭해도 Ctrl+C가 계속 이 다이얼로그의 W/A/S/D 처리로만 가고
        # 복사로는 안 이어졌다). 우클릭 메뉴는 마우스 이벤트라 이 문제와
        # 무관하게 정상 작동한다. Ctrl+C만 다이얼로그(self, StrongFocus라
        # 항상 포커스를 들고 있음) 레벨에 하나 걸어서, _enable_plain_copy가
        # 반환하는 복사 함수를 그대로 재사용한다 — 아래 스탯 표(tbl)가
        # 있으면 그것도 self._copy_fns에 같이 등록되고, __init__ 끝에서
        # "지금 선택된 셀이 있는 표"를 찾아 그 표의 복사 함수를 부른다.
        from ui.world_browser_window import _enable_plain_copy
        self._copy_fns = [(info_tbl, _enable_plain_copy(info_tbl))]

        # [2026-07 신설, 신민용 요청] 소속팀 표시 (국제대회 화면에서 상대국
        # 선수 클릭 시 — "어느 클럽 소속인지"가 국적보다 새 정보이므로 표시)
        # [2026-08 수정] 예전엔 여기서 아이콘+_CopyableField로 된 별도 줄
        # (club_row/league_row)을 그렸는데, 위 info_rows 쪽으로 옮겨서
        # "현재 팀"/"소속 리그" 행으로 info_tbl 그리드에 합쳤다(어려움
        # 난이도에서 숨기는 것도 위 _club_for_rows 판정으로 그대로 유지).

        # [2026-08 확장, 신민용 요청] 어려움 난이도는 세부 스탯 표 자체를
        # 안 그린다 — 이름/포지션/나이/국적 4개 항목만 남는다.
        if not _hard:
            tbl = QTableWidget(len(ALL_STATS), 2)
            tbl.setHorizontalHeaderLabels(["스탯","수치"])
            tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
            tbl.setFocusPolicy(Qt.FocusPolicy.NoFocus)   # [2026-08] 위 info_tbl과 동일한 이유(WASD 포커스 가로채기 방지)
            tbl.setStyleSheet(
                "QTableWidget{background:#1e1e1e;color:#ccc;gridline-color:#2a2a2a;border:none;}"
                "QHeaderView::section{background:#252525;color:#888;border:none;padding:2px;}")
            tbl.verticalHeader().setVisible(False)
            tbl.verticalHeader().setDefaultSectionSize(22)
            for i, s in enumerate(ALL_STATS):
                tbl.setItem(i, 0, QTableWidgetItem(STAT_KO.get(s, s)))
                tbl.setItem(i, 1, QTableWidgetItem(str(pl.get(s, 0))))
            tbl.horizontalHeader().setStretchLastSection(True)
            self._lay.addWidget(tbl)
            # [2026-08 버그수정] info_tbl과 동일한 이유로 이 표도 NoFocus라
            # WidgetShortcut Ctrl+C가 안 먹는다 — 복사 함수만 등록해서
            # 위 다이얼로그 레벨 Ctrl+C가 같이 처리하게 한다.
            self._copy_fns.append((tbl, _enable_plain_copy(tbl)))

        # [2026-08 신설, 신민용 요청: "클릭했을 때 기본은 이 팝업이어야
        # 하지만, 예전에 요청했던 세계 기록실(연도별 기록/국가대표 기록/
        # 기록 복사/이름 변경) 상세도 필요할 때 볼 수 있어야 한다"] 실제
        # ai_players 레코드가 있는 선수(id>=-1, 나 자신 포함 — world_
        # browser.MY_PLAYER_ID와 동일)만 버튼을 보여준다. 국제대회 등
        # 스쿼드가 부족할 때 채워 넣는 가상 폴백 선수(id<-1)는 세계
        # 기록실에 조회할 DB 행 자체가 없어 버튼을 만들지 않는다.
        # _open_world_browser_for_player가 nav/panel을 그대로 넘겨주므로
        # 이 버튼으로 연 세계 기록실 창에서도 WASD 전환이 그대로 작동한다.
        _wb_pid = pl.get("id")
        if _wb_pid is not None and _wb_pid >= -1 and self._nav is not None:
            wb_btn = QPushButton("🌍 세계기록실에서 상세 보기")
            wb_btn.setStyleSheet(
                "background:#22344a;color:#cfe6ff;border:1px solid #3a6a9a;"
                "border-radius:4px;padding:5px;")
            wb_btn.clicked.connect(
                lambda _c=False, _pid=_wb_pid, _panel=self._panel:
                    self._nav._open_world_browser_for_player(_pid, _panel))
            self._lay.addWidget(wb_btn)

        ok = QPushButton("닫기")
        ok.setStyleSheet("background:#2a2a2a;color:#ccc;border:1px solid #444;"
                         "border-radius:4px;padding:5px;")
        ok.clicked.connect(self.close)
        self._lay.addWidget(ok)

        # [2026-08 버그수정, 신민용 리포트: "WASD로 넘기면 스탯 표가
        # 사라지고 이름/포지션/OVR/나이/국적 줄만 남는다"] 처음엔 여기서
        # 무조건 adjustSize()를 불렀는데, "이미 화면에 떠 있는" 창에
        # adjustSize를 걸면 방금 갈아끼운 내용이 레이아웃에 반영되기
        # 전의 크기로 줄어들면서 스탯 표(유일하게 늘어나는 항목)가
        # 헤더만 남기고 납작하게 접혔다 — 첫 생성 때는 창이 아직 안
        # 보이는 상태라 이 문제가 없어서 클릭으로 연 팝업은 멀쩡했다.
        #   · 아직 안 보이는 창(첫 생성): 예전대로 adjustSize.
        #   · 이미 보이는 창(WASD 전환): 레이아웃을 즉시 갱신만 하고
        #     크기는 유지한다. 필요할 때만(소속팀 줄이 늘어 내용이 더
        #     커진 경우 등) 키우고, 줄이지는 않는다 — 줄이는 방향이
        #     바로 위의 접힘 현상이었으므로 아예 막는다.
        if not self.isVisible():
            self.adjustSize()
        else:
            self._lay.activate()
            _hint = self.sizeHint()
            if _hint.width() > self.width() or _hint.height() > self.height():
                self.resize(max(self.width(), _hint.width()),
                            max(self.height(), _hint.height()))

    def keyPressEvent(self, event):
        """[2026-08 신설, 신민용 요청: "W/S로 우측(지금 보고 있는 팀)
        포메이션 기준 위/아래 선수로, A/D로 좌우 팀(내 팀 ↔ 상대팀)
        전환"] nav/panel이 없으면(예전 방식 호출) 그냥 기본 동작.

        - W/S: self._panel의 "주전(N)" 순서에서 한 칸 위/아래 선수로
          전환. 지금 보고 있는 선수가 그 팀 주전이 아니면(후보 선수를
          명단 패널에서 클릭한 경우 등) 이동하지 않는다 — "위/아래"의
          기준이 되는 목록 자체에 없기 때문.
        - A: 지금 상대팀(우측)을 보고 있을 때만 내 팀(좌측) 주전 맨
          위 선수로 전환. 이미 내 팀이면 아무 것도 안 함.
        - D: 지금 내 팀(좌측)을 보고 있을 때만 상대팀(우측) 주전 맨
          위 선수로 전환. 이미 상대팀이면 아무 것도 안 함.
        모든 전환은 nav.open_player_popup()을 거치므로 "이전 팝업을
        닫고 새 팝업 하나만 연다"는 규칙이 여기서도 그대로 지켜진다."""
        if self._nav is None or self._panel is None:
            return super().keyPressEvent(event)

        key = event.key()
        if key in (Qt.Key.Key_W, Qt.Key.Key_S):
            # [2026-08 수정, 신민용 재요청: "우측에서 움직이는 건 주전
            # 뿐 아니라 후보까지고, 맨 위에서 w 누르면 후보 맨 아래로
            # 넘어가야 해"] 예전엔 주전(get_starters_ordered, 11명)만
            # 대상이라 후보 선수를 보고 있으면 W/S가 아예 안 먹혔다 —
            # 이제 명단 패널에 실제로 보이는 순서 그대로(주전 전체 →
            # 후보 전체) 전체 로스터를 대상으로 하고, 맨 위/맨 아래에서
            # 반대쪽 끝으로 순환(wrap-around)한다.
            roster = self._panel.get_full_roster_ordered()
            ids = [p.get("id") for p in roster]
            my_id = self._pl.get("id")
            if not roster or my_id not in ids:
                return   # id 없는 가상 선수 등 — 이 목록 기준 위/아래가 정의되지 않음
            idx = ids.index(my_id)
            if key == Qt.Key.Key_W:
                new_idx = (idx - 1) % len(roster)
            else:
                new_idx = (idx + 1) % len(roster)
            self._nav.open_player_popup(roster[new_idx], self._panel)
            return

        if key == Qt.Key.Key_A and self._panel.is_opponent:
            target = self._nav.my_panel
            starters = target.get_starters_ordered()
            if starters:
                self._nav.open_player_popup(starters[0], target)
            return

        if key == Qt.Key.Key_D and not self._panel.is_opponent:
            target = self._nav.opp_panel
            starters = target.get_starters_ordered()
            if starters:
                self._nav.open_player_popup(starters[0], target)
            return

        super().keyPressEvent(event)

    def _on_info_cell_clicked(self, row, col):
        """[2026-08 신설, 신민용 요청] "이름" 행의 라벨 칸(0번 칸, "이름"
        글자 자체 — world_browser.py에서 파란색으로 표시되던 게 값이
        아니라 라벨 쪽이었던 것과 동일)을 눌렀을 때만 반응한다 — 나머지
        행(포지션/OVR/나이/국적)과 값 칸(1번)은 그대로 읽기전용. 본인·id
        없는 가상 선수는 애초에 _rename_pid가 None이라 클릭 연결 자체를
        안 해뒀으므로 여기까지 안 온다."""
        if col != 0:
            return
        if row == self._name_row_idx:
            self._open_rename_dialog()
            return
        # [2026-08 신설] OVR 라벨 칸 클릭 → 쉬움 난이도 전용 스탯 편집 창.
        # _ovr_edit_pid가 None이면(보통/어려움 난이도, 또는 애초에 이
        # 표에 OVR 행이 없는 경우) 여기 도달해도 조용히 무시된다.
        if row == self._ovr_row_idx and self._ovr_edit_pid is not None:
            self._open_stat_edit_dialog()
            return
        # [2026-09 신설] "국적" 라벨 칸 클릭 → 쉬움 난이도 전용 국적
        # 편집 창. OVR과 동일한 판정.
        if row == self._nat_row_idx and self._nat_edit_pid is not None:
            self._open_nationality_edit_dialog()

    def _open_rename_dialog(self):
        """AI 선수 이름 변경 창 — world_browser.py의 "선수 검색" 상세
        패널에 있는 _open_ai_rename_dialog와 완전히 동일한 저장 로직
        (get_ai_player_custom_name/set_ai_player_custom_name)을 그대로
        쓴다. 저장 후:
          1) 이 팝업 자신의 표시를 즉시 갱신
          2) apply_custom_name_live로 지금 열려 있는 모든 포메이션 화면
             (내 팀/상대팀 캔버스+명단, 이 팝업을 띄운 화면 포함)에 즉시 반영
          3) 세계 축구 기록실(선수 검색)이 지금 열려 있으면 그쪽 목록/
             상세 패널도 즉시 반영 — world_browser.py 쪽에서 반대 방향
             (선수 검색에서 바꾸면 포메이션에 반영)은 이미 되어 있었는데,
             이 방향(포메이션에서 바꾸면 선수 검색에 반영)만 빠져 있었다.
        """
        pid = self._rename_pid
        if pid is None:
            return
        from database import get_ai_player_custom_name, set_ai_player_custom_name
        from constants import ai_player_code
        current = get_ai_player_custom_name(pid) or ""
        code = ai_player_code(pid)

        dlg = QDialog(self)
        dlg.setWindowTitle("선수 이름 변경")
        dlg.setStyleSheet("QDialog{background:#1e1e1e;color:#ccc;}")
        dlg.setMinimumWidth(300)
        v = QVBoxLayout(dlg)

        info_lbl = QLabel(f"식별코드: {code}\n이 선수에게 부를 이름을 지어주세요.")
        info_lbl.setStyleSheet("color:#888;font-size:11px;")
        v.addWidget(info_lbl)

        edit = QLineEdit(current)
        edit.setPlaceholderText(f"비워두면 다시 \"{code}\"로 표시됩니다")
        edit.setStyleSheet(
            "QLineEdit{background:#161616;color:#eee;font-size:13px;"
            "border:1px solid #333;border-radius:4px;padding:6px 8px;}"
            "QLineEdit:focus{border:1px solid #4da6ff;}")
        edit.selectAll()
        v.addWidget(edit)

        btn_row = QHBoxLayout()
        save_btn = QPushButton("저장")
        save_btn.setStyleSheet(
            "background:#2d4a6b;color:#eee;border:1px solid #4a7ab0;"
            "border-radius:4px;padding:6px 14px;")
        cancel_btn = QPushButton("취소")
        cancel_btn.setStyleSheet(
            "background:#2a2a2a;color:#ccc;border:1px solid #444;"
            "border-radius:4px;padding:6px 14px;")
        btn_row.addStretch(1)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        v.addLayout(btn_row)

        save_btn.clicked.connect(dlg.accept)
        cancel_btn.clicked.connect(dlg.reject)
        edit.returnPressed.connect(dlg.accept)

        _accepted = dlg.exec() == QDialog.DialogCode.Accepted
        _new_text = edit.text()
        # [2026-08 최적화/누수수정] QDialog는 부모(self)가 있으면 파이썬
        # 쪽 참조가 사라져도 C++ 객체가 부모에 매달린 채 계속 살아남는다
        # — 이름을 100명 넘게 바꾸면 그만큼의 숨은 다이얼로그(각각
        # 입력칸·버튼 여러 개)가 화면 뒤에 쌓인다. 다 쓴 즉시 삭제 예약.
        dlg.deleteLater()
        if not _accepted:
            return
        set_ai_player_custom_name(pid, _new_text)
        new_display = get_ai_player_custom_name(pid) or code

        global _ovr_cache_invalidated
        _ovr_cache_invalidated = True

        # 1) 이 팝업 자신 갱신
        self._pl["name"] = new_display
        self.setWindowTitle(f"{new_display}  [{self._pl.get('position','')}]")
        if self._name_value_item is not None:
            self._name_value_item.setText(new_display)

        # 2) 지금 열려 있는 모든 포메이션 화면(이 화면 포함)에 즉시 반영
        apply_custom_name_live(pid, new_display)

        # 3) 세계 축구 기록실(선수 검색)이 열려 있으면 그쪽도 즉시 반영
        try:
            from ui.world_browser_window import apply_custom_name_live_to_browser
            apply_custom_name_live_to_browser(pid)
        except Exception:
            pass

    def _open_stat_edit_dialog(self):
        """[2026-08 신설, 신민용 요청: "쉬움 난이도에서는 상대팀이든
        우리팀이든 나 빼고 선수들의 한계 스탯(OVR)을 조정할 수 있게 하고
        싶어 ... OVR을 늘리는 거에 따라 현재 스탯이 조정되게 해줘(플레이어도
        OVR100이랑 OVR70이 스탯이 다른 것처럼)"] 목표 OVR을 입력받아
        database.rescale_ai_player_to_target_ovr()로 15개 스탯 전부를 같은
        델타만큼 평행이동시켜 재계산한다 — 승격/강등 때 팀 전체에 이미
        쓰던 rescale_team_to_target_ovr()의 개인용 버전이라, 그 선수 고유의
        스탯 분포(개성)는 유지한 채 전체 수준만 오르내린다.
        [2026-09 재작업, 신민용 요청: "OVR도 선수 검색에서 이름처럼 바꿀
        수 있게"] 다이얼로그 자체(엔터=적용 포함)와 DB 반영, 열려 있는
        모든 포메이션 화면/세계 축구 기록실 반영은 이제 공용 함수
        open_ovr_edit_dialog()가 전부 처리한다 — 여기서는 이 팝업
        자신의 표시만 최신 스탯으로 다시 그린다."""
        pid = self._ovr_edit_pid
        if pid is None:
            return
        cur_ovr = int(self._pl.get("ovr", 50) or 50)
        result = open_ovr_edit_dialog(self, pid, cur_ovr)
        if result is None:
            return

        # 이 팝업 자신을 최신 스탯/OVR로 갱신 (club 등 원래 있던 부가
        # 정보는 새로 조회한 dict에 없으므로 옮겨 붙인다).
        fresh = _fetch_single_ai_player(pid)
        if fresh is not None:
            # [2026-11] 자리(field_pos 등)도 옮겨 붙여야 새 OVR 기준 "원래 - 깎인 수치"가 그대로 보인다
            for k in ("club", "club_country", "club_tier", "field_pos", "_slot_idx", "main_pos"):
                if k in self._pl and k not in fresh:
                    fresh[k] = self._pl[k]
            self.load_player(fresh)

    def _open_nationality_edit_dialog(self):
        """[2026-09 신설, 신민용 요청: "국적은 내가 입력하면 변하게"]
        _open_stat_edit_dialog와 동일한 구조 — 다이얼로그·DB 반영·화면
        반영은 공용 함수 open_nationality_edit_dialog()가 전부 처리하고,
        여기서는 이 팝업 자신의 "국적" 값 칸만 새로 표시한다(캔버스에는
        국적이 그려지지 않으므로 그 외엔 다시 그릴 게 없다)."""
        pid = self._nat_edit_pid
        if pid is None:
            return
        cur_nat = self._pl.get("nationality", "") or ""
        new_nat = open_nationality_edit_dialog(self, pid, cur_nat)
        if new_nat is None:
            return
        self._pl["nationality"] = new_nat
        if self._nat_value_item is not None:
            self._nat_value_item.setText(new_nat)