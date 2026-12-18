"""match_sim/match_recorder.py — 경기 기록 보강 [2026-12-18 신설, 신민용 확정 "1단계: 표시·저장 개선"]

점유 체인 엔진(chain_engine)의 진행에는 손대지 않고, 엔진이 도는 동안 "이미 정해진 일"을 기록에 덧붙여 적기만 한다.
난수를 뽑지 않고, 엔진이 읽는 값을 바꾸지 않는다 → 같은 시드면 스코어·평점·사건·난수 흐름이 예전과 비트 단위로 같다
(tools/match_record_qa.py가 새로 적은 키만 떼고 원래 엔진 결과와 통째로 비교한다).

덧붙이는 것
  · 코너 기록: taker_id(엔진이 그 코너에 쓰는 키커 — 크로스 최고, 같으면 프리킥), short(짧은 코너로 이어졌나)
  · 파울 기록: why(파울이 난 장면 — FOUL_WHY), dogso(득점 기회 저지 상황)
  · 팀 세부 통계(home/away_stats_detail): halves = [[구간(1~4), 볼 소유 초, 패스, 패스 성공], ...]
    — payload["team_stats_detail"] 또는 payload["half_stats"]로 저장된다(새 DB 컬럼 없음).
"""
import inspect

from match_sim import chain_engine as _ce

# 파울이 난 장면 → 화면 문구. 저장은 키로만 한다(문구를 바꿔도 예전 저장분에 그대로 적용).
FOUL_WHY = {
    "counter": "역습 차단",        # step() — 역습을 끊는 전술 파울
    "grab": "압박 중 반칙",        # after_receive() — 받는 순간 밀기·잡아채기(태클 없음)
    "tackle": "태클 반칙",         # after_receive() — 볼 받은 선수에게 태클
    "dribble": "드리블 저지",      # act_drib() — 돌파를 막다가
    "through": "뒷공간 침투 저지",  # act_through() — 스루패스로 빠져나간 선수에게
    "aerial": "공중볼 경합",       # aerial()
}


