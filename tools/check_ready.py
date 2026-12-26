# -*- coding: utf-8 -*-
"""시험 전 확인 — 게임이 꺼졌는지 · 수정 파일이 모두 같은 버전인지 · 세이브 시점 · 마지막 연도 전환 오류 · 백업.

  py tools/check_ready.py           확인만 한다(아무것도 고치지 않는다)
  py tools/check_ready.py backup    확인하고, 게임이 꺼져 있으면 세이브를 DB/backup_날짜_시각/ 에 복사한다
"""
import glob
import hashlib
import os
import re
import shutil
import sqlite3
import sys
import time
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(ROOT, "DB")
GAME, HIST = os.path.join(DB, "game.db"), os.path.join(DB, "game.history.db")
FILES = {      # 파일: [이번 버전, 그 전 버전들]
    "ai_lifecycle.py": ["25ed201bb0", "e179bef205"],
    "database.py": ["3e38cc5e46", "32d8971860", "155f188f96"],
    "game_engine.py": ["a4dfae7365", "a18aac29ab"],
    "world_browser.py": ["ecf9764180", "f58c994174"],
    "club/club_finance.py": ["ecee3cabba", "2488937701"],
    "mode/roster.py": ["718a0696a5", "c299f60ee7"],
    "mode/custom_team.py": ["80d55daa5f", "0248e1e0a1"],
    "records/lineup_pack.py": ["a45cc6d09f"],
    "records/past_records.py": ["604a106787"],
    "youth/virtual_youth.py": ["bf6858153c", "60e9b2782a"],
    "tools/test_lineup_pack.py": ["39ffa7691b"],
}


def in_use(path):
    """다른 프로그램이 이 파일을 열고 있나(윈도우에서만 알 수 있다). 같은 이름으로 바꿔 보는 것이라 파일은 그대로다."""
    if not os.path.exists(path):
        return False
    try:
        os.rename(path, path)
        return False
    except OSError:
        return True


def ro(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=2)


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def logs():
    out = []
    for n in ("live_sim.prev.log", "live_sim.log"):
        p = os.path.join(DB, n)
        if os.path.exists(p):
            out += open(p, encoding="utf-8", errors="replace").read().splitlines()
    return out


def main():
    stop = []
    print("1. 게임 종료")
    used = [os.path.basename(p) for p in (GAME, HIST) if in_use(p)]
    if used:
        stop.append("게임이 아직 켜져 있음")
        print(f"   ! 아직 열려 있음: {', '.join(used)} — 게임을 끄거나 작업 관리자에서 python을 끝내고 다시 실행하세요")
    else:
        print("   꺼져 있음" + ("" if os.name == "nt" else " (이 운영체제에서는 확인할 수 없음)"))
    lines = logs()
    last = [x for x in lines if "[끄기]" in x or "[켜기]" in x]
    if last:
        print("   마지막 기록: " + last[-1].strip()[:150])

    print("2. 수정 파일")
    for f, (new, *old) in FILES.items():
        p = os.path.join(ROOT, *f.split("/"))
        if not os.path.exists(p):
            s = "없음 — 넣어야 함"
        else:
            with open(p, "rb") as fh:
                h = hashlib.md5(fh.read().replace(b"\r\n", b"\n").rstrip(b"\n")).hexdigest()[:10]
            s = "이번 버전" if h == new else "예전 버전 — 다시 넣어야 함" if h in old else "내용이 다름 — 다른 창에서 고친 듯"
        if s != "이번 버전":
            stop.append(f"{f}: {s}")
        print(f"   {'  ' if s == '이번 버전' else '! '}{f}: {s}")

    print("3. 세이브")
    if used:
        print("   게임을 끈 뒤에 확인합니다")
    elif not os.path.exists(GAME):
        print("   세이브가 없습니다(새로 시작하면 만들어집니다)")
    else:
        try:
            c = ro(GAME)
            r = c.execute("SELECT current_year, current_week FROM season_state WHERE id=1").fetchone()
            c.close()
            print(f"   {r[0]}년 {r[1]}주차 · game.db {os.path.getsize(GAME) / 1e6:.0f}MB" if r else "   아직 시작하지 않은 세계")
            if not os.path.exists(HIST):
                raise RuntimeError("game.history.db가 없음")
            c = ro(HIST)
            k = {"text": 0, "blob": 0}
            for t in ("team_season_lineup", "team_season_lineup_half"):
                for ty, n in c.execute(f"SELECT typeof(slots_json), COUNT(*) FROM {t} GROUP BY 1"):
                    k[ty] = k.get(ty, 0) + n
            c.close()
            print(f"   기록 파일 {os.path.getsize(HIST) / 1e6:.0f}MB · 라인업 원문 {k['text']:,}행, 압축 {k['blob']:,}행")
        except Exception as e:
            stop.append("세이브를 읽지 못함")
            print(f"   ! 세이브를 읽지 못함: {e!r}")

    print("4. 마지막 연도 전환 오류")
    at = [i for i, x in enumerate(lines) if "연도 전환이 중간에 끊김" in x]
    if not at:
        print("   로그에 없음")
    else:
        i = at[-1]
        print("   " + lines[i].strip())
        for x in lines[i + 1:i + 80]:
            if re.match(r"\[\d\d-\d\d ", x):
                break
            if x.strip():
                print("   | " + x.rstrip()[:170])

    print("5. 백업")
    for p in sorted(glob.glob(os.path.join(DB, "*.before_split.bak")) + glob.glob(os.path.join(DB, "backup_*"))):
        print(f"   있음: {os.path.basename(p)}")
    if sys.argv[1:2] != ["backup"]:
        print("   새로 만들려면: py tools/check_ready.py backup")
    elif used or not os.path.exists(GAME) or "세이브를 읽지 못함" in stop:
        print("   ! 만들지 않음 — 위 문제를 먼저 해결하세요")
    else:
        src = [p for p in (GAME, GAME + "-wal", HIST, HIST + "-wal") if os.path.exists(p)]
        need = sum(map(os.path.getsize, src))
        if shutil.disk_usage(DB).free < need * 1.1 + 5e7:
            stop.append("백업할 공간 부족")
            print(f"   ! 빈 공간이 부족합니다({need / 1e6:.0f}MB 필요)")
        else:
            d = os.path.join(DB, time.strftime("backup_%Y%m%d_%H%M%S"))
            os.makedirs(d)
            for p in src:
                shutil.copy2(p, d)
            if all(sha(p) == sha(os.path.join(d, os.path.basename(p))) for p in src):
                print(f"   만듦: DB/{os.path.basename(d)} ({need / 1e6:.0f}MB, 원본과 같음을 확인)")
            else:
                stop.append("백업이 원본과 다름")
                print("   ! 복사본이 원본과 다릅니다 — 게임이 꺼져 있는지 확인하고 다시 하세요")

    print("\n결과: " + ("시험을 시작해도 됩니다" if not stop else "먼저 해결할 것 — " + " / ".join(stop)))
    return 1 if stop else 0


if __name__ == "__main__":
    sys.exit(main())