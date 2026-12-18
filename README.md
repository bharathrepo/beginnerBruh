# beginnerBruh 🧭
Local-only code onboarding assistant: pick a folder, get an overview, workflow diagrams with an example flow,
and chat with the code. Everything runs on your machine via Ollama. No code leaves it.

## Setup on a new machine
1. Install Python 3.10+ and Ollama.
2. Pull models: `ollama pull llama3.1:8b` and (optional) `ollama pull nomic-embed-text`
3. Windows: double-click `run.bat`  |  Mac/Linux: `./run.sh`
   (first run creates a virtual env and installs requirements)

Manual: `pip install -r requirements.txt` then `streamlit run app.py`

## How it handles 1000s of lines
1. `ast` extracts functions/classes and the call graph (exact, no LLM).
2. Each function is summarized alone, then rolled up to file, then project.
3. Ask retrieves the top 5 relevant chunks (embeddings or keyword) and sends only those.

## Structure
- `app.py` Streamlit UI
- `core/parser.py` chunks, call graph, file deps
- `core/diagram.py` Graphviz diagrams
- `core/example.py` example flow
- `core/summarizer.py` hierarchical summaries
- `core/rag.py` retrieval
- `core/llm.py` Ollama client
