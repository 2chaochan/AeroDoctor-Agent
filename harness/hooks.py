"""Minimal s04 lifecycle hooks with a durable JSONL trace."""
import json
from datetime import datetime, timezone

class Hooks:
    def __init__(self, path):
        self.path = path
        self.callbacks = {}

    def on(self, event, callback):
        self.callbacks.setdefault(event, []).append(callback)

    def emit(self, event, **data):
        for callback in self.callbacks.get(event, []):
            callback(**data)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"time": datetime.now(timezone.utc).isoformat(),
                                "event": event, **data}, ensure_ascii=False) + "\n")
