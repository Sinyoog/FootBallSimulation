# -*- coding: utf-8 -*-
"""ui/game_team_maker.py — 게임 모드 "팀 만들기" 화면. [2026-12-18 신설, 신민용 확정]

게임 모드 창(ui/game_mode_window.py) 맨 위 첫 버튼을 누르면 뜬다. 로직은 mode/custom_team.py, 이 파일은 화면만.
  왼쪽: 팀 이름·포메이션·감독 → 선수 찾기(연도 + 이름·당시 팀·포지션·국적 중 아는 것만) → 주전 11자리와 후보
  오른쪽: 저장한 내 팀 목록(열기·복사·삭제)
[2026-12-25] 연도 + 팀(국가)으로 찾으면 찾기 칸 아래 "그대로 붙이기" 줄이 뜬다 — 그 해 선수단·포메이션·감독·전술을 새 팀으로 한 번에.
저장한 팀은 대회의 "+ 팀 추가 → 내 팀"에서 넣는다(사본이 들어가므로 나중에 고쳐도 이미 넣은 대회는 그대로).
"""
import copy

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QIntValidator
from PyQt6.QtWidgets import (QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
                             QVBoxLayout, QWidget)

from constants import FORMATION_SLOTS, MANAGER_BUILDUP_KO, MANAGER_PRESS_KO, MANAGER_TYPES, TACTIC_TENDENCY_KO
from mode import custom_team as T
from mode import store as S
from ui.game_mode_window import _C_DIRECT, _C_GREY, _C_LOSE, _C_PLAYOFF, _fill, _item, _table

_LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
_STYLES = (("style_attack", "공격 성향", TACTIC_TENDENCY_KO), ("style_buildup", "빌드업", MANAGER_BUILDUP_KO),
           ("style_press", "수비 라인", MANAGER_PRESS_KO), ("manager_type", "관리 성향", {k: k for k in MANAGER_TYPES}))


def _lab(text):
    lb = QLabel(text)
    lb.setStyleSheet("color:#ccc;")
    return lb



_C_UP = QColor("#4da6ff")      # [2026-12-18] 자리 OVR이 원래보다 높을 때(부포 등)


def _hard():
    """[2026-12-18 신민용 리포트] 어려움 난이도 — 게임 모드에서도 OVR 숫자를 안 보인다(본 게임 정보 제한과 같은 규칙)."""
    try:
        from game_engine import is_hard_mode
        return bool(is_hard_mode())
    except Exception:
        return False


def _ov(v):
    return "-" if _hard() else v

