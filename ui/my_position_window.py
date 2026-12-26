"""ui/my_position_window.py — [2026-12-25 신설, 신민용 확정] 내 포지션 창(메인 화면 "🎯 포지션" 버튼).

익힐 자리(목표) 선택 · 숙련도 · 부포 교체 · 기용 희망 · 이번 시즌 실제로 뛴 자리를 보여준다.
규칙은 전부 엔진(subpos/my_subpos.py) — 이 창은 상태를 보여주고 선택만 전달한다.
"""
from PyQt6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox, QProgressBar, QFrame
from PyQt6.QtCore import Qt, QTimer

from game_engine import get_player, get_state
from subpos import my_subpos as MS
from constants import MY_SUB_REGISTER, MY_SUB_MAX, MY_SUB_SLOTS, MY_SUB_TRAIN_PER_WEEK

_NO_TARGET = "(선택 안 함)"


def position_button_label():
    i = MS.info()
    if i["target"]:
        return f"🎯 포지션 ({i['target']} {int(i['skill'].get(i['target'], 0))})"
    return "🎯 포지션"


def _team_slots(p):
    """지금 소속팀 포메이션 (이름, 자리 목록). 무소속이면 (None, ())."""
    from constants import FORMATION_SLOTS
    from database import get_conn
    tid = (p or {}).get("current_team_id") or 0
    if not tid:
        return None, ()
    conn = get_conn()
    try:
        r = conn.execute("SELECT formation FROM teams WHERE id=?", (tid,)).fetchone()
    finally:
        conn.close()
    f = (r[0] if r else None) or "4-4-2"
    return f, FORMATION_SLOTS.get(f, FORMATION_SLOTS["4-4-2"])


