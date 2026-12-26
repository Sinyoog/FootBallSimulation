"""[2026-12-25 신설, 신민용 승인] 다시 바뀌지 않는 지난 기록 두 가지를 본 DB(game.db)에서 기록 DB(game.history.db)로 옮긴다.

본 DB는 실행 중 메모리에 통째로 있고 자동저장 때마다 통째로 복사된다. 해가 쌓일수록 커지는 지난 기록을 빼면 저장 중 메모리와
디스크 쓰기가 줄어든다. 옮기는 것:
  · ai_transfer_log_archive  5시즌 지난 이적 보관표 — 이름 그대로 기록 DB로(본 DB에는 이 표가 없다)
  · intl_half_stats          국가대표 선발용 상반기 추정 기록 — 지난 해 행만 hist.intl_half_stats_past로(게임은 그 해 것만 읽는다)

읽는 쪽 코드는 그대로다. SQLite는 스키마를 안 붙인 표 이름을 본 DB → 붙인 DB 순서로 찾으므로 "FROM ai_transfer_log_archive"가 기록 DB의
표를 읽는다. 그래서 **본 DB에 같은 이름의 표가 (비어 있어도) 생기면 옛 기록이 전부 가려진다** — 만드는 코드는 is_split을 먼저 보고,
켤 때마다 _absorb_main_table이 가리는 표가 없는지 확인한다.

두 파일의 시점: 기록 DB는 커밋 즉시 디스크에 남고 본 DB는 자동저장한 시점으로 돌아간다. 그래서
  · 옮길 때 — 기록 DB에 쓰고, 디스크에 확정하고, 행을 대조한 뒤에만 본 DB에서 지운다(본 저장이 기록보다 앞설 수 없다).
  · 켤 때 — 본 DB가 옮기기 전 시점이면 같은 행이 양쪽에 있다. 본 DB를 기준으로 기록 DB 쪽을 지운다(on_load).
  · 지운 행 — 유스 전용 선수 정리는 보관표 행도 지운다. 지운 행을 따로 적어 두고(stash_delete), 켰을 때 그 선수가 본 DB에 아직 있으면
    (= 지우기 전 시점) 되살린다.
"""
import os
import sqlite3
import time

FLAG = "past_records_split_v1"
ARCH = "ai_transfer_log_archive"
UNDO = "ai_transfer_log_archive_undo"
HALF = "intl_half_stats_past"
HALF_COLS = ("player_id, year, team_id, matches, goals, assists, clean_sheets, saves, goals_conceded")
_ARCH_INDEXES = (("idx_ai_transfer_log_archive_player", "player_id"),
                 ("idx_ai_transfer_log_archive_teams", "from_team_id, to_team_id"))
_ARCH_COLDEF = ("id INTEGER PRIMARY KEY, season INTEGER, year INTEGER, player_id INTEGER, from_team_id INTEGER, to_team_id INTEGER, "
                "player_position TEXT DEFAULT '', player_role TEXT DEFAULT '', is_mid_season INTEGER DEFAULT 0, "
                "is_loan INTEGER DEFAULT 0, loan_return_year INTEGER DEFAULT 0, salary INTEGER DEFAULT 0, "
                "transfer_type TEXT DEFAULT '', fee INTEGER DEFAULT 0, contract_end_year INTEGER DEFAULT 0")


def is_split(c):
    """이 세이브가 이미 옮긴 세이브인가(본 DB의 meta 표시)."""
    try:
        r = c.execute("SELECT value FROM main.meta WHERE key=?", (FLAG,)).fetchone()
    except sqlite3.OperationalError:
        return False
    return bool(r and r[0] == "1")