class TeamMaker(QWidget):
    teams_changed = pyqtSignal()          # 저장·삭제 → 게임 모드 창의 "내 팀" 줄 갱신

    def __init__(self, teams, world_no):
        super().__init__()
        self.teams = teams                # 저장한 팀 목록(게임 모드 창과 같은 리스트 객체)
        self._world_no = world_no
        self.team = T.new_team()          # 지금 만들고 있는 팀
        self._saved = copy.deepcopy(self.team)     # 마지막으로 저장(또는 연)한 모습 — 저장 안 한 변경 확인용
        self._found, self._mgrs = [], []
        self._paste = []                  # 그대로 붙이기 후보(T.paste_options)
        self._pick = None                 # 자리 바꾸기로 고른 줄 ("L"/"B", 번호)
        self._refs = []
        self._loading = False

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        left = QVBoxLayout()
        root.addLayout(left, 1)
        left.addWidget(self._build_head())
        left.addWidget(self._build_search())
        self.tbl = _table(["", "자리", "선수", "연도", "당시 팀", "포지션", "OVR", "자리 OVR", "국적", "", ""], stretch_col=2)
        self.tbl.cellClicked.connect(self._on_cell)
        left.addWidget(self.tbl, 1)
        self.msg = QLabel("")
        self.msg.setObjectName("sub")
        self.msg.setWordWrap(True)
        left.addWidget(self.msg)
        root.addWidget(self._build_list())
        for t in (self.tbl, self.found_tbl, self.list_tbl):      # 주전 11명이 한눈에 들어오게 줄을 낮춘다
            t.verticalHeader().setMinimumSectionSize(20)
            t.verticalHeader().setDefaultSectionSize(24)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
            b.setDefault(False)
        self._refresh_all()

    # ── 화면 만들기 ──
    def _build_head(self):
        box = QFrame()
        box.setObjectName("box")
        g = QGridLayout(box)
        g.setContentsMargins(10, 8, 10, 8)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("팀 이름 (예: 나의 드림팀)")
        self.name_edit.setMaxLength(T.MAX_NAME)
        self.name_edit.textChanged.connect(self._on_name)
        self.form_cb = QComboBox()
        self.form_cb.addItems(list(FORMATION_SLOTS))
        self.form_cb.currentTextChanged.connect(self._on_formation)
        self.auto_btn = QPushButton("⚡ 자동 배치")
        self.auto_btn.setToolTip("주전·후보 전원 중 가장 좋은 11명을 자리에 맞게 다시 배치합니다")
        self.auto_btn.clicked.connect(self._on_auto)
        self.new_btn = QPushButton("＋ 새 팀")
        self.new_btn.clicked.connect(self._on_new)
        self.save_btn = QPushButton("💾 팀 저장")
        self.save_btn.setObjectName("primary")
        self.save_btn.clicked.connect(self._on_save)
        r = QHBoxLayout()
        r.addWidget(self.name_edit, 1)
        r.addWidget(_lab("포메이션"))
        for w in (self.form_cb, self.auto_btn, self.new_btn, self.save_btn):
            r.addWidget(w)
        g.addWidget(_lab("팀"), 0, 0)
        g.addLayout(r, 0, 1)
        # 감독 — 실제 감독을 찾거나 가상 감독을 만든다
        self.mgr_kind = QComboBox()
        for k, lab in ((None, "감독 없음 (균형 전술)"), ("real", "실제 감독"), ("virtual", "가상 감독")):
            self.mgr_kind.addItem(lab, k)
        self.mgr_kind.currentIndexChanged.connect(self._on_mgr_kind)
        self.mgr_name = QLineEdit()
        self.mgr_team = QLineEdit()
        self.mgr_team.setPlaceholderText("당시 팀·국가대표")
        self.mgr_team.returnPressed.connect(self._on_mgr_search)
        self.mgr_year = QLineEdit()
        self.mgr_year.setPlaceholderText("연도")
        self.mgr_year.setValidator(QIntValidator(1900, 2999, self))
        self.mgr_year.setFixedWidth(70)
        self.mgr_go = QPushButton("🔎 찾기")
        self.mgr_go.clicked.connect(self._on_mgr_search)
        self.mgr_name.returnPressed.connect(self._on_mgr_search)
        self.mgr_year.returnPressed.connect(self._on_mgr_search)
        self.mgr_name.textEdited.connect(self._on_mgr_text)
        self.mgr_cb = QComboBox()
        self.mgr_cb.activated.connect(self._on_mgr_pick)
        r = QHBoxLayout()
        r.addWidget(self.mgr_kind)
        r.addWidget(self.mgr_year)
        r.addWidget(self.mgr_name, 1)
        r.addWidget(self.mgr_team, 1)
        r.addWidget(self.mgr_go)
        g.addWidget(_lab("감독"), 1, 0)
        g.addLayout(r, 1, 1)
        g.addWidget(self.mgr_cb, 2, 1)
        r = QHBoxLayout()
        self.style_cbs = {}
        for key, lab, names in _STYLES:
            cb = QComboBox()
            for k, v in names.items():
                cb.addItem(v, k)
            cb.currentIndexChanged.connect(self._on_style)
            self.style_cbs[key] = cb
            r.addWidget(_lab(lab))
            r.addWidget(cb)
        r.addStretch(1)
        g.addWidget(_lab("전술"), 3, 0)
        g.addLayout(r, 3, 1)
        g.setColumnStretch(1, 1)
        return box

    def _build_search(self):
        box = QFrame()
        box.setObjectName("box")
        v = QVBoxLayout(box)
        v.setContentsMargins(10, 8, 10, 8)
        r = QHBoxLayout()
        self.q_name = QLineEdit()
        self.q_name.setPlaceholderText("이름·코드 (몰라도 됩니다)")
        self.q_team = QLineEdit()
        self.q_team.setPlaceholderText("당시 팀·국가대표 (예: 아스널)")
        self.q_pos = QComboBox()
        self.q_pos.addItem("포지션 전체", "")
        for p in T.POSITIONS:
            self.q_pos.addItem(p, p)
        self.q_nat = QLineEdit()
        self.q_nat.setPlaceholderText("국적")
        self.q_nat.setFixedWidth(110)
        self.q_year = QLineEdit()
        self.q_year.setPlaceholderText("연도")
        self.q_year.setValidator(QIntValidator(1900, 2999, self))
        self.q_year.setFixedWidth(70)
        go = QPushButton("🔎 선수 찾기")
        go.clicked.connect(self._on_search)
        self.q_name.returnPressed.connect(self._on_search)
        for w in (self.q_year, self.q_team, self.q_nat):
            w.returnPressed.connect(self._on_search)
        for w, st in ((self.q_year, 0), (self.q_name, 3), (self.q_team, 3), (self.q_pos, 0), (self.q_nat, 0), (go, 0)):
            r.addWidget(w, st)
        v.addLayout(r)
        self.hint = QLabel("연도와 함께 아는 것만 넣으세요 — 2001 + 아스널(그 해 선수단), 2001 + 아스널 + ST, 2001 + LB + 브라질(OVR 순)")
        self.hint.setObjectName("sub")
        self.hint.setWordWrap(True)
        v.addWidget(self.hint)
        self.suggest_row = QHBoxLayout()          # 비슷한 팀 이름 버튼
        v.addLayout(self.suggest_row)
        # [2026-12-25 신민용 요청: "그 연도 팀 검색하고 그대로 붙이기 — 선수·감독이 그 당시로"] 연도 + 팀으로 찾았을 때만 보인다
        self.paste_box = QWidget()
        r = QHBoxLayout(self.paste_box)
        r.setContentsMargins(0, 0, 0, 0)
        self.paste_cb = QComboBox()
        self.paste_btn = QPushButton()
        self.paste_btn.setObjectName("primary")
        self.paste_btn.setToolTip("그 해 주전·후보·포메이션·감독·전술을 그대로 담은 새 팀을 만듭니다(저장은 직접)")
        self.paste_btn.clicked.connect(self._on_paste)
        r.addWidget(self.paste_btn)
        r.addWidget(self.paste_cb, 1)
        self.paste_box.setVisible(False)
        v.addWidget(self.paste_box)
        self.found_tbl = _table(["연도", "선수", "당시 팀", "포지션", "OVR", "나이", "국적", "주전", "후보"], stretch_col=1)
        self.found_tbl.setFixedHeight(170)
        self.found_tbl.cellClicked.connect(self._on_found)
        v.addWidget(self.found_tbl)
        return box

    def _build_list(self):
        w = QFrame()
        w.setObjectName("box")
        w.setFixedWidth(330)
        v = QVBoxLayout(w)
        v.setContentsMargins(8, 8, 8, 8)
        self.list_title = QLabel("내 팀")
        self.list_title.setObjectName("title")
        v.addWidget(self.list_title)
        self.list_tbl = _table(["팀", "포메이션", "OVR", "", ""], stretch_col=0)
        self.list_tbl.cellClicked.connect(self._on_list)
        v.addWidget(self.list_tbl, 1)
        hint = QLabel("팀 이름을 누르면 열기 · ⧉ 복사 · ✕ 삭제\n대회에서는 '+ 팀 추가 → 내 팀'으로 넣습니다. "
                      "넣은 뒤에 팀을 고쳐도 그 대회에는 반영되지 않습니다.")
        hint.setObjectName("sub")
        hint.setWordWrap(True)
        v.addWidget(hint)
        return w

    def _show_suggest(self, names, pick):
        """비슷한 팀 이름 버튼 — 누르면 그 이름으로 다시 찾는다."""
        while self.suggest_row.count():
            w = self.suggest_row.takeAt(0).widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        for nm in names:
            b = QPushButton(nm)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _c=False, n=nm: pick(n))
            self.suggest_row.addWidget(b)
        if names:
            self.suggest_row.addStretch(1)

    # ── 그리기 ──
    def _refresh_all(self):
        """팀을 새로 열었을 때 — 입력칸까지 전부."""
        self._loading = True
        t = self.team
        self.name_edit.setText(t["name"])
        self.form_cb.setCurrentText(t["formation"])
        m = t["manager"] or {}
        self.mgr_kind.setCurrentIndex(max(0, self.mgr_kind.findData(m.get("kind"))))
        self.mgr_name.setText(m.get("name") or "")
        self.mgr_year.setText(str(m.get("year") or ""))
        self.mgr_team.clear()
        self._mgrs = []
        self._loading = False
        self._pick = None
        self._sync_manager()
        self._refresh_team()
        self._refresh_list()

    def _sync_manager(self):
        kind = self.mgr_kind.currentData()
        self._loading = True
        self.mgr_name.setVisible(kind is not None)
        self.mgr_name.setPlaceholderText("감독 이름·코드 (몰라도 됩니다)" if kind == "real" else "가상 감독 이름")
        for w in (self.mgr_year, self.mgr_team, self.mgr_go):
            w.setVisible(kind == "real")
        self.mgr_cb.setVisible(kind == "real" and bool(self._mgrs))
        for key, cb in self.style_cbs.items():
            cb.setCurrentIndex(max(0, cb.findData(self.team["style"].get(key))))
            cb.setEnabled(kind == "virtual")      # 실제 감독은 그 감독의 성향 그대로
        self._loading = False

    def _refresh_team(self):
        t = self.team
        sl = T.slots_of(t)
        rows, self._refs = [], []

        def line(ref, tag, slot, p):
            hot = _C_PLAYOFF if self._pick == ref else None
            if p is None:
                cells = [_item(tag), _item(slot, color=hot), _item("(빈 자리)", _LEFT, color=hot or _C_GREY)] + [""] * 6 + \
                    [_item("↔", color=hot or _C_DIRECT), ""]
            else:
                fit = T.fit_ovr(p, slot) if slot else ""
                off = slot and p["ovr"] - fit >= 3
                # [2026-12-18 신민용 요청] 자리 OVR — 내려가면 빨강, 올라가면 파랑(그리는 즉시 — 편집 중에도)
                fit_c = (_C_LOSE if fit < p["ovr"] else _C_UP if fit > p["ovr"] else None) if slot else None
                cells = [_item(tag, color=None if ref[0] == "L" else _C_GREY), _item(slot, color=hot),
                         _item(p["name"] + ("" if p.get("exact") else " *"), _LEFT, color=hot), _item(p["year"]),
                         _item(p.get("club_then") or "", _LEFT), _item(p["position"], color=_C_LOSE if off else None), _item(_ov(p["ovr"])),
                         _item(_ov(fit), color=None if _hard() else fit_c), _item(p.get("nationality") or ""),
                         _item("↔", color=hot or _C_DIRECT), _item("✕", color=_C_LOSE)]
            rows.append(cells)
            self._refs.append(ref)
        for i, s in enumerate(sl):
            line(("L", i), "주전", s, t["lineup"][i])
        for i, p in enumerate(t["bench"]):
            line(("B", i), "후보", "", p)
        _fill(self.tbl, rows)
        info = [("" if _hard() else f"선발 OVR {T.ovr11(t)} (자리 반영) · ")
                + f"주전 {T.n_starters(t)}/11 · 후보 {len(t['bench'])}/{T.MAX_BENCH}"]
        if self._pick is not None:
            info.append("↔ 바꿀 다른 줄을 누르세요(같은 줄을 다시 누르면 취소)")
        else:
            info += T.warnings(t)
            if any(not p.get("exact") for p in T.players_of(t)):
                info.append("* = 그 해 능력치 기록이 없어 OVR에 맞춰 복원한 선수")
        self.msg.setText("\n".join(info))
        self._fill_found()

    def _fill_found(self):
        rows = []
        for p in self._found:
            has = T.has_player(self.team, p["src_id"])
            c = _C_GREY if has else None
            rows.append([_item(p["year"], color=c), _item(p["name"] + ("" if p.get("exact") else " *"), _LEFT, color=c),
                         _item(p.get("club_then") or "-", _LEFT, color=c), _item(p["position"], color=c), _item(_ov(p["ovr"]), color=c),
                         _item(p.get("age", ""), color=c), _item(p.get("nationality") or "", color=c),
                         _item("✓ 있음" if has else "+ 주전", color=c or _C_DIRECT), _item("" if has else "+ 후보", color=_C_DIRECT)])
        _fill(self.found_tbl, rows)

    def _refresh_list(self):
        self.list_title.setText(f"내 팀 {len(self.teams)}")
        rows = []
        for t in self.teams:
            on = _C_DIRECT if t["id"] == self.team.get("id") else None
            ok = T.complete(t)
            rows.append([_item(t["name"], _LEFT, color=on), _item(t["formation"]),
                         _item(_ov(T.ovr11(t)) if ok else f"{T.n_starters(t)}/11명", color=None if ok else _C_LOSE),
                         _item("⧉"), _item("✕", color=_C_LOSE)])
        _fill(self.list_tbl, rows)

    # ── 팀 정보 ──
    def _on_name(self, txt):
        if not self._loading:
            self.team["name"] = " ".join(txt.split())

    def _on_formation(self, f):
        if self._loading or f == self.team["formation"]:
            return
        T.set_formation(self.team, f)
        self._pick = None
        self._refresh_team()

    def _on_auto(self):
        T.auto_place(self.team)
        self._pick = None
        self._refresh_team()

    # ── 감독 ──
    def _on_mgr_kind(self, _i):
        if self._loading:
            return
        kind = self.mgr_kind.currentData()
        self._mgrs = []
        self._loading = True
        self.mgr_name.clear()
        self.mgr_year.clear()
        self.mgr_team.clear()
        self._loading = False
        self.team["manager"] = {"kind": "virtual", "name": ""} if kind == "virtual" else None
        self.team["style"] = dict(T.DEFAULT_STYLE)
        self._sync_manager()

    def _on_mgr_text(self, txt):
        if not self._loading and self.mgr_kind.currentData() == "virtual":
            self.team["manager"] = {"kind": "virtual", "name": " ".join(txt.split())}

    def _on_style(self, _i):
        if not self._loading and self.mgr_kind.currentData() == "virtual":
            self.team["style"] = {k: cb.currentData() for k, cb in self.style_cbs.items()}

    def _on_mgr_search(self):
        if self.mgr_kind.currentData() != "real":
            return
        y = self.mgr_year.text().strip()
        try:
            res = T.search_managers(self.mgr_name.text(), int(y) if y else None, team=self.mgr_team.text())
        except Exception as e:
            self.msg.setText(f"감독 찾기 실패: {e}")
            return
        self.mgr_team.setText(res["team"])
        self._show_suggest(res["suggest"], lambda n: (self.mgr_team.setText(n), self._on_mgr_search()))
        self._mgrs = res["items"]
        self.mgr_cb.clear()
        for m in self._mgrs:
            self.mgr_cb.addItem(f"{m['name']} · {m['nationality']} · {m['year']} {m['team'] or '지휘 기록 없음'}"
                                + (f" · {m['formation']}" if m["formation"] else ""))
        if len(self._mgrs) == 1:
            self._on_mgr_pick(0)
            return
        self.mgr_cb.setCurrentIndex(-1)
        self.mgr_cb.setPlaceholderText(f"{len(self._mgrs)}명 — 고르세요")
        self._sync_manager()
        self.msg.setText("\n".join(res["hints"]))

    def _on_mgr_pick(self, i):
        if not (0 <= i < len(self._mgrs)):
            return
        m = self._mgrs[i]
        self.team["manager"] = {"kind": "real", "id": m["id"], "year": m["year"], "name": m["name"]}
        self.team["style"] = dict(m["style"])
        self._loading = True
        self.mgr_name.setText(m["name"])
        self.mgr_year.setText(str(m["year"]))
        self._loading = False
        self._sync_manager()
        f = m["formation"]
        if f and f != self.team["formation"]:
            # 선수가 없으면 그 감독의 포메이션으로 맞추고, 이미 짜 둔 배치가 있으면 물어본다
            if not any(self.team["lineup"]) or self._ask(f"{m['name']} 감독의 {m['year']}년 포메이션은 {f}입니다. 바꿀까요?"):
                self.form_cb.setCurrentText(f)
        self._refresh_team()

    # ── 선수 ──
    def _on_search(self):
        y = self.q_year.text().strip()
        try:
            res = T.search_players(self.q_name.text(), int(y) if y else None, team=self.q_team.text(),
                                   pos=self.q_pos.currentData(), nat=self.q_nat.text())
        except Exception as e:
            self.hint.setText(f"찾기 실패: {e}")
            return
        self.q_team.setText(res["team"])
        self._show_suggest(res["suggest"], lambda n: (self.q_team.setText(n), self._on_search()))
        self._found = res["items"]
        self.hint.setText("\n".join(res["hints"]))
        self._fill_found()
        self._fill_paste(res)

    # ── 그 해 팀 그대로 붙이기 ──
    def _fill_paste(self, res):
        """찾은 팀·연도의 선수단 후보(하반기·상반기 / 국가대표는 그 해 대회별)를 고르는 칸에 — 팀으로 찾지 않았으면 숨긴다."""
        self._paste = []
        if res["team"] and res["year"] is not None and not res["suggest"]:
            try:
                self._paste = T.paste_options(res["year"], res["team"])
            except Exception as e:
                print(f"[게임 모드] 그대로 붙이기 후보 조회 실패: {e}", flush=True)
        self.paste_cb.clear()
        for x in self._paste:
            self.paste_cb.addItem(x["text"])
        self.paste_btn.setText(f"📋 {res['year']} {res['team']} 그대로 붙이기")
        self.paste_box.setVisible(bool(self._paste))

    def _on_paste(self):
        i = self.paste_cb.currentIndex()
        if not (0 <= i < len(self._paste)) or not self.confirm_leave():
            return
        try:
            team, cut = T.from_entry(self._paste[i]["entry"])
        except Exception as e:
            self.hint.setText(f"붙이기 실패: {e}")
            return
        if any(x["name"] == team["name"] for x in self.teams):
            team["name"] = T.copy_name(self.teams, team["name"])
        self._open(team)
        self._saved = T.new_team()               # 아직 저장 전
        m = team["manager"]
        self.hint.setText(f"{team['name']} 붙이기 완료 — 감독 {m['name'] if m else '없음'} · {team['formation']} · "
                          f"주전 {T.n_starters(team)} · 후보 {len(team['bench'])}. 고친 뒤 '팀 저장'을 누르세요"
                          + (f"\n후보는 {T.MAX_BENCH}명까지라 빠진 선수: " + ", ".join(p["name"] for p in cut) if cut else ""))

    def _on_found(self, row, col):
        if not (0 <= row < len(self._found)) or col not in (7, 8):
            return
        p = self._found[row]
        # 빈 자리나 주전 줄을 ↔로 골라 둔 상태면 그 자리에 넣는다(있던 선수는 후보로)
        slot = self._pick[1] if (col == 7 and self._pick and self._pick[0] == "L") else None
        err = T.add_player(self.team, p, slot_idx=slot, bench=(col == 8))
        self.hint.setText(err or f"{p['year']} {p['name']} 추가")
        if not err:
            self._pick = None
        self._refresh_team()

    def _on_cell(self, row, col):
        if not (0 <= row < len(self._refs)):
            return
        ref = self._refs[row]
        p = self.team["lineup"][ref[1]] if ref[0] == "L" else self.team["bench"][ref[1]]
        if self._pick is not None:
            a, self._pick = self._pick, None
            if a != ref:
                T.swap(self.team, a, ref)
        elif col == 9:
            self._pick = ref
        elif col == 10 and p is not None:
            T.remove_player(self.team, ref)
        else:
            return
        self._refresh_team()

    # ── 저장·목록 ──
    def dirty(self):
        return self.team != self._saved

    def _ask(self, text):
        return QMessageBox.question(self, "팀 만들기", text, QMessageBox.StandardButton.Yes
                                    | QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes

    def confirm_leave(self):
        """저장하지 않은 변경이 있으면 물어본다 — 버려도 되면 True."""
        return not self.dirty() or self._ask("저장하지 않은 팀이 있습니다. 저장하지 않고 계속할까요?")

    def _open(self, team):
        self.team = copy.deepcopy(team)
        self._saved = copy.deepcopy(team)
        self._refresh_all()

    def _on_new(self):
        if self.confirm_leave():
            self._open(T.new_team())

    def _on_save(self):
        if self._world_no != S.world_no:
            self.msg.setText("새 게임이 시작되어 저장할 수 없습니다 — 게임 모드 창을 다시 열어 주세요")
            return
        t = self.team
        if not t["name"]:
            self.msg.setText("팀 이름을 입력해 주세요")
            self.name_edit.setFocus()
            return
        if len(t["bench"]) > T.MAX_BENCH:
            self.msg.setText(f"후보가 {len(t['bench'])}명입니다 — {T.MAX_BENCH}명까지 저장할 수 있습니다")
            return
        if self.mgr_kind.currentData() == "real" and not t["manager"]:
            self.msg.setText("실제 감독을 찾아 고르거나 '감독 없음'으로 바꿔 주세요")
            return
        if any(x["name"] == t["name"] and x["id"] != t.get("id") for x in self.teams):
            self.msg.setText(f"'{t['name']}' 이름의 팀이 이미 있습니다 — 다른 이름을 써 주세요")
            return
        before = list(self.teams)
        saved = T.save_into(self.teams, t)
        if not S.save_teams(self.teams):
            self.teams[:] = before
            QMessageBox.warning(self, "팀 만들기", "저장 파일을 쓰지 못했습니다 — 저장되지 않았습니다")
            return
        self._open(saved)
        self.msg.setText(f"'{saved['name']}' 저장했습니다" + ("" if T.complete(saved) else
                                                        f" — 주전이 {T.n_starters(saved)}명이라 아직 대회에는 넣을 수 없습니다"))
        self.teams_changed.emit()

    def _on_list(self, row, col):
        if not (0 <= row < len(self.teams)):
            return
        t = self.teams[row]
        if col == 4:
            if self._world_no != S.world_no or not self._ask(f"'{t['name']}' 팀을 지울까요? 이미 대회에 넣은 팀은 그대로 남습니다."):
                return
            self.teams.remove(t)
            if not S.save_teams(self.teams):
                self.teams.insert(row, t)
                QMessageBox.warning(self, "팀 만들기", "저장 파일을 쓰지 못했습니다 — 지우지 않았습니다")
                return
            if t["id"] == self.team.get("id"):       # 열어 둔 팀을 지웠다 — 다시 저장하면 새 팀이 된다
                self.team.update(id=None, rev=0)
                self._saved = T.new_team()
            self._refresh_list()
            self.teams_changed.emit()
            return
        if not self.confirm_leave():
            return
        if col == 3:
            c = copy.deepcopy(t)
            c.update(id=None, rev=0, name=T.copy_name(self.teams, t["name"]))
            self._open(c)
            self._saved = T.new_team()               # 아직 저장 전
            self.msg.setText(f"'{t['name']}' 복사본입니다 — 저장하면 새 팀이 됩니다")
        elif col == 0:
            self._open(t)

    # ── 이름 변경 실시간 반영(게임 모드 창이 부른다) ──
    def held_teams(self):
        return list(self.teams) + [self.team, self._saved]

    def apply_people(self, fix):
        for t in self.held_teams():
            for p in T.players_of(t):
                fix(p)
        for p in self._found:
            fix(p)

    def redraw_people(self):
        m = self.team["manager"] or {}
        if m.get("kind") == "real" and not self.mgr_name.hasFocus() and self.mgr_name.text() != m.get("name"):
            self._loading = True
            self.mgr_name.setText(m.get("name") or "")
            self._loading = False
        self._refresh_team()