class RecordingMatch(_ce._ChainMatch):
    """_ChainMatch 그대로 + 기록 덧붙이기. 모든 재정의는 원래 함수를 같은 인자로 부르고 결과를 그대로 돌려준다."""

    def __init__(self, *a, **kw):
        self._aerial_now = False       # 지금 공중볼 경합 함수 안인가
        self._foul_tag = None          # 다음 파울 기록에 적을 (why, dogso)
        self._corner_rec = None        # 키커를 적을 코너 기록 (기록, 팀)
        self._corner_last = None       # 방금 난 코너 기록(이어지는 슈팅과 짝짓기용)
        self._corner_next = None       # 짧은 코너인지 확인 중인 코너 기록 (기록, 팀)
        self._halves = {"home": [], "away": []}
        super().__init__(*a, **kw)

    # ── 파울 이유 ─────────────────────────────────────────
    def aerial(self, *a, **kw):
        self._corner_next = None
        self._aerial_now = True
        try:
            return super().aerial(*a, **kw)
        finally:
            self._aerial_now = False

    def foul(self, D, d, A, v, z, ln, tactical=False, dogso=False):
        prev = self.plog[-1] if self.plog else {}
        if self._aerial_now:
            why = "aerial"
        elif prev.get("def_action") == "foul":     # 엔진이 파울 바로 앞에 남긴 경합 기록
            why = "dribble" if prev.get("action") == "dribble" else ("through" if dogso else "tackle")
        else:
            why = "counter" if tactical else "grab"
        self._aerial_now = False       # 이 파울 뒤로 이어지는 프리킥 장면은 별개다
        self._foul_tag = (why, dogso)
        return super().foul(D, d, A, v, z, ln, tactical=tactical, dogso=dogso)

    def rec(self, outcome, team, zone=None, lane=None, **kw):
        r = super().rec(outcome, team, zone=zone, lane=lane, **kw)
        if outcome == "foul" and self._foul_tag:
            r["why"] = self._foul_tag[0]
            if self._foul_tag[1]:
                r["dogso"] = True
            self._foul_tag = None
        elif outcome == "corner":
            self._corner_rec = (r, team)
            self._corner_last = r
        elif kw.get("kind") == "corner" and self._corner_last is not None and self.rules < 2:
            # 엔진은 키커를 박스 안 공중볼 후보에서 빼지 않아 자기가 찬 코너를 자기가 헤딩하는 장면이 생긴다(이때 엔진도
            # 도움을 안 준다). 기록에서는 그 선수가 헤딩했으니 키커를 다음 순번으로 적는다 — 경기 결과와는 무관하다.
            sid = kw.get("scorer_id", kw.get("shooter_id"))
            ac = self.assist_cand
            if sid is not None and sid == self._corner_last.get("taker_id") and ac is not None and ac.p.get("id") == sid:
                self._corner_last["taker_id"] = self._taker(team, skip=sid)
            self._corner_last = None
        return r

    @staticmethod
    def _taker(A, skip=None):
        """엔진 corner()와 같은 기준의 키커 id(크로스 최고, 같으면 프리킥). 없으면 None."""
        t = max((e for e in A.ents if e.pos != "GK" and (skip is None or e.p.get("id") != skip)),
                key=lambda e: (e.crs, e.fk), default=None)
        return t.p.get("id") if t is not None else None

    # ── 코너킥 키커 ───────────────────────────────────────
    def dead_time(self, kind):
        super().dead_time(kind)
        if kind == "corner" and self._corner_rec:
            # 데드볼 중 교체가 끝난 뒤 — 엔진 corner()가 키커를 고르는 시점·기준과 같다.
            r, A = self._corner_rec
            self._corner_rec = None
            r["taker_id"] = self._taker(A)
            self._corner_next = (r, A)

    def start_poss(self, sd, z, ln, carrier=None, counter=0, ctx=None):
        if self._corner_next:
            r, A = self._corner_next
            self._corner_next = None
            if sd is A and z == _ce.A3 and carrier is None:
                r["short"] = True
        return super().start_poss(sd, z, ln, carrier=carrier, counter=counter, ctx=ctx)

    # ── 전반·후반(연장)별 점유·패스 ────────────────────────
    def play_half(self, h, kick_side):
        before = [(sd, sd.inplay, sd.detail["passes"], sd.detail["passes_ok"]) for sd in (self.H, self.A)]
        super().play_half(h, kick_side)
        for sd, t0, p0, k0 in before:
            self._halves[sd.name].append([h, round(sd.inplay - t0, 1), sd.detail["passes"] - p0,
                                          sd.detail["passes_ok"] - k0])

    def finish(self, *a, **kw):
        out = super().finish(*a, **kw)
        for side in ("home", "away"):
            # 리그·관전·게임 모드는 세부 통계(stats_detail)를 저장하고, 컵·대륙 대회·국가대표는 팀 통계(stats)만 저장 함수에
            # 넘긴다(game_engine._save_match_detail이 half_stats로 저장) — 어느 쪽이든 남게 둘 다에 둔다.
            out[side + "_stats_detail"]["halves"] = out[side + "_stats"]["halves"] = self._halves[side]
        return out


class LegacyRecordingMatch(RecordingMatch):
    """예전 경기 규칙(chain_engine "경기 규칙 2판" 전) — 게임 모드에 저장된 예전 대회를 그때 결과 그대로 되살릴 때만."""
    rules = 1


_SIG = inspect.signature(_ce.simulate_chain_match)


def simulate_chain_match(*args, **kw):
    """chain_engine.simulate_chain_match과 같은 인자·같은 결과 + 위 기록."""
    b = _SIG.bind(*args, **kw)
    b.apply_defaults()
    return RecordingMatch(**b.arguments).run()