# -*- coding: utf-8 -*-
"""가문 시스템 — 플레이어 결혼 후보 창(2026-12-19 확정).

결혼하기를 누르면 후보 3~5명(국적·나이)이 뜬다. "새로운 배우자 찾기"는 후보를 새로 뽑는다(횟수 제한 없음).
후보 중 적어도 1명은 내 국적, 1명은 지금 뛰는 리그 나라 국적. 후보 자료는 family.core.player_spouse_candidates,
결혼 처리는 family.core.player_marry(고른 국적·출생 연도를 넘김) — 이 파일에는 판정 규칙이 없다."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTableWidget,
                             QTableWidgetItem, QHeaderView, QAbstractItemView)

from family import core as F

_QSS = """
QDialog { background:#1a1a2e; color:#e0e0e0; }
QLabel { color:#cccccc; font-size:12px; }
QTableWidget { background:#202020; color:#e0e0e0; gridline-color:#3a3a3a; border:1px solid #333; font-size:12px; }
QTableWidget::item:selected { background:#34404c; }
QHeaderView::section { background:#2e2e2e; color:#dddddd; border:none; padding:4px; font-weight:bold; }
QPushButton { padding:6px 14px; border-radius:4px; font-size:12px; font-weight:bold; background:#333; color:white; }
QPushButton:disabled { color:#777; background:#2a2a2a; }
"""
COLS = ["국적", "나이", "나이 차이", "임신 가능", "비고"]


def gap_text(spouse_by, my_by):
    d = int(spouse_by) - int(my_by)          # 배우자가 늦게 태어났으면 연하
    if d == 0:
        return "동갑"
    return f"{abs(d)}살 {'연하' if d > 0 else '연상'}"


def fertile_text(c, year):
    if c["age"] > F.PREG_LAST_AGE:
        return "어려움"
    return f"{c['fertile_until']}년까지" + (" (확률 낮아지는 중)" if c["age"] >= 35 else "")


class MarryDialog(QDialog):
    def __init__(self, parent=None, conn=None):
        super().__init__(parent)
        self.setWindowTitle("결혼 상대 찾기")
        self.setStyleSheet(_QSS)
        self.setMinimumWidth(560)
        self._conn = conn
        self.choice = None
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 12)
        v.setSpacing(10)
        info = QLabel("결혼은 평생 한 번이며 되돌릴 수 없습니다(이혼·재혼 없음).\n"
                      "결혼한 이번 주(1주차)부터 자녀 갖기를 시도할 수 있고, 임신 확률은 배우자 나이에 따라 달라집니다\n"
                      "(34세까지 85% · 35~39세 75% · 40~42세 45% · 43~45세 15% · 46~49세 3% · 그 뒤 불가).")
        info.setWordWrap(True)
        v.addWidget(info)
        self.tbl = QTableWidget(0, len(COLS))
        self.tbl.setHorizontalHeaderLabels(COLS)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl.itemSelectionChanged.connect(self._on_sel)
        self.tbl.cellDoubleClicked.connect(lambda *_: self._accept())
        v.addWidget(self.tbl)
        row = QHBoxLayout()
        self.btn_new = QPushButton("🔄 새로운 배우자 찾기")
        self.btn_new.clicked.connect(lambda: self.load(reroll=True))
        self.btn_ok = QPushButton("💍 이 사람과 결혼")
        self.btn_ok.setStyleSheet("background:#005522;")
        self.btn_ok.clicked.connect(self._accept)
        self.btn_ok.setEnabled(False)
        no = QPushButton("취소")
        no.setStyleSheet("background:#440000;")
        no.clicked.connect(self.reject)
        row.addWidget(self.btn_new); row.addStretch(1); row.addWidget(self.btn_ok); row.addWidget(no)
        v.addLayout(row)
        self.data = None
        self.load()

    def load(self, reroll=False):
        self.data = F.player_spouse_candidates(self._conn, reroll=reroll)
        cands = self.data.get("candidates") or []
        my_by = None
        try:
            r = F._row(F._conn(self._conn), "SELECT birth_year FROM family_members WHERE is_player=1")
            my_by = r["birth_year"] if r else None
        except Exception:
            pass
        self.tbl.setRowCount(len(cands))
        for i, c in enumerate(cands):
            note = []
            if c["nat"] == self.data.get("mine"):
                note.append("내 국적")
            if c["nat"] == self.data.get("league") and self.data.get("league") != self.data.get("mine"):
                note.append("지금 뛰는 나라")
            vals = [c["nat"], f"{c['age']}세", gap_text(c["birth_year"], my_by) if my_by else "-",
                    fertile_text(c, self.data.get("year")), " · ".join(note)]
            for j, t in enumerate(vals):
                it = QTableWidgetItem(t)
                it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.tbl.setItem(i, j, it)
        self.tbl.clearSelection()
        self.btn_ok.setEnabled(False)
        self.tbl.setFixedHeight(self.tbl.horizontalHeader().height() + 30 * max(1, len(cands)) + 4)
        for i in range(len(cands)):
            self.tbl.setRowHeight(i, 30)

    def _on_sel(self):
        self.btn_ok.setEnabled(bool(self.tbl.selectedItems()))

    def _accept(self):
        rows = {i.row() for i in self.tbl.selectedItems()}
        if not rows:
            return
        c = (self.data.get("candidates") or [])[min(rows)]
        self.choice = {"nat": c["nat"], "birth_year": c["birth_year"], "age": c["age"]}
        self.accept()


def open_marry_dialog(parent=None, conn=None):
    """후보 창을 띄워 고른 후보 {nat, birth_year, age}를 돌려준다(취소 None)."""
    dlg = MarryDialog(parent, conn)
    res = dlg.exec()
    ch = dlg.choice if res == QDialog.DialogCode.Accepted else None
    dlg.deleteLater()
    return ch