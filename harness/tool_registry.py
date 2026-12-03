"""s02 handler dispatch with strict schemas, s03 permissions and s04 hooks."""
import json
import math
import time
from .permissions import permission_hook, ALLOWED

def validate(value, schema, path="arguments"):
    types = {"object": dict, "array": list, "string": str, "integer": int,
             "number": (int, float), "boolean": bool}
    typ = schema.get("type")
    if typ and (not isinstance(value, types[typ]) or
                (typ in ("integer", "number") and isinstance(value, bool))):
        raise ValueError(f"{path}: expected {typ}")
    if isinstance(value, (int, float)) and (not math.isfinite(value)):
        raise ValueError(f"{path}: must be finite")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{path}: invalid enum")
    if isinstance(value, dict):
        props = schema.get("properties", {})
        if set(schema.get("required", [])) - value.keys():
            raise ValueError(f"{path}: missing required arguments")
        if schema.get("additionalProperties") is False and value.keys() - props.keys():
            raise ValueError(f"{path}: unknown arguments")
        for k, v in value.items():
            if k in props: validate(v, props[k], f"{path}.{k}")
    elif isinstance(value, list):
        if len(value) < schema.get("minItems", 0): raise ValueError("Too few items")
        if len(value) > schema.get("maxItems", 100): raise ValueError("Too many items")
        for v in value: validate(v, schema.get("items", {}), path + "[]")
    elif isinstance(value, str):
        if not schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", 4000):
            raise ValueError(f"{path}: invalid length")
    if isinstance(value, (int, float)):
        if not schema.get("minimum", -math.inf) <= value <= schema.get("maximum", math.inf):
            raise ValueError(f"{path}: out of range")

class ToolRegistry:
    def __init__(self, hooks, max_calls=30):
        self.tools = {}
        self.hooks = hooks
        if permission_hook not in hooks.callbacks.get("PreToolUse",[]):
            hooks.on("PreToolUse",permission_hook,first=True)
        self.remaining = max_calls
        self.ready = lambda role: False
        self.validate_final = lambda role, result: None
        self.context = None

    def register(self, name, description, properties, handler, required=None):
        schema = {"type": "object", "properties": properties,
                  "required": list(properties) if required is None else required,
                  "additionalProperties": False}
        self.tools[name] = ({"type": "function", "function": {
            "name": name, "description": description, "parameters": schema}}, handler)

    def schemas(self, role):
        return [spec for name, (spec, _) in self.tools.items() if name in ALLOWED.get(role, set())]

    def execute(self, role, name, arguments):
        started = time.monotonic()
        try:
            if self.remaining <= 0: raise ValueError("Shared tool budget exhausted")
            self.remaining -= 1
            decision=self.hooks.emit("PreToolUse", role=role, tool=name, arguments=arguments)
            if isinstance(decision,dict) and decision.get("deny"):
                raise PermissionError(decision["deny"])
            if name not in self.tools: raise ValueError("Unknown tool")
            spec, handler = self.tools[name]
            if isinstance(arguments, str): arguments = json.loads(arguments)
            validate(arguments, spec["function"]["parameters"])
            output = handler(**arguments)
            result = {"ok": True, "result": output}
        except (ValueError, TypeError, KeyError, PermissionError, OSError) as exc:
            result = {"ok": False, "error": str(exc)}
            self.hooks.emit("ToolError",role=role,tool=name,error=str(exc))
        self.hooks.emit("PostToolUse", role=role, tool=name, ok=result["ok"],
                        elapsed=round(time.monotonic()-started, 4))
        return result
