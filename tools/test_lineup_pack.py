# -*- coding: utf-8 -*-
"""팀 라인업 기록 압축(records/lineup_pack.py) 회귀 시험 — 실제 세이브는 건드리지 않는다(임시 폴더에서만 쓰고 끝나면 지운다).

  py tools/test_lineup_pack.py          기본 시험(라인업 6시즌)
  py tools/test_lineup_pack.py 40       라인업 40시즌을 쌓아 저장 시간·메모리까지 확인
  py tools/test_lineup_pack.py save     내 세이브의 라인업 기록을 전부 풀어 본다(읽기 전용 — 게임을 끄고 실행)

확인하는 것: 새 기록은 압축으로 저장 · 껐다 켜도 같은 내용 · 옛 원문(첫 시즌)도 그대로 읽힘 · 읽는 화면/계산이 원문일 때와 같음 ·
발롱도르 예상 순위 = 이 시험이 직접 계산한 정답 · 손상된 칸은 그 팀·연도만 비고 로그에 남음 · 압축본을 json.loads에 바로 넣는 곳 없음.
"""
import json
import os
import random
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
Y0 = 2000
BAD = []


def check(name, ok, info=""):
    print(f"  {'통과' if ok else '실패'}  {name}{' — ' + str(info) if info != '' else ''}", flush=True)
    if not ok:
        BAD.append(name)


def peak_mb():
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes as w

            class C(ctypes.Structure):
                _fields_ = [("cb", w.DWORD), ("PageFaultCount", w.DWORD)] + [(n, ctypes.c_size_t) for n in (
                    "PeakWorkingSetSize", "WorkingSetSize", "a", "b", "c", "d", "PagefileUsage", "PeakPagefileUsage")]
            m = C()
            m.cb = ctypes.sizeof(C)
            k = ctypes.WinDLL("kernel32", use_last_error=True)
            k.GetCurrentProcess.restype = w.HANDLE
            k.K32GetProcessMemoryInfo.argtypes = [w.HANDLE, ctypes.POINTER(C), w.DWORD]
            return round(m.PeakWorkingSetSize / 1e6) if k.K32GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(m), m.cb) else "?"
        import resource
        return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
    except Exception:
        return "?"


# ── 시험용 라인업 ────────────────────────────────────────────────
def lineup(tid, year, slots, role):
    """팀·연도로 정해지는 라인업(원문 글자 두 개) — 게임이 저장하는 모양 그대로."""
    r = random.Random(tid * 10007 + year)
    ids = [tid * 30 + k + (year - Y0) % 3 for k in range(24)]
    s = [{"slot": x, "id": ids[i], "salary": r.randrange(0, 90000)} for i, x in enumerate(slots)]
    b = [{"id": i, "position": r.choice(("GK", "CB", "CM", "ST", "LW")), "salary": r.randrange(0, 20000)} for i in ids[11:]]
    if role:
        for x in s:
            x["role"] = r.choice(("핵심", "주전"))
        for x in b:
            x["role"] = r.choice(("준주전", "로테이션", "유망주"))
    return json.dumps(s), json.dumps(b)


def open_game(path):
    import database
    import game_engine as ge
    database.DB_PATH = path
    ge._live_log_path = lambda: os.path.join(os.path.dirname(path), "live_sim.log")     # 실제 로그 파일에 시험 줄이 섞이지 않게
    database.init_db()
    return database, ge


def teams_of(c):
    from constants import FORMATION_SLOTS
    return [(t, f if f in FORMATION_SLOTS else "4-4-2", l) for t, f, l in c.execute(
        "SELECT id, formation, league_id FROM teams ORDER BY id").fetchall()], FORMATION_SLOTS


