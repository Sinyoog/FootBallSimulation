# -*- coding: utf-8 -*-
"""tidy_folders.py — 최상위 .py 파일을 관련 있는 것끼리 폴더로 옮기고, 불러오는 경로(import)만 바꿔 연결한다.

게임 로직·함수·클래스·DB는 건드리지 않는다. 바꾸는 것은 ① 파일 위치 ② import 경로 ③ 아래 FIXES에 적힌 경로 문자열뿐이고,
"그 셋 말고는 한 글자도 안 바뀌었는지"를 스크립트가 직접 비교해 확인한다(다르면 적용하지 않는다).

사용(프로젝트 폴더에서, 게임을 끈 상태로):
    python tidy_folders.py             미리보기 — 아무 파일도 옮기지 않는다. 전체 목록은 tidy_preview.txt
    python tidy_folders.py --apply     실제 적용 — 임시 폴더에서 먼저 검사 → 전체 백업 → 적용 → 재확인(실패하면 자동 복구)
    python tidy_folders.py --restore   적용 전으로 복구(세이브는 건드리지 않는다)
    python tidy_folders.py --check     정리 뒤 점검 — 예전 경로로 된 파일이 섞여 들어왔는지
    python tidy_folders.py --relink    정리 뒤에 예전 구조로 된 파일을 받아 덮어썼을 때 — 그 파일만 새 경로로 다시 잇는다
"""
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
SELF = os.path.basename(os.path.abspath(__file__))
STATE = "tidy_state.json"
PREVIEW = "tidy_preview.txt"

# ── 옮길 파일 ─────────────────────────────────────────────────────────
GROUPS = {
    "youth": "affiliate_classify affiliate_tiers my_youth virtual_youth youth_career youth_coach youth_ladder "
             "youth_market youth_paths youth_reform youth_supply",
    "club": "club_goals club_owner owner_manager owner_records owner_staff owner_talks",
    "manager": "assistant_coach manager_ability manager_salary national_eval national_manager",
    "awards": "ballon_award best_xi_award comp_xi_award golden_glove mvp_award yashin_award",
    "squad": "club_ledger form_rule formation_logic intl_squad_v4 retire_rules scout_fit squad_depth squad_targets "
             "sub_positions team_plan vet_cleanup",
    "player": "my_loan offer_rng opponent_context story_generator",
    "records": "power_ranking record_ledger",
    "competition": "card_rules league_live league_regions promotion_playoff promotion_playoff_engine shootout",
    "match_sim": "controlled_matches goal_gen real_stats",
}
MOVE = {m: g for g, s in GROUPS.items() for m in s.split()}
# 최상위에 그대로 두는 파일 — 여기에도 MOVE에도 없는 .py가 최상위에 있으면 멈춘다.
STAY = set("main constants database game_engine ai_lifecycle intl_engine world_browser economy military_service "
           "pitch_names stall_check reorganize".split())

# import 말고 경로·이름을 글자로 적어 둔 곳 — (파일, 예전 글자, 새 글자). 정확히 한 번 나와야 한다(아니면 멈춘다).
FIXES = [
    ("affiliate_classify.py", 'os.path.join(os.path.dirname(__file__), "data", "affiliate_raw.jsonl")',
     'os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "affiliate_raw.jsonl")'),
    ("tools/ratings_sum_qa.py", '"competition.competition_common", "promotion_playoff_engine"):',
     '"competition.competition_common", "competition.promotion_playoff_engine"):'),
    ("tools/et_score_binding_qa.py", '    "promotion_playoff_engine.py",', '    "competition/promotion_playoff_engine.py",'),
]
# 모듈 이름과 글자는 같지만 경로가 아닌 것(DB 칸 이름·기록 종류·난수 표시·화면 자료 키) — 바꾸면 안 된다.
DATA_KEYS = set("manager_ability record_ledger squad_depth club_goals virtual_youth sub_positions youth_coach golden_glove "
                "shootout".split())
