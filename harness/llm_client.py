"""Native Ollama chat adapter; no dependency on Anthropic credentials."""
import json
import os
import time
import urllib.request
import urllib.error
from pathlib import Path

class OllamaClient:
    def choose_tool(self, role, messages, tools):
        """Schema-constrained tool selection when native calling stalled on an invalid final draft."""
        functions=[tool["function"] for tool in tools]
        # Separate the choice from argument generation. Large anyOf schemas made
        # this local model repeatedly choose the same branch regardless of progress.
        selection=messages+[{"role":"user","content":
            "Select the next tool that advances this request. Inspect actual successful observations "
            "and tool errors first; prefer obtaining missing information over repeating unchanged calls. "
            "Do not write a final report yet. Allowed tools: "+json.dumps(functions,ensure_ascii=False)}]
        response=self.chat(role,selection,[],response_schema={"type":"object","additionalProperties":False,
            "required":["name"],"properties":{"name":{"type":"string","enum":[fn["name"] for fn in functions]}}})
        name=json.loads(response["content"])["name"]
        fn=next(fn for fn in functions if fn["name"]==name)
        response=self.chat(role,selection+[{"role":"user","content":
            "Chosen tool: "+name+". Return only its arguments using actual observations; do not invent evidence IDs."}],
            [],response_schema=fn["parameters"])
        return {"role":"assistant","content":"","tool_calls":[{"function":{
            "name":name,"arguments":json.loads(response["content"])}}]}

    def __init__(self, model=None, base_url=None, timeout=600, trace_path=None):
        self.model = model or os.getenv("AERODOCTOR_MODEL", "aerodoctor-qwen")
        self.base_url = (base_url or os.getenv("OLLAMA_HOST", "http://localhost:11434")).rstrip("/")
        if "://" not in self.base_url:
            self.base_url = "http://" + self.base_url
        self.timeout = timeout
        self.trace_path = trace_path or Path(__file__).resolve().parents[1]/"runtime/llm-calls.jsonl"

    def chat(self, role, messages, tools, response_schema=None):
        payload = {"model": self.model, "messages": messages, "stream": False,
                   "think": False, "keep_alive": "30m",
                   "options": {"temperature": 0, "seed": 0, "num_ctx": 8192, "num_predict": 2048, "num_thread": 2}}
        if response_schema is not None: payload["format"] = response_schema
        elif tools: payload["tools"] = tools
        elif role in ("decision", "diagnosis"):
            from agents.verifier import REPORT_SCHEMA
            payload["format"] = REPORT_SCHEMA
        else:
            from agents.verifier import VERDICT_SCHEMA
            payload["format"] = VERDICT_SCHEMA
        request = urllib.request.Request(self.base_url+"/api/chat",
            data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
        for attempt in range(2):
            try:
                started = time.monotonic()
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    result = json.load(response)
                self.trace_path.parent.mkdir(parents=True, exist_ok=True)
                with self.trace_path.open("a", encoding="utf-8") as trace:
                    trace.write(json.dumps({"role": role, "model": self.model,
                        "task_id": getattr(self,"task_id",None),
                        "elapsed": round(time.monotonic()-started, 3),
                        "prompt_eval_count": result.get("prompt_eval_count"),
                        "eval_count": result.get("eval_count"),
                        "done_reason": result.get("done_reason"),
                        "message": result.get("message")}, ensure_ascii=False)+"\n")
                if result.get("done_reason") == "length": raise ValueError("Model output truncated")
                return result["message"]
            except urllib.error.HTTPError as exc:
                if exc.code not in (429, 502, 503, 504) or attempt:
                    raise RuntimeError(f"Ollama HTTP {exc.code}; check model and service") from exc
            except (urllib.error.URLError, TimeoutError) as exc:
                if attempt:
                    raise RuntimeError("Ollama unavailable; start service and import model, or use --backend replay") from exc
            time.sleep(0.2)
