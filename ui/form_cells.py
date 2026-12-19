# -*- coding: utf-8 -*-
"""[2026-12-18 신설, 신민용 요청: "순위표 우측 끝에 최근 5경기"] 순위표 "최근 5경기" 칸 — 메인 순위표(standings_window)와
게임 모드 순위표(game_mode_window)가 같이 쓴다. 표시 전용(읽기만 한다).

[2026-12-19 수정, 신민용 리포트: "최근 5경기가 4경기만 보인다"] 예전엔 "승 무 패" 글자를 QLabel에 넣었는데, 표의 칸 폭이
머리글 글자 폭(ResizeToContents는 셀 위젯 크기를 안 본다)에 맞춰져 다섯 번째 글자가 잘렸다. 이제 아이콘 5칸을 직접 그리는
고정 폭 위젯으로 바꾸고, 표 쪽은 setup_form_column으로 그 칸을 FORM_COL_W 고정 폭으로 둔다.
아이콘(신민용 확정): 승 = 녹색 원 안 체크 · 무 = 가로 막대(–) · 패 = 빨간 원 안 X · 아직 안 치른 칸 = 회색 원.
왼쪽이 오래된 경기, 오른쪽이 가장 최근 경기(가장 최근 칸은 바깥 고리로 표시). 5경기가 안 되면 모자란 만큼 왼쪽이 회색 원."""
from PyQt6.QtCore import Qt, QPointF, QRectF
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QHeaderView, QSizePolicy, QWidget

FORM_HEAD = "최근 5경기"
FORM_TIP = "최근 5경기 결과 — 왼쪽이 오래된 경기, 오른쪽이 가장 최근 경기(바깥 고리) · 회색 원 = 아직 경기 없음"
FORM_N = 5
_D = 14            # 아이콘 지름(px)
_GAP = 6           # 아이콘 사이 간격
_RING = 3          # 가장 최근 칸 바깥 고리 여백
FORM_COL_W = FORM_N * _D + (FORM_N - 1) * _GAP + 2 * (_RING + 6)   # 칸 고정 폭(좌우 여백 포함)
_GREEN = QColor("#1e8e3e")
_RED = QColor("#d93025")
_GRAY = QColor("#5f6368")
_DASH = QColor("#9aa0a6")
_WHITE = QColor("#ffffff")


class FormCell(QWidget):
    """최근 5경기 아이콘 칸. results: ["승"/"무"/"패", ...](오래된 것부터)."""

    def __init__(self, results=None, parent=None):
        super().__init__(parent)
        res = list(results or [])[-FORM_N:]
        self._slots = [None] * (FORM_N - len(res)) + res
        self.setMinimumWidth(FORM_COL_W)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        self.setToolTip(FORM_TIP)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def sizeHint(self):
        from PyQt6.QtCore import QSize
        return QSize(FORM_COL_W, _D + 2 * _RING + 6)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        total = FORM_N * _D + (FORM_N - 1) * _GAP
        x0 = (self.width() - total) / 2.0
        cy = self.height() / 2.0
        last = FORM_N - 1
        for i, r in enumerate(self._slots):
            cx = x0 + i * (_D + _GAP) + _D / 2.0
            rect = QRectF(cx - _D / 2.0, cy - _D / 2.0, _D, _D)
            if r == "승":
                self._disc(p, rect, _GREEN)
                pen = QPen(_WHITE, 2.0)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                p.setPen(pen)
                p.drawPolyline(QPointF(cx - 3.6, cy + 0.2), QPointF(cx - 1.0, cy + 2.8), QPointF(cx + 3.8, cy - 2.6))
            elif r == "패":
                self._disc(p, rect, _RED)
                pen = QPen(_WHITE, 2.0)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                p.drawLine(QPointF(cx - 3.0, cy - 3.0), QPointF(cx + 3.0, cy + 3.0))
                p.drawLine(QPointF(cx - 3.0, cy + 3.0), QPointF(cx + 3.0, cy - 3.0))
            elif r == "무":
                pen = QPen(_DASH, 2.4)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                p.drawLine(QPointF(cx - 4.5, cy), QPointF(cx + 4.5, cy))
            else:
                self._disc(p, rect, _GRAY)
            if i == last and r is not None:
                ring = {"승": _GREEN, "패": _RED}.get(r, _DASH)
                p.setPen(QPen(ring, 1.6))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(rect.adjusted(-_RING, -_RING, _RING, _RING))
        p.end()

    @staticmethod
    def _disc(p, rect, color):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawEllipse(rect)


def form_label(results):
    """results: ["승"/"무"/"패", ...](오래된 것부터, 최대 5개) → 칸에 넣을 위젯(이름은 예전 호출부 그대로)."""
    return FormCell(results)


def setup_form_column(table, col):
    """표의 최근 5경기 칸을 아이콘 5개가 다 보이는 고정 폭으로(ResizeToContents는 셀 위젯 폭을 안 봐서 잘린다)."""
    hh = table.horizontalHeader()
    hh.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
    table.setColumnWidth(col, max(FORM_COL_W, hh.fontMetrics().horizontalAdvance(FORM_HEAD) + 16))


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