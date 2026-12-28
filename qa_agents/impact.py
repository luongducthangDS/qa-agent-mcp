"""Static impact analysis: unified diff -> changed functions -> pytest tests that reach them.

Call graph is built with `ast` by short name (over-approximation: any function with the called name is a
callee). Over-selecting is safe; under-selecting is the failure we measure in eval (safety recall).
"""
from __future__ import annotations

import ast
import re
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path

HTTP_VERBS = {"get", "post", "put", "patch", "delete"}
SKIP_DIRS = {".venv", "venv", "__pycache__", ".git", "node_modules"}


@dataclass
class Fn:
    qname: str            # "shop/cart.py::Cart.add"
    file: str             # path relative to the app root, posix
    start: int
    end: int
    calls: set[str]       # short names called (f(), obj.f(), Class())
    reads: set[str]       # names loaded (for module-level constants)
    strings: set[str]     # string literals (test -> HTTP route links)
    params: list[str]
    is_test: bool = False
    autouse: bool = False

    @property
    def short(self) -> str:
        return self.qname.split("::")[1].split(".")[-1]


def _decorator_name(d) -> str:
    f = d.func if isinstance(d, ast.Call) else d
    return f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")


def index_file(path: Path, rel: str) -> tuple[list[Fn], dict[str, str], list[tuple[int, int, set[str]]], dict[str, tuple[int, int]]]:
    """-> functions, route -> handler qname, module-level assignments (start, end, names), class ranges."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    fns, routes, assigns, classes = [], {}, [], {}
    in_tests = rel.startswith("tests/") or "/tests/" in rel

    def visit(node, prefix: str):
        for n in ast.iter_child_nodes(node):
            if isinstance(n, ast.ClassDef):
                classes[prefix + n.name] = (n.lineno, n.end_lineno)
                visit(n, prefix + n.name + ".")
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                calls, reads, strings = set(), set(), set()
                for x in ast.walk(n):
                    if isinstance(x, ast.Call):
                        calls.add(x.func.attr if isinstance(x.func, ast.Attribute) else getattr(x.func, "id", ""))
                    elif isinstance(x, ast.Name) and isinstance(x.ctx, ast.Load):
                        reads.add(x.id)
                    elif isinstance(x, ast.Constant) and isinstance(x.value, str):
                        strings.add(x.value)
                start = min([d.lineno for d in n.decorator_list] + [n.lineno])
                autouse = any(isinstance(d, ast.Call) and any(k.arg == "autouse" and getattr(k.value, "value", False)
                                                                for k in d.keywords) for d in n.decorator_list)
                fn = Fn(f"{rel}::{prefix}{n.name}", rel, start, n.end_lineno, calls - {""}, reads, strings,
                        [a.arg for a in n.args.args],
                        is_test=in_tests and n.name.startswith("test") and (not prefix or prefix.startswith("Test")),
                        autouse=autouse)
                fns.append(fn)
                for d in n.decorator_list:  # @app.post("/checkout")
                    if (_decorator_name(d) in HTTP_VERBS and isinstance(d, ast.Call) and d.args
                            and isinstance(d.args[0], ast.Constant) and isinstance(d.args[0].value, str)):
                        routes[d.args[0].value] = fn.qname
            elif not prefix and isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                targets = n.targets if isinstance(n, ast.Assign) else [n.target]
                assigns.append((n.lineno, n.end_lineno, {t.id for t in targets if isinstance(t, ast.Name)}))

    visit(tree, "")
    if tree.body and isinstance(tree.body[0], ast.Expr) and isinstance(getattr(tree.body[0], "value", None), ast.Constant):
        assigns.append((tree.body[0].lineno, tree.body[0].end_lineno, set()))  # module docstring: affects nothing
    return fns, routes, assigns, classes


class Index:
    def __init__(self, app_root: Path):
        self.root = Path(app_root)
        self.fns: dict[str, Fn] = {}
        self.routes: dict[str, str] = {}
        self.assigns: dict[str, list] = {}
        self.classes: dict[str, dict] = {}
        self.files: set[str] = set()
        self.broken: set[str] = set()
        for p in sorted(self.root.rglob("*.py")):
            if SKIP_DIRS & set(p.relative_to(self.root).parts):
                continue
            rel = p.relative_to(self.root).as_posix()
            self.files.add(rel)
            try:
                fns, routes, assigns, classes = index_file(p, rel)
            except SyntaxError:
                self.broken.add(rel)
                continue
            self.fns.update({f.qname: f for f in fns})
            self.routes.update(routes)
            self.assigns[rel] = assigns
            self.classes[rel] = classes
        self.by_short: dict[str, set[str]] = defaultdict(set)
        for f in self.fns.values():
            if not f.is_test:
                self.by_short[f.short].add(f.qname)
                cls = f.qname.split("::")[1].rsplit(".", 1)
                if len(cls) == 2 and f.short == "__init__":
                    self.by_short[cls[0].split(".")[-1]].add(f.qname)  # Cart() -> Cart.__init__
        self.fixtures = {f.short: f.qname for f in self.fns.values() if not f.is_test and _is_test_path(f.file)}
        self.autouse = [f.qname for f in self.fns.values() if f.autouse]

    @property
    def tests(self) -> list[Fn]:
        return [f for f in self.fns.values() if f.is_test]

    def edges(self, f: Fn) -> set[str]:
        out = set()
        for name in f.calls:
            out |= self.by_short.get(name, set())
        out |= {self.routes[s] for s in f.strings if s in self.routes}
        if _is_test_path(f.file):  # pytest fixtures arrive as parameters
            out |= {self.fixtures[p] for p in f.params if p in self.fixtures}
        out.discard(f.qname)
        return out


def _is_test_path(rel: str) -> bool:
    return rel.startswith("tests/") or "/tests/" in rel or Path(rel).name == "conftest.py"


def nodeid(f: Fn) -> str:
    file, name = f.qname.split("::")
    return f"{file}::{name.replace('.', '::')}"  # TestX.test_y -> TestX::test_y


# ------------------------------------------------------------------ diff

def parse_diff(diff: str) -> dict[str, set[int]]:
    """-> {path in new tree: touched new-file line numbers}. Deleted files map to {-1}.
    ponytail: a pure deletion is anchored to the new-file line where it happened."""
    files: dict[str, set[int]] = {}
    cur, old, line = None, None, 0
    for raw in diff.splitlines():
        if raw.startswith("--- "):
            old = raw[4:].strip()
            old = old[2:] if old.startswith("a/") else old
        elif raw.startswith("+++ "):
            new = raw[4:].strip()
            if new == "/dev/null":
                cur = old
                files.setdefault(cur, set()).add(-1)
            else:
                cur = new[2:] if new.startswith("b/") else new
                files.setdefault(cur, set())
        elif raw.startswith("@@"):
            m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", raw)
            line = int(m.group(1)) if m else 0
        elif cur is None or raw.startswith("diff --git"):
            continue
        elif raw.startswith("+"):
            files[cur].add(line)
            line += 1
        elif raw.startswith("-"):
            files[cur].add(max(line, 1))
        elif raw.startswith(" "):
            line += 1
    return files


# ------------------------------------------------------------------ analysis

@dataclass
class Impact:
    changed_files: list[str]
    outside_app: list[str]
    changed_fns: list[str]
    direct: dict[str, str] = field(default_factory=dict)        # nodeid -> reason
    integration: dict[str, str] = field(default_factory=dict)   # nodeid -> reason
    select_all: str = ""                                        # non-empty = reason everything was selected
    untested: list[str] = field(default_factory=list)           # changed source functions no test reaches
    total_tests: int = 0

    @property
    def selected(self) -> list[str]:
        return sorted({**self.direct, **self.integration})


def _fns_at(idx: Index, rel: str, line: int) -> set[str]:
    hits = [f for f in idx.fns.values() if f.file == rel and f.start <= line <= f.end]
    if hits:
        return {min(hits, key=lambda f: f.end - f.start).qname}
    for cls, (s, e) in idx.classes.get(rel, {}).items():  # class body outside methods -> every method
        if s <= line <= e:
            return {q for q, f in idx.fns.items() if f.file == rel and q.split("::")[1].startswith(cls + ".")}
    for s, e, names in idx.assigns.get(rel, []):  # module constant -> every function reading it
        if s <= line <= e:
            return {q for q, f in idx.fns.items() if f.reads & names}
    return {q for q, f in idx.fns.items() if f.file == rel}  # imports / other module code -> whole module


def analyze(diff: str, app_root: Path, prefix: str = "") -> Impact:
    """prefix: path of the app root inside the repo as it appears in the diff, e.g. 'demo-shop/'."""
    idx = Index(app_root)
    touched = parse_diff(diff)
    inside = {p[len(prefix):]: lines for p, lines in touched.items() if p.startswith(prefix)}
    imp = Impact(sorted(inside), sorted(p for p in touched if not p.startswith(prefix)), [],
                 total_tests=len(idx.tests))
    changed: set[str] = set()
    for rel, lines in inside.items():
        if not rel.endswith(".py"):
            if rel.endswith((".toml", ".ini", ".cfg", "requirements.txt")):
                imp.select_all = f"config file changed: {rel}"
            continue
        if -1 in lines or rel not in idx.files or rel in idx.broken:
            imp.select_all = f"cannot analyse {rel} (deleted or unparseable)"
            continue
        if Path(rel).name == "conftest.py":
            imp.select_all = f"conftest changed: {rel}"
        for ln in lines:
            changed |= _fns_at(idx, rel, ln)
    imp.changed_fns = sorted(changed)
    tests = idx.tests
    if imp.select_all:
        imp.direct = {nodeid(t): imp.select_all for t in tests}
        return imp

    for t in tests:
        if t.qname in changed:
            imp.direct[nodeid(t)] = "test itself changed"
            continue
        first = idx.edges(t) | set(idx.autouse)
        hit = first & changed
        if hit:
            imp.direct[nodeid(t)] = f"calls changed {_label(sorted(hit)[0])}"
            continue
        parent = {q: None for q in first}  # BFS for a call chain to explain the selection
        queue = deque(first)
        while queue:
            q = queue.popleft()
            if q in changed:
                chain = [q]
                while parent[chain[-1]]:
                    chain.append(parent[chain[-1]])
                imp.integration[nodeid(t)] = "via " + " -> ".join(_label(c) for c in reversed(chain))
                break
            for nxt in idx.edges(idx.fns[q]):
                if nxt not in parent:
                    parent[nxt] = q
                    queue.append(nxt)
    imp.untested = sorted(q for q in changed if not idx.fns[q].is_test and not _is_test_path(idx.fns[q].file)
                          and not _reached_by_any(idx, q, tests))
    return imp


def _reached_by_any(idx: Index, target: str, tests: list[Fn]) -> bool:
    seen, queue = set(), deque(q for t in tests for q in idx.edges(t))
    while queue:
        q = queue.popleft()
        if q == target:
            return True
        if q not in seen:
            seen.add(q)
            queue.extend(idx.edges(idx.fns[q]))
    return False


def _label(qname: str) -> str:
    file, name = qname.split("::")
    return f"{name}() [{file}]"
