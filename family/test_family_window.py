# -*- coding: utf-8 -*-
"""가문 시스템 7단계 테스트 — 가족 창(조회 함수·카드 정보·능력 노출 규칙·이름 변경 양방향·창 한 개·주간 갱신·
기존 세이브 로드 직후 가족 행). 실제 세이브(game.db) 사본에서 화면 없이(offscreen) 돈다.
실행: 프로젝트 폴더에서  python3 -m family.test_family_window"""
import hashlib
import os
import random
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS, FAILS = [], []


def check(name, ok, detail=""):
    RESULTS.append((name, ok, detail))
    if not ok:
        FAILS.append(name)


def setup():
    tmp = tempfile.mkdtemp(prefix="family_win_")
    for f in ("game.db", "game.history.db"):
        if os.path.exists(os.path.join(ROOT, "DB", f)):
            shutil.copy(os.path.join(ROOT, "DB", f), os.path.join(tmp, f))
    os.chdir(tmp)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    import database
    database.DB_PATH = os.path.join(tmp, "game.db")
    database.flush_to_disk_async = lambda *a, **k: None
    database.init_db()
    return database.get_conn()


def table_hash(c, tables):
    h = hashlib.sha256()
    for t in tables:
        for r in c.execute(f"SELECT * FROM {t} ORDER BY rowid"):
            h.update(repr(tuple(r)).encode())
    return h.hexdigest()[:16]


WORLD = ("ai_players", "ai_players_retired", "managers", "team_managers", "youth_coach_links", "team_assistants",
         "teams", "ai_player_custom_names", "manager_custom_names", "my_player")
FAM = ("family_members", "family_pregnancies", "family_events", "family_meta")


def add(c, parent, gen, sex, by, order=1, preg=None, **kw):
    cols = ["lineage_parent_id", "generation", "is_player", "sex", "birth_year", "birth_week", "nat1",
            "football_z", "coach_z", "career_status", "target_children", "marry_type", "born_preg_id", "born_order",
            "created_year"]
    vals = [parent, gen, 0, sex, by, 41, "대한민국", 0, 0, "child", 0, "none", preg, order, by]
    for k, v in kw.items():                 # 같은 칸이면 기본값을 덮어쓴다
        if k in cols:
            vals[cols.index(k)] = v
        else:
            cols.append(k); vals.append(v)
    c.execute(f"INSERT INTO family_members({','.join(cols)}) VALUES({','.join('?' * len(vals))})", vals)
    return c.execute("SELECT MAX(id) FROM family_members").fetchone()[0]


