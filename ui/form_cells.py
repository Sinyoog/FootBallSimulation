# -*- coding: utf-8 -*-
"""[2026-12-18 신설, 신민용 요청: "순위표 우측 끝에 최근 5경기"] 순위표 "최근 5경기" 칸 — 메인 순위표(standings_window)와
게임 모드 순위표(game_mode_window)가 같이 쓴다. 표시 전용(읽기만 한다).

왼쪽이 오래된 경기, 오른쪽이 가장 최근 경기. 승 파랑 · 무 회색 · 패 빨강(게임 모드 경기 결과 색과 같은 계열)."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel

FORM_HEAD = "최근 5경기"
FORM_TIP = "최근 5경기 결과 — 왼쪽이 오래된 경기, 오른쪽이 가장 최근 경기"
_COLORS = {"승": "#4da6ff", "무": "#9a9a9a", "패": "#ff6666"}


def form_label(results):
    """results: ["승"/"무"/"패", ...](오래된 것부터, 최대 5개) → 칸에 넣을 QLabel. 경기가 없으면 빈 칸."""
    html = "&nbsp;".join(f'<span style="color:{_COLORS.get(r, "#cccccc")};font-weight:bold;">{r}</span>'
                         for r in (results or [])[-5:])
    lb = QLabel(html)
    lb.setTextFormat(Qt.TextFormat.RichText)
    lb.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lb.setStyleSheet("background:transparent;padding:0 4px;")
    lb.setToolTip(FORM_TIP)
    return lb


def results_from_scores(team_id, games):
    """games: [(홈 id, 원정 id, 홈 점수, 원정 점수), ...](오래된 것부터, 치른 경기만) → 그 팀 결과 목록(최근 5개)."""
    out = []
    for h, a, hs, as_ in games:
        if team_id == h:
            f, g = hs, as_
        elif team_id == a:
            f, g = as_, hs
        else:
            continue
        out.append("승" if f > g else ("무" if f == g else "패"))
    return out[-5:]