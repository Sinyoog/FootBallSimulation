# -*- coding: utf-8 -*-
"""[2026-12-19 신설, 신민용 요청] 메인 화면 '내 구단' 상자 — 가족 상자와 같은 줄, 같은 높이(예상 변화 표 기준).

  · 위: 대표 구단(최대 3개 — 내 구단 창에서 저장, 저장한 게 없으면 구매 순 앞 3개) [구단명 | 리그명 | 순위(현/전체)].
    순위는 이번 시즌 실시간(메인 화면이 갱신될 때마다 다시 읽음). 승강 구역이면 줄 글자색이 바뀐다 —
    자동 강등권 빨강 · 승강 플레이오프권(강등·승격) 노랑 · 자동 승격권 파랑(순위표 창과 같은 규칙, owner_records.zone_of).
  · [2026-12-19 신민용 요청: "가족처럼 누르면 내 구단 창이 뜨게 — 지금은 그리드라 구단명·리그명 칸이 눌린다"]
    목록은 칸 단위로 눌리는 표가 아니라 직접 그린 그림이다 — 상자 위쪽 어디를 눌러도 clicked(내 구단 창).
  · 아래: "구매하기" 버튼 → 구단 구매 창(ui/club_buy_window.py, 창은 하나만). 사고판 뒤 changed 신호.
  · 구단 이름은 바꾼 이름(club_owner.display_team_names)으로 보인다.
초기 버전은 구단을 사고팔 때만 돈이 오간다(연봉·운영비·수입 없음 — club_buy_window 머리 주석)."""
from PyQt6.QtCore import Qt, pyqtSignal, QRect
from PyQt6.QtGui import QPainter, QColor, QPen, QFont, QFontMetrics
from PyQt6.QtWidgets import QFrame, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QWidget

_QSS = """
#ownerBox { background-color:#202020; border:1px solid #3a3a3a; border-radius:4px; }
#ownerHead { background-color:#2e2e2e; color:#dddddd; font-size:12px; font-weight:bold; padding:0px 8px;
             border-top-left-radius:4px; border-top-right-radius:4px; }
#ownerHeadR { background-color:#2e2e2e; color:#888888; font-size:11px; padding:0px 8px;
              border-top-right-radius:4px; }
#ownerBox QPushButton { background-color:#2a2a2a; color:#cccccc; border:1px solid #444;
                        border-radius:4px; padding:2px 6px; font-size:12px; }
#ownerBox QPushButton:hover { background-color:#383838; }
"""
HEAD_H = 22
BTN_H = 24
ROW_H = 22


