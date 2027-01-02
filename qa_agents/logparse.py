"""Parse pytest output (`--tb=short`, local or GitHub Actions log) into failures with a root-cause frame."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

TS = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+Z ?")              # GitHub Actions line prefix
HEADER = re.compile(r"^_{3,} (.+?) _{3,}$")
FRAME = re.compile(r"^(\S[^:]*?\.py):(\d+): in (\S+)")
EXC = re.compile(r"^E\s+([A-Za-z_][\w.]*(?:Error|Exception|Exit|Interrupt))\b:?\s*(.*)")
SECTION_END = re.compile(r"^={5,} .*(short test summary|passed|failed|error)", re.I)
LIB = ("site-packages", "/lib/python", "python3", "/Lib/", "contextlib.py")


@dataclass
class Frame:
    file: str
    line: int
    func: str
    code: str = ""   # source line pytest prints under the frame


@dataclass
class Failure:
    test: str                      # node id, e.g. demo-shop/tests/test_cart.py::test_add_item
    exc_type: str
    message: str
    frames: list[Frame] = field(default_factory=list)
    root: Frame | None = None      # innermost frame in application code (not tests, not libraries)
    http_status: int | None = None
    text: str = ""

    @property
    def signature(self) -> str:
        """Crash in app code: exception type + root function (same bug from many tests -> one signature).
        Deliberate `raise` in app code (business rule): the rule may be right and its input wrong, so the app call
        path is part of the identity; the same rule reached through another caller is not enough to link tickets.
        Assertion with no app frame: the root is unknown, so test + message (actual values) is the identity;
        a different bug failing the same test then gets a different signature instead of a false merge."""
        if self.root:  # ponytail: two bugs with the same message, site and call path are still merged
            where = self.root.func
            if self.root.code.startswith("raise "):
                where = ">".join(f.func for f in self.frames if not _is_test(f.file) and not _is_lib(f.file))
            key = f"{self.exc_type}|{self.root.file}|{where}|{re.sub(r'[0-9]+', '#', self.message)[:120]}"
        else:
            test = re.sub(r"\[.*\]$", "", self.test)
            key = f"{self.exc_type}|{test}|{self.message[:200]}"
        return hashlib.sha1(key.encode()).hexdigest()[:10]

    @property
    def location(self) -> str:
        r = self.root or (self.frames[-1] if self.frames else None)
        return f"{r.file}:{r.line} in {r.func}()" if r else "unknown"


def _is_test(path: str) -> bool:
    return "/tests/" in path or path.startswith("tests/") or path.split("/")[-1].startswith("test_")


def _is_lib(path: str) -> bool:
    return any(x.lower() in path.lower() for x in LIB)


def _norm(path: str, workdir_markers=("demo-shop/",)) -> str:
    p = path.replace("\\", "/")
    for m in workdir_markers:  # absolute CI paths -> repo-relative
        if m in p:
            return p[p.index(m):]
    return p


def parse(log: str) -> list[Failure]:
    lines = [TS.sub("", l.rstrip("\r")) for l in log.splitlines()]
    out, cur, in_failures = [], None, False
    for line in lines:
        if re.match(r"^={5,} (FAILURES|ERRORS) ={5,}", line):
            in_failures = True
            continue
        if not in_failures:
            continue
        if SECTION_END.match(line):
            in_failures = False
            cur = None
            continue
        if m := HEADER.match(line):
            name = m.group(1).removeprefix("ERROR at setup of ").removeprefix("ERROR at teardown of ")
            cur = Failure(test=name, exc_type="", message="")
            out.append(cur)
            continue
        if cur is None:
            continue
        cur.text += line + "\n"
        if m := FRAME.match(line):
            cur.frames.append(Frame(_norm(m.group(1)), int(m.group(2)), m.group(3)))
        elif cur.frames and not cur.frames[-1].code and line.startswith("    "):
            cur.frames[-1].code = line.strip()
        elif line.startswith("E ") and not cur.exc_type:
            m = EXC.match(line)
            cur.exc_type, cur.message = (m.group(1).split(".")[-1], m.group(2)) if m else ("AssertionError", line[1:].strip())
            if s := re.search(r"assert (\d{3}) == \d{3}", line):
                cur.http_status = int(s.group(1))
    for f in out:
        app = [fr for fr in f.frames if not _is_test(fr.file) and not _is_lib(fr.file)]
        f.root = app[-1] if app else None
        tests = [fr for fr in f.frames if _is_test(fr.file)]
        if tests:
            f.test = f"{tests[0].file}::{f.test}"
        f.exc_type = f.exc_type or "Failure"
    return out