def main():
    c = setup()
    from family import core as F
    random.seed(9)
    st0 = random.getstate()
    root = F.ensure_player_root(c, 2000)
    year = c.execute("SELECT current_year FROM season_state WHERE id=1").fetchone()[0]

    # 고정 자료: 실제 세계의 선수·감독·유스 감독·수석에 가족을 연결
    ai_pid = c.execute("SELECT id FROM ai_players WHERE team_id IS NOT NULL ORDER BY id LIMIT 1").fetchone()[0]
    club_mid = c.execute("""SELECT m.id FROM managers m JOIN team_managers t ON t.manager_id=m.id AND t.end_year IS NULL
                            WHERE m.status='club' AND m.retired=0 AND m.from_player_id IS NULL ORDER BY m.id LIMIT 1""").fetchone()[0]
    youth_mid = c.execute("""SELECT m.id FROM managers m JOIN youth_coach_links l ON l.manager_id=m.id AND l.end_year IS NULL
                             WHERE m.status='youth' ORDER BY m.id LIMIT 1""").fetchone()[0]
    asst_mid = c.execute("""SELECT m.id FROM managers m JOIN team_assistants a ON a.manager_id=m.id AND a.end_year IS NULL
                            AND a.job_kind='club' WHERE m.status='assistant' ORDER BY m.id LIMIT 1""").fetchone()[0]
    ret_pid = 9_000_001
    c.execute("""INSERT INTO ai_players_retired(id, name, position, ovr, age, nationality, last_team_id, last_team_name,
                 retirement_year, career_years, creation_source, created_year, peak_ovr)
                 VALUES(?, 'x', 'ST', 77, 35, '대한민국', NULL, '테스트FC', ?, 15, 'test', 1980, 81)""", (ret_pid, year - 2))
    c.execute("UPDATE family_members SET married_year=?, spouse_nat='일본', spouse_birth_year=? WHERE id=?",
              (year - 40, year - 62, root))
    k_ai = add(c, root, 1, "M", year - 30, preg=501, order=2, ai_player_id=ai_pid)          # 쌍둥이 둘째
    k_cm = add(c, root, 1, "M", year - 30, preg=501, order=1, manager_id=club_mid)          # 쌍둥이 첫째
    k_yc = add(c, root, 1, "F", year - 33, manager_id=youth_mid, married_year=year - 8,
               spouse_nat="잉글랜드", spouse_birth_year=year - 35)
    k_as = add(c, root, 1, "F", year - 27, manager_id=asst_mid)
    g_ret = add(c, k_yc, 2, "M", year - 37, ai_player_id=ret_pid)                           # 나이는 자료용
    g_civ = add(c, k_yc, 2, "F", year - 5)
    g_staff = add(c, k_yc, 2, "F", year - 4, career_status="staff", job_label="구단 관계자")
    gg = add(c, g_civ, 3, "M", year - 1)
    c.commit()

    # F1 조회 함수 읽기 전용 + 뿌리 없으면 None
    h0 = table_hash(c, WORLD + FAM)
    ms = F.members_for_window(c)
    h1 = table_hash(c, WORLD + FAM)
    check("F1 members_for_window 읽기 전용(세계·가족 표 해시 그대로)", ms is not None and h0 == h1, f"{h0} → {h1}")

    # F2 세대 → 출생 → 쌍둥이 순서, 부모·자녀·배우자
    ids = [m["id"] for m in ms]
    by = {m["id"]: m for m in ms}
    exp = [root, k_yc, k_cm, k_ai, k_as, g_ret, g_civ, g_staff, gg]
    ok2 = (ids == exp and by[k_cm]["twin"] and by[k_ai]["twin"] and not by[k_as]["twin"]
           and by[g_civ]["parent_name"] == by[k_yc]["name"] and by[k_yc]["children"] == [by[g_ret]["name"],
                                                                                         by[g_civ]["name"], by[g_staff]["name"]]
           and by[root]["spouse"] == "62세 · 일본" and by[k_yc]["spouse"] == "35세 · 잉글랜드"
           and [m["gen"] for m in ms] == [0, 1, 1, 1, 1, 2, 2, 2, 3])
    check("F2 세대 → 출생 → 쌍둥이 순서 · 부모·자녀·배우자(국적·나이)", ok2, f"순서 {ids} 기대 {exp}")

    # F3 종류별 정보
    p = c.execute("SELECT ovr FROM my_player WHERE id=1").fetchone()[0]
    a = c.execute("SELECT ovr, age FROM ai_players WHERE id=?", (ai_pid,)).fetchone()
    mab = {r[0]: (r[1], r[2]) for r in c.execute(
        "SELECT id, manager_ability, assistant_ability FROM managers WHERE id IN (?,?,?)", (club_mid, youth_mid, asst_mid))}
    title = c.execute("SELECT title FROM youth_coach_links WHERE manager_id=? AND end_year IS NULL", (youth_mid,)).fetchone()[0]
    r3 = {
        "player": (by[root]["ability_name"], by[root]["ability"], by[root]["rename"]),
        "ai": (by[k_ai]["ability_name"], by[k_ai]["ability"], by[k_ai]["age"], bool(by[k_ai]["team"]), by[k_ai]["rename"]),
        "ret": (by[g_ret]["ability_name"], by[g_ret]["ability"], by[g_ret]["team"]),
        "club": (by[k_cm]["ability_name"], by[k_cm]["ability"], by[k_cm]["role"], "부" in (by[k_cm]["team"] or "")),
        "youth": (by[k_yc]["ability_name"], by[k_yc]["ability"], by[k_yc]["role"]),
        "asst": (by[k_as]["ability_name"], by[k_as]["ability"], by[k_as]["role"]),
        "civ": (by[g_civ]["status"], by[g_staff]["status"], by[gg]["status"], by[g_civ]["rename"]),
    }
    exp3 = {
        "player": ("OVR", p, None),
        "ai": ("OVR", a[0], a[1], True, "ai"),
        "ret": ("은퇴 당시 OVR", 77, "테스트FC"),
        "club": ("감독 능력", mab[club_mid][0], "감독", True),
        "youth": ("코치 능력", mab[youth_mid][1], f"유스 감독({title})"),
        "asst": ("코치 능력", mab[asst_mid][1], "수석코치"),
        "civ": ("어린이", "구단 관계자", "어린이", "family"),
    }
    bad3 = {k: (r3[k], exp3[k]) for k in exp3 if r3[k] != exp3[k]}
    check("F3 종류별 정보(플레이어·선수·은퇴 선수·감독·유스 감독·수석·일반인)", not bad3, f"어긋남 {bad3}" if bad3 else
          f"감독 소속 '{by[k_cm]['team']}' · 유스 '{by[k_yc]['team']}' · 수석 '{by[k_as]['team']}'")

    # F4 능력 노출 규칙 — 유스 감독·수석 카드에는 감독 능력이 없다(코치 능력만)
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from family.window import FamilyWindow, grid_rows, node_lines
    leak = []
    for mid_, m_ in ((youth_mid, by[k_yc]), (asst_mid, by[k_as])):
        txt = " ".join(f"{k} {v}" for k, v in grid_rows(m_))
        if "감독 능력" in txt:
            leak.append(mid_)
    check("F4 능력 노출 — 유스 감독·수석은 코치 능력만, 1군 감독은 감독 능력", not leak
          and "감독 능력" in " ".join(f"{k} {v}" for k, v in grid_rows(by[k_cm])), f"노출 {leak}")

    # F5 이름 변경 양방향
    import database as D
    D.set_ai_player_custom_name(ai_pid, "기록실선수", c)               # 기록실 쪽에서 바꿈
    D.set_manager_custom_name(club_mid, "기록실감독", c)
    w = FamilyWindow()
    names_a = {m["id"]: m["name"] for m in w.members}
    calls = {"q": []}
    import ui.world_browser_window as WBW
    orig = (WBW.open_ai_rename_dialog, WBW.open_manager_rename_dialog, WBW.queue_renames_for_browser)
    WBW.open_ai_rename_dialog = lambda parent, pid: (D.set_ai_player_custom_name(pid, "가족창선수"), "가족창선수")[1]
    WBW.open_manager_rename_dialog = lambda parent, br: (D.set_manager_custom_name(br["id"], "가족창코치"), "가족창코치")[1]
    WBW.queue_renames_for_browser = lambda pids: calls["q"].extend(pids)
    w._family_rename_dialog = lambda m: "막내손녀"
    changed = []
    w.changed.connect(lambda: changed.append(1))
    w._on_rename(k_ai); w._on_rename(k_as); w._on_rename(g_civ); w._on_rename(root)
    WBW.open_ai_rename_dialog, WBW.open_manager_rename_dialog, WBW.queue_renames_for_browser = orig
    names_b = {m["id"]: m["name"] for m in w.members}
    stored = (c.execute("SELECT custom_name FROM ai_player_custom_names WHERE player_id=?", (ai_pid,)).fetchone()[0],
              c.execute("SELECT custom_name FROM manager_custom_names WHERE manager_id=?", (asst_mid,)).fetchone()[0],
              c.execute("SELECT custom_name FROM family_members WHERE id=?", (g_civ,)).fetchone()[0])
    ok5 = (names_a[k_ai] == "기록실선수" and names_a[k_cm] == "기록실감독"
           and (names_b[k_ai], names_b[k_as], names_b[g_civ]) == ("가족창선수", "가족창코치", "막내손녀")
           and stored == ("가족창선수", "가족창코치", "막내손녀") and calls["q"] == [ai_pid] and len(changed) == 3
           and names_b[root] == names_a[root] and by[root]["rename"] is None)
    check("F5 이름 변경 양방향(기록실 → 가족 창 · 가족 창 → 기록실 저장 위치) · 플레이어 제외", ok5,
          f"기록실→가족 {names_a[k_ai]}/{names_a[k_cm]} · 가족→저장 {stored} · 기록실 갱신 예약 {calls['q']}")

    # F6 카드 배치 — 폭에 따라 열 수, 트리 처음 3세대 펼침, 트리 선택 → 카드 강조
    w.resize(1100, 680); w.show(); app.processEvents(); w._layout_cards(); app.processEvents()
    cols_wide = w._cols
    w.resize(560, 680); app.processEvents(); w._layout_cards(); app.processEvents()
    cols_narrow = w._cols
    vw = w.scroll.viewport().width()
    top = w.tree.topLevelItem(0)
    exp_state = (top.isExpanded(), all(top.child(i).isExpanded() for i in range(top.childCount())),
                 not any(top.child(i).child(j).isExpanded() for i in range(top.childCount())
                         for j in range(top.child(i).childCount())))
    w.tree.clearSelection(); w._items[g_civ].setSelected(True); app.processEvents()
    sel_ok = w._sel == g_civ and w.cards[g_civ].property("sel") == "true"
    n_items = sum(1 for _ in range(1)) + len(w._items) - 1
    check("F6 카드 열 수(폭 따라) · 트리 처음 3세대 펼침 · 트리 선택 → 카드 강조",
          cols_wide >= 2 and cols_narrow == max(1, vw // 270) and exp_state == (True, True, True) and sel_ok
          and len(w._items) == len(w.members),
          f"넓을 때 {cols_wide}열 · 좁을 때 {cols_narrow}열 · 펼침 {exp_state} · 강조 {sel_ok}")
    # F9 표 칸 클릭 — "이름" 칸 → 이름 변경 신호, "국적" 칸(보유 2개 이상·선수 되기 전) → 대표 국적, 플레이어는 반응 없음
    hits = []
    gr = w.cards[g_civ]
    gr.name_clicked.connect(lambda mid: hits.append(("name", mid)))
    gr.nat_clicked.connect(lambda mid: hits.append(("nat", mid)))
    gr._on_cell(gr.row_of("이름"), 0); gr._on_cell(gr.row_of("국적"), 0)
    rg = w.cards[root]
    rg.name_clicked.connect(lambda mid: hits.append(("name", mid)))
    rg._on_cell(rg.row_of("이름"), 0)
    check("F9 표 '이름' 칸 → 이름 변경 · '국적' 칸은 고를 수 있을 때만 · 플레이어 이름 칸은 반응 없음",
          hits == [("name", g_civ)] and not w.cards[g_civ].nat_key_active and not rg.name_key_active,
          f"{hits}")

    # F10 가계도 보기 — 칸 3줄(이름|분류 · 나이|국적 · 소속팀|위치/없음), 칸 겹침 없음, 표 1열, 칸 클릭 → 선택
    w.resize(1150, 680); w.show(); app.processEvents()
    w.set_view("graph"); [app.processEvents() for _ in range(4)]
    gp = w.graph
    rects = {mid: gp.rect_of(mid) for mid in gp.pos}
    overlap = [(a, b) for a in rects for b in rects if a < b and rects[a].intersects(rects[b])]
    nl_cm, nl_civ, nl_ai = node_lines(by[k_cm]), node_lines(by[g_civ]), node_lines(by[k_ai])
    cols_graph = w._cols
    gp.picked.emit(g_staff); app.processEvents()
    ok10 = (not overlap and len(rects) == len(w.members) and cols_graph == 1
            and nl_cm[1][2] == "감독" and nl_ai[1][2] == "선수" and node_lines(by[k_yc])[1][2] == "코치"
            and node_lines(by[k_yc])[2] == ("kv", "배우자", "35세 · 잉글랜드") and node_lines(by[k_yc])[1][0] == "pair"
            and node_lines(by[k_as])[1][2] == "코치" and node_lines(by[g_ret])[1][2] == "은퇴"
            and [r[0] for r in nl_cm] == ["full", "pair", "kv", "kv", "full"]
            and nl_cm[0][1] == by[k_cm]["name"] and nl_cm[2][1] == "국적" and nl_cm[3][1] == "소속팀"
            and nl_civ[3][2] == "없음" and nl_civ[4][1] == "-" and nl_cm[4][1].endswith("부")
            and nl_cm[1][1].endswith("세")
            and w._sel == g_staff and w._items[g_staff].isSelected())
    # F11 [2026-12-20] 배우자 — 표는 이름 바로 아래(이름과 관계 사이), 없으면 줄 없음 · 가계도 칸은 이름 아래 한 줄(6줄 칸)
    gr_yc, gr_civ = [k for k, _v in grid_rows(by[k_yc])], [k for k, _v in grid_rows(by[g_civ])]
    h5, h6 = gp.rect_of(g_civ).height(), gp.rect_of(k_yc).height()
    ok11 = (gr_yc[:3] == ["이름", "배우자", "관계"] and gr_yc.count("배우자") == 1 and "배우자" not in gr_civ
            and gr_civ[:2] == ["이름", "관계"] and len(node_lines(by[k_yc])) == 6 and len(node_lines(by[g_civ])) == 5
            and h6 == 6 * gp.ROW_H + 1 and h5 == 5 * gp.ROW_H + 1 and gp.NODE_H == h6)
    check("F11 배우자 — 표 이름·배우자·관계 순(없으면 줄 없음) · 가계도 칸 이름 → 나이|분류 → 배우자('나이 · 국적')",
          ok11, f"표 {gr_yc[:3]} / 미혼 {gr_civ[:2]} · 칸 높이 {h6}/{h5} · 세대 간격 칸 {gp.NODE_H}")
    w.set_view("list"); [app.processEvents() for _ in range(4)]
    check("F10 가계도 보기 — 칸 = 작은 표 5줄(이름 / 나이|분류 / 국적 / 소속팀 / 위치), 겹침 없음, 오른쪽 표 1열, 칸 클릭 → 목록·표 선택",
          ok10 and w._cols > 1, f"겹침 {len(overlap)} · 칸 {len(rects)} · 가계도 때 표 {cols_graph}열 → 목록 때 {w._cols}열 · "
          f"감독 칸 {nl_cm} · 일반 칸 {nl_civ}")

    # F12 [2026-12-20] 창 왼쪽 가장자리를 끌면 왼쪽 칸만, 오른쪽 가장자리를 끌면 오른쪽 칸만 늘고 준다(목록·가계도 보기 둘 다)
    def drag(dl, dr):
        g = w.geometry()
        a0, b0 = w.splitter.sizes()
        w.setGeometry(g.x() - dl, g.y(), g.width() + dl + dr, g.height())
        [app.processEvents() for _ in range(4)]
        a1, b1 = w.splitter.sizes()
        return a1 - a0, b1 - b0
    f12 = {}
    for view in ("list", "graph"):
        w.set_view(view); [app.processEvents() for _ in range(4)]
        w._remember_split()
        f12[view] = (drag(120, 0), drag(0, 90), drag(-60, 0), drag(0, -40))
    w.set_view("list"); [app.processEvents() for _ in range(4)]
    exp12 = ((120, 0), (0, 90), (-60, 0), (0, -40))
    w2 = w.splitter.sizes()
    w.splitter.moveSplitter(w2[0] + 50, 1); [app.processEvents() for _ in range(2)]   # 가운데 경계를 직접 끈 값 기억
    mid = w.splitter.sizes()
    d_after = drag(0, 70)
    keep_mid = w.splitter.sizes()[0] == mid[0] and d_after == (0, 70)
    check("F12 창 가장자리 — 왼쪽 끌면 왼쪽(목록·가계도) 칸, 오른쪽 끌면 오른쪽(가족 표) 칸만 · 가운데 경계 값 유지",
          all(f12[v] == exp12 for v in f12) and keep_mid,
          f"목록 {f12['list']} · 가계도 {f12['graph']} (기대 {exp12}) · 경계 끈 뒤 오른쪽 +70 → {d_after}, 왼쪽 {keep_mid}")
    w.close()

    # F7 창 한 개 · 주간 갱신 · 기존 세이브 로드 직후 가족 행
    from ui.main_window import MainWindow
    mw = MainWindow()
    cp = mw.center_panel
    cp._open_family_window(); a1 = cp._family_win
    cp._open_family_window(); a2 = cp._family_win
    n_win = sum(1 for x in app.topLevelWidgets() if isinstance(x, FamilyWindow) and x.isVisible())
    add(c, k_as, 2, "M", year); c.commit()
    mw._refresh_aux_window("_family_win")
    grew = len(a1.members) == len(ms) + 1
    a1.close(); app.processEvents()
    cleared = cp._family_win is None
    mw.close()
    # 기존 세이브: 플레이어 가족 행이 없는 상태에서 메인 창을 띄우면 바로 생기고 상자가 보인다
    c.execute("DELETE FROM family_members"); c.execute("DELETE FROM family_meta"); c.commit()
    hw0 = table_hash(c, WORLD)
    s_ = random.getstate()
    mw2 = MainWindow()
    mw2.resize(1280, 720); mw2.show(); app.processEvents()
    has_root = c.execute("SELECT COUNT(*) FROM family_members WHERE is_player=1").fetchone()[0]
    box_vis = mw2.center_panel.family_box.isVisible()
    hw1 = table_hash(c, WORLD)
    check("F7 창 한 개(다시 눌러도 같은 창) · 주간 갱신 반영 · 닫으면 핸들 비움 · 기존 세이브 로드 직후 가족 행·상자",
          a1 is a2 and n_win == 1 and grew and cleared and has_root == 1 and box_vis and hw0 == hw1
          and random.getstate() == s_,
          f"같은 창 {a1 is a2} · 열린 창 {n_win} · 갱신 {grew} · 비움 {cleared} · 뿌리 {has_root} · 상자 {box_vis} · "
          f"세계 표 그대로 {hw0 == hw1}")
    mw2.close()

    check("F8 게임 전역 난수 무소비", random.getstate() == st0)
    for name, ok, d in RESULTS:
        print(("통과 " if ok else "실패 ") + name + (f"  — {d}" if d else ""))
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} 통과")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())