def write(path, n):
    db, _ge = open_game(path)
    db.seed_initial_data(skip_ai_regen=True)
    conn = db.get_conn()
    c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO season_state(id, current_year, current_season) VALUES(1, ?, ?)", (Y0 + n, n + 1))
    c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('game_start_year', ?)", (str(Y0),))
    ts, SL = teams_of(c)
    some = [t for t, _f, _l in ts[::190]]
    c.execute("CREATE TABLE IF NOT EXISTS league_power(league_id INTEGER, year INTEGER, power REAL)")   # 게임에서는 첫 연도 전환 때 생긴다
    c.execute("DELETE FROM ai_players")
    c.executemany("INSERT INTO ai_players(id, name, position, ovr, age, team_id, nationality) VALUES(?,?,?,?,?,?,?)",
                  [(t * 30 + k, f"시험{t}_{k}", ("GK", "CB", "CM", "ST")[k % 4], 50 + k % 40, 20 + k % 15, t, "대한민국")
                   for t in some for k in range(26)])
    r = random.Random(1)
    for y in range(Y0, Y0 + min(n, 3)):
        c.executemany("INSERT INTO hist.ai_player_ovr_history(player_id, year, ovr) VALUES(?,?,?)",
                      [(t * 30 + k, y, r.randrange(40, 95)) for t, _f, _l in ts for k in range(26)])
        c.executemany("INSERT INTO hist.league_season_standings(league_id, season, year, team_id, wins, draws, losses, goals_for, goals_against) "
                      "VALUES(?,?,?,?,?,?,?,?,?)", [(l, y - Y0 + 1, y, t, r.randrange(30), 5, 5, r.randrange(20, 80), r.randrange(20, 80))
                                                    for t, _f, l in ts if l])
    # 첫 시즌은 예전 코드가 저장한 원문이라고 본다
    for tbl, role in (("team_season_lineup_half", False), ("team_season_lineup", True)):
        c.executemany(f"INSERT INTO hist.{tbl}(team_id, year, formation, slots_json, bench_json) VALUES(?,?,?,?,?)",
                      [(t, Y0, f, *lineup(t, Y0, SL[f], role)) for t, f, _l in ts])
    conn.commit()
    times = []
    for y in range(Y0 + 1, Y0 + n):
        a = [(t, y, f, *lineup(t, y, SL[f], False)) for t, f, _l in ts]
        b = [(t, y, f, *lineup(t, y, SL[f], True)) for t, f, _l in ts]
        t0 = time.perf_counter()
        db.history_enqueue("team_season_lineup_half", a)        # 게임과 같은 저장 경로
        db.history_enqueue("team_season_lineup", b)
        tq = time.perf_counter() - t0
        db.history_drain()
        times.append((tq, time.perf_counter() - t0))
    db.end_session()
    k = max(1, min(3, len(times)))
    av = lambda v: sum(v) / len(v)
    print(f"  저장(상·하반기 2벌, {len(ts):,}팀씩): 처음 {k}시즌 평균 {av([x[1] for x in times[:k]]):.2f}초 → 마지막 {k}시즌 평균 "
          f"{av([x[1] for x in times[-k:]]):.2f}초 · 게임 쪽이 멈추는 시간 최대 {max(x[0] for x in times) * 1000:.0f}ms")
    print(f"  기록 파일 {os.path.getsize(db._history_db_path()) / 1e6:.0f}MB · 최대 메모리 {peak_mb()}MB")


# ── 읽는 곳 전부 ─────────────────────────────────────────────────
def clean(v):
    if hasattr(v, "keys"):
        return {str(k): clean(v[k]) for k in v.keys()}
    if isinstance(v, (list, tuple)):
        return [clean(x) for x in v]
    if isinstance(v, (set, frozenset)):
        return sorted(map(repr, v))
    return v


def read_all(db, ge, years, tids):
    import world_browser as wb
    from club import club_finance as cf
    from mode import custom_team as ct, roster as ro
    c = db.get_conn()
    out = {}
    out["팀 라인업"] = [wb.get_team_season_lineup(t, y, half=h) for t in tids for y in years for h in (True, False)]
    out["하반기 역할"] = [wb._lineup_h2_role(c, t, y, t * 30 + k, years[-1] + 1) for t in tids for y in years for k in (2, 5, 14, 20)]
    out["구단 재정 연봉"] = [wb._finance_squad_salaries(c, t, y, m) for t in tids for y in years for m in ("first", "second", "both")]
    out["리그 연봉 합계"] = [sorted(cf._year_pay(c, tids, y).items()) for y in years]
    ent = [ro.club_entry(t, y, h, c) for t in tids for y in years for h in (1, 2)]
    out["게임 모드 선수단"] = ent
    out["게임 모드 후보 포지션"] = [ro.bench_positions_then(e, c) for e in ent if e]
    out["나만의 팀 명단"] = [ct._group_ids(c, {"teams": [(t, "", "")], "country": None}, y) for t in tids for y in years]
    out["나만의 팀 옛 연도 검색"] = [ct._world_ids(c, y, None, None) for y in years[:3]]
    out["발롱도르 리그 문맥"] = [sorted(ge._ballon_league_ctx(c, y).items()) for y in years[:3]]
    return {k: clean(v) for k, v in out.items()}


