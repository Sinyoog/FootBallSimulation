"""
ui/match_detail_dialog.py  ─  로그에서 경기 헤더 클릭 시 뜨는 상세 창

game_engine.get_match_detail(id) 가 돌려주는 dict 를 받아
전/후반 타임라인 · 평점 · 세부 지표 · 총평을 보기 좋게 펼쳐 보여준다.

[구조] "📊 경기 통계" / "⭐ 라인업 평점"은 새 창(QDialog.show())을 열지
않고, 이 다이얼로그 자체가 오른쪽으로 펼쳐지면서(가로 폭이 늘어나면서)
그 안에 인라인으로 들어간다.

[2026-09 제거] "▶ 시뮬 보기"(MatchSimViewer, match_sim/live 물리엔진의
2D 애니메이션 재생)는 라이브 물리엔진 자체를 없애면서 함께 제거했다 —
경기 결정은 이제 tactical_engine(포메이션 매치업)이 하고, 물리 좌표
데이터가 없어 재생할 것이 없기 때문. 통계/평점은 그대로 유지된다.
"""
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel,
                             QScrollArea, QWidget, QFrame, QPushButton,
                             QSizePolicy)
from PyQt6.QtCore import Qt, QEvent
from PyQt6.QtGui import QPainter, QColor, QBrush, QPen, QFont, QFontMetrics

from game_engine import is_hard_mode
import pitch_names as _pn   # [2026-10] 피치 이름 축약 표기(T. 몬테이루) + 폭 맞춤 그리기


# [2026-09 신설] 연장 이벤트 분 코드 — 정의와 이유는
# match_sim/tactical_engine.timeline_minute 주석 참고(유일한 원본).
from match_sim.tactical_engine import TIMELINE_ET1_BASE, TIMELINE_ET2_BASE

# 타임라인 구간 식별자 — _event_phase가 돌려주고, 아래 add_half가 쓴다.
PHASE_FIRST, PHASE_SECOND, PHASE_ET1, PHASE_ET2 = "1H", "2H", "ET1", "ET2"


def _event_phase(m):
    """이벤트 분 코드 → 어느 구간인가.

    [2026-09 신설, 신민용 리포트: "전반 후반 여기서 연장이 뜨면 연장 전반
    연장 후반 이렇게도 떠야 하는데 안 떠"] 예전엔 _is_first_half 하나로
    전반/후반 둘로만 갈랐다. 연장 이벤트는 TIMELINE_ET*_BASE가 얹힌
    코드로 오므로 그것부터 먼저 걸러낸다(기존 기록은 전부 1000 미만이라
    예전과 100% 동일하게 전반/후반으로만 갈린다)."""
    try:
        m = int(m)
    except (ValueError, TypeError):
        return PHASE_SECOND
    if m >= TIMELINE_ET2_BASE:
        return PHASE_ET2
    if m >= TIMELINE_ET1_BASE:
        return PHASE_ET1
    if m <= 45 or (146 <= m <= 155):
        return PHASE_FIRST
    return PHASE_SECOND


def _fmt_min(m):
    """정렬용 분(정수) → 표시 문자열. 전반 추가시간 146~155=45+1~10,
    후반 91~100=90+1~10, 연장은 베이스를 걷어낸 실제 표시 분(91~122)."""
    try:
        m = int(m)
    except (ValueError, TypeError):
        return str(m)
    if m >= TIMELINE_ET2_BASE:
        return str(m - TIMELINE_ET2_BASE)
    if m >= TIMELINE_ET1_BASE:
        return str(m - TIMELINE_ET1_BASE)
    if 146 <= m <= 155:
        return f"45+{m-145}"
    if 91 <= m <= 100:
        return f"90+{m-90}"
    return str(m)


def _min_sortkey(m):
    """실제 경기 시간 정렬 키. 전반 추가시간→45.x, 후반 추가시간→90.x,
    연장은 베이스를 걷어낸 표시 분(91~122) 그대로."""
    try:
        m = int(m)
    except (ValueError, TypeError):
        return 0.0
    if m >= TIMELINE_ET2_BASE:
        return float(m - TIMELINE_ET2_BASE)
    if m >= TIMELINE_ET1_BASE:
        return float(m - TIMELINE_ET1_BASE)
    if 146 <= m <= 155:
        return 45 + (m - 145) / 100.0
    if 91 <= m <= 100:
        return 90 + (m - 90) / 100.0
    return float(m)


def _is_first_half(m):
    """전반 여부. 1~45 + 전반 추가시간(146~155).
    [호환용] 새 코드는 _event_phase를 쓴다 — 이 함수는 연장을 구분하지
    못하므로(연장이 전부 '후반'으로 떨어짐) 새로 쓰지 말 것."""
    return _event_phase(m) == PHASE_FIRST


def _row(label, value, vcolor="#ffffff"):
    w = QWidget()
    h = QHBoxLayout(w); h.setContentsMargins(0, 0, 0, 0)
    l = QLabel(label); l.setStyleSheet("color:#888;font-size:12px;")
    v = QLabel(str(value)); v.setStyleSheet(f"color:{vcolor};font-size:12px;font-weight:bold;")
    v.setAlignment(Qt.AlignmentFlag.AlignRight)
    h.addWidget(l); h.addStretch(); h.addWidget(v)
    return w


# ─────────────────────────────────────────
# [2026-12 신설, 신민용 요청] 타임라인 — 양 팀 골·도움·카드 전부 + 다득점 배너 줄 정리
#   · 예전엔 내 개인 사건(내 골/도움/실점…)만 떠서, 벤치에 앉은 경기는 "특별한 장면 없음"뿐이었다.
#     엔진 포제션 로그(possession_log)의 골·카드 기록(득점자/도움/선수 id)과 player_ratings·교체
#     명단(id→이름)으로 양 팀 장면을 전부 그린다 — 저장 데이터만 읽는다(난수·경기 결과 무관).
#   · "45' 골 / 45' 해트트릭 완성!!"처럼 다득점 배너가 같은 분에 줄을 하나 더 차지하던 것은 없애고,
#     해당 골 줄 끝에 "· 🎩 해트트릭"처럼 붙인다.
#   · 엔진 골 기록이 스코어와 안 맞거나(예전 저장분·폴백 경로) 내 선수 id(-1)가 없는 예전 엔진
#     기록이면 예전처럼 개인 사건만 보여준다(배너 정리만 적용).
# ─────────────────────────────────────────
_MY_SIM_ID = -1   # tactical_engine.MY_SIM_PLAYER_ID / game_engine._SIA_MY_PLAYER_ID와 같은 값
_BANNER_KEYS = ("멀티골 달성", "해트트릭 완성", "골 하울", "더블 해트트릭", "멀티 어시스트")


def _is_banner(text):
    return any(k in (text or "") for k in _BANNER_KEYS)


def _goal_count_tag(n):
    """같은 경기 n번째 골(득점자 기준)에 붙일 꼬리표 — 1골은 없음."""
    if n == 2:
        return " · 🔥 멀티골"
    if n == 3:
        return " · 🎩 해트트릭"
    if n >= 4:
        return f" · 🎩 {n}골째"
    return ""


def _fold_banners(events):
    """개인 사건 목록에서 다득점·멀티 도움 배너 줄을 빼고, 같은 분(없으면 가장 가까운) 내 골/도움 줄 끝에
    짧은 꼬리표로 붙인다. 예전 저장분에도 그대로 적용된다."""
    evs = [list(e) if isinstance(e, (list, tuple)) and len(e) >= 2 else e for e in (events or [])]
    banners = [e for e in evs if isinstance(e, list) and _is_banner(str(e[1]))]
    if not banners:
        return evs
    rest = [e for e in evs if not (isinstance(e, list) and _is_banner(str(e[1])))]
    for b in banners:
        bt = str(b[1])
        if "어시스트" in bt:
            tag, keys = " · 🅰 멀티 도움", ("🅰",)
        else:
            if "더블 해트트릭" in bt:
                tag = " · 👑 더블 해트트릭"
            elif "해트트릭" in bt:
                tag = " · 🎩 해트트릭"
            elif "골 하울" in bt:
                import re as _re
                _m = _re.search(r"(\d+)골", bt)
                tag = f" · 🎩 {_m.group(1)}골" if _m else " · 🎩 다득점"
            else:
                tag = " · 🔥 멀티골"
            keys = ("⚽", "페널티킥 골", "프리킥 골", "세트피스")
        cands = [e for e in rest if isinstance(e, list) and any(k in str(e[1]) for k in keys)
                 and "🥅" not in str(e[1])]
        if not cands:
            continue          # 붙일 줄이 없으면 배너만 사라진다(정보는 로그 하이라이트에 남음)
        try:
            bm = _min_sortkey(b[0])
            tgt = min(cands, key=lambda e: (abs(_min_sortkey(e[0]) - bm), -_min_sortkey(e[0])))
        except Exception:
            tgt = cands[-1]
        tgt[1] = f"{tgt[1]}{tag}"
    return rest


def _unified_timeline_events(data, payload, events):
    """엔진 골·카드 기록으로 양 팀 장면을 만든다. 쓸 수 없으면 None(호출부가 예전 방식으로).
    반환: [(분 코드, 문구, 색)] — 내 개인 사건 중 골·도움·실점·배너 줄을 뺀 나머지도 함께."""
    try:
        plog = payload.get("possession_log") or []
        goals = [r for r in plog if isinstance(r, dict) and r.get("outcome") == "goal"]
        hs, as_ = int(data.get("home_score") or 0), int(data.get("away_score") or 0)
        if sum(1 for r in goals if r.get("team") == "home") != hs or \
                sum(1 for r in goals if r.get("team") == "away") != as_:
            return None
        if goals and any(r.get("scorer_id") is None for r in goals):
            return None
        from match_sim import match_events as _me
        names = _me.name_map(payload)
        played = payload.get("played", True)
        if played and _MY_SIM_ID not in names:
            return None       # 예전 전술 엔진 기록 — 내 골이 내 슬롯 AI 이름으로 찍혀 있어 개인 사건으로
        if _MY_SIM_ID not in names:
            try:
                from game_engine import get_player
                names[_MY_SIM_ID] = (get_player() or {}).get("name") or "나"
            except Exception:
                names[_MY_SIM_ID] = "나"
        my_side = "home" if data.get("is_home") else "away"
        tname = {"home": _plain_team_name(data.get("home_name", "")),
                 "away": _plain_team_name(data.get("away_name", ""))}

        def _nm(pid):
            return names.get(pid) or "?"

        # [2026-12-18 신민용 요청] 카드·PK가 어떤 반칙에서 나왔는지 한 줄로 — 저장된 파울 기록을 이어 붙이기만 한다.
        _rs = _me._order(plog)
        _card_f, _pk_f = _me.links(_rs)
        _why = _me.reasons(_rs)

        def _foul_bits(f):
            """" — 드리블 저지 → 당한 선수" 꼴(이유가 저장되지 않은 예전 경기는 당한 선수만)."""
            vt = f" → {_nm(f['victim_id'])}" if f.get("victim_id") is not None else ""
            return f"{_why.get(id(f)) or '파울'}{vt}" + (" · PK 허용" if f.get("pk") else "")

        def _pk_from(r):
            f = _pk_f.get(id(r))
            if f is None:
                return ""
            return f" (반칙: {_nm(f.get('player_id'))} → {_nm(f.get('victim_id'))}" + \
                (f", {_why[id(f)]}" if _why.get(id(f)) else "") + ")"

        out = []
        sc = {"home": 0, "away": 0}
        per_scorer = {}
        for r in sorted(goals, key=lambda r: float(r.get("min") or 0)):
            side = r.get("team")
            sc[side] += 1
            sid = r.get("scorer_id")
            if r.get("own_goal"):          # [2026-12-18] 자책골 — 넣은 선수는 상대 팀
                _opp = "away" if side == "home" else "home"
                txt = (f"🔴 자책골 — {_nm(sid)} ({tname[_opp]}) · {_nm(r.get('shooter_id'))} 슈팅이 맞고 들어감"
                       f"  · {tname[side]} [{sc['home']}-{sc['away']}]")
                _code = _me.minute_code(r)
                out.append((_code, txt, "#ffcc00" if side == my_side else "#ff6666",
                            float(_min_sortkey(_code)) if _code >= TIMELINE_ET1_BASE else float(r.get("min") or 0)))
                continue
            # 팀까지 같이 센다 — 게임 모드에서는 같은 선수(다른 연도)가 양 팀에 있을 수 있다
            per_scorer[(side, sid)] = per_scorer.get((side, sid), 0) + 1
            kind, ctx = r.get("kind"), r.get("ctx")
            head = ("🎯 페널티킥 골" if kind == "pk" else "🎯 프리킥 골" if kind == "fk"
                    else "⚽ 헤더 골" if ctx in ("header", "corner_header") else "⚽ 골")
            ast = r.get("assist_id")
            ast_txt = f" (도움: {_nm(ast)})" if ast is not None else ""
            txt = (f"{head} — {_nm(sid)}{ast_txt}{_pk_from(r)}{_goal_count_tag(per_scorer[(side, sid)])}"
                   f"  · {tname[side]} [{sc['home']}-{sc['away']}]")
            col = "#ffcc00" if side == my_side else "#ff6666"
            _code = _me.minute_code(r)
            out.append((_code, txt, col, float(_min_sortkey(_code)) if _code >= TIMELINE_ET1_BASE
                        else float(r.get("min") or 0)))
        # PK 실축 — 내 실축은 개인 사건 줄에 이미 있다.
        for r in _rs:
            if r.get("kind") == "pk" and r.get("outcome") in ("save", "shot_off", "blocked") and \
                    r.get("team") in tname and r.get("shooter_id") not in (None, _MY_SIM_ID):
                how = "선방" if r["outcome"] == "save" else "실축"
                gk = f" ({_nm(r['gk_id'])})" if r["outcome"] == "save" and r.get("gk_id") is not None else ""
                out.append((_me.minute_code(r), f"😤 페널티킥 {how}{gk} — {_nm(r['shooter_id'])}{_pk_from(r)}"
                            f"  · {tname[r['team']]}", "#cccccc", float(r.get("min") or 0)))
        # 카드 — 내 카드는 개인 사건 줄(누적·정지 안내 포함)에 이미 있으니 엔진 기록에서는 뺀다.
        ycount = {}
        reds = {(r.get("team"), r.get("player_id")) for r in plog
                if isinstance(r, dict) and r.get("outcome") == "red" and r.get("reason") == "second_yellow"}
        my_card = {}          # 내 카드(경고/퇴장) → 반칙 설명 — 아래 내 개인 사건 줄 끝에 붙인다
        for r in _rs:
            if r.get("outcome") not in ("yellow", "red"):
                continue
            pid = r.get("player_id")
            _f = _card_f.get(id(r))
            if pid == _MY_SIM_ID and _f is not None and played:
                my_card.setdefault("🟨" if r["outcome"] == "yellow" else "🟥", f" · {_foul_bits(_f)}")
            if pid is None or pid == _MY_SIM_ID:
                continue
            side = r.get("team")
            if side not in tname:
                continue
            if r.get("outcome") == "yellow":
                ycount[(side, pid)] = ycount.get((side, pid), 0) + 1
                if ycount[(side, pid)] >= 2 and (side, pid) in reds:
                    continue      # 두 번째 경고는 바로 뒤 퇴장 줄이 대신 보여준다
                txt, col = f"🟨 경고 — {_nm(pid)}  · {tname[side]}", "#d8c860"
            else:
                why = " (경고 2회)" if r.get("reason") == "second_yellow" else ""
                txt, col = f"🟥 퇴장{why} — {_nm(pid)}  · {tname[side]}", "#ff6666"
            if _f is not None:
                txt = txt.replace(f"  · {tname[side]}", f" ({_foul_bits(_f)})  · {tname[side]}")
            out.append((_me.minute_code(r), txt, col, float(r.get("min") or 0)))
        # 내 개인 사건 — 골·도움·실점·다득점 배너·팀 득점 문구는 위 줄과 겹치므로 뺀다.
        from match_sim.match_flow import _classify_personal
        for ev in (events or []):
            if not (isinstance(ev, (list, tuple)) and len(ev) >= 2):
                continue
            t = str(ev[1])
            if _is_banner(t) or "🅰" in t or "자책골" in t or _classify_personal(t) in ("goal_for", "goal_against"):
                continue
            try:
                mk = float(_min_sortkey(ev[0]))
            except Exception:
                mk = 0.0
            t += my_card.get(t[:1], "")
            out.append((ev[0], t, None, mk))
        return out
    except Exception as _e:
        print(f"[MATCH-DETAIL] 양 팀 타임라인 생성 실패(개인 사건만 표시): {_e}")
        return None