def _has(c, schema, name):
    return c.execute(f"SELECT 1 FROM {schema}.sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _cols(c, schema, name):
    return [r[1] for r in c.execute(f"PRAGMA {schema}.table_info({name})").fetchall()]


def _coldef(c, schema, name):
    """표의 열 정의(이름 · 종류 · 기본값 · 기본키)를 그대로 옮겨 적은 문장."""
    out = []
    for r in c.execute(f"PRAGMA {schema}.table_info({name})").fetchall():
        out.append(f"{r[1]} {r[2] or ''}".rstrip() + (f" DEFAULT {r[4]}" if r[4] is not None else "")
                   + (" PRIMARY KEY" if r[5] else ""))
    return ", ".join(out)


def _make_side_tables(c):
    """되살리기용 표와 상반기 추정 보관표 — 없을 때만 만든다."""
    if not _has(c, "hist", UNDO):
        c.execute(f"CREATE TABLE hist.{UNDO}({_coldef(c, 'hist', ARCH)})")
    if not _has(c, "hist", HALF):
        c.execute(f"CREATE TABLE hist.{HALF}(player_id INTEGER, year INTEGER, team_id INTEGER, matches INTEGER, goals INTEGER, "
                  "assists INTEGER, clean_sheets INTEGER, saves INTEGER, goals_conceded INTEGER, "
                  "PRIMARY KEY(year, player_id)) WITHOUT ROWID")
    if not _has(c, "hist", "past_records_state"):
        c.execute("CREATE TABLE hist.past_records_state(id INTEGER PRIMARY KEY, synced INTEGER)")


def _sync_to_disk(conn):
    """지금까지 커밋한 기록 DB 내용을 디스크에 확정한다. 평소(synchronous=NORMAL)에는 커밋해도 정전 때 마지막 몇 건이 사라질 수
    있어, 본 DB에서 지우기 전에 이 커밋만 FULL로 해서 앞선 기록까지 함께 확정한다."""
    conn.commit()
    conn.execute("PRAGMA hist.synchronous=FULL")
    try:
        conn.execute("INSERT INTO hist.past_records_state(id, synced) VALUES(1, 1) "
                     "ON CONFLICT(id) DO UPDATE SET synced=synced+1")
        conn.commit()
    finally:
        conn.execute("PRAGMA hist.synchronous=NORMAL")


def _unlike(c, src, dst, cols, key, where="1", args=()):
    """src의 행(where) 가운데 dst에 똑같이 들어 있지 않은 행 수. 기본키로 짝지어 모든 열을 비교한다 — 한 번 훑고 끝나 수백만 행도 메모리를
    거의 안 쓴다(EXCEPT는 두 표를 통째로 정렬해 담는다)."""
    n = c.execute(f"SELECT COUNT(*) FROM {src} WHERE {where}", args).fetchone()[0]
    names = [x.strip() for x in cols.split(",")]
    on = " AND ".join(f"b.{k}=a.{k}" for k in key)
    eq = " AND ".join(f"a.{x} IS b.{x}" for x in names)
    ok = c.execute(f"SELECT COUNT(*) FROM (SELECT * FROM {src} WHERE {where}) a CROSS JOIN {dst} b ON {on} WHERE {eq}", args).fetchone()[0]
    return n - ok


def _wait_history():
    """기록 저장 스레드가 쓰는 중이면 끝날 때까지 기다린다 — 두 연결이 기록 DB에 동시에 쓰지 않게."""
    from database import history_sync_for_read
    history_sync_for_read()


# ── 처음 한 번 옮기기 ─────────────────────────────────────────────
def _backup_save(n):
    """옮기기 전 세이브(game.db)의 사본 game.db.before_split.bak을 만들고 보관표 행 수(n)를 대조한다."""
    import database as _db
    if not os.path.exists(_db.DB_PATH):
        return None
    bak = _db.DB_PATH + ".before_split.bak"
    tmp = bak + ".tmp"
    if os.path.exists(tmp):
        _db._retry_on_windows_lock(os.remove, tmp)
    src = sqlite3.connect(_db.DB_PATH, timeout=30)
    dst = sqlite3.connect(tmp, timeout=30)
    try:
        src.backup(dst)
        got = dst.execute(f"SELECT COUNT(*) FROM {ARCH}").fetchone()[0] if _has(dst, "main", ARCH) else 0
    finally:
        dst.close()
        src.close()
    if got != n:
        _db._retry_on_windows_lock(os.remove, tmp)
        raise RuntimeError(f"백업 확인 실패: 보관표 {n}행 / 백업 {got}행")
    _db._retry_on_windows_lock(os.replace, tmp, bak)
    return bak


def migrate(conn):
    """init_db 끝에서 부른다. 아직 안 옮긴 세이브면 옮기고, 이미 옮겼으면 가리는 표가 없는지만 본다.
    실패하면 본 DB는 옮기기 전 그대로 두고(게임은 예전 방식으로 계속된다) 다음에 켤 때 다시 한다."""
    c = conn.cursor()
    if is_split(c):
        if not _has(c, "hist", ARCH):       # 기록 DB 파일만 다른 것으로 바뀐 경우 — 옛 이적은 없지만 화면이 멈추지 않게
            print("[PAST] 기록 DB에 이적 보관표가 없습니다 — game.history.db가 이 세이브의 짝인지 확인하세요")
            c.execute(f"CREATE TABLE hist.{ARCH}({_ARCH_COLDEF})")
            for name, on in _ARCH_INDEXES:
                c.execute(f"CREATE INDEX hist.{name} ON {ARCH}({on})")
            _make_side_tables(c)
            conn.commit()
        _absorb_main_table(conn)
        return
    if not _has(c, "main", ARCH):
        return
    t0 = time.perf_counter()
    try:
        _wait_history()
        n = c.execute(f"SELECT COUNT(*) FROM main.{ARCH}").fetchone()[0]
        r = c.execute("SELECT current_year FROM main.season_state WHERE id=1").fetchone() if _has(c, "main", "season_state") else None
        year = r[0] if r and r[0] else None
        n_half = _old_half_count(c, year)
        bak = _backup_save(n) if n or n_half else None
        conn.commit()
        # 옮기다 꺼졌거나 옛 세이브로 되돌린 경우 기록 DB에 남은 것은 낡은 사본이다 — 본 DB가 원본이므로 새로 만든다
        for t in (ARCH, UNDO, HALF):
            c.execute(f"DROP TABLE IF EXISTS hist.{t}")
        cols = ", ".join(_cols(c, "main", ARCH))
        c.execute(f"CREATE TABLE hist.{ARCH}({_coldef(c, 'main', ARCH)})")
        c.execute(f"INSERT INTO hist.{ARCH}({cols}) SELECT {cols} FROM main.{ARCH} ORDER BY id")
        for name, on in _ARCH_INDEXES:
            c.execute(f"CREATE INDEX hist.{name} ON {ARCH}({on})")
        _make_side_tables(c)
        miss, m = _unlike(c, f"main.{ARCH}", f"hist.{ARCH}", cols, ("id",)), c.execute(f"SELECT COUNT(*) FROM hist.{ARCH}").fetchone()[0]
        if miss or m != n:
            raise RuntimeError(f"이적 보관표 대조 실패: 다른 행 {miss} · {n}행 → {m}행")
        if n_half:
            _copy_old_half(c, year)
        _sync_to_disk(conn)
        # 여기부터 본 DB(메모리) — 디스크의 game.db는 다음 저장 전까지 옮기기 전 그대로다. 표시를 먼저 적어(트랜잭션 시작) 표 삭제와
        # 함께 확정되거나 함께 취소되게 한다 — 표만 지워지고 표시가 없으면 다음에 빈 표가 만들어져 옛 기록이 가려진다
        c.execute("INSERT OR REPLACE INTO main.meta(key, value) VALUES(?, '1')", (FLAG,))
        c.execute(f"DROP TABLE main.{ARCH}")
        if n_half:
            c.execute("DELETE FROM main.intl_half_stats WHERE year<?", (year,))
        conn.commit()
    except Exception as e:
        conn.rollback()
        print(f"[PAST] 지난 기록 옮기기를 미룹니다(세이브는 그대로, 다음에 켤 때 다시): {e!r}")
        return
    if n or n_half:
        try:
            conn.execute("VACUUM main")      # 뺀 만큼 저장 크기가 실제로 줄게
            conn.execute("PRAGMA hist.wal_checkpoint(TRUNCATE)")      # 옮기느라 커진 임시 파일(-wal)을 바로 비운다
        except sqlite3.OperationalError:
            pass
        print(f"[PAST] 지난 기록을 기록 DB로 옮김: 이적 {n:,}행 · 상반기 추정 {n_half:,}행 {time.perf_counter() - t0:.1f}초"
              + (f" · 옮기기 전 세이브 → {os.path.basename(bak)}" if bak else ""))


def _absorb_main_table(conn):
    """옮긴 세이브인데 본 DB에 보관표가 또 있으면(예전 코드로 켜서 생긴 경우) 그 행을 기록 DB로 합치고 없앤다."""
    c = conn.cursor()
    if not _has(c, "main", ARCH):
        return
    try:
        _wait_history()
        n = c.execute(f"SELECT COUNT(*) FROM main.{ARCH}").fetchone()[0]
        if n:
            hc = set(_cols(c, "hist", ARCH))
            cols = ", ".join(x for x in _cols(c, "main", ARCH) if x in hc)
            c.execute(f"INSERT OR REPLACE INTO hist.{ARCH}({cols}) SELECT {cols} FROM main.{ARCH}")
            _sync_to_disk(conn)
        c.execute(f"DROP TABLE main.{ARCH}")
        conn.commit()
        print(f"[PAST] 본 DB에 다시 생긴 이적 보관표 {n:,}행을 기록 DB로 합침")
    except Exception as e:
        conn.rollback()
        print(f"[PAST] 본 DB의 이적 보관표를 합치지 못함(다음에 켤 때 다시): {e!r}")


# ── 켤 때 두 파일의 시점 맞추기 ───────────────────────────────────
def on_load(conn):
    """세이브를 읽은 직후 — 본 DB보다 앞선 기록 DB 내용을 본 DB 시점으로 되돌린다. 정상 종료한 세이브면 아무 행도 안 바뀐다."""
    c = conn.cursor()
    if not is_split(c) or not _has(c, "hist", ARCH):
        return
    _make_side_tables(c)
    back = c.execute(f"SELECT COUNT(*) FROM hist.{UNDO}").fetchone()[0]
    if back:            # 지우기 전 시점으로 돌아왔으면(그 선수가 아직 있으면) 지운 행을 되살린다
        cols = ", ".join(_cols(c, "hist", ARCH))
        c.execute(f"INSERT OR IGNORE INTO hist.{ARCH}({cols}) SELECT {cols} FROM hist.{UNDO} "
                  "WHERE player_id IN (SELECT id FROM main.ai_players)")
        back = max(0, c.rowcount)
        c.execute(f"DELETE FROM hist.{UNDO}")
    gone = 0
    lo = c.execute("SELECT MIN(id) FROM main.ai_transfer_log").fetchone()[0]
    if lo is not None:  # 본 DB에 아직 있는 행 = 옮기기 전 시점
        c.execute(f"DELETE FROM hist.{ARCH} WHERE id>=? AND id IN (SELECT id FROM main.ai_transfer_log)", (lo,))
        gone += max(0, c.rowcount)
    r = c.execute("SELECT seq FROM main.sqlite_sequence WHERE name='ai_transfer_log'").fetchone()
    if r and r[0]:      # 본 DB가 아직 만들지 않은 번호 = 미래 기록(옛 game.db로 되돌린 경우)
        c.execute(f"DELETE FROM hist.{ARCH} WHERE id>?", (r[0],))
        gone += max(0, c.rowcount)
    y = [c.execute("SELECT current_year FROM main.season_state WHERE id=1").fetchone()]
    if _has(c, "main", "intl_half_stats"):
        y.append(c.execute("SELECT MIN(year) FROM main.intl_half_stats").fetchone())
    y = [v[0] for v in y if v and v[0] is not None]
    if y:
        c.execute(f"DELETE FROM hist.{HALF} WHERE year>=?", (min(y),))
        gone += max(0, c.rowcount)
    conn.commit()
    if back or gone:
        print(f"[PAST] 저장 시점에 맞춤: 지난 기록 되살림 {back:,}행 · 정리 {gone:,}행")


# ── 시즌마다 옮기기 ───────────────────────────────────────────────
def _old_half_count(c, year):
    if not year or not _has(c, "main", "intl_half_stats"):
        return 0
    return c.execute("SELECT COUNT(*) FROM main.intl_half_stats WHERE year<?", (year,)).fetchone()[0]


def _copy_old_half(c, year):
    c.execute(f"INSERT OR REPLACE INTO hist.{HALF}({HALF_COLS}) SELECT {HALF_COLS} FROM main.intl_half_stats WHERE year<?", (year,))
    left = _unlike(c, "main.intl_half_stats", f"hist.{HALF}", HALF_COLS, ("year", "player_id"), "year<?", (year,))
    if left:
        raise RuntimeError(f"상반기 추정 기록 대조 실패: {left}행")


def archive_transfers(conn, cutoff, cols):
    """연도 전환 때 — season<cutoff인 이적 기록(cols)과 지난 해 상반기 추정 기록을 기록 DB로 옮긴다. 대조에 실패하면 본 DB에서 지우지
    않는다(행은 그대로 남아 다음 해에 다시 옮겨진다)."""
    c = conn.cursor()
    try:
        _wait_history()
        r = c.execute("SELECT current_year FROM main.season_state WHERE id=1").fetchone()
        year = r[0] if r else None
        n = c.execute("SELECT COUNT(*) FROM main.ai_transfer_log WHERE season<?", (cutoff,)).fetchone()[0] if cutoff > 0 else 0
        n_half = _old_half_count(c, year)
        if not n and not n_half:
            return
        if n:
            c.execute(f"INSERT OR REPLACE INTO hist.{ARCH}({cols}) SELECT {cols} FROM main.ai_transfer_log WHERE season<?", (cutoff,))
            miss = _unlike(c, "main.ai_transfer_log", f"hist.{ARCH}", cols, ("id",), "season<?", (cutoff,))
            if miss:
                raise RuntimeError(f"이적 보관 대조 실패: {miss}행")
        if n_half:
            _copy_old_half(c, year)
        _sync_to_disk(conn)
        if n:
            c.execute("DELETE FROM main.ai_transfer_log WHERE season<?", (cutoff,))
        if n_half:
            c.execute("DELETE FROM main.intl_half_stats WHERE year<?", (year,))
        conn.commit()
    except Exception as e:
        conn.rollback()
        print(f"[PAST] 지난 기록을 이번에 옮기지 않음(본 DB에 그대로 있음, 다음 해에 다시): {e!r}")


def stash_delete(cur, ids):
    """보관표에서 이 선수들의 행을 지우기 직전에 부른다 — 저장 전에 꺼졌을 때 되살릴 사본을 남긴다(on_load)."""
    if not ids or not is_split(cur) or not _has(cur, "hist", UNDO):
        return
    cols = ", ".join(_cols(cur, "hist", ARCH))
    ph = ",".join("?" * len(ids))
    cur.execute(f"INSERT OR REPLACE INTO hist.{UNDO}({cols}) SELECT {cols} FROM hist.{ARCH} WHERE player_id IN ({ph})", list(ids))