class OwnerList(QWidget):
    """대표 구단 목록 — 직접 그린 3칸 그리드(구단명 | 리그명 | 순위). 어디를 눌러도 clicked 하나."""
    clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []                   # [{name, league, rank_text, color, tip}]
        self.empty_text = "구매한 구단이 없습니다"
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self._hover = False

    def set_rows(self, rows, empty_text=None):
        self.rows = list(rows)
        if empty_text is not None:
            self.empty_text = empty_text
        tips = [r.get("tip") for r in self.rows if r.get("tip")]
        self.setToolTip("\n".join(tips + ["", "누르면 내 구단 창이 열립니다"]) if tips else "누르면 내 구단 창이 열립니다")
        self.update()

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton and self.rect().contains(ev.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(ev)

    def enterEvent(self, ev):
        self._hover = True
        self.update()
        super().enterEvent(ev)

    def leaveEvent(self, ev):
        self._hover = False
        self.update()
        super().leaveEvent(ev)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#262626" if self._hover else "#202020"))
        if not self.rows:
            p.setPen(QColor("#777777"))
            f = QFont(self.font()); f.setPointSizeF(max(8.0, f.pointSizeF() - 1)); p.setFont(f)
            p.drawText(QRect(0, 0, w, h), Qt.AlignmentFlag.AlignCenter, self.empty_text)
            p.end()
            return
        base = QFont(self.font())
        bold = QFont(base); bold.setBold(True)
        fm = QFontMetrics(base)
        rank_w = max(fm.horizontalAdvance("00/00"), max(fm.horizontalAdvance(r["rank_text"]) for r in self.rows)) + 14
        league_w = min(int(w * 0.42), max(fm.horizontalAdvance(r["league"]) for r in self.rows) + 14)
        name_w = max(40, w - league_w - rank_w)
        grid = QPen(QColor("#3a3a3a"))
        for i, r in enumerate(self.rows):
            y = i * ROW_H
            col = QColor(r["color"]) if r.get("color") else None
            cells = ((0, name_w, r["name"], bold, Qt.AlignmentFlag.AlignLeft, col or QColor("#e0e0e0")),
                     (name_w, league_w, r["league"], base, Qt.AlignmentFlag.AlignLeft, col or QColor("#b0b0b0")),
                     (name_w + league_w, rank_w, r["rank_text"], bold, Qt.AlignmentFlag.AlignCenter,
                      col or QColor("#e0e0e0")))
            for x, cw, text, font, align, color in cells:
                p.setFont(font)
                p.setPen(color)
                rect = QRect(x + 6, y, cw - 12, ROW_H)
                txt = QFontMetrics(font).elidedText(text, Qt.TextElideMode.ElideRight, rect.width())
                p.drawText(rect, align | Qt.AlignmentFlag.AlignVCenter, txt)
            p.setPen(grid)
            p.drawLine(0, y + ROW_H - 1, w, y + ROW_H - 1)
            p.drawLine(name_w, y, name_w, y + ROW_H - 1)
            p.drawLine(name_w + league_w, y, name_w + league_w, y + ROW_H - 1)
        p.end()


class OwnerBox(QFrame):
    """메인 화면 '내 구단' 상자. height_ref(예상 변화 표)와 같은 높이."""
    changed = pyqtSignal()            # 구단을 사거나 판 뒤(메인 화면 재산 갱신용)
    clicked = pyqtSignal()            # 목록(상자 위쪽)을 눌렀을 때 — 내 구단 창
    open_record = pyqtSignal(str, int)      # [2026-12-22] 구매 창의 기록실 버튼("team", id)

    def __init__(self, parent=None, height_ref=None):
        super().__init__(parent)
        self.setObjectName("ownerBox")
        self.setStyleSheet(_QSS)
        self._ref = height_ref
        self._buy_win = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(1, 1, 1, 4)
        lay.setSpacing(2)
        head_row = QHBoxLayout()
        head_row.setContentsMargins(0, 0, 0, 0)
        head_row.setSpacing(0)
        head = QLabel("내 구단")
        head.setObjectName("ownerHead")
        head.setFixedHeight(HEAD_H)
        head.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        self.head_r = QLabel("")
        self.head_r.setObjectName("ownerHeadR")
        self.head_r.setFixedHeight(HEAD_H)
        self.head_r.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        head_row.addWidget(head, 1)
        head_row.addWidget(self.head_r, 0)
        for lb in (head, self.head_r):
            lb.setCursor(Qt.CursorShape.PointingHandCursor)
            lb.mouseReleaseEvent = lambda ev: self.clicked.emit()
        lay.addLayout(head_row)
        self.list = OwnerList(self)
        self.list.clicked.connect(self.clicked.emit)
        lay.addWidget(self.list, 1)
        self.buy_btn = QPushButton("🏟️ 구매하기")
        self.buy_btn.setFixedHeight(BTN_H)
        self.buy_btn.clicked.connect(self.open_buy_window)
        row = QVBoxLayout()
        row.setContentsMargins(5, 0, 5, 0)
        row.addWidget(self.buy_btn)
        lay.addLayout(row)
        self.rows = []

    def _sync_height(self):
        if self._ref is not None:
            h = self._ref.sizeHint().height()
            if h > 0 and self.height() != h:
                self.setFixedHeight(h)

    def showEvent(self, ev):
        self._sync_height()
        super().showEvent(ev)

    # ── 갱신 ──────────────────────────────────────────────────────────
    def owned_rows(self, conn=None):
        """대표 구단(최대 3) — [{team_id, name, league, rank_text, color, tip}] + 소유 구단 수."""
        from club import club_owner as CO
        from club import owner_records as OR
        from database import get_conn
        conn = conn or get_conn()
        n_owned = len(CO.current_ownerships(conn))
        ids = CO.featured_team_ids(conn)
        names = CO.display_team_names(ids, conn)
        out = []
        for tid in ids:
            r = conn.execute("""SELECT t.name, l.name FROM teams t LEFT JOIN leagues l ON l.id = t.league_id
                                WHERE t.id=?""", (tid,)).fetchone()
            if not r:
                continue
            name = names.get(tid) or r[0]
            st = None
            try:
                st = OR.live_standing(tid, conn)
            except Exception as e:
                print(f"[구단주] 순위 읽기 오류({tid}): {e}")
            from founding import club_founding
            prep = club_founding.preparing(tid, conn) if not r[1] else None
            league = (st or {}).get("league") or r[1] or (f"{prep['year']}시즌 {prep['league']} 참가 준비" if prep else "-")
            if st and st.get("rank") and st.get("played"):
                rank_text = f"{st['rank']}/{st['total']}"
            elif st and st.get("total"):
                rank_text = f"-/{st['total']}"
            else:
                rank_text = "-"
            zone = (st or {}).get("zone")
            tip = f"{name} | {league} | {rank_text}" + (f"  ({OR.ZONE_TEXT[zone]})" if zone else "")
            out.append({"team_id": tid, "name": name, "league": league, "rank_text": rank_text,
                        "color": OR.ZONE_COLOR.get(zone), "tip": tip})
        return out, n_owned

    def refresh(self, conn=None):
        self._sync_height()
        try:
            self.rows, n_owned = self.owned_rows(conn)
        except Exception as e:
            print(f"[구단주] 내 구단 목록 읽기 오류: {e}")
            self.rows, n_owned = [], 0
        self.head_r.setText(f"대표 {len(self.rows)} / 소유 {n_owned}" if n_owned > len(self.rows) else
                            (f"소유 {n_owned}" if n_owned else ""))
        self.list.set_rows(self.rows, "구매한 구단이 없습니다")
        self._mark_expiring(n_owned, conn)

    def _mark_expiring(self, n_owned, conn=None):
        """[2026-12-26] 올해로 계약이 끝나는데 아직 안 정한 감독 — 머리 줄 오른쪽에 주황색으로. 재계약을 골랐거나 다음 감독이 정해졌으면 없다."""
        wait = []
        if n_owned:
            try:
                from club import owner_manager as OM
                wait = [x for x in OM.expiring(conn) if not x["next"] and x["choice"] != "renew"]
            except Exception as e:
                print(f"[구단주] 감독 계약 만료 읽기 오류: {e}")
        fire = []
        if n_owned:
            try:
                from club import owner_conditions as CD
                fire = CD.rights(conn)               # [2026-12-26] 계약 조건 미달 — 52주까지 위약금 없이 해지할 수 있는 감독
            except Exception as e:
                print(f"[구단주] 감독 계약 조건 읽기 오류: {e}")
        if fire:
            self.head_r.setText(f"<span style='color:#ff8844'>📜 해지권 {len(fire)}</span> · " + self.head_r.text())
        if wait:
            self.head_r.setText(f"<span style='color:#ff8844'>⏳ 감독 계약 {len(wait)}</span> · " + self.head_r.text())
        self.head_r.setToolTip("\n".join(["올해로 계약이 끝나는 감독"] + [f"{x['team']}: {x['name']}" + (" (다음 감독 미정)" if x["choice"] else "")
                                                                for x in wait]) if wait else "")
        if fire:
            self.head_r.setToolTip("\n".join(["계약 조건 미달 — 52주까지 위약금 없이 해지 가능"] + fire + ([self.head_r.toolTip()] if wait else [])))

    # ── 행동 ──────────────────────────────────────────────────────────
    def open_buy_window(self):
        """구단 구매 창 — 같은 창은 하나만(이미 열려 있으면 앞으로)."""
        win = self._buy_win
        if win is not None:
            try:
                win.isVisible()
            except RuntimeError:
                win = None
        if win is None:
            from ui.club_buy_window import ClubBuyWindow
            win = ClubBuyWindow(self.window())
            win.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            win.destroyed.connect(lambda *_a: setattr(self, "_buy_win", None))
            win.changed.connect(self._on_changed)
            win.open_record.connect(self.open_record)
            self._buy_win = win
        win.show()
        win.raise_()
        win.activateWindow()
        return win

    def _on_changed(self):
        self.refresh()
        self.changed.emit()