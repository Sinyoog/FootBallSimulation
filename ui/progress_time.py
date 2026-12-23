# -*- coding: utf-8 -*-
"""ui/progress_time.py — 진행 바를 실제 걸리는 시간에 맞춰 움직이기 위한 시간 예측. [2026-12-23 신설, 신민용 승인]

  · 화면 전용이다. 게임·세이브(DB 폴더)·난수를 읽지도 쓰지도 않고, 게임 계산은 이 파일의 결과를 기다리지 않는다.
    예측이 틀려도 바의 속도만 달라진다. 여기서 나는 오류는 전부 여기서 끝난다(부르는 쪽으로 올리지 않는다).
  · 일을 단계(주 하나, 시즌 전환의 한 단계, 새 게임의 한 단계)로 나누고, 단계마다 예상 시간만큼 바에서 자리를 준다.
    단계 안에서는 시간이 흐른 만큼 움직이다가 예상보다 늦어지면 점점 천천히 — 그 단계 자리를 넘어가지 않는다.
    바는 뒤로 가지 않고, 일이 실제로 끝나기(finish) 전에는 99%를 넘지 않는다.
  · 걸린 시간은 progress_time.json(게임 폴더 바로 밑 — 세이브 폴더가 아님)에 모아 다음 예상에 쓴다. 파일이 없거나 깨졌으면 아래
    기본값으로 시작한다. 정상으로 끝난 만큼만 적는다: 여러 해 넘기기는 한 해가 끝날 때마다, 나머지는 전부 끝났을 때. 오류·중단·
    강제 종료로 끝나면 그 뒤의 측정은 버린다. 임시 파일에 다 쓴 뒤 바꿔 끼우므로 쓰다가 꺼져도 앞의 기록이 남는다.
  · [2026-12-23 버그수정, 신민용 리포트: "1년 진행이 왜 20분으로 뜨냐"] 예전엔 처음 잰 값은 검사 없이 그대로 적어서, 한 번 1050초 걸린
    단계(평소 25초쯤) 때문에 다음 해 예상이 통째로 20분대가 됐다. 이제 ① 한 번 크게 튄 값은 예상에 넣지 않고 따로 적어만 두며,
    다음에도 비슷하게 걸리면 그때 받아들인다(Book.add) ② 컴퓨터가 멈춰 있던 시간(절전 — 0.1초마다 그리는 화면이 FROZEN초 넘게 안
    그려짐)은 걸린 시간에서 뺀다(Meter._awake) ③ 예전 형식 기록에 남은 튄 값은 읽을 때 한 번 걸러낸다."""
import json
import math
import os
import time

VERSION = 2                     # 2: 값이 [평균 초, 횟수, 보류 중인 튄 값(초) 또는 0]
CAP = 0.99                      # 끝나기 전 최대
BLEND = 0.5                     # 새 측정의 몫(처음 한 번은 그대로) — 세이브가 커져 느려지는 것도 따라간다
SLOW_X, SLOW_S = 1.25, 10.0     # 한 단계가 예상의 이 배수 + 이 초를 넘기면 "예상보다 오래 걸리는 중"
OUTLIER, OUTLIER_S = 4.0, 30.0  # 아는 시간의 이 배수도, 이 초를 더한 것도 넘겼으면 튄 값 — 한 번이면 보류, 두 번 연속이면 받아들인다
FROZEN = 20.0                   # 화면이 이만큼 안 그려졌으면 컴퓨터가 멈춰 있던 것(절전) — 걸린 시간에서 뺀다
SEASON = tuple(f"52.{i}" for i in range(6))     # 시즌 전환(52주차)의 단계: 시작~첫 보고, 보고 0·1·2·3·4 뒤
NEWGAME = ("ng.prepare", "ng.players", "ng.world", "ng.create", "ng.save")

