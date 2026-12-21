# -*- coding: utf-8 -*-
"""가문 시스템 6단계 — 메인 화면 '이번 주 예상 변화' 오른쪽 가족 상자.

[2026-12-19 개편, 신민용 요청: "메인 화면에는 최대 내 자식까지만, 버튼은 아래로, 우측에 내 구단 자리"]
위 = 가계도 간단보기(나 → 자녀, 2세대만 — 손주 이하는 아래 한 줄에 인원 요약), 아래 = 버튼 줄(결혼하기 · 자녀 갖기 ·
그만 낳기 가로). 오른쪽 '내 구단' 자리는 ui/owner_box.py(가족 상자 밖, 같은 줄).
자료는 family.core.tree_for_ui(읽기 전용)로만 읽고, 버튼 상태는 player_marry_status / player_birth_status의
반환값을 그대로 쓴다(이 파일에는 판정 규칙이 없다). 결혼·출산·그만 낳기는 2단계 함수를 그대로 부른다.
높이는 왼쪽 예상 변화 표와 같게 맞춘다(아래 일정·버튼 줄이 밀리지 않게)."""
from PyQt6.QtCore import Qt, QRect, QPoint, pyqtSignal
from PyQt6.QtGui import QPainter, QColor, QPen, QFont, QFontMetrics
from PyQt6.QtWidgets import QFrame, QWidget, QHBoxLayout, QVBoxLayout, QPushButton, QToolTip

from family import core as F

HEAD_H = 22
BTN_H = 24               # 아래 버튼 줄 높이
GAP = 4

MARRY_REASON = {
    "ok": "결혼할 수 있습니다(평생 한 번).",
    "too_young": "만 20세부터 결혼할 수 있습니다.",
    "already_married": "이미 결혼했습니다(결혼은 평생 한 번).",
    "not_week1": "결혼은 매년 1주차에만 할 수 있습니다.",
    "military": "군 복무 중에는 결혼할 수 없습니다.",
    "no_player": "선수 정보가 없습니다.",
}
BIRTH_REASON = {
    "ok": "올해 출산 시도를 할 수 있습니다(1년에 1번).",
    "not_married": "결혼한 뒤에 자녀를 가질 수 있습니다.",
    "not_week1": "매년 1주차에만 시도 가능합니다.\n1년 넘기기를 시작하기 전에 1주차에 출산을 시도하세요.",
    "already_tried": "올해는 이미 시도했습니다.",
    "pregnant": "임신 중입니다.",
    "stopped": "그만 낳기를 선택했습니다(다시 낳기로 되돌릴 수 있습니다).",
    "full": f"자녀는 최대 {F.MAX_CHILDREN}명입니다(마지막 출산이 쌍둥이면 {F.MAX_CHILDREN + 1}명).",
    "too_old": "배우자 나이 제한(49세)으로 더 이상 자녀를 가질 수 없습니다.",
    "money": "지금은 자녀를 가질 여유가 없습니다.",
    "no_player": "선수 정보가 없습니다.",
}

_BOX_QSS = """
#familyBox { background-color:#202020; border:1px solid #3a3a3a; border-radius:4px; }
#familyBox QPushButton { background-color:#2a2a2a; color:#cccccc; border:1px solid #444;
                         border-radius:4px; padding:2px 6px; font-size:12px; }
#familyBox QPushButton:hover { background-color:#383838; }
#familyBox QPushButton:disabled { color:#666666; background-color:#242424; border-color:#333; }
"""


