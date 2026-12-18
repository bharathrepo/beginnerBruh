import io
import os
import subprocess
import sys
import zipfile

import streamlit as st

from core import diagram, rag, summarizer
from core import example as ex
from core.llm import Ollama, OllamaError, list_models
from core.parser import bfs, entry_points, parse_project

CODE_EXT = (".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".go", ".cs", ".cpp", ".c", ".h",
            ".rb", ".php", ".sql", ".sh", ".yaml", ".yml", ".json", ".md", ".txt")
SKIP_DIRS = {".git", "node_modules", "venv", ".venv", "env", "__pycache__", "dist", "build",
             ".idea", ".vscode", ".mypy_cache", ".pytest_cache", "site-packages"}
MAX_FILES, MAX_BYTES = 300, 500_000

st.set_page_config(page_title="beginnerBruh", page_icon="𓂀", layout="wide")
st.markdown("""<style>
.block-container{padding-top:2rem} h1{font-weight:700}
.small{color:#6B7280;font-size:0.9rem}
[data-testid="stMetric"]{background:#F8FAFC;border:1px solid #E2E8F0;padding:12px 16px;border-radius:10px}
.stTabs [data-baseweb="tab"]{font-weight:600}
.legend{display:flex;gap:18px;flex-wrap:wrap;color:#64748B;font-size:0.82rem;margin-top:6px}
.legend i{display:inline-block;width:12px;height:12px;border-radius:3px;border:1px solid #CBD5E1;
          margin-right:6px;vertical-align:-1px}
</style>""", unsafe_allow_html=True)

S = st.session_state
for k, v in {"project": None, "cache": {}, "summaries": {}, "fsum": {}, "overview": "",
             "index": None, "messages": [], "flow_text": {}}.items():
    S.setdefault(k, v)


def read_uploads(uploads):
    files = {}
    for u in uploads:
        data = u.getvalue()
        if u.name.endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for n in z.namelist():
                    if n.endswith(CODE_EXT) and "__pycache__" not in n and not n.startswith("."):
                        files[n] = z.read(n).decode("utf-8", errors="replace")
        else:
            files[u.name] = data.decode("utf-8", errors="replace")
    return files


def read_folder(path):
    root = os.path.abspath(os.path.expanduser(path.strip().strip('"')))
    files, skipped = {}, 0
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d not in SKIP_DIRS and not d.startswith(".")]
        for fn in sorted(fns):
            fp = os.path.join(dp, fn)
            if not fn.endswith(CODE_EXT) or os.path.getsize(fp) > MAX_BYTES:
                skipped += 1
                continue
            if len(files) >= MAX_FILES:
                return files, skipped, True
            with open(fp, encoding="utf-8", errors="replace") as f:
                files[os.path.relpath(fp, root).replace("\\", "/")] = f.read()
    return files, skipped, False


def browse_folder():
    try:
        if sys.platform == "win32":
            ps = ("Add-Type -AssemblyName System.Windows.Forms; "
                  "$f = New-Object System.Windows.Forms.FolderBrowserDialog; "
                  "$f.ShowNewFolderButton = $false; "
                  "if ($f.ShowDialog() -eq 'OK') { $f.SelectedPath }")
            cmd = ["powershell", "-NoProfile", "-STA", "-Command", ps]
        elif sys.platform == "darwin":
            cmd = ["osascript", "-e", "POSIX path of (choose folder)"]
        else:
            code = ("import tkinter as tk\nfrom tkinter import filedialog\nr=tk.Tk();r.withdraw();"
                    "r.attributes('-topmost',True);print(filedialog.askdirectory())")
            cmd = [sys.executable, "-c", code]
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        return out.stdout.strip()
    except Exception:
        return ""