# 기본값(초) — 2001년 세이브로 잰 값. 단계 사이의 비율만 맞으면 되고, 한 번 끝나면 그 컴퓨터의 값으로 바뀐다.
DEFAULT = {"52.0": 34.0, "52.1": 11.8, "52.2": 11.0, "52.3": 70.0, "52.4": 27.3, "52.5": 16.2,
           "ng.prepare": 1.1, "ng.players": 15.0, "ng.world": 29.3, "ng.create": 15.5, "ng.save": 1.0,
           "3": 3.4, "4": 3.7, "5": 1.5, "25": 3.8, "28": 13.8, "31": 5.3, "43": 24.4, "44": 1.5, "46": 14.8,
           "1": 0.5, "2": 2.1}
DEFAULT_WEEK = 0.5


def default_path():
    try:
        from database import DB_DIR
        return os.path.join(os.path.dirname(os.path.abspath(DB_DIR)), "progress_time.json")
    except Exception:
        return None


class Book:
    """단계별 걸린 시간 기록 — {"solo:43": [평균 초, 횟수], …}. 앞부분은 상황: solo(팀 없음)·team(팀 소속, 내 리그 경기까지 돌아 더
    오래 걸림)·new(새 게임). 월드컵·대륙컵이 있는 해는 주마다 걸리는 시간이 달라, 주는 4년 주기별(@0~@3)로도 따로 적는다."""

    def __init__(self, path=None):
        self.path, self.data = path, {}
        try:
            with open(path, encoding="utf-8") as f:
                raw = json.load(f)
            if raw.get("version") in (1, VERSION):
                for k, v in raw["steps"].items():
                    s, n, held = float(v[0]), int(v[1]), float(v[2]) if len(v) > 2 else 0.0
                    if isinstance(k, str) and math.isfinite(s) and 0 <= s < 36000 and n > 0:
                        self.data[k] = [s, n, held if 0 <= held < 36000 else 0.0]
                if raw.get("version") == 1:         # 예전 형식 — 검사 없이 적힌 튄 값을 보류로 옮긴다
                    ref = {k: self._usual(k.split("@")[0].split(":")[-1]) for k in self.data}
                    for k, v in self.data.items():
                        if self._jumped(v[0], ref[k]):
                            v[0], v[2] = round(ref[k], 3), v[0]
        except Exception:
            pass                                    # 없음·깨짐 → 기본값으로 시작

    @staticmethod
    def _jumped(sec, usual):
        return sec > max(OUTLIER * usual, usual + OUTLIER_S)

    def _usual(self, key):
        """기록이 없는 단계의 보통 시간 = 기본값 × 이 컴퓨터의 빠르기(기본값이 있는 단계들의 기록 ÷ 기본값, 가운데 값)."""
        r = sorted(v[0] / DEFAULT[k] for q, v in self.data.items() if "@" not in q
                   for k in [q.split(":")[-1]] if DEFAULT.get(k, 0) >= 3)
        return DEFAULT.get(key, DEFAULT_WEEK) * (max(0.3, min(8.0, r[len(r) // 2])) if len(r) >= 5 else 1.0)

    def expect(self, kind, key, cycle=None):
        """이 단계의 예상 시간(초)."""
        for k in ([f"{kind}:{key}@{cycle}"] if cycle is not None else []) + [f"{kind}:{key}", f"solo:{key}", f"team:{key}"]:
            if k in self.data:
                return max(0.02, self.data[k][0])
        return max(0.02, self._usual(key))

    def add(self, kind, key, sec, cycle=None):
        """새 측정을 넣는다. 튄 값이라 예상에 넣지 않았으면 True."""
        usual, held_any = self.expect(kind, key, cycle), False
        for k in [f"{kind}:{key}"] + ([f"{kind}:{key}@{cycle}"] if cycle is not None else []):
            s, n, held = self.data.get(k) or (None, 0, 0.0)
            base = usual if s is None else s
            if self._jumped(sec, base):
                if held and max(sec, held) <= 2.0 * min(sec, held):     # 두 번 연속 비슷하게 오래 걸렸다 — 진짜로 느려진 것
                    self.data[k] = [round(sec, 3), n + 1, 0.0]
                else:
                    self.data[k], held_any = [round(base, 3), max(1, n), round(sec, 3)], True
            else:
                self.data[k] = [round(sec if s is None else s + BLEND * (sec - s), 3), n + 1, 0.0]
        return held_any

    def save(self):
        if not self.path:
            return False
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"version": VERSION, "steps": self.data}, f, ensure_ascii=False, indent=0, sort_keys=True)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
            return True
        except Exception:
            try:
                os.remove(tmp)
            except Exception:
                pass
            return False


class Meter:
    """진행 하나. steps: [(단계 이름, 4년 주기 0~3 또는 None), …] 차례대로.
    step(i) = i번째 단계가 시작됐다(그 앞은 끝났다) · view() = (0~1, 남은 초 또는 None — 음수면 예상을 넘긴 단계의 경과 초) · commit() = 여기까지 정상으로 끝남 → 기록 ·
    finish() = 전부 끝남 · abort() = 오류·중단(그 뒤의 측정을 버림)."""

    def __init__(self, book, kind, steps, clock=time.monotonic):
        self.book, self.kind, self.clock = book, kind, clock
        self.steps = list(steps)
        self.exp = [book.expect(kind, k, cy) for k, cy in self.steps]
        self.total = sum(self.exp) or 1.0
        self.i, self.t0 = 0, clock()
        self.done_exp = self.spent = 0.0            # 끝난 단계의 예상 합 · 실제 합
        self.samples, self.shown, self.last = [], 0.0, self.t0
        self.left, self.over = None, False
        self.drawn, self.frozen = None, 0.0         # 마지막으로 화면을 그린 때 · 지금 단계에서 멈춰 있던 시간(절전)

    def _awake(self, now, drawing=False):
        """절전 등으로 컴퓨터가 멈춰 있던 시간을 지금 단계에서 뺀다 — 화면은 0.1초마다 그리므로 오래 안 그려졌으면 멈춰 있던 것."""
        if self.drawn is not None and now - self.drawn > FROZEN:
            self.frozen += now - self.drawn
            self.t0 += now - self.drawn
            self.last = now
            self.drawn = now
        if drawing:
            self.drawn = now

    def step(self, i):
        """i번째 단계 시작. 건너뛴 단계(보고가 빠진 경우)는 끝난 것으로 치고 시간은 기록하지 않는다."""
        if self.over or not self.i < i <= len(self.steps):
            return
        now = self.clock()
        self._awake(now)
        sec = max(0.0, now - self.t0)
        if self.frozen:
            _note(f"{self.steps[self.i][0]} 단계 도중 컴퓨터가 {self.frozen:.0f}초 멈춰 있었음(절전 등) — 걸린 시간에서 뺌(실제 {sec:.0f}초)")
        if i == self.i + 1:
            self.samples.append((self.steps[self.i], sec))
        self.done_exp += sum(self.exp[self.i:i])
        # 크게 튄 단계는 빠르기 계산에 넣지 않는다 — 넣으면 남은 단계의 예상까지 같이 부푼다
        self.spent += sum(self.exp[self.i:i]) if Book._jumped(sec, sum(self.exp[self.i:i])) else sec
        self.i, self.t0, self.frozen = i, now, 0.0

    def _pace(self):
        """이 컴퓨터·이 세이브의 빠르기(실제 ÷ 예상) — 지금까지 끝난 단계로 잰다. 초반에는 조금만 믿는다."""
        k = 0.25 * self.total
        return max(0.2, min(8.0, (self.spent + k) / (self.done_exp + k)))

    def view(self):
        now = self.clock()
        if self.over:
            return self.shown, 0.0 if self.shown >= 1.0 else None
        self._awake(now, True)
        pace, x, e = self._pace(), 0.0, 0.0
        slow = None
        if self.i < len(self.steps):
            e = self.exp[self.i]
            if now - self.t0 > e * pace * SLOW_X + SLOW_S:
                slow = now - self.t0                 # 이 단계를 시작하고 지난 시간
            x = max(0.0, now - self.t0) / (e * pace)
            if x > 0.9:                              # 예상에 다다르면 천천히 — 그 단계의 자리는 넘지 않는다
                x = 1.0 - 0.1 * math.exp(-(x - 0.9) / 0.1)
        target = min(CAP, (self.done_exp + e * x) / self.total)
        dt, self.last = max(0.0, now - self.last), now
        if target > self.shown:                      # 예상보다 일찍 끝난 단계는 튀지 않고 빠르게 따라붙는다
            self.shown += (target - self.shown) * min(1.0, dt * 6.0)
        if slow is not None:                         # 남은 시간을 알 수 없다 — 지난 시간을 음수로 돌려준다(left_text가 글로 바꾼다)
            self.left = None                         # 다음 단계로 넘어가면 남은 시간을 새로 계산한다
            return self.shown, -slow
        left = (self.total - self.done_exp - e * x) * pace
        if self.left is None:
            self.left = left
        else:                                        # 시계처럼 줄어들면서 새 예상 쪽으로 천천히 맞춘다(숫자가 출렁이지 않게)
            now_left = max(0.0, self.left - dt)
            self.left = now_left + (left - now_left) * min(1.0, dt * 0.3)
        return self.shown, self.left

    def commit(self):
        """여기까지의 측정을 기록에 넣고 저장한다."""
        got, self.samples = self.samples, []
        for (key, cy), sec in got:
            if self.book.add(self.kind, key, sec, cy):
                _note(f"{key} 단계가 {sec:.0f}초 걸림(보통 {self.book.expect(self.kind, key, cy):.0f}초) — 이번 한 번은 다음 예상에 넣지 않음")
        return self.book.save() if got else False

    def finish(self):
        if self.over:
            return
        self.step(len(self.steps))
        self.over, self.shown = True, 1.0
        self.commit()

    def abort(self):
        self.over, self.samples = True, []


def _note(msg):
    """콘솔과 DB/live_sim.log에 한 줄 — 다음에 또 오래 걸리면 절전이었는지 게임이 느렸는지 여기서 가린다."""
    try:
        print("[진행 바] " + msg)
        from game_engine import _live_debug
        _live_debug("[진행 바] " + msg)
    except Exception:
        pass


def left_text(sec):
    """"약 1분 20초 남음" — 1분 아래는 5초, 위는 10초 단위."""
    if sec is None:
        return ""
    if sec < 0:
        t = int(-sec)
        return "예상보다 오래 걸리는 중 · " + (f"{t // 60}분 " if t >= 60 else "") + f"{t % 60}초째"
    if sec < 3:
        return "마무리하는 중"
    if sec < 57:
        return f"약 {max(5, int(round(sec / 5.0)) * 5)}초 남음"
    t = int(round(sec / 10.0)) * 10
    if t >= 3600:
        return f"약 {t // 3600}시간 {t % 3600 // 60}분 남음"
    return f"약 {t // 60}분" + (f" {t % 60}초" if t % 60 else "") + " 남음"


def week_steps(week, year, n):
    """week주차부터 n주 — 52주차는 시즌 전환 단계로 나눈다. 반환: (단계 목록, 각 주가 시작하는 단계 번호 목록 + 끝)."""
    steps, at = [], []
    for k in range(n):
        w, y = (week - 1 + k) % 52 + 1, year + (week - 1 + k) // 52
        at.append(len(steps))
        steps += [(s, None) for s in SEASON] if w == 52 else [(str(w), y % 4)]
    return steps, at + [len(steps)]


# ── 화면에서 부르는 함수 — 어떤 경우에도 예외를 올리지 않는다(실패하면 None: 화면은 예전 방식 바로 보여준다) ──
_BOOK = [None]


def book():
    if _BOOK[0] is None:
        _BOOK[0] = Book(default_path())
    return _BOOK[0]


def start(kind, steps):
    try:
        return Meter(book(), kind, steps) if steps else None
    except Exception:
        return None


def call(meter, name, *args):
    """meter의 동작 하나 — 실패하면 None."""
    try:
        return getattr(meter, name)(*args) if meter is not None else None
    except Exception:
        return None