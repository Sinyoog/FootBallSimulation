# -*- coding: utf-8 -*-
"""[2026-12-20 신설, 신민용 요청: "원래 망가진 건 못 고치나? — 일단 다비트 얘만 해봐"] 가족 유스 선수의 빠진 "유스 이탈" 이적 기록 보정.

배경: 진로 시장 B(virtual_youth.career_market_b)는 2026-12-20 수정 전까지 24세 미승격 유스를 성인 팀으로 옮기면서
이적 기록을 남기지 않았다. 선수 검색 연도표는 이적 기록으로 그 해 소속을 되짚으므로, 그런 선수는 유스 기간이
다음 기록의 "보낸 팀"(= 진로 시장 B로 간 성인 팀) 1군 기간처럼 보이고 그 팀 성적까지 붙는다(예: 다비트 시몬스프치).

가족 선수는 family_events(kind='youth_entry', "vt=유스팀|pid=선수")에 어느 유스 팀에 들어갔는지가 정확히 남아 있어
지금 고쳐진 career_market_b가 남겼을 기록 한 줄을 그대로 다시 만들 수 있다:
  · 보낸 팀 = 가족 기록의 유스 팀, 받는 팀 = 유스 뒤 첫 성인 팀(첫 이적 기록의 보낸 팀, 기록이 없으면 지금 팀)
  · 연도 = 24세가 되는 오프시즌(진로 시장 B는 나이 > 23인 유스를 매 오프시즌 옮긴다) — 지금 나이로 역산
  · 종류 "유스 진로 이적", 오프시즌(is_mid_season=0), 이적료 0, 계약 만료 = 연도 + 2(진로 시장 B 규칙)
  · 연봉 = 진로 시장 B와 같은 공식(ai_lifecycle._calc_ai_salary) — 받는 팀은 지금 부수 기준이라 추정치
선수 상태(소속·계약·연봉·OVR)는 하나도 바꾸지 않는다. 이적 기록 한 줄만 더한다.

건너뛰는 경우(사유를 출력): 아직 유스에 있음 / 유스를 떠난 기록이 이미 있음 / 은퇴 선수(나이 역산 기준이 달라 이번 범위 밖)
/ 역산한 연도가 유스 입단 전이거나 첫 이적 기록과 겹침.

사용(게임을 끈 상태에서 — 게임이 켜져 있으면 다음 자동 저장이 메모리 내용으로 game.db를 덮어써 보정이 사라진다):
  python tools/fix_family_youth_exit.py                    # 확인만(아무것도 안 씀)
  python tools/fix_family_youth_exit.py --player 1305570   # 한 명만 확인
  python tools/fix_family_youth_exit.py --player 1305570 --apply   # 실제로 씀
  --db 경로   다른 세이브(기본: DB/game.db). 쓰기 전에 game.db를 따로 복사해 두는 것을 권장.
"""
import _path  # noqa: F401
import argparse
import os
import sqlite3
import sys

TYPE = "유스 진로 이적"   # virtual_youth.CMB_TYPE과 같은 값
CMB_AGE = 24             # virtual_youth.MAX_AGE(23) + 1 — 이 나이가 되는 오프시즌에 옮겨진다


def _logs(cur, pid):
    return cur.execute(
        "SELECT year, is_mid_season, from_team_id, to_team_id, id FROM ("
        " SELECT year, is_mid_season, from_team_id, to_team_id, id FROM ai_transfer_log WHERE player_id=?"
        " UNION ALL"
        " SELECT year, is_mid_season, from_team_id, to_team_id, id FROM ai_transfer_log_archive WHERE player_id=?)"
        " ORDER BY year, is_mid_season DESC, id", (pid, pid)).fetchall()