# ─────────────────────────────────────────
# [2026-12-18 신설, 신민용 요청: "맨 위에 현실 축구처럼 득점한 사람만 — 좌측 홈팀, 우측 원정팀, 선수 몇 분에 넣었는지"]
# 스코어 바로 아래 득점자 요약(예: "G. 스카마카 7', 87'" / "에데르송 43' (페널티)"). 저장된 엔진 골 기록(possession_log)만
# 읽는다 — 골 기록이 스코어와 안 맞거나 득점자를 모르는 예전 저장분은 아무것도 만들지 않는다(지어내지 않음).
# 자책골은 골을 얻은 팀 쪽에 "이름 30' (자책골)"로. 같은 선수의 골은 한 줄에 분을 이어 쓴다(첫 골 순서).
# ─────────────────────────────────────────
def _scorer_lines(data, payload):
    """→ (홈 줄 목록, 원정 줄 목록) 또는 None(골 기록을 쓸 수 없음)."""
    try:
        plog = payload.get("possession_log") or []
        goals = [r for r in plog if isinstance(r, dict) and r.get("outcome") == "goal"]
        hs, as_ = int(data.get("home_score") or 0), int(data.get("away_score") or 0)
        if not goals or sum(1 for r in goals if r.get("team") == "home") != hs or \
                sum(1 for r in goals if r.get("team") == "away") != as_:
            return None
        if any(r.get("scorer_id") is None or r.get("team") not in ("home", "away") for r in goals):
            return None
        from match_sim import match_events as _me
        # 팀별 이름 — 게임 모드에서는 같은 선수(다른 연도)가 양 팀에 있을 수 있다
        pr = payload.get("player_ratings") or {}
        side_names = {"home": {}, "away": {}}
        for sd in ("home", "away"):
            for e in (pr.get(sd) or []):
                if e and e.get("id") is not None and e.get("name"):
                    side_names[sd][e["id"]] = e["name"]
        allnames = _me.name_map(payload)
        if _MY_SIM_ID not in allnames:
            try:
                from game_engine import get_player
                allnames[_MY_SIM_ID] = (get_player() or {}).get("name") or "나"
            except Exception:
                allnames[_MY_SIM_ID] = "나"
        groups = {"home": [], "away": []}
        index = {}
        for r in sorted(goals, key=lambda r: (float(_min_sortkey(_me.minute_code(r))), float(r.get("min") or 0))):
            credit = r["team"]
            og = bool(r.get("own_goal"))
            owner = ("away" if credit == "home" else "home") if og else credit   # 공을 넣은 선수의 팀
            sid = r["scorer_id"]
            key = (credit, owner, sid, og)
            if key not in index:
                index[key] = {"id": sid, "owner": owner, "og": og, "mins": []}
                groups[credit].append(index[key])
            tag = " (자책골)" if og else (" (페널티)" if r.get("kind") == "pk" else "")
            index[key]["mins"].append(f"{_fmt_min(_me.minute_code(r))}'{tag}")
        out = {}
        for credit in ("home", "away"):
            lst = groups[credit]
            full = [side_names[g["owner"]].get(g["id"]) or allnames.get(g["id"]) or "?" for g in lst]
            try:
                nats = _pn.lookup_nationalities([g["id"] for g in lst if g["id"] != _MY_SIM_ID])
            except Exception:
                nats = {}
            shorts = _pn.short_names([(nm, nats.get(g["id"], "")) for nm, g in zip(full, lst)])
            out[credit] = [f"{sh or nm} {', '.join(g['mins'])}" for sh, nm, g in zip(shorts, full, lst)]
        return out["home"], out["away"]
    except Exception as _e:
        print(f"[MATCH-DETAIL] 득점자 요약 생성 실패(표시 안 함): {_e}")
        return None


def _scorer_block(lines):
    """(홈 줄, 원정 줄) → 스코어 아래 위젯: 홈(가운데 쪽 정렬) | ⚽ | 원정."""
    home, away = lines
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(8, 0, 8, 2)
    h.setSpacing(10)
    style = "color:#d0d0d0;font-size:12px;"
    hl = QLabel("\n".join(home))
    hl.setStyleSheet(style)
    hl.setWordWrap(True)
    hl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
    ball = QLabel("⚽")
    ball.setStyleSheet("font-size:13px;")
    ball.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
    al = QLabel("\n".join(away))
    al.setStyleSheet(style)
    al.setWordWrap(True)
    al.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
    h.addWidget(hl, 1)
    h.addWidget(ball, 0)
    h.addWidget(al, 1)
    w.setToolTip("득점자 — 왼쪽 홈 팀 · 오른쪽 원정 팀")
    return w


# ─────────────────────────────────────────
# 경기 통계 패널 (점유율/슈팅/코너/파울/패스성공률 + [2026-12-18] 전체·전반·후반·연장, 선수별 기록)
# game_engine._derive_match_stats()가 만든 payload["team_stats"]를 그린다.
# 그 값들은 랜덤이 아니라 최종 스코어 + 내 세부지표를 기준으로 역산된
# 결정론적 값이라, 여기서는 그냥 표시만 한다.
# ─────────────────────────────────────────
_HOME_COLOR = "#4488ff"
_AWAY_COLOR = "#ff5566"

# [2026-09 조정, 신민용 리포트: "포메이션에 따라 원 크기가 들쭉날쭉하고
# 이름도 잘린다 — 라인업 평점 칸 가로를 늘려달라"] 기존 440px는 한 줄에
# 5명(5백의 DEF행 등)이 들어가는 대형에서 원이 눌리는 원인이었다 —
# _open_lineup_panel/_resize_for_content가 전부 이 값 하나만 보고 폭을
# 맞추므로, 여기서만 바꾸면 다이얼로그 전체 너비 계산까지 한 번에 맞다.
_LINEUP_PANEL_WIDTH = 620
_STATS_PANEL_WIDTH = 380     # [2026-12-18] 300 → 380 — 선수별 기록("이름 3회 — 12' 골, …")이 들어갈 폭


class _PossBar(QWidget):
    """점유율 좌우 비교 막대."""
    def __init__(self, home_pct, away_pct):
        super().__init__()
        self.home_pct = home_pct
        self.away_pct = away_pct
        self.setFixedHeight(20)

    def paintEvent(self, _ev):
        p = QPainter(self)
        w, h = self.width(), self.height()
        hw = round(w * self.home_pct / 100)
        p.fillRect(0, 0, hw, h, QColor(_HOME_COLOR))
        p.fillRect(hw, 0, w - hw, h, QColor(_AWAY_COLOR))
        p.end()


def _stat_compare_row(label, home_val, away_val):
    w = QWidget()
    h = QHBoxLayout(w); h.setContentsMargins(0, 3, 0, 3)
    hv = QLabel(str(home_val))
    hv.setStyleSheet(f"color:{_HOME_COLOR};font-size:13px;font-weight:bold;")
    hv.setFixedWidth(46)
    hv.setAlignment(Qt.AlignmentFlag.AlignLeft)
    lbl = QLabel(label)
    lbl.setStyleSheet("color:#999;font-size:11px;")
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    av = QLabel(str(away_val))
    av.setStyleSheet(f"color:{_AWAY_COLOR};font-size:13px;font-weight:bold;")
    av.setFixedWidth(46)
    av.setAlignment(Qt.AlignmentFlag.AlignRight)
    h.addWidget(hv); h.addWidget(lbl, 1); h.addWidget(av)
    return w


_COUNTRY_NAMES = None


def _plain_team_name(name):
    """[2026-11-21 신설, 신민용 요청: "경기 통계 맨 위 팀 이름 — 챔스 등은 팀명 뒤 (국가)가 붙는데 없애줘"]
    대륙 대항전 저장 이름 "🇪🇸레알 마드리드(스페인)"에서 국기와 끝의 "(국가)"를 뗀다. 괄호 안이 실제 국가명일 때만
    떼므로 "마스트리흐트(MVV)"·"FC 이마바리(2군)"처럼 팀명 자체에 붙은 괄호는 그대로 둔다. 저장 데이터는 바꾸지 않는다."""
    global _COUNTRY_NAMES
    # 국기 = 지역 표시 문자 2개(🇪🇸) 또는 잉글랜드·스코틀랜드처럼 🏴 + 태그 문자
    n = "".join(ch for ch in (name or "")
                if not (0x1F1E6 <= ord(ch) <= 0x1F1FF or ord(ch) == 0x1F3F4 or 0xE0020 <= ord(ch) <= 0xE007F)).strip()
    if n.endswith(")") and "(" in n:
        i = n.rfind("(")
        inner = n[i + 1:-1].strip()
        if _COUNTRY_NAMES is None:
            try:
                from database import get_conn
                _c = get_conn()
                try:
                    _COUNTRY_NAMES = {r[0] for r in _c.execute("SELECT name FROM countries").fetchall()}
                finally:
                    _c.close()
            except Exception:
                _COUNTRY_NAMES = set()
        if inner in _COUNTRY_NAMES or inner == "?":
            n = n[:i].rstrip()
    return n or (name or "")


class MatchStatsPanel(QWidget):
    """경기 통계 인라인 패널. team_stats가 없는(예전 저장분) 경기는 안내
    문구만 보여준다 — 억지로 랜덤 값을 만들어 채우지 않는다."""

    def __init__(self, data, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background:#161616;")
        payload = data.get("payload", {}) or {}
        team_stats = payload.get("team_stats")

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        hdr = QLabel("📊 경기 통계")
        hdr.setStyleSheet("color:#fff;font-size:14px;font-weight:bold;")
        root.addWidget(hdr)

        # [2026-11-21 신민용 요청] 팀 이름은 한 줄 좌우 대신 두 줄(위 홈 파랑 / 아래 원정 빨강) — 통계 행의 왼쪽(파랑)·
        # 오른쪽(빨강) 값과 색으로 짝을 맞춘다. 대륙 대항전 저장 이름의 국기·(국가)는 뗀다(_plain_team_name).
        names = QWidget(); nv = QVBoxLayout(names); nv.setContentsMargins(0, 0, 0, 0); nv.setSpacing(2)
        hn = QLabel(_plain_team_name(data.get("home_name", "홈팀")))
        hn.setStyleSheet(f"color:{_HOME_COLOR};font-size:12px;font-weight:bold;")
        hn.setWordWrap(True)
        an = QLabel(_plain_team_name(data.get("away_name", "원정팀")))
        an.setStyleSheet(f"color:{_AWAY_COLOR};font-size:12px;font-weight:bold;")
        an.setWordWrap(True)
        nv.addWidget(hn); nv.addWidget(an)
        root.addWidget(names)

        if not team_stats:
            note = QLabel("이 경기는 통계 데이터가 없습니다\n(업데이트 이전 기록입니다).")
            note.setStyleSheet("color:#555;font-size:12px;")
            note.setAlignment(Qt.AlignmentFlag.AlignCenter)
            note.setWordWrap(True)
            root.addStretch()
            root.addWidget(note)
            root.addStretch()
            return

        # [2026-12-18 신민용 확정 1단계] 전체/전반/후반/연장 + 항목을 누르면 선수별 기록. 계산은 이 패널을 처음 열 때
        # 한 번(match_events.build_cached), 구간 화면과 선수 목록은 누를 때만 만들고 그 뒤로는 만든 것을 다시 쓴다.
        from match_sim import match_events as _me
        self._me, self._data = _me, data
        self._b = _me.build_cached(data)
        self._pages, self._tabs = {}, {}
        bar = QWidget(); bh = QHBoxLayout(bar); bh.setContentsMargins(0, 0, 0, 0); bh.setSpacing(4)
        for ph in (self._b["phases"] or [_me.ALL]):
            b = QPushButton(_me.PHASE_LABEL[ph])
            b.setCheckable(True)
            b.setStyleSheet(
                "QPushButton{background:#222;color:#aaa;border:1px solid #3a3a3a;border-radius:5px;"
                "padding:4px;font-size:11px;font-weight:bold;}"
                "QPushButton:checked{background:#2f4a66;color:#fff;border:1px solid #4d7aa8;}")
            b.clicked.connect(lambda _c=False, p=ph: self.show_phase(p))
            bh.addWidget(b)
            self._tabs[ph] = b
        bar.setVisible(len(self._tabs) > 1)
        root.addWidget(bar)
        hint = QLabel("항목을 누르면 선수별 기록이 펼쳐집니다" if self._b["ok"] else
                      "이 경기는 선수별·전후반 기록이 저장돼 있지 않습니다")
        hint.setStyleSheet("color:#666;font-size:10px;")
        root.addWidget(hint)

        sc = QScrollArea(); sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sc.setStyleSheet("QScrollArea{border:none;background:#161616;}"
                         "QScrollBar:vertical{background:#1a1a1a;width:6px;}"
                         "QScrollBar::handle:vertical{background:#3a3a3a;border-radius:3px;}")
        body = QWidget()
        self._body = QVBoxLayout(body)
        self._body.setContentsMargins(0, 0, 6, 0); self._body.setSpacing(2)
        self._body.addStretch()
        sc.setWidget(body)
        root.addWidget(sc, 1)

        self.show_phase(_me.ALL)

    def show_phase(self, ph):
        for p, b in self._tabs.items():
            b.setChecked(p == ph)
        for p, w in self._pages.items():
            w.setVisible(p == ph)
        if ph not in self._pages:
            w = self._pages[ph] = self._make_page(ph)
            self._body.insertWidget(self._body.count() - 1, w)

    def _make_page(self, ph):
        page = QWidget(); v = QVBoxLayout(page); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(2)
        for key, label, hv, av in self._me.stat_rows(self._data, ph):
            if key == "poss":
                lbl = QLabel(f"점유율   {hv}  -  {av}")
                lbl.setStyleSheet("color:#ccc;font-size:11px;")
                lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                v.addWidget(lbl)
                if hv != "-":
                    v.addWidget(_PossBar(int(hv[:-1]), int(av[:-1])))
                line = QFrame(); line.setFrameShape(QFrame.Shape.HLine)
                line.setStyleSheet("color:#2a2a2a;")
                v.addWidget(line)
                continue
            items = self._b["stats"][ph][key] if (self._b["ok"] and key != "pass_acc") else None
            if items and (items["home"] or items["away"]):
                v.addWidget(_StatDetailRow(label, hv, av, items, self._me))
            else:
                v.addWidget(_stat_compare_row(label, hv, av))
        return page


class _StatDetailRow(QWidget):
    """통계 한 줄 + 누르면 펼쳐지는 선수별 기록(처음 누를 때 만든다)."""

    def __init__(self, label, hv, av, items, me):
        super().__init__()
        self._items, self._me, self._detail, self._label = items, me, None, label
        self._v = QVBoxLayout(self); self._v.setContentsMargins(0, 0, 0, 0); self._v.setSpacing(0)
        self._row = _stat_compare_row(f"{label}  ▸", hv, av)
        self._row.setCursor(Qt.CursorShape.PointingHandCursor)
        self._row.mousePressEvent = lambda _ev: self.toggle()
        self._v.addWidget(self._row)

    def toggle(self):
        if self._detail is None:
            parts = []
            for side, col in (("home", _HOME_COLOR), ("away", _AWAY_COLOR)):
                lines = [self._me.player_line(n, recs) for n, _p, recs in self._me.by_player(self._items[side])]
                if lines:
                    parts.append((lines, col))
            self._detail = QWidget()
            self._detail.setStyleSheet("background:#1d1d1d;")
            dv = QVBoxLayout(self._detail); dv.setContentsMargins(8, 5, 8, 6); dv.setSpacing(5)
            for lines, col in parts:
                lb = QLabel("\n".join(lines))
                lb.setTextFormat(Qt.TextFormat.PlainText)
                lb.setWordWrap(True)
                lb.setStyleSheet(f"color:#ddd;font-size:11px;border-left:2px solid {col};padding-left:6px;")
                dv.addWidget(lb)
            self._v.addWidget(self._detail)
        else:
            self._detail.setVisible(self._detail.isHidden())
        mid = self._row.layout().itemAt(1).widget()
        mid.setText(f"{self._label}  {'▸' if self._detail.isHidden() else '▾'}")


def _rating_badge_color(rating):
    """평점 **배지 배경** 색 — FotMob류 매치센터와 같은 관례(초록=잘함,
    노랑/주황=평범, 빨강=부진)를 그대로 따른다. 배지 글자는 항상 흰색이라
    네 색 모두 흰 글자가 읽히는 어두운 톤으로 고른다.

    [2026-09 버그수정, 신민용 리포트: "경기 상세 보기에서 평점 무난하면
    흰색으로 뜨던데 이거 시각적으로 잘 안 보여 숫자가"] 이 함수는 원래
    _rating_color라는 이름이었는데, 나중에 교체 줄의 **글자색**용으로
    같은 이름의 함수가 아래에 하나 더 정의되면서 통째로 가려져 있었다
    (파이썬은 뒤에 정의된 쪽이 이긴다). 그래서 배지가 글자색 팔레트를
    쓰게 됐고, 평범한 구간(6.0~6.8)이 #c0c0c0(밝은 회색) 배경 + 흰
    글자가 되어 숫자가 안 보였다. 두 함수는 쓰임이 다르므로 이름을
    갈라놓는다 — 배지 배경은 이 함수, 글자색은 _rating_text_color.
    """
    if rating >= 7.5:
        return "#2e9e4f"
    if rating >= 6.6:
        return "#4a8f3c"
    if rating >= 6.0:
        return "#c99a2e"
    return "#c0392b"


class _ClickableLabel(QLabel):
    """[2026-09 신설, 신민용 요청: "경기 상세 이름 클릭하면 세계 기록실
    에서 그 선수를 검색한 기능을 넣고 싶어"] 클릭 가능한 QLabel — 클릭
    시 생성자에 넘긴 콜백을 player_id 인자로 호출한다."""
    def __init__(self, text, player_id, on_click):
        super().__init__(text)
        self._player_id = player_id
        self._on_click = on_click
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, ev):
        if self._on_click is not None:
            self._on_click(self._player_id)
            return
        super().mousePressEvent(ev)


