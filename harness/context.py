"""s08-inspired micro-compaction; full evidence remains in persisted task state."""
def compact(messages, limit=24000, keep=6):
    if sum(len(str(m)) for m in messages) <= limit:
        return
    # Preserve system, current task, tool protocol and recent observations.
    candidates = [m for m in messages if m.get("role") == "tool"]
    for m in candidates[:-keep]:
        if len(m["content"]) > 600:
            m["content"] = '{"compacted":true,"note":"Earlier tool result retained in task evidence."}'
    if sum(len(str(m)) for m in messages) > limit * 2:
        raise ValueError("Context budget exceeded; narrow the investigation")