def plan(cur, only=None):
    vy = {r[0] for r in cur.execute("SELECT id FROM teams WHERE classification_status='VIRTUAL_YOUTH'")}
    cy, cs = cur.execute("SELECT current_year, current_season FROM season_state WHERE id=1").fetchone()
    entries = []
    for yr, d in cur.execute("SELECT year, detail FROM family_events WHERE kind='youth_entry' ORDER BY year, id"):
        kv = dict(x.split("=", 1) for x in (d or "").split("|") if "=" in x)
        try:
            entries.append((int(kv["pid"]), int(kv["vt"]), yr))
        except (KeyError, ValueError):
            continue
    has_hist = bool(cur.execute("SELECT 1 FROM pragma_database_list WHERE name='hist'").fetchone())
    out = []
    for pid, vt, entry_year in entries:
        if only is not None and pid != only:
            continue
        p = cur.execute("SELECT id, team_id, age, ovr, position FROM ai_players WHERE id=?", (pid,)).fetchone()
        if p is None:
            out.append((pid, "건너뜀: 은퇴 선수(이번 범위 밖)", None))
            continue
        _, tid, age, ovr, pos = p
        if tid in vy:
            out.append((pid, "건너뜀: 아직 유스에 있음", None))
            continue
        L = _logs(cur, pid)
        if any(ft in vy for _y, _m, ft, _t, _i in L):
            out.append((pid, "건너뜀: 유스를 떠난 기록이 이미 있음", None))
            continue
        year = cy - 1 - (age - CMB_AGE)
        dst = L[0][2] if L else tid
        if year < entry_year or (L and L[0][0] <= year):
            out.append((pid, f"건너뜀: 역산 연도 {year}가 맞지 않음(유스 입단 {entry_year}, 첫 기록 {L[0][0] if L else '-'})", None))
            continue
        o = None
        if has_hist:
            r = cur.execute("SELECT ovr FROM hist.ai_player_ovr_history WHERE player_id=? AND year=?", (pid, year)).fetchone()
            o = r[0] if r else None
        o = o or ovr
        t = cur.execute("SELECT t.name, l.tier, cn.name FROM teams t JOIN leagues l ON l.id=t.league_id "
                        "JOIN countries cn ON cn.id=l.country_id WHERE t.id=?", (dst,)).fetchone()
        sal = 0
        if t:
            from constants import get_country_league_grade
            from ai_lifecycle import _calc_ai_salary
            sal = _calc_ai_salary(get_country_league_grade(t[2]), t[1], o, t[2], t[0], dst, year) or 0
        row = (cs - (cy - year), year, pid, "", pos, CMB_AGE, o, vt, dst, 0, 0, 0.0, 0.0, TYPE, 0, "",
               0, 0, 0, sal, year + 2)
        out.append((pid, "보정", row))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join(_path.ROOT, "DB", "game.db"))
    ap.add_argument("--player", type=int)
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    if not os.path.exists(a.db):
        sys.exit(f"세이브를 찾지 못함: {a.db}")
    # 연봉 공식(economy)이 구단 전력을 database.get_conn()으로 읽는다 — 이 세이브 파일을 디스크에서 바로 읽게 맞춘다.
    import database
    database.USE_MEMORY_DB = False
    database.DB_PATH = os.path.abspath(a.db)
    con = sqlite3.connect(a.db if a.apply else f"file:{a.db}?mode=ro", uri=not a.apply)
    hist = os.path.splitext(a.db)[0] + ".history.db"
    if os.path.exists(hist):
        con.execute("ATTACH DATABASE ? AS hist", (hist,))   # OVR 이력 읽기만
    cur = con.cursor()
    tname = {r[0]: r[1] for r in cur.execute("SELECT id, name FROM teams")}
    pname = {r[0]: r[1] for r in cur.execute("SELECT player_id, custom_name FROM ai_player_custom_names")}
    rows = plan(cur, a.player)
    if not rows:
        print("대상 없음(가족 유스 입단 기록이 없거나 --player가 가족 유스 선수가 아님)")
    todo = []
    for pid, why, row in rows:
        nm = pname.get(pid, f"id {pid}")
        if row is None:
            print(f"- {nm}: {why}")
            continue
        print(f"- {nm}: {row[1]}년 오프시즌 {tname.get(row[7], row[7])} → {tname.get(row[8], row[8])} "
              f"[{TYPE}] OVR {row[6]}, 연봉 {row[19]:,}, 계약 만료 {row[20]} (시즌 {row[0]})")
        todo.append(row)
    if not a.apply:
        print(f"\n확인만 했습니다(쓴 것 없음). 실제로 쓰려면 --apply — 보정 {len(todo)}건")
        return
    if todo:
        cur.executemany(
            """INSERT INTO ai_transfer_log(
                season, year, player_id, player_name, player_position, player_age, player_ovr,
                from_team_id, to_team_id, from_team_prestige, to_team_prestige,
                from_team_avg_ovr, to_team_avg_ovr, transfer_type, is_mid_season, player_role,
                fee, is_loan, loan_return_year, salary, contract_end_year)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", todo)
        con.commit()
    print(f"\n썼습니다: 보정 {len(todo)}건")


if __name__ == "__main__":
    main()