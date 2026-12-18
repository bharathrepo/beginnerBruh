"""Hierarchical (map-reduce) summaries: function -> file -> project."""
from __future__ import annotations

import hashlib
from .parser import Project

MAX_CHARS = 6000
SYS = ("You are a senior engineer onboarding a new graduate. Explain code in simple, plain English. "
       "Be concise and factual. Never invent things that are not in the code.")


def _ask(llm, prompt):
    return llm.chat([{"role": "system", "content": SYS}, {"role": "user", "content": prompt}])


def _windows(code, max_chars=MAX_CHARS):
    out, cur, n = [], [], 0
    for line in code.splitlines():
        if n + len(line) + 1 > max_chars and cur:
            out.append("\n".join(cur))
            cur, n = [], 0
        cur.append(line)
        n += len(line) + 1
    if cur:
        out.append("\n".join(cur))
    return out


def summarize_chunk(llm, chunk, child_summaries=None):
    head = f"File: {chunk.file}\n{chunk.kind.title()}: {chunk.name}\n"
    if chunk.kind == "class" and child_summaries:
        body = chunk.code + "\n\nMethod summaries:\n" + "\n".join(child_summaries)
        return _ask(llm, head + f"\n{body}\n\nIn 2-3 sentences: what is this class responsible for?")
    parts = _windows(chunk.code)
    if len(parts) == 1:
        return _ask(llm, head + f"\n```\n{parts[0]}\n```\n\nIn 2-3 sentences: what does this do, "
                                "what are its inputs and outputs?")
    partial = [_ask(llm, head + f"(part {i + 1}/{len(parts)})\n```\n{p}\n```\nSummarize this part in 2 sentences.")
               for i, p in enumerate(parts)]
    return _ask(llm, head + "\nPartial summaries:\n" + "\n".join(f"- {p}" for p in partial)
                + "\n\nCombine into a 2-3 sentence summary.")


def _key(llm, chunk):
    return hashlib.sha1((llm.model + chunk.code).encode()).hexdigest()


def summarize_all(llm, project: Project, cache: dict, progress=None):
    """Returns {chunk_id: summary}. `cache` is mutated so partial work survives errors."""
    order = ([c for c in project.chunks.values() if c.kind in ("function", "method", "block", "module")]
             + [c for c in project.chunks.values() if c.kind == "class"])
    result = {}
    for i, c in enumerate(order):
        k = _key(llm, c)
        if k not in cache:
            kids = None
            if c.kind == "class":
                kids = [f"{x.name}: {result[x.id]}" for x in project.chunks.values()
                        if x.parent == (c.id.split("::")[1]) and x.file == c.file and x.id in result]
            cache[k] = summarize_chunk(llm, c, kids)
        result[c.id] = cache[k]
        if progress:
            progress((i + 1) / len(order), f"Summarizing {c.name} ({i + 1}/{len(order)})")
    return result


def file_summaries(llm, project: Project, summaries: dict):
    out = {}
    for f in project.files:
        items = [f"- {c.name} ({c.kind}): {summaries[c.id]}" for c in project.chunks.values()
                 if c.file == f and c.id in summaries and c.kind != "block"
                 and not (c.kind == "method")]
        if not items:
            items = [f"- {c.name}: {summaries[c.id]}" for c in project.chunks.values() if c.file == f and c.id in summaries]
        text = "\n".join(items)[:MAX_CHARS]
        out[f] = _ask(llm, f"File: {f}\nSummaries of its parts:\n{text}\n\n"
                           "In 3-4 sentences: what is this file's responsibility in the project?")
    return out


def project_summary(llm, project: Project, fsum: dict, entries: list):
    files = "\n".join(f"- {f}: {s}" for f, s in fsum.items())[:MAX_CHARS]
    deps = "\n".join(f"- {a} imports {b}" for a, b in project.file_deps) or "- (none detected)"
    ents = ", ".join(entries[:6]) or "unknown"
    return _ask(llm, f"Files:\n{files}\n\nFile dependencies:\n{deps}\n\nLikely entry points: {ents}\n\n"
                     "Write a short onboarding overview for a new joiner: 1) what the project does, "
                     "2) how the pieces fit together, 3) a suggested order to read the files.")


def explain_flow(llm, project: Project, order: list, summaries: dict):
    lines = []
    for cid in order[:40]:
        c = project.chunks[cid]
        callees = [project.chunks[x].name for x in project.callees(cid)]
        lines.append(f"- {c.name} [{c.file}]: {summaries.get(cid, c.doc or '(no summary)')}"
                     + (f" -> calls: {', '.join(callees)}" if callees else ""))
    return _ask(llm, "Execution flow, starting at the first item (breadth-first):\n" + "\n".join(lines)[:MAX_CHARS]
                + "\n\nExplain the workflow as numbered steps in plain English for a beginner.")
