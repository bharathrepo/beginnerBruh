"""Thin local-only Ollama client."""
from __future__ import annotations

import json
import requests


class OllamaError(Exception):
    pass


def list_models(host: str):
    try:
        r = requests.get(f"{host.rstrip('/')}/api/tags", timeout=5)
        r.raise_for_status()
        return sorted(m["name"] for m in r.json().get("models", []))
    except Exception as e:
        raise OllamaError(f"Cannot reach Ollama at {host}. Is `ollama serve` running? ({e})")


class Ollama:
    def __init__(self, host, model, embed_model=None, num_ctx=8192, timeout=600):
        self.host = host.rstrip("/")
        self.model = model
        self.embed_model = embed_model
        self.num_ctx = num_ctx
        self.timeout = timeout

    def _payload(self, messages, temperature, stream):
        return {"model": self.model, "messages": messages, "stream": stream,
                "options": {"temperature": temperature, "num_ctx": self.num_ctx}}

    def chat(self, messages, temperature=0.2) -> str:
        try:
            r = requests.post(f"{self.host}/api/chat", json=self._payload(messages, temperature, False),
                              timeout=self.timeout)
            data = r.json()
        except Exception as e:
            raise OllamaError(f"Ollama request failed: {e}")
        if "error" in data:
            raise OllamaError(data["error"])
        return data["message"]["content"].strip()

    def stream(self, messages, temperature=0.2):
        try:
            with requests.post(f"{self.host}/api/chat", json=self._payload(messages, temperature, True),
                               stream=True, timeout=self.timeout) as r:
                for line in r.iter_lines():
                    if not line:
                        continue
                    d = json.loads(line)
                    if "error" in d:
                        raise OllamaError(d["error"])
                    yield d.get("message", {}).get("content", "")
        except OllamaError:
            raise
        except Exception as e:
            raise OllamaError(f"Ollama request failed: {e}")

    def embed(self, texts):
        if not self.embed_model:
            raise OllamaError("No embedding model selected")
        try:
            r = requests.post(f"{self.host}/api/embed", json={"model": self.embed_model, "input": texts},
                              timeout=self.timeout)
            d = r.json()
            if "embeddings" in d:
                return d["embeddings"]
            out = []                                    # older Ollama fallback
            for t in texts:
                r = requests.post(f"{self.host}/api/embeddings",
                                  json={"model": self.embed_model, "prompt": t}, timeout=self.timeout)
                out.append(r.json()["embedding"])
            return out
        except Exception as e:
            raise OllamaError(f"Embedding failed: {e}")