def ballon_answer(c, year, SL):
    """발롱도르 예상 순위의 정답 — 게임의 읽기 코드를 거치지 않고 시험용 라인업에서 바로 계산."""
    ovr = dict(c.execute("SELECT player_id, ovr FROM hist.ai_player_ovr_history WHERE year=?", (year,)).fetchall())
    ts, _ = teams_of(c)
    lg = {}
    for t, f, l in ts:
        if l:
            v = [ovr[x["id"]] for x in json.loads(lineup(t, year, SL[f], False)[0])]
            lg.setdefault(l, []).append((-sum(v) / len(v), t))
    return {t: i + 1 for rows in lg.values() for i, (_v, t) in enumerate(sorted(rows))}


def read(path, n):
    raw_json = json.loads
    direct = []

    def spy(s, *a, **k):
        if isinstance(s, (bytes, bytearray, memoryview)):
            direct.append(1)
        return raw_json(s, *a, **k)
    json.loads = spy
    t0 = time.perf_counter()
    db, ge = open_game(path)
    print(f"  다시 켜기 {time.perf_counter() - t0:.1f}초")
    from records import lineup_pack as lp
    conn = db.get_conn()
    c = conn.cursor()
    ts, SL = teams_of(c)
    kinds, wrong, rows = {}, 0, 0
    t0 = time.perf_counter()
    for tbl, role in (("team_season_lineup_half", False), ("team_season_lineup", True)):
        for t, y, f, s, b in c.execute(f"SELECT team_id, year, formation, slots_json, bench_json FROM hist.{tbl}"):
            rows += 1
            kinds.setdefault("원문" if isinstance(s, str) else "압축", set()).add(y)
            if (lp.unpack(s), lp.unpack(b)) != lineup(t, y, SL[f], role):
                wrong += 1
    check("껐다 켠 뒤 모든 라인업이 저장 전 원문과 같음", rows == 2 * n * len(ts) and not wrong, f"{rows:,}행 중 다른 행 {wrong}")
    check("첫 시즌(옛 기록)은 원문 그대로, 새 시즌은 전부 압축", kinds == {"원문": {Y0}, "압축": set(range(Y0 + 1, Y0 + n))} if n > 1 else True)
    tids = [t for t, _f, _l in ts[::190]]
    years = sorted({Y0, Y0 + 1, Y0 + 2, Y0 + n - 1} & set(range(Y0, Y0 + n)))
    t0 = time.perf_counter()
    got = read_all(db, ge, years, tids)
    t_pack = time.perf_counter() - t0
    for y in years[:3]:
        ans = ballon_answer(c, y, SL)
        ctx = ge._ballon_league_ctx(c, y)
        miss = sum(ctx[t]["exp"] != ans[t] for t in ans)
        check(f"발롱도르 예상 순위 = 정답 ({y}년, {'원문' if y == Y0 else '압축'})", len(ans) > 10000 and not miss, f"{len(ans):,}팀 중 다른 팀 {miss}")
    keep = lp.loads
    lp.loads = lambda *a, **k: []
    ctx = ge._ballon_league_ctx(c, Y0 + 1)
    lp.loads = keep
    ans = ballon_answer(c, Y0 + 1, SL)
    check("이 시험이 발롱도르 누락을 잡아냄(일부러 안 읽게 했을 때)", sum(ctx[t]["exp"] != ans[t] for t in ans) == len(ans))
    check("압축본을 json.loads에 바로 넣은 곳 없음", not direct, len(direct))
    check("못 읽은 칸 없음", not lp.FAILED, len(lp.FAILED))

    # 손상 — 한 팀·한 해의 상반기 두 칸만
    bt, by = tids[3], Y0 + 1
    s, b = c.execute("SELECT slots_json, bench_json FROM hist.team_season_lineup_half WHERE team_id=? AND year=?", (bt, by)).fetchone()
    hurt = [bytes(v[:40]) + bytes([v[40] ^ 1]) + bytes(v[41:]) for v in (s, b)]
    c.execute("UPDATE hist.team_season_lineup_half SET slots_json=?, bench_json=? WHERE team_id=? AND year=?", (*hurt, bt, by))
    conn.commit()
    import world_browser as wb
    broke = wb.get_team_season_lineup(bt, by, half=True)
    near = wb.get_team_season_lineup(tids[4], by, half=True)
    ctx = ge._ballon_league_ctx(c, by)
    lid = dict((t, l) for t, _f, l in ts)
    changed = {lid[t] for t in ans if ctx[t]["exp"] != ans[t]}
    log = open(ge._live_log_path(), encoding="utf-8", errors="replace").read()
    line = [x for x in log.splitlines() if "[LINEUP]" in x]
    check("손상된 팀·연도만 빈 기록, 옆 팀은 정상", not broke["starters"] and not broke["bench"] and len(near["starters"]) == 11)
    check("손상이 로그에 연도·팀·칸으로 남음(칸마다 한 줄)", len(line) == 2 and all(f"{by}년 상반기 팀 id {bt}" in x for x in line), len(line))
    check("발롱도르도 멈추지 않고 그 팀 리그만 영향", ctx[bt]["exp"] is None and changed <= {lid[bt]})
    if line:
        print("     " + line[0].strip())
    c.execute("UPDATE hist.team_season_lineup_half SET slots_json=?, bench_json=? WHERE team_id=? AND year=?", (s, b, bt, by))

    # 같은 내용을 전부 원문으로 되돌린 세이브와 비교(이 해들만)
    for tbl, role in (("team_season_lineup_half", False), ("team_season_lineup", True)):
        for y in years:
            c.executemany(f"UPDATE hist.{tbl} SET slots_json=?, bench_json=? WHERE team_id=? AND year=?",
                          [(*lineup(t, y, SL[f], role), t, y) for t, f, _l in ts])
    conn.commit()
    t0 = time.perf_counter()
    want = read_all(db, ge, years, tids)
    t_raw = time.perf_counter() - t0
    for k in want:
        check(f"{k}: 압축 = 원문", got[k] == want[k] and len(repr(want[k])) > 200, f"{len(repr(want[k])):,}자")
    print(f"  읽기 전체: 압축 {t_pack:.1f}초 · 원문 {t_raw:.1f}초 · 최대 메모리 {peak_mb()}MB")
    conn.commit()


