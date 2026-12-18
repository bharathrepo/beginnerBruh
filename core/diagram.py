"""Graphviz DOT generation: neutral slate palette, one blue accent."""
from __future__ import annotations

import os
from .parser import Project, bfs

INK, LINE, MUTED, ACCENT = "#0F172A", "#CBD5E1", "#64748B", "#2563EB"
FILLS = {"function": "#FFFFFF", "method": "#FFFFFF", "class": "#EEF2F7",
         "module": "#FFFFFF", "block": "#F8FAFC"}


def _q(s):
    return s.replace("\\", "\\\\").replace('"', '\\"')


def _nid(cid):
    return '"' + _q(cid) + '"'


def _label(c):
    if c.kind == "module":
        return f"{os.path.basename(c.file)} (script)"
    if c.parent:
        return f"{c.parent.split('.')[-1]}.{c.name}"
    return c.name


def build_dot(project: Project, root=None, depth=4, max_nodes=60, rankdir="LR", numbers=None):
    if root:
        ids = bfs(project, root, depth)
    else:
        deg = {}
        for a, b in project.edges:
            deg[a] = deg.get(a, 0) + 1
            deg[b] = deg.get(b, 0) + 1
        ids = sorted(deg, key=lambda x: -deg[x])
    truncated = len(ids) > max_nodes
    ids = ids[:max_nodes]
    keep = set(ids)

    out = ["digraph G {", f"rankdir={rankdir};", 'bgcolor="white";', "pad=0.3; nodesep=0.35; ranksep=0.7;",
           f'node [shape=box, style="rounded,filled", fillcolor="#FFFFFF", color="{LINE}", '
           f'fontname="Helvetica", fontsize=11, fontcolor="{INK}", penwidth=1.2, margin="0.18,0.10"];',
           f'edge [color="#94A3B8", arrowsize=0.6, penwidth=1.1, fontname="Helvetica", fontsize=10];']
    by_file = {}
    for i in ids:
        by_file.setdefault(project.chunks[i].file, []).append(i)
    for n, (f, members) in enumerate(by_file.items()):
        out.append(f'subgraph cluster_{n} {{ label="{_q(os.path.basename(f))}"; labeljust="l"; '
                   f'fontname="Helvetica"; fontsize=11; fontcolor="{MUTED}"; style="rounded,filled"; '
                   f'fillcolor="#F8FAFC"; color="#E2E8F0"; margin=14;')
        for i in members:
            c = project.chunks[i]
            if i == root:
                attrs = f'fillcolor="{INK}", fontcolor="#FFFFFF", color="{INK}"'
            elif c.kind == "module":
                attrs = f'fillcolor="{FILLS["module"]}", style="rounded,filled,dashed"'
            else:
                attrs = f'fillcolor="{FILLS.get(c.kind, "#FFFFFF")}"'
            out.append(f'{_nid(i)} [label="{_q(_label(c))}", {attrs}, '
                       f'tooltip="{_q(c.id)} (line {c.lineno})"];')
        out.append("}")
    for a, b in project.edges:
        if a in keep and b in keep:
            n = (numbers or {}).get((a, b))
            if n:
                out.append(f'{_nid(a)} -> {_nid(b)} [label=" {n} ", fontcolor="{ACCENT}", '
                           f'color="{ACCENT}", penwidth=1.4];')
            else:
                out.append(f"{_nid(a)} -> {_nid(b)};")
    out.append("}")
    return "\n".join(out), truncated


def build_file_dot(project: Project):
    out = ["digraph F {", "rankdir=LR;", 'bgcolor="white";', "pad=0.3; nodesep=0.4; ranksep=0.8;",
           f'node [shape=box, style="rounded,filled", fillcolor="#FFFFFF", color="{LINE}", '
           f'fontname="Helvetica", fontsize=11, fontcolor="{INK}", penwidth=1.2, margin="0.2,0.12"];',
           f'edge [color="#94A3B8", arrowsize=0.6, fontname="Helvetica", fontsize=9, fontcolor="{MUTED}"];']
    for f in project.files:
        out.append(f'"{_q(f)}" [label="{_q(os.path.basename(f))}"];')
    for a, b in project.file_deps:
        out.append(f'"{_q(a)}" -> "{_q(b)}" [label=" imports "];')
    out.append("}")
    return "\n".join(out)
