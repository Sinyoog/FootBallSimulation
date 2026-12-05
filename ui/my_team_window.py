"""
ui/my_team_window.py  ─  [2026-12 신설, 신민용 요청] 메인 화면 "👥 우리팀" 버튼 창 (모달리스)

지금 소속팀 선수단의 이번 시즌 리그 기록:
    이름 | 국적 | 포지션 | 출전(출전/팀 리그 경기(선발 N)) | 골 | 어시 | 선방률(키퍼만)
데이터는 game_engine.get_my_team_season_table() — 내 리그 경기의 경기 상세(경기 엔진 22명 개인 기록) 그대로.
"""
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QLabel, QTableWidget, QTableWidgetItem,
                             QHeaderView, QPushButton)
from PyQt6.QtCore import Qt, QEvent
from PyQt6.QtGui import QColor

STYLE = """
QDialog { background:#1e1e1e; color:#ccc; }
QTableWidget { background:#1e1e1e; color:#ccc; gridline-color:#2a2a2a; border:none; font-size:12px; }
QHeaderView::section { background:#252525; color:#888; border:none; padding:4px; }
QTableWidget::item:selected { background:#2a6a2a; }
"""

_COLS = ["이름", "국적", "포지션", "출전", "골", "어시", "선방률"]
# [2026-12-05 변경, 신민용 요청] 창 크기 규칙: 처음 열 때 창 크기는 이 기본값이고, 표 칸들은 창 너비에 맞춰 늘어난다.
# 이름 등 글자가 길어 칸이 모자랄 때만 창이 글자 폭에 맞춰 넓어진다(그보다 좁게 줄일 수도 없다).
_BASE_W, _BASE_H = 640, 520
_CELL_PAD = 12      # 칸마다 글자 양옆 여유(px)


class MyTeamWindow(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setWindowTitle("우리팀")
        self.setMinimumSize(_BASE_W, _BASE_H)
        self.resize(_BASE_W, _BASE_H)
        self.setStyleSheet(STYLE)
        lay = QVBoxLayout(self)
        self._title = QLabel("👥 우리팀")
        self._title.setStyleSheet("color:#00cc44;font-size:15px;font-weight:bold;")
        lay.addWidget(self._title)
        self._tbl = QTableWidget(0, len(_COLS))
        self._tbl.setHorizontalHeaderLabels(_COLS)
        self._tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._tbl.verticalHeader().setVisible(False)
        # [2026-12-05 변경] 칸 너비는 _fit_columns가 직접 정한다(예전: 이름 칸만 Stretch + 나머지 내용 맞춤 →
        # 매일 갱신 때 늘어난 이름 칸 너비까지 더해 창을 넓히는 바람에 창이 계속 커지거나 이름 폭에 맞춰 좁아졌다).
        _hh = self._tbl.horizontalHeader()
        _hh.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        _hh.setStretchLastSection(False)
        self._fitting = False
        self._tbl.viewport().installEventFilter(self)   # 창(=표 보이는 영역) 크기가 바뀔 때마다 칸을 다시 나눈다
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
        self._fit_columns()

    # ── [2026-12-05 신설, 신민용 요청] 창·칸 너비 규칙 ──
    def _content_widths(self):
        """칸마다 글자(머리글 포함)가 잘리지 않는 최소 너비."""
        t = self._tbl
        hh = t.horizontalHeader()
        return [max(t.sizeHintForColumn(j), hh.sectionSizeHint(j)) + _CELL_PAD for j in range(t.columnCount())]

    def _fit_columns(self):
        """글자 최소 너비 합이 표 보이는 너비보다 작으면 남는 폭을 칸마다 글자 너비 비례로 나눠 창에 꽉 채운다.
        모자라면 창 최소 너비를 글자에 맞게 올린다(창이 그만큼 넓어지고, 더 좁게 줄일 수도 없다)."""
        if self._fitting:
            return
        self._fitting = True
        try:
            t = self._tbl
            cw = self._content_widths()
            need = sum(cw)
            m = self.layout().contentsMargins()
            # 창 너비 − 표 보이는 너비 = 여백·테두리·세로 스크롤바(행이 많아 생길 수 있으니 항상 자리를 잡아 둔다)
            overhead = m.left() + m.right() + 2 * t.frameWidth() + t.verticalScrollBar().sizeHint().width()
            min_w = max(_BASE_W, need + overhead)
            scr = self.screen()
            if scr is not None:
                min_w = min(min_w, scr.availableGeometry().width())   # 화면보다 넓어지면 가로 스크롤
            if self.minimumWidth() != min_w:
                self.setMinimumWidth(min_w)   # 지금 창이 더 좁으면 Qt가 창을 이 너비로 넓힌다
            avail = t.viewport().width()
            extra = avail - need
            if extra > 0 and need > 0:
                widths = [w + extra * w // need for w in cw]
                widths[-1] += avail - sum(widths)   # 반올림 나머지는 마지막 칸에
            else:
                widths = cw
            for j, w in enumerate(widths):
                t.setColumnWidth(j, w)
        finally:
            self._fitting = False

    def eventFilter(self, obj, ev):
        try:
            if ev.type() == QEvent.Type.Resize and obj is self._tbl.viewport():
                self._fit_columns()
        except RuntimeError:
            pass   # 창이 닫히며 표가 먼저 지워진 경우
        return super().eventFilter(obj, ev)