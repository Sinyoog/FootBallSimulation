"""
ui/my_team_window.py  ─  [2026-12 신설, 신민용 요청] 메인 화면 "👥 우리팀" 버튼 창 (모달리스)

지금 소속팀 선수단의 이번 시즌 리그 기록:
    이름 | 국적 | 포지션 | 출전(출전/팀 리그 경기(선발 N)) | 골 | 어시 | 선방률(키퍼만)
데이터는 game_engine.get_my_team_season_table() — 내 리그 경기의 경기 상세(경기 엔진 22명 개인 기록) 그대로.
"""
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QLabel, QTableWidget, QTableWidgetItem,
                             QHeaderView, QPushButton)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor

STYLE = """
QDialog { background:#1e1e1e; color:#ccc; }
QTableWidget { background:#1e1e1e; color:#ccc; gridline-color:#2a2a2a; border:none; font-size:12px; }
QHeaderView::section { background:#252525; color:#888; border:none; padding:4px; }
QTableWidget::item:selected { background:#2a6a2a; }
"""

_COLS = ["이름", "국적", "포지션", "출전", "골", "어시", "선방률"]


class MyTeamWindow(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setWindowTitle("우리팀")
        self.setMinimumSize(640, 520)
        self.setStyleSheet(STYLE)
        lay = QVBoxLayout(self)
        self._title = QLabel("👥 우리팀")
        self._title.setStyleSheet("color:#00cc44;font-size:15px;font-weight:bold;")
        lay.addWidget(self._title)
        self._tbl = QTableWidget(0, len(_COLS))
        self._tbl.setHorizontalHeaderLabels(_COLS)
        self._tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._tbl.verticalHeader().setVisible(False)
        self._tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        lay.addWidget(self._tbl, 1)
        self._note = QLabel("")
        self._note.setWordWrap(True)
        self._note.setStyleSheet("color:#777;font-size:10px;")
        lay.addWidget(self._note)
        btn = QPushButton("닫기")
        btn.clicked.connect(self.close)
        btn.setStyleSheet("background:#2a2a2a;color:#ccc;border:1px solid #444;border-radius:4px;padding:6px;")
        lay.addWidget(btn)
        self.refresh()

    def refresh(self):
        try:
            from game_engine import get_my_team_season_table
            data = get_my_team_season_table()
        except Exception as e:
            print("[MY-TEAM] 우리팀 기록 조회 실패:", e)
            data = None
        t = self._tbl
        t.clearSpans()
        if not data:
            self._title.setText("👥 우리팀")
            t.setRowCount(1)
            t.setSpan(0, 0, 1, len(_COLS))
            it = QTableWidgetItem("소속 팀이 없습니다")
            it.setForeground(QColor("#666"))
            t.setItem(0, 0, it)
            self._note.setText("")
            return
        _sw = data.get("since_week") or 1
        _since = f" ({data.get('year')}년 {_sw}주 합류 이후)" if _sw > 1 else ""
        self._title.setText(f"👥 {data['team_name']}  ·  {data['league_name']} 이번 시즌{_since}")
        from game_engine import format_apps_with_starts
        rows = data["rows"]
        total = data["team_total"]
        t.setRowCount(len(rows))
        for i, r in enumerate(rows):
            if r["is_gk"]:
                shots = r["saves"] + r["conceded"]
                sv = f"{r['saves'] * 100 / shots:.0f}% ({r['saves']}/{shots})" if shots else "-"
            else:
                sv = "-"
            # 국적은 나라 이름만(국기 이모지는 윈도에서 "KR"처럼 글자로 보인다)
            vals = (r["name"], r.get("nationality") or "", r["position"],
                    format_apps_with_starts(r["apps"], total, r["starts"]),
                    str(r["goals"]), str(r["assists"]), sv)
            for j, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if j >= 2:
                    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if r["is_me"]:
                    it.setBackground(QColor("#1a3a1a"))
                    it.setForeground(QColor("#00ff66"))
                elif r["apps"] == 0:
                    it.setForeground(QColor("#777"))
                t.setItem(i, j, it)
        note = "이번 시즌 리그 경기 기준 · 출전 = 출전/팀 리그 경기(선발 N) · 선방률 = 선방/(선방+실점)"
        if _sw > 1:
            note += (f"\n※ 시즌 중 이 팀에 합류해서 {_sw}주부터 센 기록입니다(합류 전 경기는 선수별 경기 기록이 "
                     f"없습니다).")
        if data.get("missing"):
            note += (f"\n※ 팀 리그 경기 중 {data['missing']}경기는 선수별 경기 기록이 없어(내가 출전정지·부상으로 "
                     f"명단에서 빠진 경기) AI 선수 기록에 들어가지 않았습니다.")
        self._note.setText(note)
        t.resizeColumnsToContents()
        w = sum(t.columnWidth(j) for j in range(t.columnCount())) + 60
        if w > self.width():
            self.resize(w, self.height())