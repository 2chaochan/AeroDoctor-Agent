"""Adapted from learn-claude-code s01/s02/s06: one loop, restricted tools."""
import json
from .context import compact

class BudgetExceeded(RuntimeError):
    pass

def agent_loop(client, role, system, prompt, registry, hooks, max_steps=10):
    messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
    for step in range(max_steps):
        compact(messages)
        response = client.chat(role, messages, registry.schemas(role))
        if not isinstance(response, dict) or response.get("role") != "assistant":
            raise ValueError("Invalid assistant message")
        messages.append(response)
        calls = response.get("tool_calls") or []
        hooks.emit("model", role=role, step=step, tools=len(calls))
        if not calls:
            content = response.get("content", "").strip()
            if content.startswith("```"):
                content = content.split("\n", 1)[1].rsplit("```", 1)[0]
            result = json.loads(content)
            if not isinstance(result, dict):
                raise ValueError("Role output must be a JSON object")
            return result
        if len(calls) > 8:
            raise BudgetExceeded("Too many tools in one turn")
        for call in calls:
            fn = call.get("function", {})
            result = registry.execute(role, fn.get("name", ""), fn.get("arguments", {}))
            messages.append({"role": "tool", "tool_name": fn.get("name", ""),
                             "content": json.dumps(result, ensure_ascii=False)})
    raise BudgetExceeded(f"{role}: exceeded {max_steps} turns")