class FamilyTree(QWidget):
    """가계도 간단보기 — 직접 그린다(연결선 + 이름). 클릭하면 clicked."""
    clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.data = None
        self._hits = []          # [(QRect, 전체 이름·설명)]
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("")

    def set_data(self, data):
        self.data = data
        self.update()

    # ── 배치 계산(그리기·테스트 공용) ──────────────────────────────────
    def layout_plan(self, w=None, h=None):
        """칸 배치: {rows: [(y, h)] 2줄, root: rect, kids: [(node, rect)], footer: str, footer_y}.
        [2026-12-19] 메인 화면은 나·자녀 2세대만 그린다 — 손주 이하는 footer 한 줄에 인원만("손주 3명 · 증손 1명")."""
        d = self.data or {}
        w = self.width() if w is None else w
        h = self.height() if h is None else h
        kids = d.get("children") or []
        counts = d.get("counts") or {}
        preg = d.get("pregnancy")
        body_top = HEAD_H + 2
        footer_h = 16
        row_h = max(18, (h - body_top - footer_h - 2) // 2)
        rows = [(body_top + i * row_h, row_h) for i in range(2)]
        x0, x1 = 6, w - 6
        root_rect = QRect(x0, rows[0][0] + 2, x1 - x0, row_h - 10)
        kid_rects = []
        if kids:
            cw = (x1 - x0) / len(kids)
            for i, k in enumerate(kids):
                kid_rects.append((k, QRect(int(x0 + i * cw) + 2, rows[1][0] + 4, int(cw) - 4, row_h - 10)))
        parts = []
        if counts and max(counts) >= 2:
            parts.append(F.counts_summary(counts, 2))
        if preg:
            parts.append(f"출산 예정: {preg['due_year']}년 {preg['due_week']}주")
        fy = h - footer_h
        return {"rows": rows, "root": root_rect, "kids": kid_rects, "gkids": [], "gk_summary": False,
                "footer": " · ".join(p for p in parts if p), "footer_y": fy}

    # ── 그리기 ────────────────────────────────────────────────────────
    def paintEvent(self, _ev):
        d = self.data
        if not d:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        p.fillRect(QRect(0, 0, w, HEAD_H), QColor("#2e2e2e"))
        f = QFont(self.font())
        f.setPixelSize(12); f.setBold(True)
        p.setFont(f); p.setPen(QColor("#dddddd"))
        p.drawText(QRect(8, 0, w - 16, HEAD_H), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "가족")
        f.setBold(False); f.setPixelSize(10); p.setFont(f); p.setPen(QColor("#777777"))
        p.drawText(QRect(8, 0, w - 16, HEAD_H), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                   "클릭하면 가족 창")
        plan = self.layout_plan(w, h)
        self._hits = []
        nf = QFont(self.font()); nf.setPixelSize(11)
        p.setFont(nf)
        fm = QFontMetrics(nf)
        line = QPen(QColor("#7a7a7a")); line.setWidth(1)

        def box(rect, text, full, color="#eeeeee", fill="#2a2a2a"):
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(fill))
            p.drawRoundedRect(rect, 3, 3)
            p.setPen(QColor(color))
            el = fm.elidedText(text, Qt.TextElideMode.ElideRight, max(8, rect.width() - 6))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, el)
            self._hits.append((QRect(rect), full))

        def connect(a, b):
            p.setPen(line)
            ax, ay = a.center().x(), a.bottom() + 1
            bx, by = b.center().x(), b.top() - 1
            my = (ay + by) // 2
            p.drawLine(ax, ay, ax, my); p.drawLine(ax, my, bx, my); p.drawLine(bx, my, bx, by)

        r = d["root"]
        rtxt = r["name"] or ""
        if r.get("married"):
            sp = f"배우자({r.get('spouse_nat') or '?'}, {r.get('spouse_age')}세)" if r.get("spouse_age") is not None \
                else "배우자"
            rtxt = f"{rtxt}  ·  {sp}"
        # 뿌리 칸은 글자 폭만큼(가운데) — 자녀 연결선이 가운데에서 내려온다
        rw = min(plan["root"].width(), fm.horizontalAdvance(rtxt) + 24)
        rr = QRect(plan["root"].center().x() - rw // 2, plan["root"].y(), rw, plan["root"].height())
        box(rr, rtxt, rtxt, "#ffffff", "#34404c")
        if not d["children"]:
            state = "기혼" if r.get("married") else "미혼"
            y, rh = plan["rows"][1]
            p.setPen(QColor("#999999"))
            p.drawText(QRect(6, y, w - 12, rh), Qt.AlignmentFlag.AlignCenter, f"{state} · 아직 자녀가 없습니다")
        for k, kr in plan["kids"]:
            connect(rr, kr)
            full = k["name"] + (" (쌍둥이)" if k.get("twin") else "") + f" · {'아들' if k['sex'] == 'M' else '딸'} · {k['age']}세"
            box(kr, k["name"], full)
        if plan["footer"]:
            sf = QFont(self.font()); sf.setPixelSize(11); p.setFont(sf)
            p.setPen(QColor("#ffcc66"))
            fy = plan["footer_y"]
            txt = QFontMetrics(sf).elidedText(plan["footer"], Qt.TextElideMode.ElideRight, w - 12)
            p.drawText(QRect(6, fy, w - 12, 16), Qt.AlignmentFlag.AlignCenter, txt)
        p.end()

    def mouseMoveEvent(self, ev):
        pos = ev.position().toPoint()
        for rect, full in self._hits:
            if rect.contains(pos):
                QToolTip.showText(ev.globalPosition().toPoint(), full, self)
                return
        QToolTip.hideText()

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton and self.rect().contains(ev.position().toPoint()):
            self.clicked.emit()


class FamilyBox(QFrame):
    """메인 화면 가족 상자 — refresh()로 다시 읽는다. height_ref(예상 변화 표)와 같은 높이."""
    tree_clicked = pyqtSignal()
    changed = pyqtSignal()            # 결혼·출산·그만 낳기 처리 뒤(메인 화면 갱신용)

    def __init__(self, parent=None, height_ref=None):
        super().__init__(parent)
        self.setObjectName("familyBox")
        self.setStyleSheet(_BOX_QSS)
        self._ref = height_ref
        lay = QVBoxLayout(self)
        lay.setContentsMargins(1, 1, 1, 4)
        lay.setSpacing(2)
        self.tree = FamilyTree(self)
        self.tree.clicked.connect(self.tree_clicked)
        lay.addWidget(self.tree, 1)
        # [2026-12-19] 버튼은 가계도 아래 한 줄(가로)
        row = QHBoxLayout()
        row.setContentsMargins(5, 0, 5, 0)
        row.setSpacing(4)
        self.btn_marry = QPushButton("💍 결혼하기")
        self.btn_birth = QPushButton("👶 자녀 갖기")
        self.btn_stop = QPushButton("✋ 그만 낳기")
        for b in (self.btn_marry, self.btn_birth, self.btn_stop):
            b.setFixedHeight(BTN_H)
            row.addWidget(b, 1)
        lay.addLayout(row)
        self.btn_marry.clicked.connect(self._on_marry)
        self.btn_birth.clicked.connect(self._on_birth)
        self.btn_stop.clicked.connect(self._on_stop)
        self.data = None

    # ── 높이: 예상 변화 표와 같게 ────────────────────────────────────
    def _sync_height(self):
        if self._ref is not None:
            h = self._ref.sizeHint().height()
            if h > 0 and self.height() != h:
                self.setFixedHeight(h)

    def showEvent(self, ev):
        self._sync_height()
        super().showEvent(ev)

    # ── 갱신 ──────────────────────────────────────────────────────────
    def refresh(self, conn=None):
        """가족 자료·버튼 상태를 다시 읽는다. 가족 자료가 없으면 상자를 숨긴다."""
        self.data = F.tree_for_ui(conn)
        if not self.data:
            self.hide()
            return
        self.tree.set_data(self.data)
        ms = F.player_marry_status(conn)
        self.btn_marry.setEnabled(bool(ms.get("ok")))
        self.btn_marry.setToolTip(MARRY_REASON.get(ms.get("reason"), ms.get("reason") or ""))
        bs = F.player_birth_status(conn)          # 뿌리가 있을 때만 부른다(뿌리를 새로 만드는 경로를 타지 않게)
        self.btn_birth.setEnabled(bool(bs.get("ok")))
        self.btn_birth.setToolTip(BIRTH_REASON.get(bs.get("reason"), bs.get("reason") or ""))
        self._birth_status = bs
        stopped = self.data["root"].get("stop_births")
        self.btn_stop.setText("▶ 다시 낳기" if stopped else "✋ 그만 낳기")
        # 그만 낳기: 결혼했고 자녀 자리가 남아 있을 때만 의미가 있다(상태 표시용 — 출산 판정은 player_birth_status)
        can_stop = self.data["root"].get("married") and bs.get("reason") != "full" and bs.get("remaining", 1) > 0
        self.btn_stop.setEnabled(bool(can_stop))
        self.btn_stop.setToolTip("플레이어의 자녀만 해당 — 자녀·손주의 출산과는 무관합니다."
                                 + ("\n지금은 그만 낳기 상태입니다." if stopped else ""))
        self._sync_height()
        self.show()

    # ── 버튼 ──────────────────────────────────────────────────────────
    def _confirm(self, title, msg):
        from ui.main_window import _game_confirm
        return _game_confirm(self.window(), title, msg)

    def _toast(self, msg, color="#2d6a4f", ms=2200):
        try:
            from ui.center_panel import show_toast
            show_toast(self.window(), msg, color, ms)
        except Exception:
            pass

    def _pick_spouse(self):
        """결혼 후보 창 — 고른 후보 {nat, birth_year, age} 또는 None(테스트에서 바꿔 끼움)."""
        from family.marry_dialog import open_marry_dialog
        return open_marry_dialog(self.window())

    def _on_marry(self):
        st = F.player_marry_status()
        if not st.get("ok"):
            self._toast(MARRY_REASON.get(st.get("reason"), "결혼할 수 없습니다."), "#cc6600")
            return self.refresh()
        ch = self._pick_spouse()
        if not ch:
            return
        if not self._confirm("결혼하기", f"배우자: {ch['nat']}, {ch['age']}세\n\n"
                                         "결혼은 평생 한 번이며 되돌릴 수 없습니다(이혼·재혼 없음).\n"
                                         "결혼한 이번 주(1주차)에 바로 자녀 갖기를 시도할 수 있습니다.\n\n결혼하시겠습니까?"):
            return
        r = F.player_marry(spouse_nat=ch["nat"], spouse_birth_year=ch["birth_year"])
        if r.get("ok"):
            self._toast(f"💍 결혼했습니다 — 배우자: {ch['nat']}, {ch['age']}세")
        else:
            self._toast(MARRY_REASON.get(r.get("reason"), "결혼할 수 없습니다."), "#cc6600")
        self.refresh()
        self.changed.emit()

    def _on_birth(self):
        st = F.player_birth_status()
        if not st.get("ok"):
            self._toast(BIRTH_REASON.get(st.get("reason"), "지금은 시도할 수 없습니다.").split("\n")[0], "#cc6600")
            return self.refresh()
        if not self._confirm("자녀 갖기", "올해 출산 시도를 합니다(1년에 1번, 1주차).\n\n"
                                          "임신하면 올해 41주에 출산합니다.\n"
                                          "아이가 태어나면 한계 능력이 1 줄어듭니다(쌍둥이는 2).\n\n시도하시겠습니까?"):
            return
        r = F.player_try_birth()
        if r.get("ok") and r.get("result") == "pregnant":
            self._toast(f"👶 임신에 성공했습니다 — {r['due_year']}년 {r['due_week']}주 출산 예정")
        elif r.get("ok"):
            self._toast("올해는 임신되지 않았습니다.", "#555555")
        else:
            self._toast(BIRTH_REASON.get(r.get("reason"), "지금은 시도할 수 없습니다.").split("\n")[0], "#cc6600")
        self.refresh()
        self.changed.emit()

    def _on_stop(self):
        stopped = bool((self.data or {}).get("root", {}).get("stop_births"))
        F.player_set_stop_births(not stopped)
        self._toast("다시 자녀를 가질 수 있습니다." if stopped else "그만 낳기를 선택했습니다(다시 낳기로 되돌릴 수 있습니다).",
                    "#555555")
        self.refresh()
        self.changed.emit()