# ---------------- Sidebar ----------------
with st.sidebar:
    st.title("𓂀 beginnerBruh")
    st.caption("Understand big codebases fast. 100% local, nothing leaves your machine.")
    host = st.text_input("Ollama host", "http://localhost:11434")
    models, err = [], None
    try:
        models = list_models(host)
    except OllamaError as e:
        err = str(e)
    if err:
        st.warning(err)
    chat_model = st.selectbox("Chat model", models or ["(none found)"])
    embed_opts = ["(none - keyword search)"] + models
    default_embed = next((i for i, m in enumerate(embed_opts) if "embed" in m.lower()), 0)
    embed_model = st.selectbox("Embedding model", embed_opts, index=default_embed)
    num_ctx = st.select_slider("Context window", [2048, 4096, 8192, 16384], value=8192)

    st.divider()
    source = st.radio("Code source", ["Local folder", "Upload files"], horizontal=True)
    files = None
    if source == "Local folder":
        S.setdefault("folder", "")
        if st.button("Browse...", width="stretch"):
            picked = browse_folder()
            if picked:
                S["folder"] = picked
                st.rerun()
        st.text_input("Folder path", key="folder", placeholder="C:/projects/my_app")
        if S["folder"]:
            if os.path.isdir(os.path.expanduser(S["folder"].strip().strip('"'))):
                files, skipped, capped = read_folder(S["folder"])
                st.caption(f"{len(files)} code files found" + (f" · {skipped} skipped" if skipped else ""))
                if capped:
                    st.warning(f"Stopped at {MAX_FILES} files. Pick a sub-folder to narrow it down.")
            else:
                st.error("Folder not found")
    else:
        uploads = st.file_uploader("Upload code files (or a .zip)", accept_multiple_files=True,
                                   type=[e.lstrip(".") for e in CODE_EXT] + ["zip"])
        files = read_uploads(uploads) if uploads else None

    if st.button("Analyze code", type="primary", width="stretch", disabled=not files):
        S.project = parse_project(files)
        S.summaries, S.fsum, S.overview, S.index, S.messages, S.flow_text = {}, {}, "", None, [], {}
        S.index = rag.Index(S.project)          # keyword search works immediately

llm = None
if models and chat_model in models:
    llm = Ollama(host, chat_model, None if embed_model.startswith("(none") else embed_model, num_ctx)

P = S.project
if P is None:
    st.title("Welcome ⚚")
    st.write("Pick a project folder in the sidebar and click **Analyze code**. You will get:")
    st.markdown("- **Overview**: what the code does, in plain English\n"
                "- **Workflow**: call-graph diagrams built from the real code structure\n"
                "- **Ask**: chat with the codebase\n- **Explorer**: browse any function")
    st.stop()

entries = entry_points(P)
name_of = lambda cid: f"{P.chunks[cid].name}  ·  {P.chunks[cid].file}"
tab_over, tab_flow, tab_ask, tab_exp = st.tabs(["📘 Overview", "🔀 Workflow", "💬 Ask", "🔎 Explorer"])

# ---------------- Overview ----------------
with tab_over:
    kinds = [c.kind for c in P.chunks.values()]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Files", len(P.files))
    c2.metric("Functions / methods", kinds.count("function") + kinds.count("method"))
    c3.metric("Classes", kinds.count("class"))
    c4.metric("Calls detected", len(P.edges))
    for w in P.warnings:
        st.warning(w)

    st.subheader("File dependencies")
    st.graphviz_chart(diagram.build_file_dot(P), width="stretch")

    st.subheader("AI summaries")
    if st.button("Generate summaries & index", disabled=llm is None):
        bar = st.progress(0.0, "Starting...")
        try:
            S.summaries = summarizer.summarize_all(llm, P, S.cache, lambda f, t: bar.progress(f, t))
            bar.progress(1.0, "Summarizing files...")
            S.fsum = summarizer.file_summaries(llm, P, S.summaries)
            S.overview = summarizer.project_summary(llm, P, S.fsum, entries)
            S.index = rag.Index(P, S.summaries)
            if llm.embed_model:
                S.index.build_vectors(llm, lambda f, t: bar.progress(f, t))
            bar.empty()
        except OllamaError as e:
            bar.empty()
            st.error(str(e))
    if S.overview:
        st.markdown(S.overview)
        for f, s in S.fsum.items():
            with st.expander(f"📄 {f}"):
                st.write(s)
    else:
        st.markdown('<p class="small">Structure and diagrams work without the model. '
                    'Summaries improve the Overview and the Ask answers.</p>', unsafe_allow_html=True)

# ---------------- Workflow ----------------
LEGEND = ('<div class="legend">'
          '<span><i style="background:#0F172A;border-color:#0F172A"></i>Start point</span>'
          '<span><i style="background:#EEF2F7"></i>Class</span>'
          '<span><i style="background:#fff"></i>Function</span>'
          '<span><i style="background:#fff;border-style:dashed"></i>File script</span>'
          '<span style="color:#2563EB"><b>1, 2, 3</b>&nbsp;call order (Example mode)</span></div>')