# 예전 버전 파일을 일부러 읽는 테스트 도구 — 예전 위치를 가리켜야 맞아서 그대로 둔다. (파일, 글자)
KEEP = {("tools/test_golden_boy.py", "HEAD:ballon_award.py"), ("tools/test_squad_formation_v3.py", "squad_targets.py"),
        ("tools/test_squad_formation_v31.py", "squad_targets"),
        ("tools/test_golden_boy.py", "  건너뜀 — 수정 전 ballon_award.py를 읽지 못했다(저장소 밖이면 GB_OLD_BALLON=파일 경로)")}
SKIP_TEXT = {"reorganize.py", SELF}          # 예전 정리 스크립트의 파일 목록 글자는 검사하지 않는다
SKIP_DIRS = {"__pycache__", "venv", "env", "build", "dist", "node_modules"}

_NAMES = "|".join(sorted(MOVE, key=len, reverse=True))
RX_PATH = re.compile(r"(?<!\w)(%s)\.py\b" % _NAMES)
RX_CODE = re.compile(r"\b(?:import|from)\s+(?:%s)\b" % _NAMES)
RX_DOTTED = re.compile(r"^(%s)\.\w+(\.\w+)*$" % _NAMES)


class Stop(Exception):
    pass


def sha(b):
    return hashlib.sha256(b).hexdigest()


def file_sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for part in iter(lambda: f.read(1 << 20), b""):
            h.update(part)
    return h.hexdigest()


def read(p):
    with open(p, "rb") as f:
        return f.read()


def write(p, b):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tidytmp"
    with open(tmp, "wb") as f:
        f.write(b)
    os.replace(tmp, p)


def py_files(root):
    out = []
    for d, ds, fs in os.walk(root):
        ds[:] = sorted(x for x in ds if x not in SKIP_DIRS and not x.startswith((".", "tidy_relink_")))
        out += [os.path.relpath(os.path.join(d, f), root).replace(os.sep, "/") for f in sorted(fs) if f.endswith(".py")]
    return [f for f in sorted(out) if f != SELF]


def split(b):
    """(BOM, 본문)."""
    return (b[:3], b[3:]) if b[:3] == b"\xef\xbb\xbf" else (b"", b)


# ── import 바꾸기 ─────────────────────────────────────────────────────
def _alias(a):
    return a.name + (f" as {a.asname}" if a.asname else "")


def _in_try(tree):
    """오류를 무시할 수 있는 try 안에 있는 노드 id 집합."""
    out = set()
    for t in ast.walk(tree):
        if isinstance(t, (ast.Try, getattr(ast, "TryStar", ast.Try))) and any(
                h.type is None or re.search(r"Exception|ImportError|ModuleNotFound", ast.dump(h.type)) for h in t.handlers):
            for x in t.body:
                out |= {id(n) for n in ast.walk(x)}
    return out