def _badge_fg(bg_hex):
    """배지 배경색 위에서 더 잘 읽히는 글자색(흰색/짙은 회색)을 고른다.

    [2026-09 신설, 신민용 리포트: "평점 무난하면 흰색으로 뜨던데 이거
    시각적으로 잘 안 보여 숫자가"] 배지 글자를 항상 #fff로 고정하고
    있었는데, "무난" 구간의 주황(#c99a2e)은 흰 글자와의 명암비가 2.58밖에
    안 된다(작은 굵은 글씨 권장 최소 3.0 미달). 배경 밝기를 보고 글자색을
    뒤집으면 같은 색 감각(초록/주황/빨강)을 유지한 채 대비만 올릴 수 있다
    — 주황 배지는 짙은 글자가 되어 6.6까지 올라간다.

    상대휘도는 WCAG 공식 그대로다(sRGB 역감마 → 가중합)."""
    try:
        h = str(bg_hex).lstrip("#")
        r, g, b = (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    except (ValueError, IndexError):
        return "#ffffff"

    def _lin(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    lum = 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)
    # 흰 글자 대비 vs 짙은 글자 대비를 직접 비교해 큰 쪽을 쓴다.
    _DARK_LUM = 0.0103   # #1a1a1a의 상대휘도
    white = (1.05) / (lum + 0.05)
    dark = (lum + 0.05) / (_DARK_LUM + 0.05)
    return "#ffffff" if white >= dark else "#1a1a1a"


def _rating_text_color(val):
    """평점 **글자** 색 — 어두운 배경 위에 그대로 얹는 용도(교체 줄).
    배지 배경색(_rating_badge_color)과는 쓰임이 다르므로 팔레트도 다르다
    — 이쪽은 밝은 톤이어야 어두운 배경에서 읽힌다."""
    try:
        v = float(val)
    except (TypeError, ValueError):
        return "#888"
    if v >= 7.5:
        return "#4caf50"
    if v >= 6.8:
        return "#8bc34a"
    if v >= 6.0:
        return "#c0c0c0"
    return "#e57373"


# [2026-10 신설, 신민용 요청: "옐로·레드 받은 선수는 포메이션 원 우측 아래, 아래 좌우 목록·교체 글
# 이름 옆에 표시"] 카드 색은 화면 전체 공통.
_YELLOW_CARD = "#f5d90a"
_RED_CARD = "#e53935"


def _cards_from_my_events(events):
    """내 선수 카드 — game_engine._roll_card_events/_apply_red_card_dismissal이 남긴 내 이벤트
    문구("🟨 경고", "🟥 퇴장! 경고 누적(2차 경고)", "🟥 퇴장! 조기 강판")로 판정. (옐로 장수, 레드 장수)."""
    y = r = 0
    for ev in events or []:
        t = str(ev[1] if isinstance(ev, (list, tuple)) and len(ev) == 2 else ev)
        if "🟨" in t:
            y += 1
        if "🟥" in t:
            r = 1
            if "2차 경고" in t or "경고 누적" in t:
                y = max(y, 1)
    return y, r


def _card_icons_widget(cards):
    """(옐로, 레드) → 이름 옆에 붙일 작은 카드 아이콘 묶음(없으면 None). 2차 경고 퇴장은 노랑+빨강."""
    y, r = cards or (0, 0)
    if not y and not r:
        return None
    w = QWidget()
    w.setStyleSheet("background:transparent;")
    h = QHBoxLayout(w); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(2)
    for col in ([_YELLOW_CARD] if y else []) + ([_RED_CARD] if r else []):
        c = QLabel()
        c.setFixedSize(8, 11)
        c.setStyleSheet(f"background:{col};border-radius:1px;")
        h.addWidget(c)
    w.setToolTip("경고 누적 퇴장" if (y and r) else ("퇴장" if r else "경고"))
    return w


def _sub_row_widget(s, accent, on_player_click=None, short_by_id=None, cards_by_id=None):
    """[2026-09 신설] 교체 한 건을 한 줄로 그린다.

        63'  ↓ 김민수 6.8   ↑ 이준호 7.1

    분(disp)은 화면 표시 분 — 연장은 91~120으로 환산된 값이다
    (tactical_engine.display_minute 참고). 교체 이유(지침/전술)와 연장
    여부는 툴팁으로만 붙인다.

    [2026-09 확장, 신민용 요청: "교체에서 선수들도 클릭하면 위에 선수
    클릭했을 때처럼 선수 검색 창 들어가지는 것처럼 하게 해야 돼"]
    교체 레코드는 out_id/in_id를 들고 있으므로(tactical_engine의 subs
    레코드), 라인업 목록(_lineup_player_row)과 완전히 같은 방식으로
    이름을 클릭 가능하게 만든다 — 클릭 판정 기준(id >= -1)도 동일하다."""
    w = QWidget()
    w.setStyleSheet("background:#1d1d1d;border-radius:4px;")
    h = QHBoxLayout(w)
    h.setContentsMargins(6, 4, 6, 4)
    h.setSpacing(6)

    mn = QLabel(f"{int(s.get('disp') or s.get('min') or 0)}'")
    mn.setStyleSheet(f"color:{accent};font-size:11px;font-weight:bold;")
    mn.setFixedWidth(30)
    h.addWidget(mn)

    inner = QVBoxLayout()
    inner.setContentsMargins(0, 0, 0, 0)
    inner.setSpacing(1)
    for arrow, nm, rt, col, pid in (
            ("↓", s.get("out_name") or "?", s.get("out_rating"), "#e57373", s.get("out_id")),
            ("↑", s.get("in_name") or "?", s.get("in_rating"), "#4caf50", s.get("in_id"))):
        # [2026-10] 이름은 피치와 같은 축약 표기(L. 뭐시기) — 원래 이름은 툴팁으로.
        _full_nm = str(nm)
        nm = ((short_by_id or {}).get(pid) or _full_nm) if pid is not None else _full_nm
        row = QHBoxLayout(); row.setContentsMargins(0, 0, 0, 0); row.setSpacing(4)
        a = QLabel(arrow)
        a.setStyleSheet(f"color:{col};font-size:11px;font-weight:bold;")
        row.addWidget(a)
        # 클릭 가능 조건은 _lineup_player_row와 동일하게 맞춘다 — 실제
        # ai_players 레코드가 있는 선수(id >= -1, 나 자신 포함)만. 예전
        # 기록에는 out_id/in_id 키 자체가 없어서 자동으로 비활성이 된다.
        if on_player_click is not None and pid is not None and pid >= -1:
            n = _ClickableLabel(str(nm), pid, on_player_click)
            n.setStyleSheet("color:#ddd;font-size:11px;text-decoration:underline;")
        else:
            n = QLabel(str(nm))
            n.setStyleSheet("color:#ddd;font-size:11px;")
        if nm != _full_nm:
            n.setToolTip(_full_nm)
        row.addWidget(n)
        _cw = _card_icons_widget((cards_by_id or {}).get(pid)) if pid is not None else None
        if _cw is not None:
            row.addWidget(_cw)
        row.addStretch(1)
        if rt is not None:
            r = QLabel(f"{float(rt):.1f}")
            r.setStyleSheet(f"color:{_rating_text_color(rt)};font-size:11px;font-weight:bold;")
            row.addWidget(r)
        inner.addLayout(row)
    h.addLayout(inner, 1)

    # [2026-12-18] "공격/수비 강화"는 들어온 선수가 실제로 그 자리보다 공격(수비)적일 때만 — 아니면 "같은 역할 교체"
    from match_sim.match_events import sub_reason_key as _srk
    _reason = {"tired": "체력 저하", "attack": "공격 강화",
               "defend": "수비 강화", "quality": "전력 보강", "injury": "부상", "halftime": "하프타임 교체",
               "booked": "경고 관리", "same_role": "같은 역할 교체"}.get(_srk(s), "")
    _tip = f"{int(s.get('disp') or 0)}분 교체"
    if s.get("slot"):
        _tip += f" · {s['slot']}"
    if _reason:
        _tip += f" · {_reason}"
    if s.get("extra_time"):
        _tip += " · 연장전"
    if s.get("out_stamina") is not None:
        _tip += f" · 교체 시 체력 {s['out_stamina']}"
    w.setToolTip(_tip)
    return w


def _lineup_player_row(entry, accent, on_player_click=None, hard_mode=False):
    """라인업 평점 패널의 선수 한 줄 — 포지션/이름(+OVR, 어려움 난이도면
    비표시) | 평점 배지.
    entry가 None이면(그 슬롯에 실제 선수가 안 잡힌 경우) 빈 자리로 표시.
    on_player_click이 주어지고 entry에 유효한 id가 있으면 이름을 클릭
    가능하게(포인터 커서) 만든다.

    [2026-10 재디자인, 신민용 요청: 참고 이미지 "LB | AIB5L2 ↑↓74' | 6.9"] 한 줄을 어두운 카드로:
    포지션 배지 · 이름(피치와 같은 축약 "L. 뭐시기" — 원래 이름은 툴팁) · ⚽/🅰 · 교체 화살표
    (들어옴 ↑ 초록, 나감 ↓ 빨강)+분 · 옐로/레드 카드 · 평점 배지. OVR은 줄에서 빼고 툴팁으로
    옮겼다(어려움 난이도면 툴팁에도 없음)."""
    w = QWidget()
    w.setObjectName("lineup_row")
    w.setStyleSheet("QWidget#lineup_row{background:#1d1f22;border-radius:6px;}")
    h = QHBoxLayout(w); h.setContentsMargins(6, 4, 6, 4); h.setSpacing(6)

    pos_lbl = QLabel(entry.get("position", "") if entry else "-")
    pos_lbl.setFixedWidth(36)
    pos_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    if entry is None:
        pos_lbl.setStyleSheet("color:#444;font-size:10px;background:#262626;border-radius:4px;padding:2px 0;")
        name_lbl = QLabel("(공석)")
        name_lbl.setStyleSheet("color:#444;font-size:11px;")
        h.addWidget(pos_lbl); h.addWidget(name_lbl, 1)
        return w
    pos_lbl.setStyleSheet(
        f"color:{accent};font-size:10px;font-weight:bold;background:#262b33;"
        "border:1px solid #343c48;border-radius:4px;padding:2px 0;")

    is_me = bool(entry.get("is_me"))
    full_name = entry.get("name", "") or "-"
    name_txt = entry.get("_short_name") or full_name
    name_full = f"{'⭐ ' if is_me else ''}{name_txt}"
    name_color = '#ffe27a' if is_me else '#e6e6e6'
    name_weight = 'font-weight:bold;' if is_me else ''
    player_id = entry.get("id")
    # [2026-09] 실제 ai_players 레코드가 있는 선수(id>=-1, 나 자신 포함 —
    # world_browser.MY_PLAYER_ID와 동일)만 클릭 가능하게 한다. 국제대회
    # 스쿼드가 부족할 때 채워 넣는 가상 폴백 선수(id<-1)는 세계 기록실에
    # 조회할 DB 행 자체가 없다(ui/formation_widget.py와 동일한 기준).
    _clickable = (on_player_click is not None and player_id is not None
                  and player_id >= -1)
    if _clickable:
        name_lbl = _ClickableLabel(name_full, player_id, on_player_click)
    else:
        name_lbl = QLabel(name_full)
    name_lbl.setStyleSheet(f"color:{name_color};font-size:12px;{name_weight}")
    name_lbl.setWordWrap(False)
    _tip = full_name
    if not hard_mode and entry.get("ovr") is not None:
        _tip += f" (OVR {entry.get('ovr', 0)})"
    name_lbl.setToolTip(_tip)

    extra = []
    g, a = entry.get("goals", 0), entry.get("assists", 0)
    if entry.get("is_gk"):
        if entry.get("saves", 0):
            extra.append(f"<span style='color:#9ad;'>선방{entry['saves']}</span>")
    else:
        if g:
            extra.append(f"⚽{g if g > 1 else ''}")
        if entry.get("own_goals"):
            extra.append(f"🔴{entry['own_goals'] if entry['own_goals'] > 1 else ''}")
        if a:
            extra.append(f"🅰{a if a > 1 else ''}")
    # [2026-09 신설 — 교체 시스템] 교체로 들어오고/나간 분. 들어왔다가 다시 나간 선수(전술 변경·연장)는
    # 둘 다 붙는다. 예전 기록(키 없음)이나 풀타임 출전은 아무것도 안 붙는다.
    if entry.get("subbed_in") and entry.get("on_min"):
        extra.append(f"<span style='color:#4caf50;font-weight:bold;'>↑</span>"
                     f"<span style='color:#9a9a9a;'>{int(entry['on_min'])}'</span>")
    if entry.get("subbed_out") and entry.get("off_min"):
        extra.append(f"<span style='color:#e57373;font-weight:bold;'>↓</span>"
                     f"<span style='color:#9a9a9a;'>{int(entry['off_min'])}'</span>")

    rating_lbl = QLabel(f"{entry.get('rating', 0):.1f}")
    rating_lbl.setFixedWidth(34)
    rating_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    _bg = _rating_badge_color(entry.get('rating', 0))
    rating_lbl.setStyleSheet(
        f"background:{_bg};color:{_badge_fg(_bg)};"
        "font-size:11px;font-weight:bold;border-radius:4px;padding:2px 0;")

    h.addWidget(pos_lbl)
    h.addWidget(name_lbl)
    # [2026-10 신민용 확정 — 1순위] 카드는 이름 바로 오른쪽(골·교체 표시보다 앞).
    _cw = _card_icons_widget(entry.get("_cards"))
    if _cw is not None:
        h.addWidget(_cw)
    if extra:
        ex = QLabel(" ".join(extra))
        ex.setTextFormat(Qt.TextFormat.RichText)
        ex.setStyleSheet("font-size:11px;background:transparent;")
        h.addWidget(ex)
    h.addStretch(1)
    h.addWidget(rating_lbl)
    return w


# ─────────────────────────────────────────
# 포메이션 시각화 (위/아래 배치)
# [2026-08 신설, 신민용 요청: "라인업 평점이 지금은 좌우로만 나뉘어
# 있는데, 실제 포메이션처럼 위/아래로 배치해서 필드 위에서 보고 싶다 —
# 선수는 원으로, 원 안엔 평점, 원 아래엔 이름. 기존 좌우 목록은 그
# 아래로 내려서 그대로 두면 된다"] tactical_engine._build_player_ratings가
# 22명 각각에 붙여준 "position"은 항상 ui/formation_widget._FormationCanvas가
# 쓰는 것과 같은 슬롯 라벨 체계이므로, 그 라벨을 그대로 재사용해 행(GK→
# DEF→MID→MID2→ATK)으로 묶고 각 행 안에서 좌→우로 배열한다 — 로직 자체는
# formation_widget._row_key/_row_priority/_pos_x_order와 동일한 원리지만,
# 이 파일은 그 모듈(스쿼드/이적 관련 무거운 DB 조회가 잔뜩 딸려 있음)을
# 통째로 import하지 않기 위해 필요한 부분만 이 파일 안에 작게 복제해둔다.
# ─────────────────────────────────────────
_FALLBACK_MATCH_SLOTS = ["GK", "CB", "CB", "LB", "RB", "LM", "CM", "CM", "RM", "ST", "ST"]

_FP_POS_X_ORDER = {
    "LW": 0, "CF": 1, "ST": 2, "SS": 2, "RW": 4,
    "LM": 0, "CAM": 2, "RM": 4,
    "CM": 2, "CDM": 2, "DM": 2,
    "LWB": 0, "LB": 1, "CB": 2, "RB": 3, "RWB": 4, "SW": 2,
    "GK": 2,
}


def _fp_pos_x_order(pos):
    return _FP_POS_X_ORDER.get(pos, 2)


def _fp_row_key(pos):
    if pos == "GK": return "GK"
    if pos in ("CB", "LB", "RB", "LWB", "RWB", "SW"): return "DEF"
    if pos in ("CDM", "CM", "DM"): return "MID"
    if pos in ("CAM", "LM", "RM"): return "MID2"
    return "ATK"


def _fp_row_priority(k):
    # 하프라인(0)에 가까울수록 공격진 — 위/아래 각 절반 안에서 하프라인
    # 쪽에 ATK가 오도록 하는 기준. 아래팀은 그대로, 위팀은 paintEvent에서
    # 이 순서를 뒤집어(mirrored) 하프라인 쪽에 ATK가 오게 만든다.
    return {"ATK": 0, "MID2": 1, "MID": 2, "DEF": 3, "GK": 4}.get(k, 2)


def _match_formation_of(entries):
    """[2026-10 신설, 신민용 리포트: "감독은 4-1-4-1인데 경기 상세는 4-3-2-1로 뜬다"]
    선발 11명의 저장된 자리 라벨(tactical_engine이 그 경기 포메이션의 FORMATION_SLOTS
    순서 그대로 붙인 값)과 정확히 같은 포메이션 이름을 찾는다 — 이 경기에서 실제로 쓴
    포메이션이다. 라벨이 빠졌거나(예전 기록) 어느 포메이션과도 안 맞으면 ""."""
    from constants import FORMATION_SLOTS
    if not entries or len(entries) != 11:
        return ""
    labels = [(e.get("position") if e else None) for e in entries]
    if not all(labels):
        return ""
    for name, slots in FORMATION_SLOTS.items():
        if list(slots) == labels:
            return name
    return ""


class _MatchFormationPitch(QWidget):
    """양 팀 11명을 하프라인 기준 위(top)/아래(bottom)에 실제 포진처럼
    그리는 캔버스. 선수는 원으로, 원 안엔 평점, 원 아래엔 이름을 표시한다.
    위쪽 팀은 하프라인 쪽에 공격진이 오도록 상하 반전해서 배치한다(실제
    중계 그래픽과 같은 관례). 폭·높이는 이 위젯이 실제로 차지한 크기에
    맞춰 매번 다시 계산한다 — 고정 좌표가 없어서 패널 폭이 얼마든 그
    안에 꽉 차게 그려진다."""

    # [2026-09] 캔버스 위/아래 가장자리에 확보해두는 여백 — 가장 바깥
    # 줄(보통 GK)의 원과 이름표가 위젯 경계에 잘리지 않게 하기 위함
    # (신민용 리포트: "아래 키퍼 이름까지 보여야 하니 경기장 가장자리를
    # 좀 늘리고").
    _EDGE_PAD = 26

    # [2026-09 버그수정, 신민용 리포트: "포메이션에서 원 크기가 저렇게
    # 달라지던데"] 예전엔 원 지름 d를 "이 경기의" 실제 최대 줄 수
    # (max_rows)·한 줄당 실제 최대 인원(max_row_cnt)으로 나눠서 계산했다
    # — 그래서 같은 다이얼로그·같은 패널 폭이라도 포메이션이 다르면(예:
    # 백4 vs 백5, 4줄 vs 5줄) col_w/row_h가 달라져 원 크기 자체가 경기마다
    # 들쭉날쭉했다. 이제 그 계산에 "이 경기의 실제 값" 대신 축구에서
    # 나올 수 있는 최댓값(줄 5개: GK/DEF/MID/MID2/ATK, 한 줄 최대 5명:
    # 백5 등)을 고정 기준으로 써서, 원 지름이 포메이션 모양과 무관하게
    # 항상 같은 값으로 나오게 한다 — 실제 줄 수가 기준보다 적으면 그만큼
    # 여유 공간이 남을 뿐, 원 크기는 절대 변하지 않는다.
    # [2026-12-11] 줄 기준 5 → 6: 4-1-2-1-2·4-2-2-2-W처럼 GK 포함 6줄인 포메이션이 있다 — 5로 잡으면 6줄 팀의
    # 원·이름이 다음 줄과 겹친다.
    _REF_MAX_ROWS = 6
    _REF_MAX_PER_ROW = 5
    # [2026-12-11 신민용 요청: "화면에 맞춰서" → "원이 너무 작아 눈 아프다, 2배는 커야"] 캔버스는 라인업 평점 패널의
    # 보이는 높이에 맞춰지되(LineupRatingsPanel.eventFilter) 원 지름 _TARGET_D(52px, 예전 26px의 2배)가 6줄
    # 포메이션에서도 이름과 안 겹치게 들어가는 높이(_MIN_H)보다는 작아지지 않는다 — 더 낮으면 그만큼 스크롤.
    # 라인업 평점을 열면 다이얼로그 높이도 화면 높이에 맞춰 늘어난다(MatchDetailDialog._resize_for_content).
    # [2026-12-11 신민용 요청: "너무 크다 — 전체적으로 0.75 정도로"] 52 → 39px, 이름 줄 20 → 16px, 최소 높이 916 → 712.
    # 원 옆 카드·골/도움/교체 표시도 원 크기에 비례(paintEvent).
    _TARGET_D = 39
    _NAME_H = 16           # 원 아래 이름 줄 높이
    _MIN_H = 2 * 6 * (39 + 16) + 2 * 26   # = 712 (줄 6개 × (원 + 이름) × 양 팀 + 위아래 여백)

    def __init__(self, top_list, top_name, top_accent,
                 bottom_list, bottom_name, bottom_accent, parent=None,
                 on_player_click=None):
        super().__init__(parent)
        self._top = top_list or []
        self._bottom = bottom_list or []
        # [2026-10 신설, 신민용 요청: "라인업 평점 위아래 팀 이름 우측에 이 경기 포메이션"]
        self._top_formation = _match_formation_of(self._top)
        self._bottom_formation = _match_formation_of(self._bottom)
        self._top_name = (top_name or "") + (f"   {self._top_formation}" if self._top_formation else "")
        self._bottom_name = (bottom_name or "") + (f"   {self._bottom_formation}" if self._bottom_formation else "")
        self._top_accent = top_accent
        self._bottom_accent = bottom_accent
        # [2026-10 신설, 신민용 확정] 피치 원 아래 이름만 "이니셜. 성"으로 줄인다 — 아래
        # 좌우 라인업 목록·교체 목록은 원래 이름 그대로. 겹침 판정은 팀(위/아래)별로.
        self._short_by_obj = {}
        _ents = [e for e in self._top + self._bottom if e]
        if _ents and all("_short_name" in e for e in _ents):
            # 라인업 평점 패널이 이미 팀 출전자 전원 기준으로 계산해 둠 — 목록과 같은 이름을 쓴다.
            for e in _ents:
                self._short_by_obj[id(e)] = e["_short_name"]
            _sides_todo = ()
        else:
            try:
                _nats = _pn.lookup_nationalities([e.get("id") for e in _ents])
            except Exception as _e:
                print(f"[PITCH-NAME] 국적 조회 실패(기본 규칙으로 표시): {_e}")
                _nats = {}
            _sides_todo = (self._top, self._bottom)
        for _side in _sides_todo:
            _outs = _pn.short_names([((e.get("name"), _nats.get(e.get("id"), "")) if e else None)
                                     for e in _side])
            for _e2, _o in zip(_side, _outs):
                if _e2 is not None:
                    self._short_by_obj[id(_e2)] = _o
        # [2026-09 신설, 신민용 요청: "경기 상세 이름 클릭하면 세계
        # 기록실에서 그 선수를 검색한 기능을 넣고 싶어"] 원을 클릭했을 때
        # 호출할 콜백(player_id를 인자로 받음). 히트테스트용으로 매
        # paintEvent마다 그린 원들의 (x,y,반지름,entry)를 _placements에
        # 저장해뒀다가 mousePressEvent에서 그대로 재사용한다.
        self._on_player_click = on_player_click
        self._placements = []
        self.setMouseTracking(True)
        # [2026-09 재조정, 신민용 리포트: "전체 창을 키울 게 아니라 라인업
        # 평점 안에서 포메이션 영역 자체를 늘리면 되는거다"] 다이얼로그
        # 전체 높이는 다시 원래대로 되돌리고(_base_height), 이 캔버스만
        # 스크롤 가능한 패널 안에서 충분히 크게 그려지도록 최소 높이를
        # 넉넉히 잡는다 — 아래 라인업 목록은 그만큼 스크롤해서 보면 된다.
        self.setMinimumHeight(self._MIN_H)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

    def _group_rows(self, entries, formation=""):
        """entries(11개, 빈 슬롯은 None) → (rows, sorted_rows, max_row_cnt).
        rows: {행키: [(idx,label,entry), ...]}, sorted_rows: 하프라인에
        가까운 행(ATK)부터 먼 행(GK) 순.

        [2026-10 버그수정, 신민용 리포트: "감독은 4-1-4-1인데 경기 상세는 4-3-2-1로 뜬다"]
        예전엔 자리 라벨만 보고 줄을 나눠서 LM/RM이 늘 CAM과 같은 줄(MID2)로 갔다 —
        4-1-4-1(CDM | LM CM CM RM | ST)이 4-3-2-1처럼, 4-4-2가 4-2-2-2처럼 그려졌다.
        이 경기 포메이션을 알면 포메이션 화면·세계 기록실과 같은 formation_row_bands
        (포메이션 이름의 숫자대로 줄을 나눔)로 줄을 만든다. 모르면 예전 방식 그대로."""
        if formation:
            from squad.formation_logic import formation_row_bands
            labels = [e.get("position") for e in entries]
            bands = formation_row_bands(formation, labels)
            if bands and sum(len(b) for b in bands) == len(entries):
                rows = {}
                for bi, band in enumerate(bands):        # bands: 뒤(GK) → 앞(공격)
                    rows[f"B{bi}"] = [(idx, pos, entries[idx]) for idx, pos in band]
                sorted_rows = [f"B{bi}" for bi in reversed(range(len(bands)))]   # 앞 → 뒤
                max_row_cnt = max((len(v) for v in rows.values()), default=1)
                return rows, sorted_rows, max_row_cnt
        rows = {}
        row_order = []
        for idx, entry in enumerate(entries):
            label = entry.get("position") if entry else None
            if not label:
                label = _FALLBACK_MATCH_SLOTS[idx] if idx < len(_FALLBACK_MATCH_SLOTS) else "CM"
            k = _fp_row_key(label)
            if k not in rows:
                rows[k] = []; row_order.append(k)
            rows[k].append((idx, label, entry))
        sorted_rows = sorted(row_order, key=_fp_row_priority)
        max_row_cnt = max((len(v) for v in rows.values()), default=1)
        return rows, sorted_rows, max_row_cnt

    def _positions_for(self, rows, sorted_rows, w, row_h, halfway_y, direction):
        """halfway_y를 기준으로 direction(+1=아래팀, -1=위팀)쪽으로 행을
        하나씩 쌓는다. row_h가 양 팀 공통값이라 두 팀 모두 같은 '한 줄
        높이'를 쓰게 되고, 그래서 나중에 계산하는 원 지름도 자연스럽게
        같아진다(포메이션 줄 수가 달라도 원 크기가 달라지지 않음)."""
        positions = []
        for ri, rk in enumerate(sorted_rows):
            items = sorted(rows[rk], key=lambda t: _fp_pos_x_order(t[1]))
            cnt = len(items)
            ry = int(halfway_y + direction * (ri + 0.5) * row_h)
            for ci, (idx, label, entry) in enumerate(items):
                rx = int((ci + 1) * w / (cnt + 1))
                positions.append((rx, ry, entry))
        return positions

    def paintEvent(self, _ev):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        painter.fillRect(0, 0, w, h, QBrush(QColor("#123a1a")))
        painter.setPen(QPen(QColor("#2f6b34"), 1))
        painter.drawRect(6, 6, w - 12, h - 12)
        halfway_y = h / 2.0
        painter.drawLine(6, int(halfway_y), w - 6, int(halfway_y))
        cc_d = max(30, min(70, min(w, h) // 5))
        painter.drawEllipse(int(w / 2 - cc_d / 2), int(halfway_y - cc_d / 2), cc_d, cc_d)

        # [2026-09 신설] 양 팀의 포메이션 "줄 수"가 다르면(예: 5줄짜리
        # 3-4-1-2 vs 4줄짜리 4-3-3) 예전엔 같은 절반 높이를 각자 자기
        # 줄 수로 나눠서 한 줄 높이가 서로 달라졌고, 그 결과 원 지름도
        # 팀마다 달라 보였다(신민용 리포트: "위 선수 원이 아래보다
        # 1.5배 작다 — 현실엔 그런 거 없잖아"). 이제 두 팀 중 줄이 더
        # 많은 쪽 기준으로 "공통 한 줄 높이"를 하나 정해서 양쪽 다
        # 그대로 쓴다 — 줄이 적은 팀은 그만큼 하프라인 쪽/가장자리 쪽에
        # 살짝 여유 공간이 남을 뿐, 원 크기 자체는 항상 두 팀이 동일.
        top_rows, top_sorted, top_maxcnt = self._group_rows(self._top, self._top_formation)
        bot_rows, bot_sorted, bot_maxcnt = self._group_rows(self._bottom, self._bottom_formation)
        rows_top = len(top_sorted) or 1
        rows_bot = len(bot_sorted) or 1
        max_rows = max(rows_top, rows_bot, 1)

        usable_h = max(1.0, h - 2 * self._EDGE_PAD)
        half_h = usable_h / 2.0
        # [2026-12-11 신민용 리포트: "FC 서울(위)이 위에서 밀려서 내려와 있다"] 예전엔 줄 간격을 두 팀 중 줄이 더
        # 많은 쪽 기준 하나로 썼다 — 상대가 6줄(4-1-2-1-2)이고 우리가 4줄(4-3-3)이면 4줄 팀은 자기 절반의 4/6만
        # 쓰고 골문 쪽 2/6이 통째로 비어, 하프라인 쪽으로 몰려 보였다. 이제 팀마다 자기 줄 수로 자기 절반을
        # 꽉 채운다. 원 크기는 위처럼 고정 기준(_REF_MAX_ROWS)으로만 정하므로 두 팀 원 크기는 그대로 같다.
        top_positions = self._positions_for(top_rows, top_sorted, w, half_h / rows_top, halfway_y, direction=-1)
        bot_positions = self._positions_for(bot_rows, bot_sorted, w, half_h / rows_bot, halfway_y, direction=+1)

        # [2026-09 버그수정] d(원 지름)는 이 경기의 실제 max_row_cnt/
        # max_rows가 아니라 고정 기준값(_REF_MAX_PER_ROW/_REF_MAX_ROWS)만
        # 으로 계산 — 포메이션이 달라도(백4/백5, 4줄/5줄) 항상 같은 크기.
        ref_row_h = half_h / self._REF_MAX_ROWS
        ref_col_w = w / (self._REF_MAX_PER_ROW + 1)
        # [2026-12-11] 원 지름 = 한 줄 높이(고정 기준 6줄)에서 이름 줄을 뺀 값, 최대 _TARGET_D — 캔버스가 _MIN_H 이상이면
        # 항상 _TARGET_D(52px). 가로는 한 줄 최대 5명 기준.
        d = int(max(26, min(self._TARGET_D, ref_row_h - self._NAME_H, ref_col_w * 0.68)))

        placements = [(x, y, entry, self._top_accent) for x, y, entry in top_positions]
        placements += [(x, y, entry, self._bottom_accent) for x, y, entry in bot_positions]

        # 클릭 히트테스트용으로 이번에 그린 원들의 좌표를 저장해둔다.
        self._placements = [(x, y, d // 2, entry) for x, y, entry, _accent in placements]

        _name_ws = _pn.row_name_widths([(x_, y_) for x_, y_, _e, _a in placements],
                                       default_w=max(56, d + 28), min_w=44, max_w=130)
        for _pi, (x, y, entry, accent) in enumerate(placements):
            r = d // 2
            is_me = bool(entry and entry.get("is_me"))
            painter.setBrush(QBrush(QColor("#ffcc00" if is_me else accent)))
            painter.setPen(QPen(QColor("#000"), 2 if is_me else 1))
            painter.drawEllipse(x - r, y - r, d, d)

            rating_txt = f"{entry.get('rating', 0):.1f}" if entry else "-"
            f = QFont(); f.setPixelSize(max(10, round(d * 0.34))); f.setBold(True)   # [2026-12-11] 평점 글씨도 원에 비례
            painter.setFont(f)
            painter.setPen(QPen(QColor("#000" if is_me else "#fff")))
            painter.drawText(x - r, y - r, d, d, Qt.AlignmentFlag.AlignCenter, rating_txt)

            _nm = (self._short_by_obj.get(id(entry)) or entry.get("name") or "-") if entry else ""
            name_txt = "(공석)" if not entry else (("⭐" if is_me else "") + _nm)
            painter.setPen(QPen(QColor("#666" if not entry else ("#ffe27a" if is_me else "#eee"))))
            # [2026-10 버그수정] [:8] 글자 수 자르기 → 실제 폭에 맞춰 글씨를 줄인다.
            name_w = _name_ws[_pi]
            _pn.draw_fitted_text(painter, x - name_w // 2, y + r + 1, name_w, self._NAME_H, name_txt,
                                 Qt.AlignmentFlag.AlignCenter, max(7, min(11, round(d * 0.24))), bold=is_me)

            # [2026-10 신설, 신민용 확정] 옐로/레드 — 원 우측 위 작은 카드. 한 경기에 옐로와 레드를 다
            # 받았으면(경고 누적 퇴장) 둘 다 나란히. 이 경기에서 받은 카드만 — 다음 경기 포메이션엔 안 남는다.
            _yc, _rc = (entry.get("_cards") or (0, 0)) if entry else (0, 0)
            _cols = ([_YELLOW_CARD] if _yc else []) + ([_RED_CARD] if _rc else [])
            if _cols:
                cw, ch = max(6, round(d * 0.20)), max(9, round(d * 0.28))   # [2026-12-11] 원 크기에 비례
                cx, cy = x + int(r * 0.50), y - r - int(ch * 0.25)
                for _ci, _col in enumerate(_cols):
                    painter.setPen(QPen(QColor("#000"), 1))
                    painter.setBrush(QBrush(QColor(_col)))
                    painter.drawRect(cx + _ci * (cw + 2), cy, cw, ch)

            # [2026-12 신설, 신민용 요청: 실제 중계 그래픽처럼 원 우측 아래에 골·도움·교체 아웃 표시]
            # 이 경기에서 넣은 골(⚽, 2골 이상이면 수), 도움(🅰, 2개 이상이면 수), 교체로 나감(빨간 ↓)을
            # 어두운 알약 하나에 나란히. 아무것도 없으면 그리지 않는다. 자료는 아래 목록 줄과 같은 entry 값.
            if entry:
                _items = []
                _g, _a = int(entry.get("goals") or 0), int(entry.get("assists") or 0)
                if _g:
                    _items.append(("⚽" + (str(_g) if _g > 1 else ""), "#ffffff"))
                if _a:
                    _items.append(("🅰" + (str(_a) if _a > 1 else ""), "#ffffff"))
                _og = int(entry.get("own_goals") or 0)      # [2026-12-18 신민용 요청] 자책골 = 빨간 공
                if _og:
                    _items.append(("🔴" + (str(_og) if _og > 1 else ""), "#ff5252"))
                if entry.get("subbed_out"):
                    _items.append(("↓", "#ff5252"))
                if _items:
                    _bf = QFont(); _bf.setPixelSize(max(9, round(d * 0.30))); _bf.setBold(True)   # [2026-12-11] 원 크기에 비례
                    painter.setFont(_bf)
                    _fm = QFontMetrics(_bf)
                    _gap = 3
                    _ws = [_fm.horizontalAdvance(t_) for t_, _c in _items]
                    _bh = _fm.height() + 2
                    _bw = sum(_ws) + _gap * (len(_items) - 1) + 8
                    # [2026-12-11] 원 오른쪽 아래 모서리에 붙이되 원 아래 이름 줄은 가리지 않게(알약 아래 끝 ≈ 원 아래 끝)
                    _bx = x + int(r * 0.55)
                    _by = y + r - _bh + 2
                    painter.setPen(QPen(QColor("#000"), 1))
                    painter.setBrush(QBrush(QColor("#1d1f22")))
                    painter.drawRoundedRect(_bx, _by, _bw, _bh, _bh / 2, _bh / 2)
                    _tx = _bx + 4
                    for (t_, c_), w_ in zip(_items, _ws):
                        painter.setPen(QPen(QColor(c_)))
                        painter.drawText(_tx, _by, w_ + 1, _bh, Qt.AlignmentFlag.AlignCenter, t_)
                        _tx += w_ + _gap

        f3 = QFont(); f3.setPointSize(10); f3.setBold(True)
        painter.setFont(f3)
        painter.setPen(QPen(QColor(self._top_accent)))
        painter.drawText(10, 4, w - 20, 18,
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._top_name)
        painter.setPen(QPen(QColor(self._bottom_accent)))
        painter.drawText(10, h - 20, w - 20, 18,
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._bottom_name)
        painter.end()

    def _hit_player(self, pos):
        """pos(QPoint)가 어떤 선수 원 안에 있는지 찾아 entry를 돌려준다
        (없으면 None). paintEvent가 매번 채워두는 self._placements를
        그대로 히트테스트한다."""
        for x, y, r, entry in self._placements:
            if entry is None:
                continue
            pid = entry.get("id")
            # id<-1 = 국제대회 가상 폴백 선수(DB 행 없음) — 클릭 불가.
            if pid is None or pid < -1:
                continue
            dx, dy = pos.x() - x, pos.y() - y
            if dx * dx + dy * dy <= r * r:
                return entry
        return None

    def mousePressEvent(self, ev):
        entry = self._hit_player(ev.position().toPoint())
        if entry is not None and self._on_player_click is not None:
            self._on_player_click(entry["id"])
            return
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev):
        entry = self._hit_player(ev.position().toPoint())
        self.setCursor(Qt.CursorShape.PointingHandCursor if entry is not None
                        else Qt.CursorShape.ArrowCursor)
        super().mouseMoveEvent(ev)


class LineupRatingsPanel(QWidget):
    """[2026-08 신설, 신민용 요청: "경기 상세에서 22명 선수 평점을
    FotMob처럼 보여달라"] game_engine._save_match_detail이 저장한
    payload["player_ratings"](tactical_engine가 만든 22명 개인 기록+평점)를
    보여준다. 지금은 리그 경기(전술 엔진 사용)만 실제 값이 있고, 그 외
    대회는 비어 있어 안내 문구만 뜬다 — 억지로 채우지 않는다
    (MatchStatsPanel의 team_stats 없음 처리와 같은 원칙).

    [2026-08 개편, 신민용 요청: "포메이션이 지금은 좌우로만 나뉘어
    있는데, 위/아래로 실제 필드처럼 배치해서 전체 포메이션을 확인하고
    싶다 — 선수는 원으로, 원 안엔 평점, 원 아래엔 이름. 기존 좌우 목록은
    그 아래로 내려서 그대로 두면 된다"] 위쪽엔 _MatchFormationPitch로
    양팀 포진을 시각적으로 그리고, 그 아래에 기존 좌우 두 열 목록을
    그대로 둔다(구조·내용은 변경 없음, 위치만 아래로 이동). 전체를
    QScrollArea로 감싸 — 패널 폭은 고정(440px)이라도 포메이션 캔버스는
    항상 그 폭에 맞춰 그려지고(_MatchFormationPitch가 자기 크기를 그대로
    씀), 세로로 넘치는 만큼만 스크롤된다."""

    def __init__(self, data, parent=None, on_player_click=None):
        super().__init__(parent)
        self.setStyleSheet("background:#161616;")
        payload = data.get("payload", {}) or {}
        pr = payload.get("player_ratings") or {}
        home_all = pr.get("home") or []
        away_all = pr.get("away") or []
        # [2026-09 신설 — 교체 시스템] 평점표에 교체 투입 선수까지 들어오므로
        # "선발 11명"과 "교체 투입"을 나눈다. started 키가 아예 없는 예전
        # 기록은 전부 선발로 취급 → 예전 화면과 100% 동일하게 보인다.
        home_list = [r for r in home_all if not (r and r.get("started") is False)]
        away_list = [r for r in away_all if not (r and r.get("started") is False)]
        # [2026-09 신설, 신민용 리포트: "AI00QF도 AI2SO9로 교체했는데 위에
        # 보면 AI00QF도 없고 AI2SO9도 없잖아"] 교체로 들어온 선수(started=
        # False)는 위 목록에서 빠지므로 여태 라인업 어디에도 안 나왔다 —
        # 🔁 교체 섹션에서 이름을 부르는데 정작 그 선수가 라인업엔 없어서
        # "교체는 2번인데 위엔 하나만" 처럼 보이는 원인 중 하나였다.
        # 포메이션 그림(_MatchFormationPitch)은 선발 11명 배치가 전제라
        # 그대로 두고, 아래 좌우 목록에만 "교체 투입" 구간으로 덧붙인다.
        # 이렇게 하면 교체 투입 선수가 나중에 또 교체된 경우(전술 변경·
        # 연장)의 ↓ 표시도 자동으로 같이 보인다.
        home_bench = [r for r in home_all if r and r.get("started") is False]
        away_bench = [r for r in away_all if r and r.get("started") is False]
        subs = payload.get("subs") or {}
        home_subs = subs.get("home") or []
        away_subs = subs.get("away") or []
        score_90 = payload.get("score_90")
        went_et = bool(payload.get("went_extra_time"))

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(8)

        hdr = QLabel("⭐ 라인업 평점")
        hdr.setStyleSheet("color:#fff;font-size:14px;font-weight:bold;")
        root.addWidget(hdr)

        # 연장까지 간 경기는 정규시간 스코어를 같이 보여준다(신민용 확정
        # 설계: 90분 스코어를 연장 결과로 덮어쓰지 않는다).
        if went_et and isinstance(score_90, (list, tuple)) and len(score_90) == 2:
            et_lbl = QLabel(f"⏱ 정규시간 {score_90[0]}-{score_90[1]} · "
                            f"연장 종료 {data.get('home_score', '')}-{data.get('away_score', '')}")
            et_lbl.setStyleSheet("color:#ffd700;font-size:11px;")
            root.addWidget(et_lbl)

        if not home_list and not away_list:
            note = QLabel("이 경기는 선수별 평점 데이터가 없습니다\n"
                          "(리그 경기가 아니거나, 업데이트 이전 기록입니다).")
            note.setStyleSheet("color:#555;font-size:12px;")
            note.setAlignment(Qt.AlignmentFlag.AlignCenter)
            note.setWordWrap(True)
            root.addStretch(); root.addWidget(note); root.addStretch()
            return

        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea{background:transparent;border:none;}"
                             "QScrollBar:vertical{background:#1a1a1a;width:6px;}"
                             "QScrollBar::handle:vertical{background:#3a3a3a;border-radius:3px;}")
        inner = QWidget(); inner.setStyleSheet("background:transparent;")
        iv = QVBoxLayout(inner); iv.setContentsMargins(0, 0, 0, 0); iv.setSpacing(10)

        # [2026-10 신설, 신민용 요청] 피치뿐 아니라 아래 좌우 목록·교체 글도 같은 축약 이름
        # ("L. 뭐시기")과 옐로/레드 표시를 쓴다 — 팀(홈/원정)별로 한 번만 계산해 entry에 얹어 둔다
        # (_short_name/_cards, 화면 전용 키 — 저장값은 안 바뀐다). 겹침 판정은 그 팀 출전자 전원 기준.
        _all_entries = [e for e in (home_all + away_all) if e]
        try:
            _nats = _pn.lookup_nationalities([e.get("id") for e in _all_entries])
        except Exception as _e:
            print(f"[PITCH-NAME] 국적 조회 실패(기본 규칙으로 표시): {_e}")
            _nats = {}
        for _side_all in (home_all, away_all):
            _outs = _pn.short_names([((e.get("name"), _nats.get(e.get("id"), "")) if e else None)
                                     for e in _side_all])
            for _e2, _o in zip(_side_all, _outs):
                if _e2:
                    _e2["_short_name"] = _o
        # 카드: 엔진이 선수별 카드를 주면(yellow_cards/red_cards) 그 값, 내 선수는 내 경기 이벤트에서.
        _my_cards = _cards_from_my_events(payload.get("events"))
        for _e2 in _all_entries:
            _y, _r = int(_e2.get("yellow_cards") or 0), int(_e2.get("red_cards") or 0)
            if _e2.get("is_me"):
                _y, _r = max(_y, _my_cards[0]), max(_r, _my_cards[1])
            _e2["_cards"] = (_y, _r)
        _short_by_id = {e.get("id"): e.get("_short_name") for e in _all_entries if e.get("id") is not None}
        # 팀별로 — 게임 모드에서는 같은 선수(다른 연도)가 양 팀에 있을 수 있다
        _cards_by_side = {nk: {e.get("id"): e.get("_cards") for e in lst if e and e.get("id") is not None}
                          for nk, lst in (("home_name", home_all), ("away_name", away_all))}

        # ── 위: 포메이션 시각화 (원=선수, 원 안=평점, 원 아래=이름) ──
        pitch = _MatchFormationPitch(
            top_list=away_list, top_name=data.get("away_name", ""), top_accent=_AWAY_COLOR,
            bottom_list=home_list, bottom_name=data.get("home_name", ""), bottom_accent=_HOME_COLOR,
            on_player_click=on_player_click)
        iv.addWidget(pitch)

        line = QFrame(); line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet("color:#2a2a2a;")
        iv.addWidget(line)

        # ── 아래: 기존 좌우 목록 (그대로) ──
        # [버그수정] 어려움 난이도에서 OVR이 비표시되어야 하는데 이 목록의
        # 이름 옆 괄호에는 난이도 확인 없이 항상 OVR이 찍혀 나오고 있었다
        # — 루프마다 DB를 다시 조회하지 않도록 한 번만 계산해서 넘긴다.
        _hard = is_hard_mode()
        cols = QHBoxLayout(); cols.setSpacing(12)
        for name_key, side_list, side_bench, accent in (
                ("home_name", home_list, home_bench, _HOME_COLOR),
                ("away_name", away_list, away_bench, _AWAY_COLOR)):
            col = QWidget()
            cv = QVBoxLayout(col); cv.setContentsMargins(0, 0, 0, 0); cv.setSpacing(3)
            side_hdr = QLabel(data.get(name_key, ""))
            side_hdr.setStyleSheet(f"color:{accent};font-size:12px;font-weight:bold;")
            side_hdr.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cv.addWidget(side_hdr)
            for entry in side_list:
                cv.addWidget(_lineup_player_row(entry, accent, on_player_click=on_player_click,
                                                 hard_mode=_hard))
            # 교체로 들어온 선수 — 선발과 구분되도록 작은 구분선 아래에 둔다.
            if side_bench:
                bench_hdr = QLabel("교체 투입")
                bench_hdr.setStyleSheet("color:#666;font-size:10px;padding-top:4px;")
                bench_hdr.setAlignment(Qt.AlignmentFlag.AlignCenter)
                cv.addWidget(bench_hdr)
                for entry in side_bench:
                    cv.addWidget(_lineup_player_row(entry, accent,
                                                     on_player_click=on_player_click,
                                                     hard_mode=_hard))
            cv.addStretch()
            cols.addWidget(col, 1)
        iv.addLayout(cols)

        # ── [2026-09 신설, 신민용 요청: "라인업 평점에서 더 아래로 내리면
        #    누가 들어왔고 누가 나갔는지 뜨는거지. 그 선수들도 평점이 있어야
        #    하고, 나가고 들어온 시기가 위에 써져 있어야 돼. 좌측에 팀
        #    우측에 팀"] 교체 이력 — 좌=홈, 우=원정.
        if home_subs or away_subs:
            line2 = QFrame(); line2.setFrameShape(QFrame.Shape.HLine)
            line2.setStyleSheet("color:#2a2a2a;")
            iv.addWidget(line2)
            sub_hdr = QLabel("🔁 교체")
            sub_hdr.setStyleSheet("color:#fff;font-size:13px;font-weight:bold;")
            iv.addWidget(sub_hdr)
            scols = QHBoxLayout(); scols.setSpacing(12)
            for name_key, side_subs, accent in (
                    ("home_name", home_subs, _HOME_COLOR),
                    ("away_name", away_subs, _AWAY_COLOR)):
                col = QWidget()
                cv = QVBoxLayout(col); cv.setContentsMargins(0, 0, 0, 0); cv.setSpacing(4)
                sh = QLabel(data.get(name_key, ""))
                sh.setStyleSheet(f"color:{accent};font-size:12px;font-weight:bold;")
                sh.setAlignment(Qt.AlignmentFlag.AlignCenter)
                cv.addWidget(sh)
                if not side_subs:
                    none_lbl = QLabel("교체 없음")
                    none_lbl.setStyleSheet("color:#555;font-size:11px;")
                    none_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    cv.addWidget(none_lbl)
                for s in side_subs:
                    cv.addWidget(_sub_row_widget(s, accent,
                                                 on_player_click=on_player_click,
                                                 short_by_id=_short_by_id,
                                                 cards_by_id=_cards_by_side[name_key]))
                cv.addStretch()
                scols.addWidget(col, 1)
            iv.addLayout(scols)
        iv.addStretch()

        scroll.setWidget(inner)
        root.addWidget(scroll, 1)
        # [2026-12-11 신민용 요청: "화면에 맞춰서"] 포메이션 캔버스 높이를 이 패널에서 실제로 보이는 높이에 맞춘다 —
        # 창을 열면 양 팀 22명이 스크롤 없이 한 화면에 들어오고, 좌우 목록·교체는 그 아래로 스크롤해서 본다.
        # 보이는 높이가 _MIN_H보다 작으면 _MIN_H(이름 겹침 방지)로 두고 스크롤.
        self._pitch = pitch
        self._scroll = scroll
        scroll.viewport().installEventFilter(self)

    def eventFilter(self, obj, ev):
        if (ev.type() == QEvent.Type.Resize and getattr(self, "_scroll", None) is not None
                and obj is self._scroll.viewport()):
            _h = max(_MatchFormationPitch._MIN_H, obj.height())
            if self._pitch.height() != _h:
                self._pitch.setFixedHeight(_h)
        return super().eventFilter(obj, ev)


def _safe_set_text(w, text):
    try:
        w.setText(text)
    except RuntimeError:      # 그 사이 창을 닫아 버튼이 지워진 경우
        pass


def _staff_names(data):
    """경기 양 팀의 (감독, 수석코치) 이름 — {"home": (감독, 수석), "away": (...)}. 모르면 "".
    순서: payload["staff"](게임 모드가 넣어 줌) → 관전 기록의 팀 id → 팀 이름(국가명이면 대표팀)으로 찾기.
    연도는 경기 연도. 조회 실패는 빈 칸으로 넘어간다(복사 자체는 계속)."""
    payload = data.get("payload") or {}
    out = {"home": ("", ""), "away": ("", "")}
    st = payload.get("staff")
    if isinstance(st, dict):
        for side in ("home", "away"):
            v = st.get(side) or {}
            out[side] = (v.get("manager") or "", v.get("assistant") or "")
        return out
    try:
        year = int(data.get("year") or 0)
    except (TypeError, ValueError):
        year = 0
    if not year:
        return out
    try:
        import world_browser as wb
        from database import get_conn
    except Exception:
        return out
    conn = get_conn()
    try:
        for side in ("home", "away"):
            mgr = asst = None
            try:
                tid = data.get(f"{side}_team_id")
                raw = data.get(f"{side}_name", "") or ""
                plain = _plain_team_name(raw)
                if not tid:
                    nat = conn.execute("SELECT id FROM countries WHERE name=?", (plain,)).fetchone()
                    if nat is not None and plain == raw.strip():
                        rows = conn.execute(
                            "SELECT id, manager_id, start_year, end_year, end_reason FROM national_team_managers "
                            "WHERE country_id=? AND start_year<=?", (nat[0], year)).fetchall()
                        pick = wb._pick_tenure_for_year(rows, year)
                        if pick:
                            mgr = wb.get_manager_brief(pick["manager_id"], plain, year, conn)
                        asst = wb.get_national_assistant_for_year(plain, year, "nation", conn)
                    else:
                        cand = conn.execute(
                            "SELECT t.id, c.name FROM teams t LEFT JOIN countries c ON c.id=t.country_id "
                            "WHERE t.name=?", (plain,)).fetchall()
                        if len(cand) > 1 and raw.rstrip().endswith(")") and "(" in raw:
                            _cn = raw[raw.rfind("(") + 1:-1].strip()
                            cand = [r for r in cand if r[1] == _cn] or cand
                        tid = cand[0][0] if cand else None
                if tid:
                    mgr = wb.get_team_manager_for_year(tid, year, conn)
                    asst = wb.get_team_assistant_for_year(tid, year, conn)
            except Exception as _e:
                print(f"[MATCH-COPY] 감독 조회 실패({side}): {_e}", flush=True)
            out[side] = ((mgr or {}).get("display_name") or "", (asst or {}).get("display_name") or "")
    finally:
        conn.close()
    return out


def _club_where(info):
    """소속 dict(world_browser._players_club_at 모양) → "(웨스트햄 유나이티드) (잉글랜드 2부)". 모르면 "(소속 -)"."""
    if not info or not info.get("club"):
        return "(소속 -)"
    cn, tier = info.get("club_country") or "", info.get("club_tier")
    where = " ".join(x for x in (cn, f"{tier}부" if tier is not None else "") if x)
    return f"({info['club']})" + (f" ({where})" if where else "")


def _nat_side_clubs(data):
    """[2026-12-13 신설, 신민용 요청: "경기 기록 복사 — 팀이 국대면 그 선수가 어디 팀인지, 그 팀이 어느 나라 몇 부인지"]
    {"home": {선수 id: 소속 dict} 또는 None, "away": ...} — None이면 클럽 팀(소속 표시 안 함).
    순서: payload["nat_clubs"](게임 모드가 넣어 줌 — 그 대회 소집 당시 소속) → 국가명 팀(대표팀 경기)이면 경기 연도·주차
    시점 소속(world_browser._players_club_at — 세계 기록실 국가대표 명단의 "소집 당시 소속"과 같은 규칙).
    리그(몇 부)는 그 해 그 팀이 뛴 리그(그 해 순위표, 없으면 지금 리그). 조회 실패는 빈 값(복사 자체는 계속)."""
    payload = data.get("payload") or {}
    out = {"home": None, "away": None}
    nc = payload.get("nat_clubs")
    if isinstance(nc, dict):
        for side in ("home", "away"):
            v = nc.get(side)
            if isinstance(v, dict):
                out[side] = {int(k): d for k, d in v.items() if str(k).lstrip("-").isdigit()}
        return out
    try:
        year, week = int(data.get("year") or 0), int(data.get("week") or 0)
    except (TypeError, ValueError):
        return out
    if not year:
        return out
    pr = payload.get("player_ratings") or {}
    try:
        import world_browser as wb
        from database import get_conn
    except Exception:
        return out
    conn = get_conn()
    try:
        for side in ("home", "away"):
            raw = data.get(f"{side}_name", "") or ""
            plain = _plain_team_name(raw)
            if data.get(f"{side}_team_id") or plain != raw.strip():
                continue
            try:
                if conn.execute("SELECT 1 FROM countries WHERE name=?", (plain,)).fetchone() is None:
                    continue
                ids = [e.get("id") for e in (pr.get(side) or []) if e and isinstance(e.get("id"), int)]
                d = wb._players_club_at(conn, ids, year, week or 1)
                if wb.MY_PLAYER_ID in ids:
                    me = wb._my_club_at_year(conn, year)
                    if me:
                        d[wb.MY_PLAYER_ID] = me
                out[side] = d
            except Exception as _e:
                print(f"[MATCH-COPY] 국가대표 소속 조회 실패({side}): {_e}", flush=True)
    finally:
        conn.close()
    return out


def _player_nations(ids):
    """[2026-12-18 신설] {선수 id: 국적} — 현역·은퇴·내 선수. 경기 기록 복사의 클럽 선수 줄용(복사할 때 지금 값으로 조회)."""
    out = {}
    ids = sorted({i for i in ids if isinstance(i, int)})
    if not ids:
        return out
    try:
        import world_browser as wb
        from database import get_conn
        conn = get_conn()
    except Exception:
        return out
    try:
        real = [i for i in ids if i >= 0]
        for k in range(0, len(real), 500):
            part = real[k:k + 500]
            ph = ",".join("?" * len(part))
            for tbl in ("ai_players_retired", "ai_players"):
                out.update({r[0]: r[1] for r in conn.execute(
                    f"SELECT id, nationality FROM {tbl} WHERE id IN ({ph})", part) if r[1]})
        if wb.MY_PLAYER_ID in ids:
            r = conn.execute("SELECT nationality FROM my_player WHERE id=1").fetchone()
            if r and r[0]:
                out[wb.MY_PLAYER_ID] = r[0]
    except Exception as _e:
        print(f"[MATCH-COPY] 국적 조회 실패: {_e}", flush=True)
    finally:
        conn.close()
    return out


def build_match_copy_text(data, timeline=None, detail=False):
    """[2026-12-12 신설] 경기 상세 → 복사용 텍스트. 이름은 축약 없는 원래 이름(평점표·교체 기록의 name).
    맨 위 대회·스코어 → 팀마다 감독·수석코치·포메이션·선발(자리·이름·평점·골/도움/카드)·교체 투입·교체 →
    경기 내역(전반·후반·연장·승부차기) → 경기 통계.
    [2026-12-18 신민용 확정] 버튼 두 개:
      detail=False "경기 기록 복사" — 주요 장면 + 전반과 후반 사이에 전반 통계, 맨 끝에 경기 전체 통계.
      detail=True  "경기 상세 복사" — timeline에 전체 사건을 받아, 전반·후반·연장이 끝날 때마다 그 구간 통계, 맨 끝에 전체
                   통계와 선수별 기록."""
    payload = data.get("payload") or {}
    hn = _plain_team_name(data.get("home_name", "")) or "홈"
    an = _plain_team_name(data.get("away_name", "")) or "원정"
    hs, as_ = data.get("home_score", 0), data.get("away_score", 0)
    L = []
    if payload.get("header_text"):
        L.append(str(payload["header_text"]))
    else:
        L.append(f"{data.get('league_name', '')} · {data.get('year', '')}년 {data.get('week', '')}주차")
    loc = "중립 경기" if payload.get("neutral") else ""
    L.append(f"{hn} {hs} - {as_} {an}" + (f"  ({loc})" if loc else ""))
    s90 = payload.get("score_90")
    if payload.get("went_extra_time") and isinstance(s90, (list, tuple)) and len(s90) == 2:
        L.append(f"정규시간 {s90[0]}-{s90[1]} · 연장 종료 {hs}-{as_}")
    pso = payload.get("pso") if isinstance(payload.get("pso"), dict) else None
    if pso and pso.get("score"):
        L.append(f"승부차기 {pso.get('score')}")
    if payload.get("result_text"):
        L.append(str(payload["result_text"]))
    L.extend(str(x) for x in payload.get("lineup_notes") or [])      # [2026-12-18 게임 모드] 부진으로 선발 제외

    pr = payload.get("player_ratings") or {}
    subs = payload.get("subs") or {}
    staff = _staff_names(data)
    nat_clubs = _nat_side_clubs(data)
    # [2026-12-18 신민용 요청: "국대는 이름 (소속팀)인데 클럽이면 이름 (국적)으로"] 소속을 안 쓰는 쪽(클럽·베스트 11) 선수
    nations = _player_nations([e.get("id") for s in ("home", "away") if nat_clubs.get(s) is None
                               for e in (pr.get(s) or []) if e])
    # [2026-12-18 신민용 요청] 게임 모드 베스트 11·나만의 팀 — 선수마다 당시 팀도(국적과 함께)
    _tc = payload.get("then_clubs") if isinstance(payload.get("then_clubs"), dict) else {}
    then_clubs = {s: {int(k): v for k, v in (_tc.get(s) or {}).items() if str(k).lstrip("-").isdigit()}
                  for s in ("home", "away")}

    def _mark(e):
        bits = []
        if e.get("is_gk"):
            if e.get("saves"):
                bits.append(f"선방 {e['saves']}")
        else:
            if e.get("goals"):
                bits.append(f"골 {e['goals']}")
            if e.get("assists"):
                bits.append(f"도움 {e['assists']}")
        if e.get("own_goals"):
            bits.append(f"자책골 {e['own_goals']}")
        y, r = int(e.get("yellow_cards") or 0), int(e.get("red_cards") or 0)
        if y:
            bits.append("경고" + (f" {y}" if y > 1 else ""))
        if r:
            bits.append("퇴장")
        if e.get("subbed_in") and e.get("on_min"):
            bits.append(f"{int(e['on_min'])}' 투입")
        if e.get("subbed_out") and e.get("off_min"):
            bits.append(f"{int(e['off_min'])}' 교체 아웃")
        return ("  [" + ", ".join(bits) + "]") if bits else ""

    def _pline(e, clubs=None, then=None):
        rt = e.get("rating")
        if clubs is not None:
            # [2026-12-13] 국가대표: "CAM  윤승민 (웨스트햄 유나이티드) (잉글랜드 2부) OVR 87 평점 6.8  [...]"
            ov = e.get("ovr")
            # [2026-12-18] 어려움 난이도 — 복사에도 OVR을 넣지 않는다
            otxt = f" OVR {int(round(float(ov)))}" if isinstance(ov, (int, float)) and not is_hard_mode() else ""
            rtxt = f" 평점 {float(rt):.1f}" if isinstance(rt, (int, float)) else ""
            return (f"  {(e.get('position') or '-'):<4} {e.get('name') or '-'} "
                    f"{_club_where(clubs.get(e.get('id')))}{otxt}{rtxt}{_mark(e)}")
        rtxt = f"  {float(rt):.1f}" if isinstance(rt, (int, float)) else ""
        nat = nations.get(e.get("id"))
        tc = (then or {}).get(e.get("id"))
        paren = " · ".join(x for x in (tc, nat) if x)
        return (f"  {(e.get('position') or '-'):<4} {e.get('name') or '-'}" + (f" ({paren})" if paren else "")
                + f"{rtxt}{_mark(e)}")

    for side, nm, tag in (("home", hn, "홈"), ("away", an, "원정")):
        allp = [e for e in (pr.get(side) or []) if e]
        starters = [e for e in allp if e.get("started") is not False]
        bench_in = [e for e in allp if e.get("started") is False]
        L.append("")
        fm = _match_formation_of([e for e in (pr.get(side) or []) if not (e and e.get("started") is False)])
        L.append(f"■ {nm} ({'중립' if payload.get('neutral') else tag})" + (f" — {fm}" if fm else ""))
        mg, asst = staff.get(side, ("", ""))
        _noasst = ((payload.get("staff") or {}).get(side) or {}).get("no_assistant")   # 게임 모드 나만의 팀
        L.append(f"감독: {mg or '-'}" + ("" if _noasst else f" / 수석코치: {asst or '-'}"))
        clubs = nat_clubs.get(side)
        if starters:
            L.append("[선발]")
            L.extend(_pline(e, clubs, then_clubs.get(side)) for e in starters)
        if bench_in:
            L.append("[교체 투입]")
            L.extend(_pline(e, clubs, then_clubs.get(side)) for e in bench_in)
        sd = subs.get(side) or []
        if sd:
            L.append("[교체]")
            for s_ in sd:
                mn = int(s_.get("disp") or s_.get("min") or 0)
                _w = {"injury": " (부상)", "booked": " (경고 관리)"}.get(s_.get("reason"), "")
                L.append(f"  {mn}'{_w}  OUT {s_.get('out_name') or '?'} → IN {s_.get('in_name') or '?'}")
        if not starters and not sd:
            L.append("(선수 기록 없음)")

    from match_sim import match_events as _me
    ev = _me.build_cached(data)                # 구간 통계(경기 통계 창과 같은 자료)
    if timeline or ev["ok"]:
        L.append("")
        L.append("[경기 내역 · 전체 사건]" if detail else "[경기 내역]")
        its = {ph: sorted([t for t in (timeline or []) if _event_phase(t[0]) == ph], key=lambda x: (_min_sortkey(x[0]), x[3]))
               for ph in (PHASE_FIRST, PHASE_SECOND, PHASE_ET1, PHASE_ET2)}
        for title, ph, st in (("전반", PHASE_FIRST, _me.H1), ("후반", PHASE_SECOND, _me.H2), ("연장 전반", PHASE_ET1, None),
                              ("연장 후반", PHASE_ET2, _me.ET)):
            if its[ph] or ph in (PHASE_FIRST, PHASE_SECOND):
                L.append(f"- {title}")
                L.extend(f"  {_fmt_min(m)}'  {t}" for m, t, _c, _k in its[ph])
                if not its[ph]:
                    L.append("  (주요 장면 없음)")
            if ev["ok"] and st in ev["phases"] and (detail or st == _me.H1):
                L.extend(_me.phase_text(data, st, hn, an))
    if pso and pso.get("kicks"):
        L.append(f"- 승부차기 ({hn} {pso.get('home_goals', 0)} - {pso.get('away_goals', 0)} {an})")
        sc = {"home": 0, "away": 0}
        for k in pso["kicks"]:
            ok = k.get("res") == "goal"
            if ok and k.get("side") in sc:
                sc[k["side"]] += 1
            mk = "성공" if ok else ("실축(선방)" if k.get("res") == "saved" else "실축")
            L.append(f"  {k.get('n', '')}번  {k.get('name') or '?'} ({hn if k.get('side') == 'home' else an})"
                     f"  {mk}  [{sc['home']}-{sc['away']}]")

    ts = payload.get("team_stats")
    if ts and ts.get("home") and ts.get("away"):
        L.append("")
        L.extend(_me.phase_text(data, _me.ALL, hn, an))
        if detail:
            L.extend(_me.players_text(data, hn, an))
    return "\n".join(L)


class MatchDetailDialog(QDialog):
    def __init__(self, data, parent=None):
        super().__init__(parent)
        self.setWindowTitle("경기 상세")
        self.setStyleSheet("QDialog{background:#161616;}")
        self._data = data
        self._left_stats_widget = None  # [2026-08] 이름은 _left_*지만 실제로는 가운데 패널 "오른쪽"에 뜨는 통계 전용 위젯
        self._lineup_widget = None      # 맨 오른쪽 끝 — 라인업 평점 전용
        # [2026-09 신설] 이름 클릭 → 세계 기록실 선수 검색용. formation_
        # widget.py의 "선수 하나만 계속 재사용" 패턴과 동일 — 창을 계속
        # 새로 쌓지 않고 이미 떠 있으면 그 창을 그 선수로 갱신한다.
        self._world_browser_win = None

        # ── 전체 레이아웃: [가운데=기존 상세 내용] [통계] [시뮬] [라인업 평점] ──
        #   [2026-08 변경, 신민용 요청: "경기 통계도 우측에 뜨게"] 예전엔
        #   통계만 가운데 칸의 왼쪽에 반대 방향으로 펼쳐졌는데, 이제 통계·
        #   시뮬·라인업 평점 셋 다 가운데 칸 오른쪽에 나란히 독립 패널로
        #   펼쳐진다(각자 고정폭, 서로 안 건드림).
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        left_widget = QWidget()
        left_widget.setFixedWidth(420)
        root = QVBoxLayout(left_widget)
        root.setContentsMargins(16, 16, 16, 12)
        root.setSpacing(10)
        outer.addWidget(left_widget)

        # [2026-08 변경, 신민용 요청: "경기 통계도 우측에 뜨게, 얘만
        # 좌측이라 어색하다"] 예전엔 이 컨테이너가 가운데(420px) "왼쪽"에
        # 붙어서 시뮬/라인업 평점(둘 다 오른쪽)과 반대 방향으로 펼쳐졌다.
        # 변수명(_left_container 등)은 그대로 두되(다른 메서드들이 이미
        # 이 이름을 참조 중이라 이름 자체를 바꾸면 변경 범위만 커짐),
        # outer 레이아웃에 넣는 "위치"만 가운데 패널 다음(오른쪽)으로
        # 옮겨서 시뮬/라인업 평점과 같은 방향에 나란히 펼쳐지게 한다.
        self._left_container = QWidget()
        self._left_container.setStyleSheet("background:#101010;border-left:1px solid #2a2a2a;")
        self._left_layout = QVBoxLayout(self._left_container)
        self._left_layout.setContentsMargins(0, 0, 0, 0)
        self._left_container.setFixedWidth(0)  # 처음엔 접혀 있음
        outer.addWidget(self._left_container)

        # [2026-08 신설] 라인업 평점 전용 패널 — 통계와 같은 패턴으로
        # 맨 끝에 독립된 칸을 하나 더 둔다.
        self._lineup_container = QWidget()
        self._lineup_container.setStyleSheet("background:#101010;border-left:1px solid #2a2a2a;")
        self._lineup_layout = QVBoxLayout(self._lineup_container)
        self._lineup_layout.setContentsMargins(0, 0, 0, 0)
        self._lineup_container.setFixedWidth(0)  # 처음엔 접혀 있음
        outer.addWidget(self._lineup_container)

        # [2026-09 재조정, 신민용 리포트: "전체 창을 굳이 안 키워도 되는데
        # — 라인업 평점 안에서 포메이션 영역만 늘리면 되는거다"] 처음엔
        # 다이얼로그 전체 높이를 키웠었는데, 그러면 원 크기 불일치 같은
        # 진짜 문제는 그대로인 채 창만 커져서 의미가 없었다. 다이얼로그
        # 기본 높이는 원래 값으로 되돌리고, 대신 라인업 평점 패널 안의
        # _MatchFormationPitch 자체의 최소 높이를 넉넉히 키운다 — 그
        # 패널은 이미 QScrollArea라 포메이션이 커진 만큼 아래 기존
        # 좌우 목록이 스크롤로 밀려 내려갈 뿐, 다이얼로그 자체는 커지지
        # 않는다.
        self._base_height = 620
        self.setMinimumSize(420, 560)
        self.resize(420, self._base_height)

        payload = data.get("payload", {}) or {}
        events  = payload.get("events", []) or []
        detail  = payload.get("detail", {}) or {}
        played  = payload.get("played", True)
        benched = payload.get("benched", False)
        pos     = payload.get("position", "")
        # [2026-10 버그수정, 신민용 요청: "레드카드 받아도 그 경기 내역은 볼 수 있어야 해 — 다만 플레이어가
        # 없을 뿐"] 결장 경기도 팀 단위 기록(통계·라인업·우리 팀 득점 장면)이 저장돼 있으면 그대로 보여준다.
        # 예전 저장분(결장 경기는 팀 기록 자체가 없음)은 예전처럼 결장 문구만 보여준다.
        _absent_team_view = (not played) and bool(
            payload.get("team_stats") or payload.get("player_ratings") or events)

        is_home = bool(data.get("is_home"))
        # [2026-11] 중립 경기(payload["neutral"])는 홈/원정 대신 "중립"
        loc = "중립" if payload.get("neutral") else ("홈" if is_home else "원정")
        rs  = {"win": "승", "draw": "무", "loss": "패"}.get(data.get("result", ""), "")
        rs_color = {"승": "#4488ff", "무": "#888888", "패": "#ff4444"}.get(rs, "#ccc")

        # ── 헤더: 리그 / 주차 / 스코어 ──────────────────────────
        # [2026-12-12 게임 모드] payload["header_text"]가 있으면(게임 모드 경기 — 연도·주차가 없다) 그 문구를 쓴다.
        head = QLabel(f"{payload['header_text']}  ({loc})" if payload.get("header_text") else
                      f"⚽ {data.get('league_name','')}  ·  "
                      f"{data.get('year','')}년 {data.get('week','')}주차  ({loc})")
        head.setStyleSheet("color:#44ccff;font-size:13px;font-weight:bold;")
        head.setWordWrap(True)
        root.addWidget(head)

        # [2026-10 신민용 요청: "팀 이름이 길면 잘린다"] 예전엔 "홈 2 - 0 원정"을 한 줄로 이어 써서
        # 긴 팀명(예: SC 코린치앙스(브라질))이면 창 폭(420)을 넘어 잘렸다. 팀을 위아래 두 줄로
        # 나누고 점수는 오른쪽 끝에 맞춘다. 그래도 넘치는 이름은 잘리지 않고 줄바꿈된다.
        from PyQt6.QtWidgets import QGridLayout
        score = QWidget()
        sg = QGridLayout(score)
        sg.setContentsMargins(24, 2, 24, 2)
        sg.setHorizontalSpacing(16); sg.setVerticalSpacing(2)
        for _r, (_nm, _sc) in enumerate(((data.get('home_name', ''), data.get('home_score', 0)),
                                         (data.get('away_name', ''), data.get('away_score', 0)))):
            _nl = QLabel(str(_nm))
            _nl.setWordWrap(True)
            _nl.setStyleSheet("color:#fff;font-size:18px;font-weight:bold;")
            _sl = QLabel(str(_sc))
            _sl.setStyleSheet("color:#fff;font-size:18px;font-weight:bold;")
            _sl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            sg.addWidget(_nl, _r, 0)
            sg.addWidget(_sl, _r, 1)
        sg.setColumnStretch(0, 1)
        root.addWidget(score)
        # [2026-12-18 신민용 요청] 스코어 아래 득점자 요약(좌 홈 · 우 원정) — 저장된 골 기록이 있을 때만
        _sl = _scorer_lines(data, payload) if (played or _absent_team_view) else None
        if _sl and (_sl[0] or _sl[1]):
            root.addWidget(_scorer_block(_sl))

        if played or _absent_team_view:
            btn_row = QWidget()
            bh = QHBoxLayout(btn_row); bh.setContentsMargins(0, 0, 0, 0); bh.setSpacing(6)

            stats_btn = QPushButton("📊 경기 통계")
            stats_btn.setStyleSheet(
                "QPushButton{background:#2a2a2a;color:#ccc;border:1px solid #444;"
                "border-radius:6px;padding:6px;font-size:12px;font-weight:bold;}"
                "QPushButton:hover{background:#3a3a3a;}")
            stats_btn.clicked.connect(lambda: self._show_stats())
            bh.addWidget(stats_btn)

            lineup_btn = QPushButton("⭐ 라인업 평점")
            lineup_btn.setStyleSheet(
                "QPushButton{background:#2a2a2a;color:#ccc;border:1px solid #444;"
                "border-radius:6px;padding:6px;font-size:12px;font-weight:bold;}"
                "QPushButton:hover{background:#3a3a3a;}")
            lineup_btn.clicked.connect(lambda: self._show_lineup_ratings())
            bh.addWidget(lineup_btn)

            if payload.get("possession_log"):      # [2026-12-18] 주요 사건 ↔ 전체 사건
                fbtn = QPushButton("📋 전체 사건")
                fbtn.setStyleSheet(lineup_btn.styleSheet())
                fbtn.clicked.connect(lambda: self._toggle_full_timeline(fbtn))
                bh.addWidget(fbtn)

            root.addWidget(btn_row)

        # [2026-10 신민용 요청] 승부차기로 끝난 경기는 "(무)" 대신 "승부차기 (5-3) 패배".
        # 저장된 payload["pso"] = {"won": bool, "score": "5-3"} (game_engine._save_match_detail).
        _pso = payload.get("pso") or None
        if isinstance(_pso, dict):
            from game_engine import pso_result_text
            _won = bool(_pso.get("won"))
            res = QLabel(pso_result_text(_pso.get("score"), _won))
            rs_color = "#4488ff" if _won else "#ff4444"
        else:
            res = QLabel(f"({rs})")
        if payload.get("result_text") is not None:   # [2026-12-12 게임 모드] 홈 기준 승패 대신 결과 문구
            res = QLabel(payload["result_text"])
            rs_color = "#cccccc"
        res.setStyleSheet(f"color:{rs_color};font-size:14px;font-weight:bold;")
        res.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(res)
        if payload.get("lineup_notes"):                # [2026-12-18 게임 모드] 부진으로 선발 제외
            nl = QLabel("\n".join(str(x) for x in payload["lineup_notes"]))
            nl.setStyleSheet("color:#999999;font-size:11px;")
            nl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            nl.setWordWrap(True)
            root.addWidget(nl)

        line = QFrame(); line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet("color:#2a2a2a;")
        root.addWidget(line)

        # ── 출전하지 않은 경기 ────────────────────────────────
        if not played:
            # [2026-10 버그수정] 출전정지 결장이 "부상 결장"으로 뜨던 문제 — 저장된 사유로 구분한다.
            # 사유가 없는 예전 저장분은 부상인지 정지인지 알 수 없어 "결장"으로만 쓴다.
            _reason = payload.get("absence_reason")
            if _reason == "suspension":
                # [2026-10] 정지 원인(경고 누적 / 퇴장)까지 — 원인 기록이 없는 예전 저장분은 예전 문구.
                _sc = payload.get("suspension_cause")
                _txt = ("🟨 출전정지로 결장 (경고 누적)" if _sc == "yellow_accum" else
                        "🟥 출전정지로 결장 (퇴장 징계)" if _sc in ("red_card", "second_yellow") else
                        "🟥 출전정지로 결장")
            elif _reason == "injury":
                _txt = "🚑 부상 결장"
            elif benched or _reason == "bench":
                _txt = "🪑 벤치 대기"
            elif _reason == "spectator":       # [G2] 사용자 감독 팀·구단주 구단 경기 관전 기록
                _txt = "🎮 게임 모드 경기" if payload.get("header_text") else "👀 관전 경기"
            else:
                _txt = "결장"
            msg = QLabel(_txt)
            msg.setStyleSheet("color:#888;font-size:14px;")
            msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
            root.addWidget(msg)
            if not _absent_team_view:
                root.addStretch()
                self._add_close(root)
                return

        # ── 내 기록 요약 ──────────────────────────────────────
        if not played:
            pass        # 결장 — 내 기록 요약 없음(아래 타임라인은 팀 장면만)
        elif pos == "GK":
            summary = QLabel(f"평점 {data.get('rating',0)}   선방 {data.get('saves',0)}")
        else:
            summary = QLabel(f"평점 {data.get('rating',0)}   "
                             f"골 {data.get('goals',0)}   어시 {data.get('assists',0)}")
        if played:
            summary.setStyleSheet("color:#ffcc00;font-size:14px;font-weight:bold;")
            summary.setAlignment(Qt.AlignmentFlag.AlignCenter)
            root.addWidget(summary)
            # [2026-12 신민용 요청] 경기 중 부상은 타임라인에 따로 줄을 만들지 않고 내 기록 요약 아래에 표시
            _inj = payload.get("my_injury")
            if isinstance(_inj, dict) and _inj.get("name"):
                _it = f"🚑 경기 중 부상 — {_inj.get('name')}"
                _sub = ", ".join(x for x in (str(_inj.get("tier") or ""),
                                             f"{_inj.get('days')}일 휴식" if _inj.get("days") else "") if x)
                inj_lbl = QLabel(_it + (f" ({_sub})" if _sub else ""))
                inj_lbl.setStyleSheet("color:#ff6666;font-size:12px;font-weight:bold;")
                inj_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                inj_lbl.setWordWrap(True)
                root.addWidget(inj_lbl)

        # ── 타임라인 (스크롤) ─────────────────────────────────
        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea{border:1px solid #2a2a2a;border-radius:6px;"
                             "background:#1a1a1a;}"
                             "QScrollBar:vertical{background:#1a1a1a;width:6px;}"
                             "QScrollBar::handle:vertical{background:#3a3a3a;border-radius:3px;}")
        inner = QWidget(); box = QVBoxLayout(inner)
        box.setContentsMargins(10, 8, 10, 8); box.setSpacing(3)
        # [2026-12-18 신민용 확정 1단계] 주요 사건(기본)과 전체 사건(버튼을 누를 때 처음 만든다)을 같은 자리에서 바꿔 보여준다.
        self._main_tl = QWidget(); iv = QVBoxLayout(self._main_tl)
        iv.setContentsMargins(0, 0, 0, 0); iv.setSpacing(3)
        self._tl_box, self._full_tl, self._full_on = box, None, False
        box.addWidget(self._main_tl)

        # 구간별로 나눠 각각 시간순 정렬 — 전반 / 후반 / 연장 전반 / 연장 후반.
        # (연장 판정은 _event_phase 주석 참고. 연장이 없는 경기는 ET 목록이
        #  비므로 아래에서 그 구간 자체를 안 그린다 → 예전 화면과 동일.)
        # [2026-12] 양 팀 골·도움·카드 전부(엔진 기록) + 다득점 배너 줄 정리 — _unified_timeline_events 주석.
        # 항목 모양: (분 코드, 문구, 색 또는 None, 같은 분 안 정렬 키)
        _tl = _unified_timeline_events(data, payload, events)
        if _tl is None:
            _tl = []
            for _ev in _fold_banners(events):
                if isinstance(_ev, (list, tuple)) and len(_ev) >= 2:
                    _tl.append((_ev[0], str(_ev[1]), None, float(_min_sortkey(_ev[0]))))
        self._copy_tl = _tl    # [2026-12-12] "경기 기록 복사"가 같은 타임라인을 쓴다

        def _phase_items(phase):
            _its = sorted([(m, t, c, _k) for m, t, c, _k in _tl if _event_phase(m) == phase],
                          key=lambda x: (_min_sortkey(x[0]), x[3]))
            return [(m, t, c) for m, t, c, _k in _its]

        fh = _phase_items(PHASE_FIRST)
        sh = _phase_items(PHASE_SECOND)
        et1 = _phase_items(PHASE_ET1)
        et2 = _phase_items(PHASE_ET2)

        def add_half(title, items, skip_if_empty=False):
            # skip_if_empty: 연장 구간 전용 — 연장에 안 간 경기(대부분)에서
            # "연장 전반 / 특별한 장면 없음"이 늘 붙어 있으면 오히려 헷갈린다.
            if skip_if_empty and not items:
                return
            hdr = QLabel(title)
            hdr.setStyleSheet("color:#66aaff;font-size:11px;font-weight:bold;"
                              "padding-top:4px;")
            iv.addWidget(hdr)
            if not items:
                e = QLabel("   특별한 장면 없음")
                e.setStyleSheet("color:#555;font-size:11px;")
                iv.addWidget(e)
            for m, t, _c in items:
                if _c:
                    color = _c
                elif any(x in t for x in ("⚽","🅰","🎩","🔥","🧤","🧱","🏆","🎯")):
                    color = "#ffcc00"
                elif any(x in t for x in ("🛡","🔑","🌪","↗","💪")):
                    color = "#44ccff"   # 수비/창조 활약 — 하늘색
                elif any(x in t for x in ("😞","🟥","🥅","⚠","😤")):
                    color = "#ff6666"
                else:
                    color = "#cccccc"
                row = QLabel(f"  {_fmt_min(m)}'  {t}")
                row.setStyleSheet(f"color:{color};font-size:12px;")
                row.setWordWrap(True)
                iv.addWidget(row)

        add_half("⏱ 전반", fh)
        add_half("⏱ 후반", sh)
        # 연장 구간 — went_extra_time이 켜진 경기면 이벤트가 없어도 구간
        # 자체는 보여준다("연장까지 갔다"는 사실이 화면에 남아야 하므로).
        _went_et = bool(payload.get("went_extra_time"))
        add_half("⏱ 연장 전반", et1, skip_if_empty=not _went_et)
        add_half("⏱ 연장 후반", et2, skip_if_empty=not _went_et)
        # [2026-12-01 신설, 신민용 요청] 승부차기 — 연장 후반 아래에 차는 순서대로(양 팀 번갈아)
        # "번호  이름 (팀)  O 성공 / X 실축(선방)  [홈-원정 누적]". 킥 기록은 shootout.detail(payload["pso"]["kicks"]).
        _pso_tl = payload.get("pso") if isinstance(payload.get("pso"), dict) else None
        if _pso_tl and _pso_tl.get("kicks"):
            # [2026-12 신민용 요청] "이름 (🇰🇷대전 하나 시티즌(대한민국))" → "이름 (대전 하나 시티즌)" — 국기·국가 괄호 제거
            _hn = _plain_team_name(data.get("home_name", ""))
            _an = _plain_team_name(data.get("away_name", ""))
            hdr = QLabel(f"⏱ 승부차기  ({_hn} {_pso_tl.get('home_goals', 0)} - {_pso_tl.get('away_goals', 0)} {_an})")
            hdr.setStyleSheet("color:#66aaff;font-size:11px;font-weight:bold;padding-top:4px;")
            hdr.setWordWrap(True)
            box.addWidget(hdr)
            _sc = {"home": 0, "away": 0}
            for _k in _pso_tl["kicks"]:
                _side = _k.get("side")
                _ok = _k.get("res") == "goal"
                if _ok and _side in _sc:
                    _sc[_side] += 1
                _team = _hn if _side == "home" else _an
                _mark = "O 성공" if _ok else ("X 실축(선방)" if _k.get("res") == "saved" else "X 실축")
                row = QLabel(f"  {_k.get('n', '')}번  {_k.get('name') or '?'} ({_team})  {_mark}"
                             f"   [{_sc['home']}-{_sc['away']}]")
                row.setStyleSheet(f"color:{'#7fdc7f' if _ok else '#ff6666'};font-size:12px;")
                row.setWordWrap(True)
                box.addWidget(row)
        box.addStretch()
        scroll.setWidget(inner)
        root.addWidget(scroll, 1)

        if not played:
            # 결장 — 내 세부 지표·총평은 없다(팀 통계·라인업은 위 버튼으로 본다).
            self._add_close(root)
            return

        # ── 세부 지표 ─────────────────────────────────────────
        stat_box = QWidget()
        sv = QVBoxLayout(stat_box); sv.setContentsMargins(0, 0, 0, 0); sv.setSpacing(2)
        st_hdr = QLabel("📊 세부 지표")
        st_hdr.setStyleSheet("color:#888;font-size:11px;font-weight:bold;")
        sv.addWidget(st_hdr)
        pa = detail.get("pass_acc", 0.0)
        pa_str = f"{pa*100:.0f}%" if pa else "-"
        shots     = detail.get("shots", 0)
        shots_on  = detail.get("shots_on", 0)
        key_passes= detail.get("key_passes", 0)
        dribbles  = detail.get("dribbles", 0)
        blocks    = detail.get("blocks", 0)
        saves_det = data.get("saves", 0)

        from constants import position_group
        pos_grp = position_group(pos)

        if pos == "GK":
            # GK: 선방수 + 선방률 + 패스%
            tot_shots = saves_det + (data.get("away_score",0) if data.get("is_home") else data.get("home_score",0))
            sr_str = f"{saves_det}/{tot_shots} ({saves_det*100//tot_shots if tot_shots else 0}%)" if tot_shots else f"{saves_det}"
            sv.addWidget(_row("선방 (유효슈팅)", sr_str, "#44ccff"))
            sv.addWidget(_row("패스 성공률", pa_str))

        elif pos in ("CB",):
            # CB: 차단 우선, 헤딩 클리어 개념, 패스%
            sv.addWidget(_row("차단 (태클·인터셉트)", str(blocks), "#44ff88" if blocks >= 3 else "#fff"))
            sv.addWidget(_row("패스 성공률", pa_str))
            sv.addWidget(_row("슈팅", str(shots)))

        elif pos in ("CDM",):
            # CDM: 차단 + 키패스(전방연결) + 패스%
            sv.addWidget(_row("차단 (태클·인터셉트)", str(blocks), "#44ff88" if blocks >= 3 else "#fff"))
            sv.addWidget(_row("기회 창출 (키패스)", str(key_passes)))
            sv.addWidget(_row("패스 성공률", pa_str))

        elif pos in ("LB", "RB"):
            # LB/RB: 어시 창출(키패스) + 차단 + 패스%
            sv.addWidget(_row("기회 창출 (키패스)", str(key_passes), "#44ccff" if key_passes >= 2 else "#fff"))
            sv.addWidget(_row("차단 (태클·인터셉트)", str(blocks)))
            sv.addWidget(_row("드리블 성공", str(dribbles)))
            sv.addWidget(_row("패스 성공률", pa_str))

        elif pos in ("CM",):
            # CM: 키패스 + 차단 + 드리블 + 패스%
            sv.addWidget(_row("기회 창출 (키패스)", str(key_passes)))
            sv.addWidget(_row("차단 (태클·인터셉트)", str(blocks)))
            sv.addWidget(_row("드리블 성공", str(dribbles)))
            sv.addWidget(_row("패스 성공률", pa_str))

        elif pos == "CAM":
            # CAM: 키패스 우선, 드리블, 슈팅, 패스%
            sv.addWidget(_row("기회 창출 (키패스)", str(key_passes), "#44ccff" if key_passes >= 3 else "#fff"))
            sv.addWidget(_row("드리블 성공", str(dribbles)))
            sv.addWidget(_row("슈팅 (유효)", f"{shots} ({shots_on})"))
            sv.addWidget(_row("패스 성공률", pa_str))

        elif pos in ("LW", "RW"):
            # LW/RW: 드리블 + 키패스 + 슈팅 + 패스%
            sv.addWidget(_row("드리블 성공", str(dribbles), "#44ccff" if dribbles >= 4 else "#fff"))
            sv.addWidget(_row("기회 창출 (키패스)", str(key_passes)))
            sv.addWidget(_row("슈팅 (유효)", f"{shots} ({shots_on})"))
            sv.addWidget(_row("패스 성공률", pa_str))

        else:  # ST/CF 및 기타
            # ST/CF: 슈팅 우선, 키패스, 드리블
            sv.addWidget(_row("슈팅 (유효)", f"{shots} ({shots_on})", "#ffcc44" if shots >= 4 else "#fff"))
            sv.addWidget(_row("기회 창출 (키패스)", str(key_passes)))
            sv.addWidget(_row("드리블 성공", str(dribbles)))
            sv.addWidget(_row("패스 성공률", pa_str))
        root.addWidget(stat_box)

        # ── 총평 ──────────────────────────────────────────────
        verdict = payload.get("verdict", "")
        if verdict:
            v = QLabel(verdict)
            v.setStyleSheet("color:#fff;font-size:13px;font-weight:bold;"
                            "background:#222;border-radius:6px;padding:8px;")
            v.setAlignment(Qt.AlignmentFlag.AlignCenter)
            v.setWordWrap(True)
            root.addWidget(v)

        self._add_close(root)

    def _full_events(self):
        """전체 사건 [(분 코드, 문구, 강조, 순번)] — 선수별 기록이 없는 경기는 빈 목록. 화면·복사 공용."""
        from match_sim import match_events as _me
        tn = {"home": _plain_team_name(self._data.get("home_name", "")),
              "away": _plain_team_name(self._data.get("away_name", ""))}
        op = {"home": tn["away"], "away": tn["home"]}
        return [(m, f"{t.replace(_me.OPP_TEAM, op[sd])}  · {tn[sd]}", st, i)
                for i, (m, _ph, sd, t, st) in enumerate(_me.build_cached(self._data)["events"])]

    def _toggle_full_timeline(self, btn):
        """[2026-12-18] 주요 사건 ↔ 전체 사건(슈팅·선방·파울·카드·오프사이드·코너·교체)."""
        if self._full_tl is None:
            evs = self._full_events()
            self._full_tl = QWidget()
            v = QVBoxLayout(self._full_tl); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(3)
            if not evs:
                e = QLabel("이 경기는 선수별 사건 기록이 저장돼 있지 않습니다.")
                e.setStyleSheet("color:#777;font-size:11px;"); e.setWordWrap(True)
                v.addWidget(e)
            for title, ph in (("⏱ 전반", PHASE_FIRST), ("⏱ 후반", PHASE_SECOND), ("⏱ 연장 전반", PHASE_ET1),
                              ("⏱ 연장 후반", PHASE_ET2)):
                its = [x for x in evs if _event_phase(x[0]) == ph]
                if not its:
                    continue
                hdr = QLabel(title)
                hdr.setStyleSheet("color:#66aaff;font-size:11px;font-weight:bold;padding-top:4px;")
                v.addWidget(hdr)
                for m, t, st, _i in its:
                    row = QLabel(f"  {_fmt_min(m)}'  {t}")
                    row.setTextFormat(Qt.TextFormat.PlainText)
                    row.setStyleSheet("font-size:12px;color:%s;" % {
                        "goal": "#ffcc00", "red": "#ff6666", "yellow": "#d8c860", "sub": "#7fb8d8"}.get(st, "#bbbbbb"))
                    row.setWordWrap(True)
                    v.addWidget(row)
            self._tl_box.insertWidget(1, self._full_tl)
            self._full_tl.hide()
        self._full_on = not self._full_on
        self._main_tl.setVisible(not self._full_on)
        self._full_tl.setVisible(self._full_on)
        btn.setText("📋 주요 사건" if self._full_on else "📋 전체 사건")

    def _clear_left_stats(self):
        """통계 패널 비우기 (가운데 패널 오른쪽에 뜬다 — 변수명은 옛 구조의
        흔적이라 '왼쪽'이지만 실제 표시 위치와는 무관)."""
        if self._left_stats_widget is not None:
            self._left_layout.removeWidget(self._left_stats_widget)
            # [2026-08] 위 _clear_right_panel과 같은 이유.
            self._left_stats_widget.hide()
            self._left_stats_widget.deleteLater()
            self._left_stats_widget = None
        self._left_container.setFixedWidth(0)

    def _open_left_panel(self, widget, width=_STATS_PANEL_WIDTH):
        """[통계 전용] 가운데 패널 오른쪽에 뜨는 통계 패널."""
        self._clear_left_stats()
        self._left_stats_widget = widget
        self._left_layout.addWidget(widget)
        self._left_container.setFixedWidth(width)
        self._resize_for_content()

    def _clear_lineup_panel(self):
        """[2026-08 신설] 라인업 평점 패널 비우기 — _clear_left_stats와
        동일한 이유(유령 흰 창 방지)로 부모를 떼지 않고 숨긴 뒤 삭제 예약."""
        if self._lineup_widget is not None:
            self._lineup_layout.removeWidget(self._lineup_widget)
            self._lineup_widget.hide()
            self._lineup_widget.deleteLater()
            self._lineup_widget = None
        self._lineup_container.setFixedWidth(0)

    def _open_lineup_panel(self, widget, width=_LINEUP_PANEL_WIDTH):
        self._clear_lineup_panel()
        self._lineup_widget = widget
        self._lineup_layout.addWidget(widget)
        self._lineup_container.setFixedWidth(width)
        self._resize_for_content()

    def _show_lineup_ratings(self):
        """[2026-08 버그수정, 신민용 리포트: "버튼 한 번 더 누르면 그
        창 닫히게 해줘"] 이미 열려 있으면 닫고(토글), 닫혀 있으면 연다."""
        if self._lineup_widget is not None:
            self._clear_lineup_panel()
            self._resize_for_content()
            return
        self._open_lineup_panel(
            LineupRatingsPanel(self._data, self, on_player_click=self._open_player_search),
            width=_LINEUP_PANEL_WIDTH)

    def _open_player_search(self, player_id):
        """[2026-09 신설, 신민용 요청: "경기 상세 이름 클릭하면 세계
        기록실에서 그 선수를 검색한 기능을 넣고 싶어"] ui/formation_
        widget.py._open_world_browser_for와 같은 패턴 — 이미 창이 떠
        있으면 그 창을 이 선수로 갱신하고, 없으면 새로 연다. 항상
        비모달로 띄워서(WA_DeleteOnClose + show()) 경기 상세·다른 창과
        동시에 조작할 수 있다."""
        # id<-1 = 국제대회 스쿼드가 부족할 때 채워 넣는 가상 폴백 선수 —
        # ai_players에 실제 행이 없어 세계 기록실에서 조회할 수 없다.
        if player_id is None or player_id < -1:
            return
        win = self._world_browser_win
        if win is not None:
            try:
                win.isVisible()
            except RuntimeError:
                win = None
                self._world_browser_win = None
        if win is not None:
            win.open_to_player(player_id)
            win.raise_()
            win.activateWindow()
            return
        from ui.world_browser_window import WorldBrowserWindow, STYLE as _WB_STYLE
        win = WorldBrowserWindow(self, open_player_id=player_id)
        # [2026-11-29 버그수정, 신민용 리포트: "로그 → 경기 상세 → 라인업 평점에서 선수를 누르면 세계 기록실이
        # 원래보다 크게 뜬다"] Qt 스타일시트는 부모를 따라 자식 창에도 내려간다. 평소(메인 메뉴·포메이션)에 여는
        # 기록실은 가운데 패널(CenterPanel) 아래에서 만들어져 그 패널의 기본 규칙(CENTER_STYLE의
        # "QWidget { 배경 #1e1e1e; 글자색 #ccc; font-size:12px }")을 물려받는데, 경기 상세는 로그 패널에서 열려
        # 그 규칙이 없다 — 그래서 글자 크기를 따로 안 정한 칸이 전부 시스템 기본 글꼴 크기로 그려져 화면이 커
        # 보였다. 같은 기본 규칙을 이 창에 직접 깔아 평소와 똑같이 보이게 한다(기록실 자체 STYLE 규칙이 더
        # 구체적이라 그대로 우선한다).
        win.setStyleSheet("QWidget { background-color: #1e1e1e; color: #cccccc; font-size: 12px; }\n"
                          + _WB_STYLE)
        win.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        win.finished.connect(self._on_world_browser_closed)
        self._world_browser_win = win
        win.show()
        win.raise_()
        win.activateWindow()

    def _on_world_browser_closed(self, *_a):
        self._world_browser_win = None

    def _resize_for_content(self):
        """현재 왼쪽(통계 유무)·라인업 평점 유무에 맞춰 다이얼로그 너비를
        다시 계산한다. 각자 고정폭 패널로 독립돼 있어서(기존 420px 칸은
        안 건드림) 높이는 항상 기본값 그대로다."""
        left_w = _STATS_PANEL_WIDTH if self._left_stats_widget is not None else 0
        lineup_w = _LINEUP_PANEL_WIDTH if self._lineup_widget is not None else 0
        new_w = left_w + 420 + lineup_w
        new_h = self._base_height
        if self._lineup_widget is not None:
            # [2026-12-11 신민용 요청: "원 2배"] 라인업 평점을 열면 높이를 화면에 맞춰 늘린다(최대 1100) — 세로 배치에서
            # 원을 키우려면 높이가 필요하다. 닫으면 기본 높이로 돌아간다. 창이 화면 밖으로 나가면 위로 당긴다.
            try:
                _ag = self.screen().availableGeometry()
                new_h = max(self._base_height, min(860, _ag.height() - 40))   # [2026-12-11] 1100 → 860(원 0.75배에 맞춤)
            except Exception:
                _ag = None
        self.setMinimumSize(420, self._base_height)
        self.resize(new_w, new_h)
        if self._lineup_widget is not None and _ag is not None:
            _g = self.frameGeometry()
            _x = min(max(_g.x(), _ag.x()), max(_ag.x(), _ag.right() - _g.width()))
            _y = min(max(_g.y(), _ag.y()), max(_ag.y(), _ag.bottom() - _g.height()))
            if (_x, _y) != (_g.x(), _g.y()):
                self.move(_x, _y)

    def _copy_match_record(self, btn, detail=False):
        from PyQt6.QtGui import QGuiApplication
        from PyQt6.QtCore import QTimer
        label = btn.property("label")
        try:
            tl = (self._full_events() if detail else None) or getattr(self, "_copy_tl", None)
            txt = build_match_copy_text(self._data, tl, detail=detail)
        except Exception as _e:
            print(f"[MATCH-DETAIL] 경기 기록 복사 실패: {_e}", flush=True)
            btn.setText("⚠ 복사 실패")
            QTimer.singleShot(1500, lambda: _safe_set_text(btn, label))
            return
        QGuiApplication.clipboard().setText(txt)
        btn.setText("✅ 복사됨")
        QTimer.singleShot(1200, lambda: _safe_set_text(btn, label))

    def _show_stats(self):
        """[2026-08 버그수정, 신민용 리포트: "버튼 한 번 더 누르면 그
        창 닫히게 해줘"] 이미 열려 있으면 닫고(토글), 닫혀 있으면 연다.
        오른쪽 패널은 시뮬 전용이라 여기서 건드리지 않는다."""
        if self._left_stats_widget is not None:
            self._clear_left_stats()
            self._resize_for_content()
            return
        self._open_left_panel(MatchStatsPanel(self._data, self))

    def closeEvent(self, event):
        self._clear_left_stats()
        self._clear_lineup_panel()
        super().closeEvent(event)

    def _add_close(self, root):
        # [2026-12-12 신설, 신민용 요청: "경기 상세 닫기 버튼 위에 '경기 기록 복사' — 팀명, 감독·수석코치, 포메이션,
        # 주전, 교체, 경기 통계까지 텍스트로. 이름은 L. 마리니 같은 축약이 아니라 원래 이름(로렌초 마리니)"]
        # [2026-12-18 신민용 확정] 오른쪽에 "경기 상세 복사" — 전체 사건·구간별 통계·선수별 기록까지 전부.
        crow = QHBoxLayout(); crow.setSpacing(6)
        for label, tip, det in (("📋 경기 기록 복사", "주요 장면 + 전반 종료 통계 + 경기 통계", False),
                                ("📋 경기 상세 복사", "전체 사건 + 전반·후반·연장별 통계 + 선수별 기록", True)):
            cbtn = QPushButton(label)
            cbtn.setProperty("label", label)
            cbtn.setToolTip(tip)
            cbtn.setStyleSheet("QPushButton{background:#22303a;color:#cde;border:1px solid #33506a;"
                               "border-radius:6px;padding:8px;font-size:12px;font-weight:bold;}"
                               "QPushButton:hover{background:#2b3d4a;}")
            cbtn.clicked.connect(lambda _c=False, b=cbtn, d=det: self._copy_match_record(b, d))
            crow.addWidget(cbtn)
        root.addLayout(crow)
        btn = QPushButton("닫기")
        btn.setStyleSheet("QPushButton{background:#2a2a2a;color:#ccc;border:none;"
                          "border-radius:6px;padding:8px;font-size:12px;}"
                          "QPushButton:hover{background:#3a3a3a;}")
        btn.clicked.connect(self.accept)
        root.addWidget(btn)