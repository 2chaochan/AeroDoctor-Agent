"""Native Ollama chat adapter; no dependency on Anthropic credentials."""
import json
import os
import time
import urllib.request
import urllib.error

class OllamaClient:
    def __init__(self, model=None, base_url=None, timeout=180):
        self.model = model or os.getenv("AERODOCTOR_MODEL", "qwen3.5:9b")
        self.base_url = (base_url or os.getenv("OLLAMA_HOST", "http://localhost:11434")).rstrip("/")
        self.timeout = timeout

    def chat(self, role, messages, tools):
        payload = {"model": self.model, "messages": messages, "stream": False,
                   "think": False, "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 1600}}
        if tools: payload["tools"] = tools
        else: payload["format"] = "json"
        request = urllib.request.Request(self.base_url+"/api/chat",
            data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
        for attempt in range(2):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    result = json.load(response)
                if result.get("done_reason") == "length": raise ValueError("Model output truncated")
                return result["message"]
            except urllib.error.HTTPError as exc:
                if exc.code not in (429, 502, 503, 504) or attempt:
                    raise RuntimeError(f"Ollama HTTP {exc.code}; check model and service") from exc
            except (urllib.error.URLError, TimeoutError) as exc:
                if attempt:
                    raise RuntimeError("Ollama unavailable; start service and import model, or use --backend replay") from exc
            time.sleep(0.2)
