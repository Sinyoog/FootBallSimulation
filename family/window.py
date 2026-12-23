# -*- coding: utf-8 -*-
"""가문 시스템 7단계(+2026-12-19 개편) — 가족 창(한 개만).

왼쪽 = 두 가지 보기: [목록](펼치고 접는 트리 목록 "이름 (성별)", 처음엔 3세대까지 펼침) / [가계도](메인 화면처럼 선으로 이은
  그림, 전체 세대 — "가계도" 글자 오른쪽 [세로] 버튼으로 가로(세대 아래로)·세로(세대 오른쪽으로) 전환).
오른쪽 = 구성원마다 칸 나뉜 표(세계 축구 기록실처럼): 이름·배우자(있을 때만)·관계·국적·나이·능력·신분·소속·부모·자녀,
  맨 아래 '세계 축구 기록실 가기' 버튼(기록실에서 그 사람을 검색한 결과 — 선수·지도자가 아니면 비활성).
  · "이름" 칸(파란색)을 누르면 이름 변경 — 저장 위치는 기록실과 같다(선수 → 기록실 선수 이름 변경 창,
    감독·유스 감독·수석 → 기록실 감독 이름 변경 창, 아직 선수·감독이 아닌 가족 → family.core.rename_member).
  · "국적" 칸(파란색일 때만)을 누르면 대표 국적 고르기 — 아직 선수·감독이 아니고 보유 국적이 2개 이상인 가족.
  · 플레이어 본인은 둘 다 회색(바꾸지 않음).
자료는 family.core.members_for_window(읽기 전용)로만 읽는다. 창이 다시 활성화될 때와 주간 갱신 때 다시 읽는다."""
from PyQt6.QtCore import Qt, QEvent, QRect, pyqtSignal, QTimer, QSize
from PyQt6.QtGui import QPainter, QColor, QPen, QFont, QFontMetrics, QBrush
from PyQt6.QtWidgets import (QDialog, QHBoxLayout, QVBoxLayout, QGridLayout, QTreeWidget, QTreeWidgetItem,
                             QScrollArea, QWidget, QFrame, QLabel, QPushButton, QSplitter, QLineEdit,
                             QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView, QStackedWidget,
                             QToolTip)

from family import core as F

CARD_MIN_W = 270
GEN_NAMES = {0: "나", 1: "자녀", 2: "손주", 3: "증손", 4: "고손"}
KEY_BLUE = "#4ea3ff"

_QSS = """
QDialog { background:#1a1a1a; color:#cccccc; }
QTreeWidget { background:#202020; color:#dddddd; border:1px solid #333; font-size:12px; }
QTreeWidget::item:selected { background:#34404c; }
QScrollArea { border:none; background:#1a1a1a; }
#famCardHost, #famGraphHost { background:#1a1a1a; }
QTableWidget#famGrid { background:#202020; color:#e0e0e0; gridline-color:#3a3a3a; border:1px solid #3a3a3a;
                       font-size:12px; }
QTableWidget#famGrid[sel="true"] { border:2px solid #6fa8dc; }
QPushButton { background:#2a2a2a; color:#cccccc; border:1px solid #444; border-radius:4px; padding:3px 8px;
              font-size:11px; }
QPushButton:hover { background:#383838; }
QPushButton:checked { background:#34404c; color:#ffffff; border-color:#6fa8dc; }
QPushButton#famRecordBtn { background:#1f2a36; color:#9fcfff; border:none; border-radius:0; padding:4px 6px; }
QPushButton#famRecordBtn:hover { background:#2a3a4c; color:#ffffff; }
QPushButton#famRecordBtn:disabled { background:#222222; color:#555555; }
"""


def gen_name(g):
    return GEN_NAMES.get(g, f"{g}대손")


def relation_text(m):
    if m.get("is_player"):
        return "나"
    if m["gen"] == 1:
        return "자녀 · " + ("아들" if m["sex"] == "M" else "딸")
    return gen_name(m["gen"]) + " · " + ("남" if m["sex"] == "M" else "여")


def tree_label(m):
    """[2026-12-23 신민용 요청] 목록 보기 한 줄 = "이름 (나이) (성별)" — 나이는 지금 기준, 쌍둥이·나는 성별 괄호 안에 이어 붙인다.
    예: "김민수 (23) (남)", "김지아 (20) (여 · 쌍둥이)", "김철수 (58) (남 · 나)"."""
    tags = ["남" if m.get("sex") == "M" else "여"]
    if m.get("twin") and not m.get("is_player"):
        tags.append("쌍둥이")
    if m.get("is_player"):
        tags.append("나")
    age = f" ({m['age']})" if m.get("age") is not None else ""
    return f"{m['name']}{age} ({' · '.join(tags)})"


COACH_COLOR = "#ffcc66"      # 가계도 칸 '감독' 분류 색(FamilyGraph.KIND_COLORS)과 같은 색


