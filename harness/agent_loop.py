"""Adapted from learn-claude-code s01/s02/s06: one loop, restricted tools."""
import json
from .context import compact, model_view

class BudgetExceeded(RuntimeError):
    pass

def agent_loop(client, role, system, prompt, registry, hooks, max_steps=10):
    messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
    final_error = ""
    for step in range(max_steps):
        compact(messages)
        ready = registry.ready(role)
        if ready:
            messages.append({"role": "user", "content":
                "Required successful evidence/tool results are now collected. Stop collecting. "
                "Return only the final JSON object required by your role, citing actual evidence IDs."})
        response = client.chat(role, messages, [] if ready else registry.schemas(role))
        if not isinstance(response, dict) or response.get("role") != "assistant":
            raise ValueError("Invalid assistant message")
        messages.append(response)
        calls = response.get("tool_calls") or []
        hooks.emit("model", role=role, step=step, tools=len(calls))
        if not calls:
            content = response.get("content", "").strip()
            if content.startswith("```"):
                content = content.split("\n", 1)[1].rsplit("```", 1)[0]
            try:
                result = json.loads(content)
            except json.JSONDecodeError:
                messages.append({"role": "user", "content":
                    "Your final output was not valid JSON. Return only the role's JSON object, "
                    "without commentary or markdown. Reuse the actual evidence already collected."})
                continue
            if not isinstance(result, dict):
                raise ValueError("Role output must be a JSON object")
            try:
                registry.validate_final(role, result)
            except ValueError as exc:
                final_error = str(exc)
                messages.append({"role": "user", "content":
                    "Final output rejected: " + final_error +
                    " Correct it using the actual evidence IDs in this conversation. "
                    "Include sensor_analysis, manual and historical_case evidence in evidence_ids; "
                    "reuse provided prior evidence or call tools if it is missing."})
                continue
            return result
        if len(calls) > 8:
            raise BudgetExceeded("Too many tools in one turn")
        for call in calls:
            fn = call.get("function", {})
            result = registry.execute(role, fn.get("name", ""), fn.get("arguments", {}))
            messages.append({"role": "tool", "tool_name": fn.get("name", ""),
                             "content": json.dumps(model_view(result), ensure_ascii=False)})
    raise BudgetExceeded(f"{role}: exceeded {max_steps} turns" + (": " + final_error if final_error else ""))
