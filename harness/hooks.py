"""Minimal s04 lifecycle hooks with a durable JSONL trace."""
import json
from datetime import datetime, timezone

class Hooks:
    def __init__(self, path):
        self.path = path
        self.callbacks = {}

    def on(self, event, callback, first=False):
        callbacks=self.callbacks.setdefault(event, [])
        if first:callbacks.insert(0,callback)
        else:callbacks.append(callback)

    def emit(self, event, **data):
        decision=None
        for callback in self.callbacks.get(event, []):
            result=callback(**data)
            if result is not None:
                decision=result
                break
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"time": datetime.now(timezone.utc).isoformat(),
                                "event": event, **data, "decision":decision}, ensure_ascii=False) + "\n")
        return decision