def ability_parts(m):
    """'능력' 칸 = [(글자, 색 또는 None), ...] — 색이 있는 조각만 그 색으로 그린다(grid_rows는 글자만 이어 붙인다).
    [2026-12-21 신민용 요청] 쉬움 모드에서만 숨은 재능을 보여준다:
      · 선수 진로가 남은 아들 = "(한계 OVR 87)" / 현역 선수가 된 자녀 = "OVR 64 (한계 87)"
      · 딸·지도자(일반) 진로 아들 = "감독 재능 72", 은퇴한 선수(아직 지도자가 아닐 때) = "감독 재능 72" — 감독 재능 숫자는 감독 색.
        [2026-12-22 신민용 요청] 은퇴 선수는 감독 재능만(은퇴 당시 OVR 뺌), 한계 OVR은 혼자 있어도 괄호.
    나(플레이어)·감독·코치 칸과 보통·어려움 모드는 예전 그대로."""
    has_ab = m.get("ability") is not None and bool(m.get("ability_name"))
    parts = [(f"{m['ability_name']} {m['ability']}", None)] if has_ab else []
    if m.get("show_limit") and not m.get("is_player"):
        lim, ct = m.get("limit"), m.get("coach_talent")
        if lim:
            if not has_ab:
                parts = [(f"(한계 OVR {lim})", None)]
            elif m.get("ability_name") == "OVR":
                parts = [(f"OVR {m['ability']} (한계 {lim})", None)]
        if ct is not None:
            if m.get("ability_name") == "은퇴 당시 OVR":
                parts = []
            parts += [((" · " if parts else "") + "감독 재능 ", None), (str(ct), COACH_COLOR)]
    return parts or [("-", None)]


def grid_rows(m):
    """표에 쓸 (항목, 값) — 화면·테스트 공용. 첫 줄은 항상 이름."""
    ab = "".join(t for t, _c in ability_parts(m))
    rows = [("이름", m["name"] + ("  (쌍둥이)" if m.get("twin") else ""))]
    if m.get("spouse"):                                   # [2026-12-20] 이름과 관계 사이 — 배우자가 없으면 줄 자체를 안 넣는다
        rows.append(("배우자", m["spouse"]))
    rows += [("관계", relation_text(m)),
            ("국적", m.get("nat") or "-"),
            ("나이", f"{m['age']}세" if m.get("age") is not None else "-"),
            ("능력", ab),
            ("신분", m.get("role") or m.get("status") or "-"),
            ("소속", m.get("team") or "-"),
            ("부모", m.get("parent_name") or "-")]
    rows.append(("자녀", ", ".join(m.get("children") or []) or "없음"))
    return rows


def record_target(m):
    """[2026-12-19 신민용 요청] '세계 축구 기록실 가기'가 열 곳 — ("player", 선수 id) / ("manager", 감독 id) / None.
    나 = 기록실의 내 선수(MY_PLAYER_ID), 감독·유스 감독·수석 = 지도자 검색, 선수(현역·은퇴) = 선수 검색.
    아직 선수·감독이 아닌 가족(어린이·학생·U-15·일반인 등)은 기록실에 없다 → None."""
    if m.get("is_player"):
        from world_browser import MY_PLAYER_ID
        return ("player", MY_PLAYER_ID)
    if m.get("manager_id") and m.get("kind"):
        return ("manager", int(m["manager_id"]))
    if m.get("ai_player_id") and m.get("kind"):
        return ("player", int(m["ai_player_id"]))
    return None


class MemberGrid(QTableWidget):
    """구성원 한 명의 칸 나뉜 표(2열: 항목 | 값). 이름·국적 항목 칸 클릭 신호."""
    name_clicked = pyqtSignal(int)
    nat_clicked = pyqtSignal(int)
    picked = pyqtSignal(int)
    record_clicked = pyqtSignal(int)

    def __init__(self, m, parent=None):
        self.member = m
        self.rows = grid_rows(m)
        super().__init__(len(self.rows) + 1, 2, parent)       # 맨 아래 한 줄 = '세계 축구 기록실 가기' 버튼
        self.setObjectName("famGrid")
        self.horizontalHeader().setVisible(False)
        self.verticalHeader().setVisible(False)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWordWrap(True)
        self.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.setColumnWidth(0, 62)
        self.setMinimumWidth(CARD_MIN_W - 10)
        self.name_key_active = bool(m.get("rename"))
        self.nat_key_active = bool(m.get("nat_choosable"))
        for i, (k, v) in enumerate(self.rows):
            ki = QTableWidgetItem(k)
            ki.setBackground(QBrush(QColor("#2a2a2a")))
            ki.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if (k == "이름" and self.name_key_active) or (k == "국적" and self.nat_key_active):
                ki.setForeground(QBrush(QColor(KEY_BLUE)))
                ki.setToolTip("클릭하면 이름을 바꿀 수 있습니다" if k == "이름" else "클릭하면 대표 국적을 고를 수 있습니다")
            else:
                ki.setForeground(QBrush(QColor("#888888")))
            vi = QTableWidgetItem(str(v))
            if k == "이름":
                f = vi.font(); f.setBold(True); vi.setFont(f)
                vi.setForeground(QBrush(QColor("#ffffff")))
            vi.setToolTip(str(v))
            self.setItem(i, 0, ki)
            self.setItem(i, 1, vi)
            if k == "능력":
                _parts = ability_parts(m)
                if any(c for _t, c in _parts):   # [2026-12-21] 감독 재능 숫자만 감독 색 — 그 칸은 글자 상자로 그린다
                    import html as _html
                    lb = QLabel("".join(f'<span style="color:{c};font-weight:bold;">{_html.escape(t)}</span>' if c
                                        else _html.escape(t) for t, c in _parts))
                    lb.setStyleSheet("color:#e0e0e0;background:transparent;padding:0 3px;font-size:12px;")
                    lb.setToolTip(str(v))
                    vi.setText("")
                    self.setCellWidget(i, 1, lb)
        # [2026-12-19 신민용 요청] 자녀 아래 '세계 축구 기록실 가기' — 기록실에서 이 사람을 검색한 결과로
        br = len(self.rows)
        self.setSpan(br, 0, 1, 2)
        self.record_target = record_target(m)
        btn = QPushButton("🌍 세계 축구 기록실 가기")
        btn.setObjectName("famRecordBtn")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setEnabled(self.record_target is not None)
        btn.setToolTip("세계 축구 기록실에서 이 사람을 검색한 결과를 엽니다" if self.record_target is not None
                       else "아직 선수·지도자가 아니라 세계 축구 기록실에 기록이 없습니다")
        btn.clicked.connect(lambda _=False: self.record_clicked.emit(self.member["id"]))
        self.record_btn = btn
        self.setCellWidget(br, 0, btn)
        self.cellClicked.connect(self._on_cell)
        self._fit_height()

    def _fit_height(self):
        self.resizeRowsToContents()
        self.setRowHeight(len(self.rows), max(self.rowHeight(len(self.rows)), 26))
        h = sum(self.rowHeight(i) for i in range(self.rowCount())) + 2 * self.frameWidth()
        self.setFixedHeight(h)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        QTimer.singleShot(0, self._fit_height)

    def row_of(self, key):
        return next((i for i, (k, _v) in enumerate(self.rows) if k == key), -1)

    def _on_cell(self, row, col):
        if row >= len(self.rows):
            return
        k = self.rows[row][0]
        mid = self.member["id"]
        if col == 0 and k == "이름" and self.name_key_active:
            self.name_clicked.emit(mid)
        elif col == 0 and k == "국적" and self.nat_key_active:
            self.nat_clicked.emit(mid)
        else:
            self.picked.emit(mid)

    def set_selected(self, on):
        self.setProperty("sel", "true" if on else "false")
        self.style().unpolish(self); self.style().polish(self)


