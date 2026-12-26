"""[2026-12-25 신설, 신민용 승인] 팀 라인업 기록 압축 — hist.team_season_lineup · team_season_lineup_half의 slots_json · bench_json.

새로 저장하는 칸만 zlib 6단계로 압축한다(시즌당 약 38MB → 9.5MB). 표 구조는 그대로고, 칸의 저장 종류로 형식을 구분한다:
  · TEXT = 예전 원문 JSON — 바꾸지 않고 그대로 읽는다(옛 기록은 변환하지 않는다. 한 표에 두 형식이 섞여 있어도 된다)
  · BLOB = 압축본 — 풀면 예전에 저장하던 원문 글자와 완전히 같다

쓰기는 기록 저장 스레드 한 곳(database._history_worker_loop → pack_rows). 읽기는 **반드시 loads()로** 한다 — json.loads에 압축본을 그대로
넣으면 예외가 나는데, 예외를 넘기는 곳(발롱도르 예상 순위 game_engine._ballon_league_ctx 등)에서는 오류 없이 결과만 달라진다.
두 표의 이 칸을 읽는 코드를 새로 만들면 tools/test_lineup_pack.py를 돌려 빠진 곳이 없는지 확인한다.
"""
import json
import threading
import zlib

TABLES = ("team_season_lineup", "team_season_lineup_half")
LEVEL = 6
FAILED = {}          # 읽지 못한 칸 {(표, 연도, 팀, 칸): 이유} — 이번 실행에서 찾은 것
_lock = threading.Lock()


def pack(text):
    """원문 JSON 글자 → 압축본. 글자가 아니면(None·이미 압축본) 그대로."""
    return zlib.compress(text.encode("utf-8"), LEVEL) if isinstance(text, str) else text


def unpack(value):
    """저장된 칸 → 원문 JSON 글자. 압축본이 손상됐으면 예외(zlib이 검사 합으로 찾아낸다)."""
    return zlib.decompress(value).decode("utf-8") if isinstance(value, (bytes, bytearray, memoryview)) else value


def pack_rows(rows):
    """저장할 행 (team_id, year, formation, slots_json, bench_json) 목록 → 두 칸을 압축한 새 목록."""
    return [(t, y, f, pack(s), pack(b)) for t, y, f, s, b in rows]


def loads(value, team_id, year, col, half=False):
    """저장된 칸 → 목록(원문·압축본 모두). 빈 칸이면 []. half: team_season_lineup_half에서 읽은 칸.
    못 읽으면 팀·연도·칸을 콘솔과 live_sim.log에 남기고(같은 칸은 한 번) 그 칸만 빈 기록 []으로 돌려준다 — 다른 팀·연도는 영향이 없다."""
    if value is None or value == "":
        return []
    try:
        out = json.loads(unpack(value))
        if not isinstance(out, list):
            raise ValueError(f"목록이 아님({type(out).__name__})")
        return out
    except Exception as e:
        _report((TABLES[1] if half else TABLES[0], year, team_id, col), value, e)
        return []


def _report(key, value, e):
    with _lock:
        if key in FAILED:
            return
        FAILED[key] = repr(e)
    kind = "원문" if isinstance(value, str) else "압축본"
    msg = (f"[LINEUP] 라인업 기록을 읽지 못함: {key[1]}년 {'상반기' if key[0] == TABLES[1] else '하반기'} 팀 id {key[2]} · {key[3]} "
           f"({kind} {len(value)}) — 이 칸만 빈 기록으로 처리: {e!r}")
    try:
        from database import _history_log
        _history_log(msg)
    except Exception:
        print(msg)