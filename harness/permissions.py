"""Only registered, role-scoped tools exist; there is no shell or arbitrary IO."""
ALLOWED = {
    "decision": {"load_skill", "run_subagent", "request_human_feedback"},
    "diagnosis": {"query_sensor_data", "analyze_sensor_data", "search_manual", "search_fault_cases"},
    "verifier": set(),
}

def require_allowed(role, name):
    if name not in ALLOWED.get(role, set()):
        raise PermissionError(f"{role} cannot call {name}")
