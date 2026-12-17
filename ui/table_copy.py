# -*- coding: utf-8 -*-
"""[2026-12-13 신설, 신민용 요청: "여러 칸을 한 번에 선택해도 복사하면 '2010 대한민국'처럼 한 칸 글자만 나온다 —
세계 축구 기록실 역대 우승팀 표처럼 선택한 영역 전체가 (그리드로) 복사되게"]

왜 표마다 달랐나:
  · 세계 축구 기록실·일정 창 등의 표는 표마다 Ctrl+C 단축키를 따로 달아 두었다(world_browser_window.
    _enable_plain_copy 등) — 선택한 칸 전부를 줄은 줄바꿈, 칸은 탭으로 묶어 복사한다.
  · 그 단축키가 없는 표(게임 모드 표 등)는 Qt 기본 동작을 탄다 — Qt의 표(QAbstractItemView)는 Ctrl+C를 받으면
    "지금 칸(current index)" 하나의 글자만 복사한다. 그래서 여러 줄을 골라도 한 칸만 나왔다.

여기서는 앱 전체(QApplication 이벤트 필터)에 한 번 걸어, 자기 단축키가 없는 표의 Ctrl+C도 선택 영역 전체를 복사하게
한다. 자기 단축키가 있는 표는 단축키가 먼저 처리하므로(키 입력이 표까지 오지 않음) 예전 그대로다.

복사 규칙(_enable_plain_copy와 같은 모양):
  · 선택된 칸들을 감싸는 사각형 — 줄은 화면 순서대로 줄바꿈, 칸은 화면 순서대로 탭. 사각형 안에서 선택 안 된 칸은 빈
    칸으로 둔다(엑셀 등에 붙여 넣어도 열이 어긋나지 않게). 숨긴 줄·칸은 뺀다.
  · 칸 글자 = 복사용 깨끗한 글자(UserRole+50 — 국기 등을 뺀 글자)가 있으면 그것, 없으면 보이는 글자. 칸에 위젯(라벨)이
    올라가 있고 글자가 없으면 그 위젯 글자(HTML 태그 제거). 칸 안 줄바꿈은 공백으로 — 그리드 모양 유지.
"""
import re

from PyQt6.QtCore import QEvent, QObject, Qt
from PyQt6.QtGui import QGuiApplication, QKeySequence
from PyQt6.QtWidgets import QAbstractButton, QLabel, QTableView

CLEAN_TEXT_ROLE = Qt.ItemDataRole.UserRole + 50   # world_browser_window._CLEAN_TEXT_ROLE와 같은 값
_TAG_RE = re.compile(r"<[^>]+>")


def _widget_text(w):
    if isinstance(w, (QLabel, QAbstractButton)):
        t = w.text() or ""
    else:
        lab = w.findChild(QLabel) if w is not None else None
        t = lab.text() if lab is not None else ""
    t = _TAG_RE.sub("", t.replace("<br>", " ").replace("<br/>", " "))
    return t.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").strip()


def _cell_text(view, idx):
    v = idx.data(CLEAN_TEXT_ROLE)
    t = v if isinstance(v, str) and v else idx.data(Qt.ItemDataRole.DisplayRole)
    t = "" if t is None else str(t)
    if not t:
        w = view.indexWidget(idx)
        if w is not None:
            t = _widget_text(w)
    return " ".join(t.split("\n")).strip() if "\n" in t else t


def selection_text(view):
    """표(QTableView 계열)의 선택 영역 → 탭·줄바꿈 텍스트. 선택이 없으면 None."""
    sm = view.selectionModel()
    if sm is None:
        return None
    idxs = [i for i in sm.selectedIndexes()
            if i.isValid() and not view.isRowHidden(i.row()) and not view.isColumnHidden(i.column())]
    if not idxs:
        return None
    hh, vh = view.horizontalHeader(), view.verticalHeader()
    rows = sorted({i.row() for i in idxs}, key=lambda r: vh.visualIndex(r) if vh is not None else r)
    cols = sorted({i.column() for i in idxs}, key=lambda c: hh.visualIndex(c) if hh is not None else c)
    sel = {(i.row(), i.column()): i for i in idxs}
    lines = []
    for r in rows:
        lines.append("\t".join(_cell_text(view, sel[(r, c)]) if (r, c) in sel else "" for c in cols))
    return "\n".join(lines)


class TableGridCopy(QObject):
    """앱 전체 이벤트 필터 — 표에서 Ctrl+C(플랫폼 복사 키)를 누르면 선택 영역 전체를 복사한다."""

    def eventFilter(self, obj, ev):
        if ev.type() != QEvent.Type.KeyPress or not isinstance(obj, QTableView):
            return False
        try:
            if not ev.matches(QKeySequence.StandardKey.Copy):
                return False
            text = selection_text(obj)
        except Exception:
            return False          # 편의 기능 — 실패하면 Qt 기본 복사로
        if text is None:
            return False
        QGuiApplication.clipboard().setText(text)
        return True