def _const(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _is_import_call(n):
    if not isinstance(n, ast.Call) or not n.args:
        return ""
    f = n.func
    if isinstance(f, ast.Name) and f.id in ("__import__", "import_module"):
        return f.id
    return "import_module" if isinstance(f, ast.Attribute) and f.attr == "import_module" else ""


def rewrite(rel, body):
    """본문에서 옮길 모듈을 부르는 import만 새 경로로. 반환 (새 본문, [(줄, 예전, 새것, 무시되는 try 안인지)])."""
    tree = ast.parse(body)
    lines = body.split(b"\n")
    start = [0]
    for ln in lines:
        start.append(start[-1] + len(ln) + 1)
    span = lambda n: (start[n.lineno - 1] + n.col_offset, start[n.end_lineno - 1] + n.end_col_offset)  # noqa: E731
    tried, edits = _in_try(tree), []
    for n in ast.walk(tree):
        if isinstance(n, ast.Import) and any(a.name in MOVE for a in n.names):
            s, e = span(n)
            new = "; ".join(f"from {MOVE[a.name]} import {_alias(a)}" if a.name in MOVE else f"import {_alias(a)}" for a in n.names)
            edits.append((s, e, new.encode(), n))
        elif isinstance(n, ast.ImportFrom) and n.level == 0 and n.module in MOVE:
            s, e = span(n)
            m = re.match(rb"from\s+(%s)(?=\s)" % n.module.encode(), body[s:e])
            if not m:
                raise Stop(f"{rel}:{n.lineno} import 모양을 알아보지 못했습니다")
            edits.append((s + m.start(1), s + m.end(1), f"{MOVE[n.module]}.{n.module}".encode(), n))
        elif _is_import_call(n):
            v = _const(n.args[0])
            if v in MOVE:
                s, e = span(n.args[0])
                if _is_import_call(n) == "__import__":
                    if len(n.args) > 1 or n.keywords:
                        raise Stop(f"{rel}:{n.lineno} 처음 보는 __import__ 모양입니다")
                    new = f'"{MOVE[v]}.{v}", fromlist=["{v}"]'
                else:
                    new = f'"{MOVE[v]}.{v}"'
                edits.append((s, e, new.encode(), n))
    out, log = body, []
    for s, e, new, n in sorted(edits, key=lambda x: -x[0]):
        a, b = body.rfind(b"\n", 0, s) + 1, body.find(b"\n", e)
        b = len(body) if b < 0 else b
        old_line = b" ".join(body[a:b].split()).decode("utf-8")
        new_line = b" ".join((body[a:s] + new + body[e:b]).split()).decode("utf-8")
        log.append((n.lineno, old_line, new_line, id(n) in tried))
        out = out[:s] + new + out[e:]
    return out, log[::-1]


class _Norm(ast.NodeTransformer):
    """새 import를 예전 모양으로 되돌린 나무 — 예전 나무와 똑같으면 import 경로 말고는 아무것도 안 바뀐 것이다."""

    def visit_Import(self, n):
        return [ast.Import([a]) for a in n.names]

    def visit_ImportFrom(self, n):
        if n.level == 0 and n.module in GROUPS and len(n.names) == 1 and MOVE.get(n.names[0].name) == n.module:
            return [ast.Import([n.names[0]])]
        p, _, m = (n.module or "").partition(".")
        if n.level == 0 and MOVE.get(m) == p:
            n.module = m
        return n

    def visit_Call(self, n):
        self.generic_visit(n)
        v = _const(n.args[0]) if _is_import_call(n) else None
        p, _, m = (v or "").partition(".")
        if v and MOVE.get(m) == p:
            n.args[0] = ast.Constant(m)
            if _is_import_call(n) == "__import__":
                n.keywords = []
        return n


def same_code(old, new):
    return ast.dump(_Norm().visit(ast.parse(old))) == ast.dump(_Norm().visit(ast.parse(new)))


def old_refs(rel, body):
    """본문에 남은 예전 import — [(줄, 글)]."""
    out = []
    for n in ast.walk(ast.parse(body)):
        bad = (isinstance(n, ast.Import) and any(a.name.split(".")[0] in MOVE for a in n.names)
               or isinstance(n, ast.ImportFrom) and n.level == 0 and (n.module or "").split(".")[0] in MOVE
               or bool(_is_import_call(n)) and (_const(n.args[0]) or "").split(".")[0] in MOVE)
        if bad:
            out.append((n.lineno, body.split(b"\n")[n.lineno - 1].strip().decode("utf-8")))
    return out


def text_refs(rel, body):
    """모듈 이름·파일 이름을 글자로 적은 곳 — 해설(독스트링·주석)은 빼고 [(줄, 글자, 분류)]. 분류 '?' = 처음 보는 것."""
    if rel in SKIP_TEXT:
        return []
    tree, doc, call, out = ast.parse(body), set(), set(), []
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body \
                and isinstance(n.body[0], ast.Expr):
            doc.add(id(n.body[0].value))
        if _is_import_call(n):
            call |= {id(x) for x in ast.walk(n) if x is not n.func}
    for n in ast.walk(tree):
        v = _const(n)
        if v is None or id(n) in doc or id(n) in call:
            continue
        done = v.rpartition("/")[0] in GROUPS and MOVE.get(v.rpartition("/")[2][:-3]) == v.rpartition("/")[0]
        if done or not (v in MOVE or RX_PATH.search(v) or RX_CODE.search(v) or RX_DOTTED.match(v)):
            continue
        kind = "그대로(예전 버전을 읽는 도구)" if (rel, v) in KEEP else "그대로(이름만 같은 자료 키)" if v in DATA_KEYS else "?"
        out.append((n.lineno, v, kind))
    return out


# ── 계획 ──────────────────────────────────────────────────────────────
def new_path(rel):
    return f"{MOVE[rel[:-3]]}/{rel}" if "/" not in rel and rel[:-3] in MOVE else rel


def make_plan(root):
    """읽기만 한다. {"files": {예전 경로: {"new", "old_sha", "data", "log"}}, "init": [...], "fixes", "refs", "stop"}"""
    files, stop, refs, fixed = {}, [], [], []
    have = py_files(root)
    top = {f[:-3] for f in have if "/" not in f}
    for m in sorted(top - set(MOVE) - STAY):
        stop.append(f"최상위에 목록에 없는 파일이 있습니다: {m}.py (새로 생긴 파일이면 어느 폴더로 보낼지 정해야 합니다)")
    for m in sorted((STAY - {"stall_check", "reorganize"}) - top):
        stop.append(f"있어야 할 파일이 없습니다: {m}.py")
    for m, g in sorted(MOVE.items()):
        moved = f"{g}/{m}.py" in have
        if m in top and moved:
            stop.append(f"같은 파일이 두 곳에 있습니다: {m}.py · {g}/{m}.py")
        elif m not in top and not moved:
            stop.append(f"있어야 할 파일이 없습니다: {m}.py")
    for rel in have:
        raw = read(os.path.join(root, rel))
        bom, body = split(raw)
        try:
            if b"\r" in body.replace(b"\r\n", b"\n"):
                raise Stop("줄바꿈 문자가 이상합니다")
            fixed_body = body
            for f, a, b in FIXES:
                if rel not in (f, new_path(f)):
                    continue
                a, b = a.encode(), b.encode()
                if fixed_body.count(b) == 1:
                    continue                                     # 이미 바뀜
                if fixed_body.count(a) != 1:
                    raise Stop(f"경로 글자를 찾지 못했습니다(내용이 바뀐 듯): {a.decode()[:70]}")
                fixed_body = fixed_body.replace(a, b)
                fixed.append((f, a.decode().strip(), b.decode().strip()))
            out, log = rewrite(rel, fixed_body)
            if not same_code(fixed_body, out):
                raise Stop("import 말고 다른 것이 바뀌었습니다")
            left = old_refs(rel, out)
            if left:
                raise Stop(f"예전 import가 남았습니다: {left[:3]}")
            if "/" not in rel and rel[:-3] in MOVE:              # 옮기는 파일이 자기 위치(__file__)를 쓰면 아는 것만 허용
                n_file = sum(isinstance(n, ast.Name) and n.id == "__file__" for n in ast.walk(ast.parse(out)))
                if n_file != sum(b.count("__file__") for f, _a, b in FIXES if f == rel):
                    raise Stop("자기 위치(__file__)를 쓰는 코드가 새로 생겼습니다")
            for ln, v, kind in text_refs(rel, out):
                refs.append((rel, ln, v, kind))
                if kind == "?":
                    raise Stop(f"{ln}줄에 처음 보는 경로 글자가 있습니다: {v[:80]!r}")
        except (Stop, SyntaxError, UnicodeDecodeError) as e:
            stop.append(f"{rel}: {e}")
            continue
        files[rel] = {"new": new_path(rel), "old_sha": sha(raw), "data": bom + out, "log": log, "changed": out != body}
    init = [f"{g}/__init__.py" for g in GROUPS if not os.path.exists(os.path.join(root, g, "__init__.py"))]
    return {"files": files, "init": init, "fixes": fixed, "refs": refs, "stop": stop}


def report(plan):
    fs = plan["files"]
    moves = [(r, f["new"]) for r, f in fs.items() if f["new"] != r]
    edits = [(r, x) for r, f in fs.items() for x in f["log"]]
    tried = [(r, x) for r, x in edits if x[3]]
    out = ["[1] 옮길 파일 %d개" % len(moves)] + [f"  {a}  →  {b}" for a, b in sorted(moves, key=lambda x: x[1])]
    out += ["", "[2] 새로 만드는 빈 __init__.py %d개" % len(plan["init"])] + ["  " + x for x in plan["init"]]
    out += ["", "[3] 경로 글자 수정 %d곳" % len(plan["fixes"])] + [f"  {f}\n    - {a}\n    + {b}" for f, a, b in plan["fixes"]]
    out += ["", "[4] 오류를 무시하는 try 안의 import %d곳(따로 검사)" % len(tried)] + [f"  {r}:{x[0]}  {x[2]}" for r, x in tried]
    out += ["", "[5] 이름은 같지만 바꾸지 않는 글자 %d곳" % len(plan["refs"])] + [f"  {r}:{n}  {v[:60]!r}  {k}" for r, n, v, k in plan["refs"]]
    out += ["", "[6] import 변경 전체 %d곳 · 파일 %d개" % (len(edits), len({r for r, _x in edits}))]
    for r, x in edits:
        out += [f"  {r}:{x[0]}", f"    - {x[1]}", f"    + {x[2]}"]
    summary = (f"옮길 파일 {len(moves)}개 · import 변경 {len(edits)}곳(파일 {len({r for r, _x in edits})}개, 그중 오류를 무시하는 곳 {len(tried)}) · "
               f"경로 글자 {len(plan['fixes'])}곳 · 새 __init__.py {len(plan['init'])}개")
    return summary, "\n".join(out) + "\n"


# ── 임시 폴더 검사 ────────────────────────────────────────────────────
_PROBE = r'''
import ast, importlib, json, os, sys
root, names = sys.argv[1], json.loads(sys.stdin.read())
sys.path.insert(0, root); os.chdir(root)
bad, attr = {}, []
for n in names["mods"]:
    try:
        importlib.import_module(n)
    except BaseException as e:
        bad[n] = f"{type(e).__name__}: {e}"
for m, x, where in names["names"]:               # from 폴더.모듈 import 이름 — 그 이름이 정말 있는지(오류를 무시하는 곳 포함)
    try:
        if not hasattr(importlib.import_module(m), x):
            attr.append([where, m, x])
    except BaseException:
        attr.append([where, m, x])
sys.stdout.write("\n@@" + json.dumps([bad, attr]))
sys.stdout.flush(); os._exit(0)
'''


def _probe(root):
    mods, names = [], []
    for rel in py_files(root):
        body = split(read(os.path.join(root, rel)))[1]
        game = not (rel.startswith("tools/") or "/test_" in rel or rel in ("reorganize.py", "stall_check.py", "main.py"))
        if game:
            mods.append(rel[:-3].replace("/", ".").replace(".__init__", ""))
        for n in ast.walk(ast.parse(body)):
            if isinstance(n, ast.ImportFrom) and n.level == 0:
                p, _, m = (n.module or "").partition(".")
                old = MOVE.get(n.module)
                if old or MOVE.get(m) == p:
                    names += [[n.module, a.name, f"{rel}:{n.lineno}"] for a in n.names if a.name != "*"]
                elif n.module in GROUPS:
                    names += [[f"{n.module}.{a.name}", "__name__", f"{rel}:{n.lineno}"] for a in n.names]
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    r = subprocess.run([sys.executable, "-c", _PROBE, root], input=json.dumps({"mods": mods, "names": names}), text=True,
                       encoding="utf-8", capture_output=True, env=env)
    if "\n@@" not in r.stdout:
        raise Stop("불러오기 검사가 끝나지 않았습니다: " + (r.stderr or r.stdout)[-400:])
    bad, attr = json.loads(r.stdout.rsplit("\n@@", 1)[1])
    return bad, {(w.split(":")[0], m.split(".")[-1], x) for w, m, x in attr}, len(mods), len(names)


def _copy_code(dst):
    """게임 코드만 임시 폴더로(세이브·.git 제외)."""
    for d, ds, fs in os.walk(ROOT):
        ds[:] = [x for x in ds if x not in SKIP_DIRS and not x.startswith(".") and not (d == ROOT and x.upper() == "DB")]
        for f in fs:
            if f.endswith((".py", ".json", ".jsonl", ".example")):
                t = os.path.join(dst, os.path.relpath(os.path.join(d, f), ROOT))
                os.makedirs(os.path.dirname(t), exist_ok=True)
                shutil.copyfile(os.path.join(d, f), t)


def _put(root, plan):
    for rel, f in plan["files"].items():
        if f["new"] != rel or f["changed"]:
            write(os.path.join(root, f["new"]), f["data"])
    for x in plan["init"]:
        write(os.path.join(root, x), b"")
    for rel, f in plan["files"].items():
        if f["new"] != rel:
            os.remove(os.path.join(root, rel))


def stage_test(plan):
    """임시 폴더에 정리 전·후를 만들어 전부 불러와 본다. 정리 뒤에만 실패하는 것이 하나라도 있으면 멈춘다."""
    tmp = tempfile.mkdtemp(prefix="tidy_")
    try:
        a, b = os.path.join(tmp, "before"), os.path.join(tmp, "after")
        _copy_code(a)
        _copy_code(b)
        _put(b, plan)
        for rel in py_files(b):
            compile(read(os.path.join(b, rel)), rel, "exec")
        bad0, attr0, _n, _m = _probe(a)
        bad1, attr1, n, m = _probe(b)
        old = set(bad0)
        new = {k: v for k, v in bad1.items() if k.split(".")[-1] not in {x.split(".")[-1] for x in old}}
        moved = {(new_path(w), x, y) for w, x, y in attr0}
        worse = sorted(attr1 - moved)
        if new or worse:
            raise Stop(f"정리 뒤에만 실패합니다: {list(new.items())[:5]} {worse[:5]}")
        print(f"  임시 폴더 검사 통과 — 구문 {len(py_files(b))}개 · 모듈 불러오기 {n}개 · 가져오는 이름 {m}개"
              + (f" (정리 전부터 실패하던 것 {len(bad0)}+{len(attr0)}개는 그대로)" if bad0 or attr0 else ""))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ── 백업 · 적용 · 복구 ────────────────────────────────────────────────
def backup():
    dst = f"{ROOT}_backup_{time.strftime('%Y%m%d_%H%M%S')}"
    todo = []
    for d, ds, fs in os.walk(ROOT):
        ds[:] = [x for x in ds if x != "__pycache__"]
        todo += [os.path.relpath(os.path.join(d, f), ROOT) for f in fs]
        for x in ds:
            os.makedirs(os.path.join(dst, os.path.relpath(os.path.join(d, x), ROOT)), exist_ok=True)
    size = sum(os.path.getsize(os.path.join(ROOT, f)) for f in todo)
    if shutil.disk_usage(os.path.dirname(ROOT)).free < size * 1.1 + (200 << 20):
        raise Stop(f"백업할 공간이 모자랍니다(필요 {size / 1e9:.1f}GB)")
    print(f"  백업 중: {dst}  ({len(todo)}개, {size / 1e6:.0f}MB)")
    sums = {}
    for f in todo:
        t = os.path.join(dst, f)
        os.makedirs(os.path.dirname(t), exist_ok=True)
        shutil.copy2(os.path.join(ROOT, f), t)
        sums[f.replace(os.sep, "/")] = file_sha(t)
        if file_sha(os.path.join(ROOT, f)) != sums[f.replace(os.sep, "/")]:
            raise Stop(f"백업이 원본과 다릅니다(게임이 켜져 있으면 끄세요): {f}")
    with open(dst + "_hashes.json", "w", encoding="utf-8") as fp:
        json.dump(sums, fp, ensure_ascii=False, indent=0)
    print("  백업 확인 완료 — 원본과 해시 일치")
    return dst, sums


def do_restore(st, force=False):
    """적용 때 옮기거나 고친 .py만 백업에서 되돌린다."""
    bak = st["backup"]
    edited = [n for n, h in st["after"].items() if not os.path.exists(os.path.join(ROOT, n)) or file_sha(os.path.join(ROOT, n)) != h]
    if edited and not force:
        raise Stop("정리한 뒤에 고친 파일이 있습니다. 복구하면 그 수정이 사라집니다:\n    " + "\n    ".join(edited[:20])
                   + "\n  그래도 되돌리려면: python %s --restore --force (고친 파일은 백업 폴더 옆에 따로 남깁니다)" % SELF)
    for r, h in st["before"].items():
        if file_sha(os.path.join(bak, r)) != h:
            raise Stop(f"백업 파일이 손상됐습니다: {r}")
    side = bak + "_edited_after"
    for n in edited:
        if os.path.exists(os.path.join(ROOT, n)):
            write(os.path.join(side, n), read(os.path.join(ROOT, n)))
    for r in st["before"]:
        write(os.path.join(ROOT, r), read(os.path.join(bak, r)))
    for n in st["after"]:
        if n not in st["before"] and os.path.exists(os.path.join(ROOT, n)):
            os.remove(os.path.join(ROOT, n))
    for g in GROUPS:
        p = os.path.join(ROOT, g)
        if os.path.isdir(p) and all(x == "__pycache__" for x in os.listdir(p)):
            shutil.rmtree(p)
    bad = [r for r, h in st["before"].items() if file_sha(os.path.join(ROOT, r)) != h]
    if bad:
        raise Stop(f"복구 뒤 해시가 다릅니다: {bad[:5]} — 백업 폴더에서 직접 복사하세요: {bak}")
    if os.path.exists(os.path.join(ROOT, STATE)):
        os.remove(os.path.join(ROOT, STATE))
    print(f"복구 완료 — 파일 {len(st['before'])}개가 정리 전과 해시까지 같습니다." + (f" 고친 파일 보관: {side}" if edited else ""))


def apply(plan):
    if not any(f["new"] != r or f["changed"] for r, f in plan["files"].items()) and not plan["init"]:
        print("이미 정리돼 있습니다 — 바꿀 것이 없습니다.")
        return
    if os.path.exists(os.path.join(ROOT, STATE)):
        raise Stop("이미 한 번 적용했습니다(tidy_state.json). 되돌리려면 --restore, 점검은 --check")
    print("1) 임시 폴더에서 먼저 검사합니다")
    stage_test(plan)
    print("2) 전체 백업")
    bak, sums = backup()
    touched = {r: f for r, f in plan["files"].items() if f["new"] != r or f["changed"]}
    st = {"backup": bak, "before": {r: f["old_sha"] for r, f in touched.items()},
          "after": dict({f["new"]: sha(f["data"]) for f in touched.values()}, **{x: sha(b"") for x in plan["init"]})}
    late = [r for r, f in plan["files"].items() if sums.get(r) != f["old_sha"]]
    if late:
        raise Stop(f"검사하는 동안 파일이 바뀌었습니다: {late[:5]}")
    with open(os.path.join(ROOT, STATE), "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=0)
    print("3) 적용")
    try:
        _put(ROOT, plan)
        bad = [n for n, h in st["after"].items() if file_sha(os.path.join(ROOT, n)) != h]
        moved = {r for r, f in touched.items() if f["new"] != r}
        other = [f for f, h in sums.items() if f not in st["before"] and f not in (STATE, SELF)
                 and (not os.path.exists(os.path.join(ROOT, f)) or file_sha(os.path.join(ROOT, f)) != h)]
        again = make_plan(ROOT)
        if bad or other or again["stop"] or any(os.path.exists(os.path.join(ROOT, r)) for r in moved) \
                or any(f["changed"] for f in again["files"].values()):
            raise Stop(f"적용 뒤 확인 실패: {bad[:3]} {other[:3]} {again['stop'][:3]}")
    except BaseException as e:
        print(f"실패 — 원래대로 되돌립니다: {e}")
        do_restore(st, force=True)
        raise Stop("적용하지 않았습니다(원본 그대로)")
    print(f"완료 — 옮긴 파일 {len(moved)}개, 자리만 두고 연결만 고친 파일 {len(touched) - len(moved)}개, 그 밖의 파일(세이브 포함) {len(sums) - len(touched)}개는 해시 그대로")
    print(f"백업: {bak}\n되돌리기: python {SELF} --restore")


def relink():
    """정리 뒤에 예전 구조로 된 파일을 덮어썼을 때 — 최상위에 놓인 옮길 파일은 (방금 받은 최신본으로 보고) 제 폴더에 넣고,
    예전 import만 새 경로로 잇는다. 바꾸기 전 파일은 tidy_relink_날짜/ 에 남긴다."""
    side = os.path.join(ROOT, f"tidy_relink_{time.strftime('%Y%m%d_%H%M%S')}")
    both = [f"{m}.py" for m, g in sorted(MOVE.items()) if all(os.path.exists(os.path.join(ROOT, *x)) for x in ((f"{m}.py",), (g, f"{m}.py")))]
    keep = {n: read(os.path.join(ROOT, n)) for n in [new_path(f) for f in both]}
    plan = make_plan(ROOT)
    stop = [s for s in plan["stop"] if not s.startswith("같은 파일이 두 곳에")]
    if stop:
        raise Stop("예상과 다른 것이 있어 고치지 않습니다:\n    " + "\n    ".join(stop))
    todo = {r: f for r, f in plan["files"].items() if (f["new"] != r or f["changed"]) and r not in keep}
    if not todo:
        print("이을 것이 없습니다 — 예전 경로 0곳")
        return
    for n, b in keep.items():
        write(os.path.join(side, n), b)
    for r, f in todo.items():
        write(os.path.join(side, r), read(os.path.join(ROOT, r)))
        write(os.path.join(ROOT, f["new"]), f["data"])
        if f["new"] != r:
            os.remove(os.path.join(ROOT, r))
        print(f"  {r}" + (f"  →  {f['new']}" if f["new"] != r else "") + f"  (import {len(f['log'])}곳)")
    print(f"완료 — {len(todo)}개. 바꾸기 전 파일: {os.path.basename(side)}")


def check(plan):
    old = [(r, x) for r, f in plan["files"].items() for x in f["log"]]
    stray = [r for r, f in plan["files"].items() if f["new"] != r]
    for s in plan["stop"] + [f"옮겨야 할 파일이 최상위에 있습니다: {r}" for r in stray] + [f"예전 경로 import: {r}:{x[0]}  {x[1]}" for r, x in old]:
        print("  " + s)
    print("점검 결과: " + ("문제 있음" if plan["stop"] or old or stray else "예전 경로 0곳 — 정상"))
    return 1 if plan["stop"] or old or stray else 0


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    args = set(sys.argv[1:])
    if args - {"--apply", "--restore", "--check", "--relink", "--force"}:
        print(__doc__)
        return 2
    try:
        if "--restore" in args:
            if not os.path.exists(os.path.join(ROOT, STATE)):
                raise Stop("적용한 기록(tidy_state.json)이 없습니다")
            with open(os.path.join(ROOT, STATE), encoding="utf-8") as f:
                do_restore(json.load(f), "--force" in args)
            return 0
        if "--relink" in args:
            relink()
            return check(make_plan(ROOT))
        plan = make_plan(ROOT)
        if "--check" in args:
            return check(plan)
        summary, text = report(plan)
        if "--apply" not in args:
            with open(os.path.join(ROOT, PREVIEW), "w", encoding="utf-8") as f:
                f.write(summary + "\n\n" + ("[멈춤 사유]\n  " + "\n  ".join(plan["stop"]) + "\n\n" if plan["stop"] else "") + text)
        print(summary)
        if plan["stop"]:
            print("예상과 다른 것이 있어 적용하지 않습니다:")
            for s in plan["stop"]:
                print("  - " + s)
            return 1
        if "--apply" in args:
            apply(plan)
        else:
            print(f"미리보기입니다 — 아무것도 옮기지 않았습니다. 전체 목록: {PREVIEW}\n실제 적용: python {SELF} --apply")
        return 0
    except Stop as e:
        print(f"중단: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
