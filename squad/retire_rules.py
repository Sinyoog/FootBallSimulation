# -*- coding: utf-8 -*-
"""[2026-12-22 신설, 신민용 요청: "약한 리그여도 선수 개인 실력도 봐야 하잖아"] 30세 미만 선수의 은퇴에 개인 실력을 반영한다.

두 곳에서 쓴다(둘 다 같은 "실력 순위"를 본다).
  ① 은퇴 추첨(ai_lifecycle._retire_and_replace) — young_mult: 자기 리그 또래 중 상위 10%는 확률 약 1/5, 하위는 더 높게.
     곡선 평균이 거의 1이라 전체 은퇴 인원은 그대로고, 누가 은퇴하는지만 바뀐다.
  ② 승강팀 재구성으로 방출된 선수(ai_lifecycle.apply_squad_turnover_after_movement) — relocate_cut: 바로 은퇴시키지 않고
     지금 리그 또래 상위 절반(KEEP_PCT)이면 수준이 맞는 팀의 가장 떨어지는 같은 포지션 선수와 자리를 바꾼다.
     밀려나는 선수는 자기 리그 하위 절반에서만 고르므로 같은 규칙으로 은퇴다 — 자리바꿈은 한 번으로 끝난다.

[검증 기록 2026-12-22] 1차안(방출 선수를 거의 다 살리고 연쇄 최대 3번)은 불합격 — 하부 부수 평균 OVR이 한 시즌에
  +0.64~0.88(기준 ±0.5). 잘하는 선수는 남고 맨 아래만 빠져서 생긴 상승이라 상위 절반·한 번으로 좁혔다.

실력 순위 = 같은 나라·같은 부수의 또래(21세 이하 / 22~24 / 25~29 / 30세 이상) 안에서의 백분위(0~1).
값은 25세 이상 OVR, 24세 이하 OVR과 잠재력의 평균(아직 크는 선수를 지금 OVR만으로 내치지 않게).
난수를 쓰지 않는다."""
from bisect import bisect_left, bisect_right

YOUNG_AGE = 30            # 이 나이 미만에만 적용
YOUNG_MULT_PTS = ((0.0, 1.35), (0.50, 1.25), (0.75, 0.70), (0.90, 0.20), (1.0, 0.15))
MIN_GROUP = 8             # 또래가 이보다 적으면 그 리그 전체와 비교

KEEP_PCT = 0.50           # 방출된 선수가 지금 리그 또래 중 이 순위 이상일 때만 살린다(경쟁력 있는 선수)
FIT_PCT = 0.40            # 새 리그 또래 중 이 순위 이상이어야 그 리그로 간다(수준 비교)
VICTIM_MAX_PCT = KEEP_PCT # 밀려나는 선수는 자기 리그 또래 하위 절반에서만(그래서 연쇄가 없다)
MAX_IN_PER_TEAM = 2       # 한 팀이 이 경로로 받는 최대 인원
MOVE_TYPE = "자유 이적"

LOG = {}                  # 마지막 실행 계측(오프시즌마다 새로)


def _band(age):
    a = int(age or 25)
    return 0 if a <= 21 else 1 if a <= 24 else 2 if a < YOUNG_AGE else 3


def _value(age, ovr, pot):
    o = float(ovr or 0)
    return (o + max(o, float(pot or 0))) / 2.0 if int(age or 25) <= 24 else o


class Ranks:
    """(나라, 부수)별 또래 순위. entries: (나라, 부수, 나이, OVR, 잠재력)."""

    def __init__(self, entries):
        self._g = {}
        for cn, tier, age, ovr, pot in entries:
            v = _value(age, ovr, pot)
            self._g.setdefault((cn, tier, _band(age)), []).append(v)
            self._g.setdefault((cn, tier, None), []).append(v)
        for v in self._g.values():
            v.sort()

    def pct(self, cn, tier, age, ovr, pot):
        g = self._g.get((cn, tier, _band(age))) or []
        if len(g) < MIN_GROUP:
            g = self._g.get((cn, tier, None)) or []
        if not g:
            return 0.5
        v = _value(age, ovr, pot)
        return (bisect_left(g, v) + bisect_right(g, v)) / 2.0 / len(g)


