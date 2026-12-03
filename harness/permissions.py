"""Only registered, role-scoped tools exist; there is no shell or arbitrary IO."""
ALLOWED = {
    "decision": {"load_skill", "run_subagent", "request_human_feedback"},
    "diagnosis": {"query_sensor_data", "analyze_sensor_data", "search_manual", "search_fault_cases"},
    "verifier": set(),
}
for role in ("decision","diagnosis"):
    ALLOWED[role].update({"read_evidence","read_context"})
ALLOWED["decision"].update({"todo_write","todo_read","memory_write","memory_read"})

def require_allowed(role, name):
    if name not in ALLOWED.get(role, set()):
        raise PermissionError(f"{role} cannot call {name}")


def permission_hook(role,tool,arguments):
    try:require_allowed(role,tool)
    except PermissionError as exc:return {"deny":str(exc)}