with tab_flow:
    t1, t2, t3 = st.columns([3, 2, 2])
    scope = t1.radio("Scope", ["Whole project", "From an entry point"], horizontal=True)
    layout = t2.radio("Layout", ["Left to right", "Top to bottom"], horizontal=True)
    example = t3.toggle("Show example", help="Numbers the calls and explains the flow step by step")

    root, depth = None, 4
    if scope == "From an entry point" or example:
        pool = entries or list(P.chunks)
        s1, s2 = st.columns([3, 2])
        root = s1.selectbox("Start at", pool, format_func=name_of)
        depth = s2.slider("Depth", 1, 8, 4)

    steps = ex.trace(P, root, depth) if (example and root) else []
    numbers = ex.step_numbers(steps) if steps else None

    if not P.edges:
        st.info("No function calls detected between the uploaded files.")
    else:
        dot, truncated = diagram.build_dot(P, root, depth, rankdir="LR" if layout.startswith("Left") else "TB",
                                           numbers=numbers)
        with st.container(border=True):
            st.graphviz_chart(dot, width="stretch")
            st.markdown(LEGEND, unsafe_allow_html=True)
        if truncated:
            st.caption("Large graph: showing the most connected nodes. Pick an entry point to focus.")

    if example and root:
        st.markdown("#### Example flow")
        with st.container(border=True):
            st.markdown(ex.example_markdown(P, root, steps, S.summaries))
        if not S.summaries:
            st.caption("Tip: generate summaries in the Overview tab to get a description on every step.")
        key = ("example", root, depth)
        if st.button("Add a sample-data walkthrough (AI)", disabled=llm is None):
            try:
                with st.spinner("Thinking..."):
                    S.flow_text[key] = ex.ai_walkthrough(llm, P, root, steps, S.summaries)
            except OllamaError as e:
                st.error(str(e))
        if key in S.flow_text:
            with st.container(border=True):
                st.markdown(S.flow_text[key])
    elif root and st.button("Explain this flow in plain English", disabled=llm is None):
        try:
            with st.spinner("Thinking..."):
                S.flow_text[root] = summarizer.explain_flow(llm, P, bfs(P, root, depth), S.summaries)
        except OllamaError as e:
            st.error(str(e))
    if root and not example and root in S.flow_text:
        st.markdown(S.flow_text[root])

# ---------------- Ask ----------------
with tab_ask:
    mode = "semantic" if (S.index and S.index.vecs is not None) else "keyword"
    st.caption(f"Search mode: {mode}. Only the most relevant code chunks are sent to the model.")
    for m in S.messages:
        with st.chat_message(m["role"]):
            st.markdown(m["content"])
    q = st.chat_input("Ask about the code, e.g. 'where is the data loaded?'")
    if q:
        S.messages.append({"role": "user", "content": q})
        with st.chat_message("user"):
            st.markdown(q)
        with st.chat_message("assistant"):
            if llm is None:
                st.error("No Ollama model available.")
            else:
                hits = S.index.search(llm, q, k=5)
                ctx = []
                for cid in hits:
                    c = P.chunks[cid]
                    calls = ", ".join(P.chunks[x].name for x in P.callees(cid)) or "-"
                    by = ", ".join(P.chunks[x].name for x in P.callers(cid)) or "-"
                    ctx.append(f"### {c.id} (lines {c.lineno}-{c.end_lineno})\nCalls: {calls} | Called by: {by}\n"
                               f"```\n{c.code[:2500]}\n```")
                sys_prompt = (summarizer.SYS + " Answer ONLY from the context. Mention file and function names. "
                              "If the context is not enough, say what is missing.")
                msgs = [{"role": "system", "content": sys_prompt},
                        {"role": "user", "content": f"Project overview:\n{S.overview[:1500] or '(not generated)'}\n\n"
                                                    "Context:\n" + "\n\n".join(ctx)}]
                msgs += S.messages[-7:-1] + [{"role": "user", "content": q}]
                try:
                    ans = st.write_stream(llm.stream(msgs))
                    S.messages.append({"role": "assistant", "content": ans})
                    with st.expander("Sources used"):
                        for cid in hits:
                            st.write(f"`{cid}`")
                except OllamaError as e:
                    st.error(str(e))

# ---------------- Explorer ----------------
with tab_exp:
    cid = st.selectbox("Pick a function / class", list(P.chunks), format_func=name_of)
    c = P.chunks[cid]
    st.caption(f"{c.kind} · {c.file} · lines {c.lineno}-{c.end_lineno}")
    st.code(c.code, language="python" if c.file.endswith(".py") else None, line_numbers=True)
    a, b = st.columns(2)
    a.markdown("**Calls**\n\n" + ("\n".join(f"- `{P.chunks[x].name}`" for x in P.callees(cid)) or "-"))
    b.markdown("**Called by**\n\n" + ("\n".join(f"- `{P.chunks[x].name}`" for x in P.callers(cid)) or "-"))
    if cid in S.summaries:
        st.info(S.summaries[cid])
    elif st.button("Explain this", disabled=llm is None):
        try:
            with st.spinner("Thinking..."):
                S.summaries[cid] = summarizer.summarize_chunk(llm, c)
            st.rerun()
        except OllamaError as e:
            st.error(str(e))