def young_mult(pct):
    pts = YOUNG_MULT_PTS
    if pct <= pts[0][0]:
        return pts[0][1]
    for (a, x), (b, y) in zip(pts, pts[1:]):
        if pct <= b:
            return x + (y - x) * (pct - a) / (b - a)
    return pts[-1][1]


def relocate_cut(c, cut_ids, turnover_teams, year):
    """승강팀 재구성으로 방출될 선수 → 실제로 은퇴시킬 선수 목록. 이동은 여기서 DB에 바로 쓴다.

    · 30세 이상은 예전처럼 은퇴. 임대 중이던 30세 미만은 원소속팀으로 돌아간다.
    · 30세 미만이라도 지금 리그 또래 KEEP_PCT 미만이면 예전처럼 은퇴.
    · 나머지는 지금 나라(없으면 국적 나라)에서 위 부수부터 보며, 그 리그 또래 FIT_PCT 이상이 되는 첫 부수로 간다.
      어느 부수에서도 안 되면 은퇴(무조건 보내지 않는다).
    · 그 부수의 같은 포지션에서 실력 순위가 가장 낮고 OVR이 더 낮은 선수와 자리를 바꾼다(팀 인원·포지션·GK 수 그대로,
      외국인 자리는 외국인끼리만). 밀려난 선수는 은퇴.
    · 한 선수는 한 오프시즌에 한 번만 움직인다. 이 경로로 은퇴하는 인원 = 방출 인원 − 임대 복귀 인원."""
    from constants import MILITARY_COUNTRY, get_country_league_grade
    from database import is_roster_foreign
    from family.core import family_player_ids
    from ai_lifecycle import _calc_ai_salary
    log = LOG
    log.clear()
    log.update(cut=0, cut_u30=0, loan_back=0, moved=0, tier_moves=0, country_moves=0, retired=0,
               retired_u30=0, retired_u30_top=0, retired_bottom_tier=0)
    cut_ids = list(dict.fromkeys(cut_ids))
    if not cut_ids:
        return cut_ids
    log["cut"] = len(cut_ids)
    r = c.execute("SELECT current_team_id FROM my_player WHERE id=1").fetchone()
    banned = {t for t in turnover_teams}
    if r and r[0]:
        banned.add(r[0])
    try:
        from squad import team_plan as _TP
        banned |= set(_TP.user_control(c))
    except Exception:
        pass
    P, pools, entries, max_tier = {}, {}, [], {}
    for x in c.execute("""SELECT p.id, p.team_id, p.position, p.age, p.ovr, p.potential_ovr, p.nationality,
                                 COALESCE(p.on_loan_from_team_id,0), t.current_tier, cn.name,
                                 COALESCE(t.classification_status,'NORMAL'), t.name
                          FROM ai_players p JOIN teams t ON t.id=p.team_id JOIN leagues l ON l.id=t.league_id
                          JOIN countries cn ON cn.id=l.country_id ORDER BY p.id"""):
        if x[9] == MILITARY_COUNTRY or x[10] == "VIRTUAL_YOUTH":
            continue
        P[x[0]] = x
        if x[10] == "NORMAL":
            tier = x[8] or 1
            entries.append((x[9], tier, x[3], x[4], x[5]))
            max_tier[x[9]] = max(max_tier.get(x[9], 1), tier)
    ranks = Ranks(entries)
    fam, cutset = family_player_ids(c), set(cut_ids)
    for x in P.values():
        if x[10] == "NORMAL" and x[1] not in banned and x[0] not in cutset and x[0] not in fam and not x[7]:
            k = ranks.pct(x[9], x[8] or 1, x[3], x[4], x[5])
            if k < VICTIM_MAX_PCT:
                pools.setdefault((x[9], x[8] or 1, x[2]), []).append((k, x[4] or 0, x[0]))
    for v in pools.values():
        v.sort()
    st = c.execute("SELECT current_season FROM season_state WHERE id=1").fetchone()
    season, cend = (st[0] if st else 0), int(year) + 2
    alive_team = {q[0] for q in c.execute("SELECT id FROM teams")}
    used, into, ups, logs, out = set(cut_ids), {}, [], [], []

    def final(pid):
        out.append(pid)
        log["retired"] += 1
        x = P.get(pid)
        if x is None:
            return
        if (x[8] or 1) >= max_tier.get(x[9], 1):
            log["retired_bottom_tier"] += 1
        if (x[3] or 25) < YOUNG_AGE:
            log["retired_u30"] += 1
            if ranks.pct(x[9], x[8] or 1, x[3], x[4], x[5]) >= 0.75:
                log["retired_u30_top"] += 1

    def place(pid):
        """(받는 팀의 밀려날 선수 id) 또는 None."""
        x = P[pid]
        for cn in dict.fromkeys([x[9], x[6]]):
            if not cn or cn not in max_tier:
                continue
            foreign = is_roster_foreign(x[6], cn)
            for tier in range(1, max_tier[cn] + 1):
                if ranks.pct(cn, tier, x[3], x[4], x[5]) < FIT_PCT:
                    continue
                for _k, ovr, vid in pools.get((cn, tier, x[2]), ()):
                    v = P[vid]
                    if vid in used or ovr >= (x[4] or 0) or v[1] == x[1] or into.get(v[1], 0) >= MAX_IN_PER_TEAM:
                        continue
                    if foreign and not is_roster_foreign(v[6], cn):
                        continue
                    return vid
        return None

    queue = []
    for pid in cut_ids:
        x = P.get(pid)
        if x is None or (x[3] or 25) >= YOUNG_AGE:
            final(pid)
            continue
        log["cut_u30"] += 1
        if x[7] and x[7] in alive_team and x[7] != x[1]:
            ups.append((x[7], pid))
            log["loan_back"] += 1
        elif ranks.pct(x[9], x[8] or 1, x[3], x[4], x[5]) < KEEP_PCT:
            final(pid)
        else:
            queue.append(pid)
    for pid in sorted(queue, key=lambda i: (-(P[i][4] or 0), i)):
        vid = place(pid)
        if vid is None:
            final(pid)
            continue
        x, v = P[pid], P[vid]
        used.add(vid)
        into[v[1]] = into.get(v[1], 0) + 1
        sal = _calc_ai_salary(get_country_league_grade(v[9]), v[8] or 1, x[4], v[9], v[11], v[1], year)
        logs.append((v[1], sal, cend, year, v[9], pid, (season, year, pid, "", x[2], x[3], x[4], x[1], v[1], 0, 0,
                                                       0.0, 0.0, MOVE_TYPE, 0, "", 0, 0, 0, sal, cend)))
        log["moved"] += 1
        log["tier_moves"] += (v[9], v[8]) != (x[9], x[8])
        log["country_moves"] += v[9] != x[9]
        final(vid)
    if ups:
        c.executemany("UPDATE ai_players SET team_id=?, on_loan_from_team_id=0, loan_return_year=0 WHERE id=?", ups)
    if logs:
        # 자국 등록(quota_local_country)은 다른 나라로 옮길 때만 지운다
        c.executemany("""UPDATE ai_players SET team_id=?, salary=?, contract_end_year=?, last_transfer_year=?,
                         quota_local_country=CASE WHEN quota_local_country=? THEN quota_local_country ELSE '' END
                         WHERE id=?""", [q[:6] for q in logs])
        c.executemany("""INSERT INTO ai_transfer_log(
                season, year, player_id, player_name, player_position, player_age, player_ovr,
                from_team_id, to_team_id, from_team_prestige, to_team_prestige,
                from_team_avg_ovr, to_team_avg_ovr, transfer_type, is_mid_season, player_role,
                fee, is_loan, loan_return_year, salary, contract_end_year)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", [q[6] for q in logs])
    return out