def static():
    """라인업 표의 두 칸을 SQL로 읽는 파일은 모두 lineup_pack을 써야 한다."""
    miss = []
    for d, ds, fs in os.walk(ROOT):
        ds[:] = [x for x in ds if x not in ("tools", "__pycache__", ".git", "qa_runs")]
        for f in fs:
            if f.endswith(".py") and f != "apply_past_records.py":
                s = open(os.path.join(d, f), encoding="utf-8", errors="replace").read()
                if re.search(r"SELECT[^;]{0,80}(slots_json|bench_json)", s) and "team_season_lineup" in s and "lineup_pack" not in s:
                    miss.append(f)
    check("라인업을 읽는 파일이 모두 압축 읽기를 씀", not miss, ", ".join(miss) or "빠진 파일 없음")


def save():
    import database
    from records import lineup_pack as lp
    p = database._history_db_path()
    if not os.path.exists(p):
        print("기록 파일이 없습니다:", p)
        return
    from pathlib import Path
    c = sqlite3.connect(Path(p).resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
    for tbl in lp.TABLES:
        st = {}
        for t, y, s, b in c.execute(f"SELECT team_id, year, slots_json, bench_json FROM {tbl}"):
            r = st.setdefault(y, [0, 0, 0])
            r[0 if isinstance(s, str) else 1] += 1
            for col, v in (("slots_json", s), ("bench_json", b)):
                try:
                    json.loads(lp.unpack(v) or "[]")
                except Exception as e:
                    r[2] += 1
                    print(f"  손상: {tbl} {y}년 팀 id {t} {col} {e!r}")
        print(tbl, "— 기록 없음" if not st else "")
        for y in sorted(st):
            print(f"  {y}년: 원문 {st[y][0]:,}팀 · 압축 {st[y][1]:,}팀 · 손상 {st[y][2]}칸")
    c.close()


def main():
    a = sys.argv[1:]
    if a[:1] == ["save"]:
        return save()
    if a[:1] in (["_write"], ["_read"]):
        (write if a[0] == "_write" else read)(a[1], int(a[2]))
        sys.stdout.flush()
        os._exit(1 if BAD else 0)
    n = max(3, int(a[0])) if a else 6
    import zlib
    print(f"파이썬 {sys.version.split()[0]} · {sys.platform} · zlib {zlib.ZLIB_RUNTIME_VERSION} · SQLite {sqlite3.sqlite_version} · 라인업 {n}시즌")
    static()
    d = tempfile.mkdtemp(prefix="lineup_test_")
    ok = not BAD
    try:
        for step, title in (("_write", "① 저장"), ("_read", "② 껐다 켜서 읽기")):
            print(title, flush=True)
            r = subprocess.run([sys.executable, os.path.abspath(__file__), step, os.path.join(d, "game.db"), str(n)],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace", cwd=d)
            lines = r.stdout.splitlines()
            print("\n".join(x for x in lines if x.startswith("  ")))
            if r.returncode:
                ok = False
                if not any(x.startswith("  실패") for x in lines):
                    print("\n".join(lines[-25:]))
                break
    finally:
        shutil.rmtree(d, ignore_errors=True)
    print("결과: 모두 통과" if ok else "결과: 실패한 항목이 있습니다 — 이 화면을 그대로 보내 주세요")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main() or 0)