def node_lines(m):
    """[2026-12-19 신민용 요청] 가계도 칸 = 작은 표 5줄.
    ("full", 이름) / ("pair", 나이, 큰 분류) / ("kv", "국적", 국적) / ("kv", "소속팀", 팀 또는 없음) / ("full", 위치 또는 -)
    [2026-12-20 신민용 요청] 배우자가 있으면 ("kv", "배우자", "나이 · 국적") 한 줄을 더 넣는다(6줄) —
    자리는 이름 · 나이|분류 바로 아래(이름 → 나이|분류 → 배우자 → 국적 …)."""
    kind = m.get("kind") or m.get("status") or ""
    nat = m.get("rep_nat") or (m.get("held_nats") or [None])[0] or (m.get("nat") or "-").split(" · ")[0]
    team = m.get("team_name") or "없음"
    loc = m.get("team_loc") or "-"
    out = [("full", m["name"]), ("pair", f"{m['age']}세" if m.get("age") is not None else "-", kind)]
    if m.get("spouse"):
        out.append(("kv", "배우자", m["spouse"]))
    return out + [("kv", "국적", nat or "-"), ("kv", "소속팀", team), ("full", loc)]


class FamilyGraph(QWidget):
    """[가계도 보기] 메인 화면 상자처럼 선으로 이은 그림 — 전체 세대. 칸 클릭 = 그 사람 선택.
    [2026-12-20 신민용 요청] 두 가지 방향(칸 모양은 같음):
      · 가로(기본) — 세대가 아래로 내려가고 형제는 좌우로 펼쳐진다(옆으로 넓어짐).
      · 세로 — 세대가 오른쪽으로 뻗고 형제는 위아래로 쌓인다(아래로 길어짐)."""
    picked = pyqtSignal(int)
    NODE_W, NODE_H, HGAP, VGAP, PAD = 210, 5 * 18 + 1, 10, 26, 10
    ROW_H, KEY_W = 18, 52
    # 세로 보기 — 세대(열) 사이 간격(선이 지나갈 자리) · 형제(줄) 사이 간격
    COL_GAP, SIB_GAP = 30, 8
    # [2026-12-20] 배우자 줄이 있는 칸은 6줄 — 세대 줄 간격은 가장 긴 칸(NODE_H) 기준, 칸 높이는 사람마다(줄 수)
    KIND_COLORS = {"선수": "#7fd27f", "감독": "#ffcc66", "코치": "#6fc3ff", "은퇴": "#999999", "프로 은퇴": "#999999"}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.members = []
        self.pos = {}
        self.sel = None
        self.vertical = False
        self.setMouseTracking(True)

    def set_members(self, members):
        self.members = members
        self._layout()
        self.update()

    def set_vertical(self, on):
        on = bool(on)
        if on != self.vertical:
            self.vertical = on
            self._layout()
            self.update()

    def _layout(self):
        """잎(자식 없는 사람)을 한 칸씩(가로 = 왼쪽부터, 세로 = 위부터), 부모는 첫·끝 자식의 가운데 — 칸이 겹치지 않는다."""
        kids = {}
        root = None
        for m in self.members:
            if m["is_player"]:
                root = m
            else:
                kids.setdefault(m["parent_id"], []).append(m)
        self.pos = {}
        if root is None:
            self.setFixedSize(10, 10)
            return
        # 칸 폭 = 가장 긴 줄에 맞춤(모든 칸 같은 폭, 150~340) — 글자가 잘리지 않게
        f = QFont(self.font()); f.setPixelSize(11)
        bf = QFont(f); bf.setBold(True)
        fm, bfm = QFontMetrics(f), QFontMetrics(bf)
        need = 0
        for m in self.members:
            for i, row in enumerate(node_lines(m)):
                if row[0] == "full":
                    need = max(need, (bfm if i == 0 else fm).horizontalAdvance(row[1]) + 12)
                else:
                    need = max(need, self.KEY_W + fm.horizontalAdvance(row[2]) + 14)
            need = max(need, bfm.horizontalAdvance(m["name"]) + 12)
        self.NODE_W = max(150, min(340, need))
        self._nrows = {m["id"]: len(node_lines(m)) for m in self.members}
        self.NODE_H = max(self._nrows.values() or [5]) * self.ROW_H + 1
        step = self.NODE_W + self.HGAP
        nxt = [0]

        def place(m):
            ch = kids.get(m["id"], [])
            if not ch:
                x = nxt[0] * step
                nxt[0] += 1
            else:
                xs = [place(c) for c in ch]
                x = (xs[0] + xs[-1]) / 2.0
            self.pos[m["id"]] = (x, m["gen"])
            return x
        place(root)
        maxg = max(g for _x, g in self.pos.values())
        n = max(1, nxt[0])
        if self.vertical:
            # 세로: 칸 자리(x) = 줄 번호, 한 줄 높이 = 가장 긴 칸 + 형제 간격, 세대 = 열
            self._vstep = self.NODE_H + self.SIB_GAP
            for mid, (x, g) in list(self.pos.items()):
                self.pos[mid] = (x / step, g)
            w = int((maxg + 1) * (self.NODE_W + self.COL_GAP) - self.COL_GAP + 2 * self.PAD)
            h = int(n * self._vstep - self.SIB_GAP + 2 * self.PAD)
        else:
            w = int(n * step - self.HGAP + 2 * self.PAD)
            h = int((maxg + 1) * (self.NODE_H + self.VGAP) - self.VGAP + 2 * self.PAD)
        self.setFixedSize(max(w, 120), max(h, 60))
        self._kids = kids

    def rect_of(self, mid):
        x, g = self.pos[mid]
        h = getattr(self, "_nrows", {}).get(mid, 5) * self.ROW_H + 1
        if self.vertical:
            # 칸 가운데를 줄 가운데에 맞춘다(5줄·6줄 칸이 섞여도 부모-자식 선이 칸 가운데로 이어짐)
            cy = self.PAD + x * self._vstep + self.NODE_H / 2.0
            return QRect(int(self.PAD + g * (self.NODE_W + self.COL_GAP)), int(round(cy - h / 2.0)), self.NODE_W, h)
        return QRect(int(self.PAD + x), int(self.PAD + g * (self.NODE_H + self.VGAP)), self.NODE_W, h)

    def paintEvent(self, _ev):
        if not self.pos:
            return
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#1a1a1a"))
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        f = QFont(self.font()); f.setPixelSize(11); p.setFont(f)
        bf = QFont(f); bf.setBold(True)
        fm = QFontMetrics(f)
        pen = QPen(QColor("#7a7a7a")); pen.setWidth(1)
        byid = {m["id"]: m for m in self.members}
        for m in self.members:
            if m["is_player"] or m["parent_id"] not in self.pos or m["id"] not in self.pos:
                continue
            a, b = self.rect_of(m["parent_id"]), self.rect_of(m["id"])
            p.setPen(pen)
            if self.vertical:
                mx = b.left() - self.COL_GAP // 2            # 세로선은 자식 칸 바로 왼쪽 같은 x
                p.drawLine(a.right() + 1, a.center().y(), mx, a.center().y())
                p.drawLine(mx, a.center().y(), mx, b.center().y())
                p.drawLine(mx, b.center().y(), b.left() - 1, b.center().y())
                continue
            my = b.top() - self.VGAP // 2                # [2026-12-20] 칸 높이가 달라도 가로선은 자식 칸 바로 위 같은 높이
            p.drawLine(a.center().x(), a.bottom() + 1, a.center().x(), my)
            p.drawLine(a.center().x(), my, b.center().x(), my)
            p.drawLine(b.center().x(), my, b.center().x(), b.top() - 1)
        grid = QPen(QColor("#3a3a3a")); grid.setWidth(1)
        for mid in self.pos:
            m = byid[mid]
            r = self.rect_of(mid)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#202020"))
            p.drawRect(r)
            for i, row in enumerate(node_lines(m)):
                y = r.y() + i * self.ROW_H
                full = QRect(r.x(), y, r.width(), self.ROW_H)
                key = QRect(r.x(), y, self.KEY_W, self.ROW_H)
                val = QRect(r.x() + self.KEY_W, y, r.width() - self.KEY_W, self.ROW_H)
                if row[0] == "full":
                    if i == 0:
                        p.fillRect(full, QColor("#34404c" if m["is_player"] else "#2e2e2e"))
                        p.setFont(bf); p.setPen(QColor("#ffffff"))
                    else:
                        p.setFont(f); p.setPen(QColor("#cfcfcf"))
                    p.drawText(full.adjusted(6, 0, -6, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                               fm.elidedText(row[1], Qt.TextElideMode.ElideRight, full.width() - 12))
                elif row[0] == "pair":
                    p.setFont(f); p.setPen(QColor("#e0e0e0"))
                    p.drawText(key, Qt.AlignmentFlag.AlignCenter, row[1])
                    p.setPen(QColor(self.KIND_COLORS.get(row[2], "#bbbbbb")))
                    p.drawText(val.adjusted(6, 0, -6, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                               fm.elidedText(row[2], Qt.TextElideMode.ElideRight, val.width() - 12))
                else:
                    p.fillRect(key, QColor("#2a2a2a"))
                    p.setFont(f); p.setPen(QColor("#888888"))
                    p.drawText(key, Qt.AlignmentFlag.AlignCenter, row[1])
                    p.setPen(QColor("#e0e0e0"))
                    p.drawText(val.adjusted(6, 0, -6, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                               fm.elidedText(row[2], Qt.TextElideMode.ElideRight, val.width() - 12))
                # 칸 선
                p.setPen(grid)
                p.drawLine(r.x(), y + self.ROW_H, r.right(), y + self.ROW_H)
                if row[0] != "full":
                    p.drawLine(r.x() + self.KEY_W, y, r.x() + self.KEY_W, y + self.ROW_H)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor("#6fa8dc"), 2) if mid == self.sel else QPen(QColor("#4a4a4a"), 1))
            p.drawRect(r)
        p.end()

    def _hit(self, pos):
        for mid in self.pos:
            if self.rect_of(mid).contains(pos):
                return mid
        return None

    def mouseMoveEvent(self, ev):
        mid = self._hit(ev.position().toPoint())
        if mid is None:
            QToolTip.hideText()
            return
        m = next(x for x in self.members if x["id"] == mid)
        tip = "\n".join(" | ".join(x for x in row[1:] if x) for row in node_lines(m)) + f"\n{relation_text(m)}"
        QToolTip.showText(ev.globalPosition().toPoint(), tip, self)

    def mouseReleaseEvent(self, ev):
        mid = self._hit(ev.position().toPoint())
        if mid is not None:
            self.picked.emit(mid)


class FamilyWindow(QDialog):
    changed = pyqtSignal()           # 이름·국적 변경 뒤(메인 화면 가족 상자 갱신용)
    open_record = pyqtSignal(str, int)   # [2026-12-19] ("player"|"manager", id) — 세계 축구 기록실 창(하나만)은 메인 화면이 연다

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("가족")
        self.setModal(False)
        self.setStyleSheet(_QSS)
        self.resize(1150, 700)
        self.members = []
        self.cards = {}
        self._expanded = None
        self._sel = None
        self._cols = 0
        self._items = {}
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        sp = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget(); lv = QVBoxLayout(left); lv.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        hl = QLabel("가계도"); hl.setStyleSheet("color:#dddddd;font-weight:bold;font-size:13px;")
        top.addWidget(hl)
        # [2026-12-20 신민용 요청] 가계도 보기일 때만 "가계도" 글자 오른쪽에 방향 버튼 — 누르면 세로(세대가 오른쪽으로 뻗음),
        # 한 번 더 누르면 원래 가로. 칸 모양은 같다.
        self.btn_orient = QPushButton("세로")
        self.btn_orient.setCheckable(True)
        self.btn_orient.setToolTip("세로: 세대가 오른쪽으로 뻗고 형제는 위아래로 쌓입니다\n한 번 더 누르면 원래 가로로 돌아갑니다")
        self.btn_orient.clicked.connect(lambda on: self.set_orientation(on))
        self.btn_orient.setVisible(False)
        top.addWidget(self.btn_orient)
        top.addStretch(1)
        self.btn_list = QPushButton("목록"); self.btn_graph = QPushButton("가계도")
        for b in (self.btn_list, self.btn_graph):
            b.setCheckable(True)
            top.addWidget(b)
        self.btn_list.setChecked(True)
        self.btn_list.clicked.connect(lambda: self.set_view("list"))
        self.btn_graph.clicked.connect(lambda: self.set_view("graph"))
        lv.addLayout(top)
        self.stack = QStackedWidget()
        # 목록 보기
        lw = QWidget(); lwl = QVBoxLayout(lw); lwl.setContentsMargins(0, 0, 0, 0)
        self.tree = QTreeWidget(); self.tree.setHeaderHidden(True)
        self.tree.itemSelectionChanged.connect(self._on_tree_select)
        lwl.addWidget(self.tree, 1)
        brow = QHBoxLayout()
        b1 = QPushButton("전체 펼치기"); b1.clicked.connect(self.tree.expandAll)
        b2 = QPushButton("전체 접기"); b2.clicked.connect(self._collapse_all)
        brow.addWidget(b1); brow.addWidget(b2)
        lwl.addLayout(brow)
        self.stack.addWidget(lw)
        # 가계도 보기
        self.graph = FamilyGraph()
        self.graph.picked.connect(lambda mid: self._select(mid, from_graph=True))
        self.graph_scroll = QScrollArea(); self.graph_scroll.setWidgetResizable(False)
        self.graph_scroll.setStyleSheet("QScrollArea{background:#1a1a1a;}")
        self.graph_scroll.setWidget(self.graph)
        self.stack.addWidget(self.graph_scroll)
        lv.addWidget(self.stack, 1)
        sp.addWidget(left)
        # 오른쪽 표
        self.scroll = QScrollArea(); self.scroll.setWidgetResizable(True)
        self.card_host = QWidget(); self.card_host.setObjectName("famCardHost")
        self.card_grid = QGridLayout(self.card_host)
        self.card_grid.setContentsMargins(4, 4, 4, 4)
        self.card_grid.setSpacing(8)
        self.card_grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(self.card_host)
        sp.addWidget(self.scroll)
        sp.setStretchFactor(0, 0); sp.setStretchFactor(1, 1)
        sp.setSizes([320, 820])
        self.splitter = sp
        # [2026-12-20 신민용 요청] 창 왼쪽 가장자리를 끌면 왼쪽(목록·가계도)이, 오른쪽 가장자리를 끌면 오른쪽(가족 표)이
        # 늘고 준다 — 늘어난(줄어든) 폭을 끈 쪽 칸에만 준다. 가운데 경계를 직접 끈 값은 그대로 기억한다.
        self._prev_geo = None
        self._split_prev = None
        sp.splitterMoved.connect(lambda *_a: self._remember_split())
        lay.addWidget(sp)
        self.refresh()

    # ── 창 가장자리별 크기 조절 ─────────────────────────────────────────
    SPLIT_MIN = 150

    def _remember_split(self):
        sz = self.splitter.sizes()
        if len(sz) == 2 and sum(sz) > 0:
            self._split_prev = list(sz)
        self._prev_geo = self.geometry()

    def showEvent(self, ev):
        super().showEvent(ev)
        QTimer.singleShot(0, self._remember_split)

    def moveEvent(self, ev):
        super().moveEvent(ev)
        if self._prev_geo is not None and self.size() == self._prev_geo.size():
            self._prev_geo = self.geometry()            # 크기는 그대로, 창만 옮김

    def edge_split(self, prev_geo, geo, prev_sizes, total):
        """창 크기가 바뀔 때 두 칸 폭 — 왼쪽 가장자리만 움직였으면 왼쪽 칸에, 오른쪽 가장자리만이면 오른쪽 칸에
        늘어난 폭을 준다(줄면 그 칸이 준다, 한 칸이 SPLIT_MIN 밑이면 나머지를 다른 칸에서). 둘 다 움직였으면
        (최대화·복원 등) 지금 비율대로. 화면·테스트 공용 계산."""
        a, b = prev_sizes
        d = total - (a + b)
        left_moved = geo.left() != prev_geo.left()
        right_moved = geo.right() != prev_geo.right()
        if left_moved and not right_moved:
            a += d
        elif right_moved and not left_moved:
            b += d
        else:
            a = round(total * a / max(1, a + b))
            b = total - a
        lo = min(self.SPLIT_MIN, total // 2)
        if a < lo:
            a, b = lo, total - lo
        if b < lo:
            a, b = total - lo, lo
        return [a, b]

    def _edge_resize(self):
        geo = self.geometry()
        prev, sizes = self._prev_geo, self._split_prev
        total = sum(self.splitter.sizes())
        if prev is None or not sizes or total <= 0 or geo.size() == prev.size():
            self._prev_geo = geo
            return
        new = self.edge_split(prev, geo, sizes, total)
        self.splitter.setSizes(new)
        self._split_prev = new
        self._prev_geo = geo

    # ── 보기 전환 ─────────────────────────────────────────────────────
    def set_view(self, mode):
        graph = mode == "graph"
        self.stack.setCurrentIndex(1 if graph else 0)
        self.btn_list.setChecked(not graph)
        self.btn_graph.setChecked(graph)
        self.btn_orient.setVisible(graph)
        if graph:
            # [2026-12-19 신민용 요청] 가계도 보기에서는 오른쪽 표를 한 줄(1열)로 줄이고 나머지 폭을 전부 그림에 준다
            tot = sum(self.splitter.sizes())
            right = CARD_MIN_W + 30                          # 표 1열 + 스크롤바
            self.splitter.setSizes([max(320, tot - right), right])
            self._split_prev = self.splitter.sizes()
            focus = self._sel if self._sel in self.graph.pos else next(
                (m["id"] for m in self.members if m["is_player"]), None)
            if focus in self.graph.pos:
                r = self.graph.rect_of(focus)
                QTimer.singleShot(0, lambda: self.graph_scroll.ensureVisible(r.center().x(), r.center().y(), 120, 60))
        else:
            tot = sum(self.splitter.sizes())
            self.splitter.setSizes([320, max(300, tot - 320)])
            self._split_prev = self.splitter.sizes()
        self._cols = 0
        QTimer.singleShot(0, self._relayout_keep_sel)

    def set_orientation(self, vertical):
        """[2026-12-20] 가계도 방향 — True 세로 / False 가로. 고른 사람(없으면 나)이 보이게 스크롤을 맞춘다."""
        vertical = bool(vertical)
        self.btn_orient.blockSignals(True)
        self.btn_orient.setChecked(vertical)
        self.btn_orient.blockSignals(False)
        self.graph.set_vertical(vertical)
        focus = self._sel if self._sel in self.graph.pos else next(
            (m["id"] for m in self.members if m["is_player"]), None)
        if focus in self.graph.pos:
            r = self.graph.rect_of(focus)
            QTimer.singleShot(0, lambda: self.graph_scroll.ensureVisible(r.center().x(), r.center().y(), 120, 60))

    def _relayout_keep_sel(self):
        """보기를 바꿔 표 열 수가 달라진 뒤에도 고른 사람의 표가 보이게."""
        self._layout_cards()
        c = self.cards.get(self._sel)
        if c is not None:
            QTimer.singleShot(0, lambda: self.scroll.ensureWidgetVisible(c, 20, 20))

    # ── 자료 → 화면 ───────────────────────────────────────────────────
    def refresh(self):
        sv = self.scroll.verticalScrollBar().value()
        new = F.members_for_window() or []
        try:   # [2026-12-21] 쉬움 모드에서만 한계 능력치 표시 — 난이도가 바뀌면 비교에서 달라져 다시 그린다
            from game_engine import is_easy_mode
            _easy = bool(is_easy_mode())
        except Exception:
            _easy = False
        for _m in new:
            _m["show_limit"] = _easy
        if new == self.members and self.cards:
            return                                       # 바뀐 게 없으면 다시 그리지 않는다(매일 갱신 대비)
        self.members = new
        self._build_tree()
        self.graph.sel = self._sel
        self.graph.set_members(self.members)
        self._build_cards()
        QTimer.singleShot(0, lambda: self.scroll.verticalScrollBar().setValue(sv))

    def _collapse_all(self):
        self.tree.collapseAll()
        top = self.tree.topLevelItem(0)
        if top is not None:
            top.setExpanded(True)

    def _remember_expanded(self):
        out = set()

        def walk(it):
            if it.isExpanded():
                out.add(it.data(0, Qt.ItemDataRole.UserRole))
            for i in range(it.childCount()):
                walk(it.child(i))
        for i in range(self.tree.topLevelItemCount()):
            walk(self.tree.topLevelItem(i))
        return out

    def _build_tree(self):
        keep = self._remember_expanded() if self.tree.topLevelItemCount() else None
        if keep is not None:
            self._expanded = keep
        self.tree.blockSignals(True)
        self.tree.clear()
        items = {}
        for m in self.members:
            it = QTreeWidgetItem([tree_label(m)])            # [2026-12-20] "이름 (성별)"
            if m["is_player"]:
                self.tree.addTopLevelItem(it)
            else:
                par = items.get(m["parent_id"])
                if par is None:
                    continue
                par.addChild(it)
            it.setData(0, Qt.ItemDataRole.UserRole, m["id"])
            it.setToolTip(0, f"{relation_text(m)} · {m.get('role') or m.get('status') or ''}")
            items[m["id"]] = it
        for m in self.members:
            it = items.get(m["id"])
            if it is None:
                continue
            if self._expanded is None:
                it.setExpanded(m["gen"] < 2)            # 처음: 나·자녀 펼침 → 손주까지(3세대) 보임
            else:
                it.setExpanded(m["id"] in self._expanded)
        self._items = items
        if self._sel in items:
            items[self._sel].setSelected(True)
        self.tree.blockSignals(False)

    def _build_cards(self):
        while self.card_grid.count():
            w = self.card_grid.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        self.cards = {}
        for m in self.members:
            g = MemberGrid(m, self.card_host)
            g.name_clicked.connect(self._on_rename)
            g.nat_clicked.connect(self._on_choose_nat)
            g.record_clicked.connect(self._on_record)
            g.picked.connect(lambda mid: self._select(mid, from_card=True))
            self.cards[m["id"]] = g
        self._cols = 0
        self._layout_cards()
        if self._sel in self.cards:
            self.cards[self._sel].set_selected(True)

    def _col_count(self):
        if self.stack.currentIndex() == 1:                   # 가계도 보기 = 표 1열
            return 1
        return max(1, self.scroll.viewport().width() // CARD_MIN_W)

    def _layout_cards(self):
        cols = self._col_count()
        if cols == self._cols and self.card_grid.count() == len(self.cards):
            return
        self._cols = cols
        for c in self.cards.values():
            self.card_grid.removeWidget(c)
        for i, m in enumerate(self.members):
            r, col = divmod(i, cols)
            self.card_grid.addWidget(self.cards[m["id"]], r, col, Qt.AlignmentFlag.AlignTop)
        for col in range(cols):
            self.card_grid.setColumnStretch(col, 1)
        for col in range(cols, cols + 8):
            self.card_grid.setColumnStretch(col, 0)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._edge_resize()                               # [2026-12-20] 끈 가장자리 쪽 칸만 늘고 줄게
        QTimer.singleShot(0, self._layout_cards)

    # ── 선택(목록·가계도·표 연동) ─────────────────────────────────────
    def _on_tree_select(self):
        its = self.tree.selectedItems()
        if not its:
            return
        ids = [it.data(0, Qt.ItemDataRole.UserRole) for it in its]
        new = next((i for i in ids if i != self._sel), ids[0])     # 새로 고른 쪽
        self._select(new, from_tree=True)

    def _select(self, mid, from_card=False, from_graph=False, from_tree=False):
        if self._sel in self.cards:
            self.cards[self._sel].set_selected(False)
        self._sel = mid
        c = self.cards.get(mid)
        if c is not None:
            c.set_selected(True)
            self.scroll.ensureWidgetVisible(c, 20, 20)
        self.graph.sel = mid
        self.graph.update()
        if from_card and mid in self.graph.pos:
            r = self.graph.rect_of(mid)
            self.graph_scroll.ensureVisible(r.center().x(), r.center().y(), 60, 40)
        if not from_tree and mid in self._items:                  # 목록 선택도 늘 같은 사람으로 맞춘다
            self.tree.blockSignals(True)
            self.tree.clearSelection()
            self._items[mid].setSelected(True)
            self.tree.scrollToItem(self._items[mid])
            self.tree.blockSignals(False)

    # ── 세계 축구 기록실 가기 ─────────────────────────────────────────
    def _on_record(self, mid):
        self._select(mid)
        m = next((x for x in self.members if x["id"] == mid), None)
        t = record_target(m) if m else None
        if t is not None:
            self.open_record.emit(t[0], int(t[1]))

    # ── 이름 변경 ─────────────────────────────────────────────────────
    def _on_rename(self, mid):
        self._select(mid)
        m = next((x for x in self.members if x["id"] == mid), None)
        if not m or not m.get("rename"):
            return
        new = None
        if m["rename"] == "ai":
            from ui.world_browser_window import open_ai_rename_dialog, queue_renames_for_browser
            new = open_ai_rename_dialog(self, int(m["ai_player_id"]))
            if new is not None:
                queue_renames_for_browser([int(m["ai_player_id"])])
        elif m["rename"] == "manager":
            from ui.world_browser_window import open_manager_rename_dialog, queue_renames_for_browser
            from world_browser import get_manager_brief
            br = get_manager_brief(int(m["manager_id"])) or {"id": int(m["manager_id"])}
            st = br.get("status") or ""
            if st in F.COACH_STATUSES:
                br = dict(br, role="assistant", coach_kind="youth" if st.startswith("youth") else "club")
            new = open_manager_rename_dialog(self, br)
            if new is not None and br.get("from_player_id"):
                queue_renames_for_browser([int(br["from_player_id"])])
        else:
            new = self._family_rename_dialog(m)
            if new is not None:
                F.rename_member(mid, new)
        if new is not None:
            self.refresh()
            self.changed.emit()

    def _family_rename_dialog(self, m):
        """아직 선수·감독이 아닌 가족 이름 — 비우면 가족 코드(FAMILY01…)로. 반환: 새 이름(빈 문자열 포함) / 취소 None."""
        dlg = QDialog(self)
        dlg.setWindowTitle("가족 이름 변경")
        dlg.setStyleSheet("QDialog{background:#1e1e1e;color:#ccc;} QLabel{color:#ccc;}")
        dlg.setMinimumWidth(300)
        v = QVBoxLayout(dlg)
        code = F.family_code(m["id"])
        v.addWidget(QLabel(f"코드: {code}\n비워 두면 코드로 표시됩니다.\n"
                           "나중에 선수·감독이 되면 이 이름이 그대로 이어집니다."))
        ed = QLineEdit(m["name"] if m["name"] != code else "")
        ed.setPlaceholderText(f"비워 두면 \"{code}\"로 표시됩니다")
        ed.setMaxLength(40)
        v.addWidget(ed)
        row = QHBoxLayout()
        ok = QPushButton("저장"); no = QPushButton("취소")
        row.addStretch(1); row.addWidget(ok); row.addWidget(no)
        v.addLayout(row)
        ok.clicked.connect(dlg.accept); no.clicked.connect(dlg.reject)
        res = dlg.exec()
        txt = ed.text()
        dlg.deleteLater()
        return txt.strip() if res == QDialog.DialogCode.Accepted else None

    # ── 대표 국적 고르기 ───────────────────────────────────────────────
    def _on_choose_nat(self, mid):
        self._select(mid)
        m = next((x for x in self.members if x["id"] == mid), None)
        if not m or not m.get("nat_choosable"):
            return
        res = self._nat_dialog(m)
        if res is not None and F.set_rep_nat(mid, res[0]):
            self.refresh()
            self.changed.emit()

    # [2026-12-19 신민용 요청] 고른 국적은 글자 "(지금 대표)" 대신 상자를 녹색으로 — 다른 국적을 누르면 그쪽으로
    # 옮겨 가고, 녹색인 상자를 한 번 더 누르면 선택이 풀린다(대표 미정). '확인'을 눌러야 저장된다.
    _NAT_BTN_QSS = ("QPushButton{background:#2a2a2a;color:#cccccc;border:1px solid #444;border-radius:4px;"
                    "padding:7px 12px;font-size:12px;text-align:left;}"
                    "QPushButton:hover{background:#383838;}"
                    "QPushButton:checked{background:#0d3d1a;color:#00cc44;border:1px solid #00cc44;font-weight:bold;}"
                    "QPushButton:checked:hover{background:#125224;}")

    def _nat_dialog(self, m):
        """보유 국적 중 대표 국적 하나(또는 없음) — 반환: (고른 국적 또는 None,) / 취소 None."""
        dlg = QDialog(self)
        dlg.setWindowTitle("대표 국적 고르기")
        dlg.setStyleSheet("QDialog{background:#1e1e1e;color:#ccc;} QLabel{color:#ccc;}")
        dlg.setMinimumWidth(320)
        v = QVBoxLayout(dlg)
        v.addWidget(QLabel("대표 국적을 고르면 16세 유스 입단 때 그 나라 유스를 먼저 찾습니다.\n"
                           "유스에 들어가 선수가 된 뒤에는 기록실의 국적 규칙을 따릅니다.\n"
                           "녹색 = 지금 고른 대표 국적 · 한 번 더 누르면 선택이 풀립니다(대표 미정)."))
        held = list(m.get("held_nats") or [])
        cur = [m.get("rep_nat") if m.get("rep_nat") in held else None]
        btns = {}
        state = QLabel("")
        state.setStyleSheet("color:#888;font-size:11px;")

        def paint():
            for n, b in btns.items():
                b.blockSignals(True)
                b.setChecked(n == cur[0])
                b.blockSignals(False)
            state.setText(f"대표 국적: {cur[0]}" if cur[0] else "대표 국적: 미정")

        def toggle(n):
            cur[0] = None if cur[0] == n else n
            paint()

        for nat in held:
            b = QPushButton(nat)
            b.setCheckable(True)
            b.setStyleSheet(self._NAT_BTN_QSS)
            b.clicked.connect(lambda _=False, n=nat: toggle(n))
            btns[nat] = b
            v.addWidget(b)
        v.addWidget(state)
        row = QHBoxLayout()
        ok = QPushButton("확인"); no = QPushButton("취소")
        row.addStretch(1); row.addWidget(ok); row.addWidget(no)
        v.addLayout(row)
        ok.clicked.connect(dlg.accept); no.clicked.connect(dlg.reject)
        paint()
        res = dlg.exec()
        dlg.deleteLater()
        return (cur[0],) if res == QDialog.DialogCode.Accepted else None

    # ── 다시 활성화되면 다시 읽기(기록실에서 바꾼 이름 반영) ─────────────
    def changeEvent(self, ev):
        if ev.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            QTimer.singleShot(0, self.refresh)
        super().changeEvent(ev)