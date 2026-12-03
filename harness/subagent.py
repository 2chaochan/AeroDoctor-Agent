"""s06: fresh messages, same client, final structured summary only."""
import json
from .agent_loop import agent_loop

def run_subagent(role, client, prompt, registry, hooks):
    if role == "diagnosis":
        from agents.diagnosis import SYSTEM
    elif role == "verifier":
        from agents.verifier import SYSTEM
    else:
        raise ValueError("Unknown subagent role")
    return agent_loop(client, role, SYSTEM, json.dumps(prompt, ensure_ascii=False), registry, hooks)
