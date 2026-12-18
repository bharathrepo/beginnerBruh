"""Structural analysis (no LLM): chunks, call graph, file dependencies."""
from __future__ import annotations

import ast
import os
from dataclasses import dataclass, field

BLOCK_LINES = 80
OVERLAP = 10


@dataclass
class Chunk:
    id: str                 # "file::qualname"
    file: str
    name: str
    kind: str               # function | method | class | module | block
    lineno: int
    end_lineno: int
    code: str
    calls: list = field(default_factory=list)   # (name, via) via: name|self|attr
    doc: str = ""
    parent: str | None = None                   # owning class qualname


@dataclass
class Project:
    files: dict
    chunks: dict = field(default_factory=dict)
    edges: list = field(default_factory=list)       # (caller_id, callee_id)
    file_deps: list = field(default_factory=list)   # (file_a, file_b)
    warnings: list = field(default_factory=list)

    def callees(self, cid):
        return [b for a, b in self.edges if a == cid]

    def callers(self, cid):
        return [a for a, b in self.edges if b == cid]


class _Calls(ast.NodeVisitor):
    def __init__(self):
        self.calls = []

    def visit_Call(self, node):
        f = node.func
        if isinstance(f, ast.Name):
            self.calls.append((f.id, "name"))
        elif isinstance(f, ast.Attribute):
            via = "self" if isinstance(f.value, ast.Name) and f.value.id in ("self", "cls") else "attr"
            self.calls.append((f.attr, via))
        self.generic_visit(node)


def _collect_calls(nodes):
    v = _Calls()
    for n in nodes:
        v.visit(n)
    seen, out = set(), []
    for c in v.calls:
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


def _start(node):
    decos = getattr(node, "decorator_list", [])
    return min([node.lineno] + [d.lineno for d in decos])


def _walk_defs(body, file, lines, prefix, parent, project):
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            qn = prefix + node.name
            s, e = _start(node), node.end_lineno
            project.chunks[f"{file}::{qn}"] = Chunk(
                id=f"{file}::{qn}", file=file, name=node.name,
                kind="method" if parent else "function", lineno=s, end_lineno=e,
                code="\n".join(lines[s - 1:e]), calls=_collect_calls(node.body),
                doc=ast.get_docstring(node) or "", parent=parent)
        elif isinstance(node, ast.ClassDef):
            qn = prefix + node.name
            s, e = _start(node), node.end_lineno
            methods = [n.name for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
            extra = [n for n in node.body if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
            parts = [lines[node.lineno - 1]]
            for n in extra:
                parts.append("\n".join(lines[n.lineno - 1:n.end_lineno]))
            parts.append("    # methods: " + ", ".join(methods))
            project.chunks[f"{file}::{qn}"] = Chunk(
                id=f"{file}::{qn}", file=file, name=node.name, kind="class",
                lineno=s, end_lineno=e, code="\n".join(parts),
                doc=ast.get_docstring(node) or "", parent=parent)
            _walk_defs(node.body, file, lines, qn + ".", qn, project)


def _parse_python(file, src, project):
    tree = ast.parse(src)
    lines = src.splitlines()
    _walk_defs(tree.body, file, lines, "", None, project)

    loose = [n for n in tree.body if not isinstance(
        n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom))]
    if loose:
        code = "\n".join("\n".join(lines[n.lineno - 1:n.end_lineno]) for n in loose)
        project.chunks[f"{file}::<module>"] = Chunk(
            id=f"{file}::<module>", file=file, name="<module>", kind="module",
            lineno=loose[0].lineno, end_lineno=loose[-1].end_lineno,
            code=code, calls=_collect_calls(loose), doc=ast.get_docstring(tree) or "")

    # imports -> file dependencies
    stems = {os.path.splitext(os.path.basename(f))[0]: f for f in project.files}
    for n in ast.walk(tree):
        names = []
        if isinstance(n, ast.Import):
            names = [a.name.split(".")[-1] for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            names = ([n.module.split(".")[-1]] if n.module else []) + [a.name for a in n.names]
        for nm in names:
            tgt = stems.get(nm)
            if tgt and tgt != file and (file, tgt) not in project.file_deps:
                project.file_deps.append((file, tgt))


def _parse_blocks(file, src, project):
    lines = src.splitlines()
    step = BLOCK_LINES - OVERLAP
    for i, start in enumerate(range(0, max(len(lines), 1), step)):
        seg = lines[start:start + BLOCK_LINES]
        if not seg:
            break
        cid = f"{file}::block{i + 1}"
        project.chunks[cid] = Chunk(id=cid, file=file, name=f"block{i + 1}", kind="block",
                                    lineno=start + 1, end_lineno=start + len(seg), code="\n".join(seg))
        if start + BLOCK_LINES >= len(lines):
            break


def _resolve(project):
    chunks = project.chunks
    index = {}
    for c in chunks.values():
        if c.kind in ("function", "method"):
            index.setdefault(c.name, []).append(c.id)
        elif c.kind == "class":
            init = f"{c.file}::{c.name}.__init__"
            index.setdefault(c.name, []).append(init if init in chunks else c.id)

    seen = set()
    for c in chunks.values():
        for name, via in c.calls:
            cands = index.get(name, [])
            if not cands:
                continue
            if via == "attr":
                if len(cands) != 1:        # avoid false links like obj.get()
                    continue
            elif via == "self" and c.parent:
                same = [x for x in cands if chunks[x].parent == c.parent and chunks[x].file == c.file]
                cands = same or cands
            else:
                same = [x for x in cands if chunks[x].file == c.file]
                cands = same or cands
            for t in cands[:3]:
                if t != c.id and (c.id, t) not in seen:
                    seen.add((c.id, t))
                    project.edges.append((c.id, t))


def parse_project(files: dict) -> Project:
    project = Project(files=files)
    for fname, src in files.items():
        if fname.endswith(".py"):
            try:
                _parse_python(fname, src, project)
                continue
            except SyntaxError as e:
                project.warnings.append(f"{fname}: syntax error line {e.lineno}, using plain chunks")
        _parse_blocks(fname, src, project)
    _resolve(project)
    return project


def entry_points(project: Project):
    called = {b for _, b in project.edges}
    out = [c.id for c in project.chunks.values() if c.kind == "module" and project.callees(c.id)]
    out += [c.id for c in project.chunks.values()
            if c.kind in ("function", "method") and c.name in ("main", "run", "app") and c.id not in out]
    out += [c.id for c in project.chunks.values()
            if c.kind in ("function", "method") and c.id not in called and c.id not in out
            and project.callees(c.id)]
    return out


def bfs(project: Project, root: str, depth: int = 4):
    order, seen, frontier = [root], {root}, [root]
    for _ in range(depth):
        nxt = []
        for n in frontier:
            for m in project.callees(n):
                if m not in seen:
                    seen.add(m)
                    order.append(m)
                    nxt.append(m)
        frontier = nxt
    return order