class MyPositionDialog(QDialog):
    def __init__(self, parent=None, style=""):
        super().__init__(parent)
        self.setWindowTitle("🎯 내 포지션")
        self.setMinimumWidth(500)
        if style:
            self.setStyleSheet(style)
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(18, 16, 18, 16)
        self.root.setSpacing(10)
        self._msg = ("", True)
        self._build()

    # ── 공통 ──
    def _clear(self, lay=None):
        lay = lay or self.root
        while lay.count():
            it = lay.takeAt(0)
            if it.widget() is not None:
                it.widget().hide()
                it.widget().deleteLater()
            elif it.layout() is not None:
                self._clear(it.layout())

    def _header(self, text):
        h = QLabel(text)
        h.setObjectName("dlgHeader")
        self.root.addWidget(h)

    def _note(self, text, color="#999"):
        n = QLabel(text)
        n.setWordWrap(True)
        n.setStyleSheet(f"color:{color};font-size:12px;")
        self.root.addWidget(n)

    # ── 화면 ──
    def _build(self):
        self._clear()
        p = get_player() or {}
        main, foot = p.get("position") or "CM", p.get("foot") or ""
        i = MS.info()
        form, slots = _team_slots(p)
        self._header(f"주포 {main}  ·  부포 {' / '.join(i['subs']) or '없음'}")
        if form:
            self._note(f"현재 팀 포메이션 {form}")
        opts = MS.options(main, foot)
        if not opts:
            self._note("이 포지션은 부포를 익힐 수 없습니다.")
            self._close_row()
            return

        shown = list(i["subs"]) + [x for x in sorted(i["skill"], key=lambda k: -i["skill"][k]) if x not in i["subs"]]
        if i["target"] and i["target"] not in shown:
            shown.append(i["target"])
        for pos in shown:
            self.root.addWidget(self._skill_row(pos, i, form, slots))

        self._header("익힐 자리")
        row = QHBoxLayout()
        self.cb_target = QComboBox()
        self.cb_target.addItem(_NO_TARGET, "")
        for pos, tier in opts:
            t = f"{pos} — {'가까운 자리' if tier == 1 else '먼 자리'}"
            if form and pos not in slots:
                t += " · 현재 팀에 이 자리 없음"
            self.cb_target.addItem(t, pos)
        k = self.cb_target.findData(i["target"])
        self.cb_target.setCurrentIndex(max(0, k))
        row.addWidget(self.cb_target, 2)
        self.cb_replace = QComboBox()
        for s in i["subs"]:
            self.cb_replace.addItem(f"{s}와(과) 교체", s)
        k = self.cb_replace.findData(i["replace"])
        self.cb_replace.setCurrentIndex(max(0, k))
        row.addWidget(self.cb_replace, 1)
        b = QPushButton("정하기")
        b.setObjectName("dlgOk")
        b.clicked.connect(self._pick)
        row.addWidget(b)
        self.root.addLayout(row)
        self._subs = i["subs"]
        self.cb_target.currentIndexChanged.connect(self._sync_replace)
        self._sync_replace()
        self._note(f"요일 훈련에서 '포지션 훈련'을 고르면 오릅니다(한 주 {MY_SUB_TRAIN_PER_WEEK}회까지 인정). "
                   f"{int(MY_SUB_REGISTER)}이 되면 부포로 등록되고, 그 뒤로는 그 자리에 실제로 출전해야 "
                   f"{int(MY_SUB_MAX)}까지 오릅니다. 부포를 교체하면 빠지는 부포의 숙련도는 사라집니다.")

        self._header("기용 희망")
        row = QHBoxLayout()
        for v, label in MS.PREF_LABEL.items():
            b = QPushButton(("✔ " if i["pref"] == v else "") + label)
            b.setMinimumHeight(42)
            b.setObjectName("dlgChoice" if i["pref"] == v else "")
            b.setEnabled(v == MS.PREF_MAIN or bool(i["subs"]))
            b.clicked.connect(lambda _=False, x=v: self._pref(x))
            row.addWidget(b, 1)
        self.root.addLayout(row)
        self._note("최종 기용은 감독이 정합니다. '부포도 가능'은 팀 전력이 떨어지지 않을 때, '부포 우선'은 조금 떨어지는 것까지 "
                   f"감수하고 부포 자리에 세웁니다. 숙련도 {int(MY_SUB_REGISTER)}부터 고를 수 있습니다.")

        year = (get_state() or {}).get("current_year") or 0
        log = MS.slot_log(year)
        self._header(f"{year}년 실제 출전 자리")
        self._note("  ·  ".join(f"{q} {m}경기 {mn}분" for q, m, _s, mn in log) or "아직 없습니다.", "#ccc")

        if self._msg[0]:
            self._note(self._msg[0], "#66dd88" if self._msg[1] else "#ff8866")
        self._close_row()

    def _skill_row(self, pos, i, form, slots):
        v = i["skill"].get(pos, 0.0)
        w = QFrame()
        w.setObjectName("dlgCard")
        h = QHBoxLayout(w)
        h.setContentsMargins(12, 6, 12, 6)
        nm = QLabel(f"<b style='color:#fff'>{pos}</b>")
        nm.setFixedWidth(44)
        h.addWidget(nm)
        bar = QProgressBar()
        bar.setRange(0, int(MY_SUB_MAX * 10))
        bar.setValue(int(round(v * 10)))
        bar.setFormat(f"{v:.1f} / {int(MY_SUB_MAX)}")
        bar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bar.setStyleSheet("QProgressBar{background:#1a1a1a;border:1px solid #444;border-radius:4px;color:#fff;}"
                          "QProgressBar::chunk{background:#2a6a2a;border-radius:3px;}")
        h.addWidget(bar, 1)
        tag = "완성" if v >= MY_SUB_MAX else ("부포" if pos in i["subs"] else ("목표" if pos == i["target"] else "중단"))
        if form and pos not in slots:
            tag += " · 팀에 자리 없음"
        h.addWidget(QLabel(tag))
        return w

    def _close_row(self):
        b = QPushButton("닫기")
        b.clicked.connect(self.accept)
        self.root.addWidget(b)
        QTimer.singleShot(0, self._fit)

    def _fit(self):
        """줄바꿈 안내문이 잘리지 않게 — 새로 만든 칸이 화면에 붙은 뒤, 지금 폭에서 필요한 높이로 맞춘다."""
        for k in range(self.root.count()):
            w = self.root.itemAt(k).widget()
            if w is not None:
                w.show()
        self.root.activate()
        width = max(self.minimumWidth(), self.width())
        self.resize(width, max(self.root.totalHeightForWidth(width), self.root.totalSizeHint().height()))

    # ── 동작 ──
    def _sync_replace(self):
        t = self.cb_target.currentData()
        self.cb_replace.setVisible(bool(t) and t not in self._subs and len(self._subs) >= MY_SUB_SLOTS)

    def _pick(self):
        ok, msg = MS.set_target(get_player() or {}, self.cb_target.currentData() or "",
                                self.cb_replace.currentData() or "")
        self._msg = (msg, ok)
        self._build()

    def _pref(self, v):
        ok, msg = MS.set_pref(v)
        self._msg = (msg, ok)
        self._build()