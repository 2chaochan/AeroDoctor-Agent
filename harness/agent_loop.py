"""Adapted from learn-claude-code s01/s02/s06: one loop, restricted tools."""
import json
from .context import compact, model_view

class BudgetExceeded(RuntimeError):
    pass

def agent_loop(client, role, system, prompt, registry, hooks, max_steps=10):
    hooks.emit("UserPromptSubmit",role=role,prompt_chars=len(prompt))
    hooks.emit("Start",role=role)
    try:
        result=_run_loop(client,role,system,prompt,registry,hooks,max_steps)
    except BaseException as exc:
        hooks.emit("Error",role=role,error=str(exc),error_type=type(exc).__name__)
        raise
    finally:
        hooks.emit("LoopEnd",role=role)
    return result


def _run_loop(client, role, system, prompt, registry, hooks, max_steps=10):
    messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
    final_error = ""
    structured_tools = False
    for step in range(max_steps):
        ready = registry.ready(role)
        if ready:
            messages.append({"role": "user", "content":
                "Required successful evidence/tool results are now collected. Stop collecting. "
                "Return only the final JSON object required by your role, citing actual evidence IDs."})
        tools=[] if ready else registry.schemas(role)
        if ready:
            structured_tools=False
            if registry.context is not None and registry.context.compacted:
                tools=[t for t in registry.schemas(role) if t["function"]["name"] in ("read_context","read_evidence")]
        if registry.context is not None:registry.context.prepare(messages,tools)
        else:compact(messages)
        if structured_tools and tools and hasattr(client,"choose_tool"):
            response=client.choose_tool(role,messages,tools)
        else:
            response = client.chat(role, messages, tools)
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
                structured_tools = not ready
                # Rejected model drafts are not observations. Do not let their invented
                # citations or claimed tool results anchor the next attempt.
                messages.pop()
                messages.append({"role": "user", "content":
                    "Final output rejected: " + final_error +
                    " Correct it using the actual evidence IDs in this conversation. "
                    "Include sensor_analysis, manual and historical_case evidence in evidence_ids; "
                    "reuse provided prior evidence or call tools if it is missing. "
                    "If no tool observations have been returned, invoke the provided function tools "
                    "before writing a report. A rejected draft is not evidence that any tool was run."})
                continue
            decision=hooks.emit("Stop",role=role,result=result)
            if isinstance(decision,dict) and decision.get("continue"):
                messages.append({"role":"user","content":str(decision["continue"])})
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
