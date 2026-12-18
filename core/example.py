"""Example flow: step trace in call order (no LLM) + optional AI walkthrough with sample data."""
from __future__ import annotations

import re
from .parser import Project
from .summarizer import _ask, MAX_CHARS


def label(project: Project, cid):
    c = project.chunks[cid]
    if c.kind == "module":
        return c.file
    if c.kind == "class":
        return c.name
    if c.name == "__init__" and c.parent:
        return c.parent.split(".")[-1] + "()"
    if c.parent:
        return f"{c.parent.split('.')[-1]}.{c.name}()"
    return c.name + "()"


def trace(project: Project, root, max_depth=4, max_steps=40):
    """Depth-first, in source call order. Returns [(n, depth, caller, callee, note)]."""
    steps, expanded = [], {root}

    def walk(cid, depth, stack):
        if depth >= max_depth:
            return
        for callee in project.callees(cid):
            if len(steps) >= max_steps:
                return
            note = "recursive" if callee in stack else ("seen" if callee in expanded else "")
            steps.append((len(steps) + 1, depth + 1, cid, callee, note))
            if not note:
                expanded.add(callee)
                walk(callee, depth + 1, stack | {callee})

    walk(root, 0, {root})
    return steps


def step_numbers(steps):
    nums = {}
    for n, _, a, b, _ in steps:
        nums.setdefault((a, b), n)
    return nums


def _first_sentence(text, limit=140):
    t = " ".join((text or "").split())
    m = re.match(r"(.+?[.!?])(\s|$)", t)
    s = m.group(1) if m else t
    return s if len(s) <= limit else s[:limit - 1].rstrip() + "…"


def describe(project, cid, summaries):
    return _first_sentence(summaries.get(cid) or project.chunks[cid].doc)


def example_markdown(project: Project, root, steps, summaries):
    if not steps:
        return "_This starting point does not call other functions in the project._"
    top = [s[3] for s in steps if s[1] == 1]
    names = ", ".join(f"`{label(project, x)}`" for x in top[:6])
    more = " and more" if len(top) > 6 else ""
    out = [f"**In words:** starting at `{label(project, root)}`, the code runs {names}{more}.\n",
           "**Step by step**\n"]
    for n, depth, a, b, note in steps:
        line = f"{'    ' * (depth - 1)}- **{n}.** `{label(project, a)}` calls `{label(project, b)}`"
        d = describe(project, b, summaries)
        if d:
            line += f" — {d}"
        if note == "recursive":
            line += " *(calls itself again)*"
        elif note == "seen":
            line += " *(already explained above)*"
        out.append(line)
    return "\n".join(out)


def ai_walkthrough(llm, project: Project, root, steps, summaries):
    lines = [f"{n}. {label(project, a)} -> {label(project, b)}: {describe(project, b, summaries) or '(no description)'}"
             for n, _, a, b, _ in steps[:30]]
    return _ask(llm, f"Entry point: {label(project, root)}\nCall flow in execution order:\n"
                + "\n".join(lines)[:MAX_CHARS]
                + "\n\nWrite a concrete example run for a beginner. Invent realistic sample input values "
                  "(say they are made up) and show what each function receives and returns, e.g. "
                  "`load_data(\"sales.csv\")` returns a table with 500 rows. Use function names in backticks, "
                  "numbered steps, at most 10 steps, plain English.")
