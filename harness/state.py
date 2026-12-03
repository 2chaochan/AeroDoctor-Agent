"""One append-only evidence collection, atomic task snapshots, explicit transitions."""
import json
import re
from dataclasses import dataclass, field, asdict
from uuid import uuid4

TRANSITIONS = {
    "NEW": {"ROUTING", "UNSUPPORTED"}, "ROUTING": {"DIAGNOSING", "FAILED_SAFE"},
    "DIAGNOSING": {"VERIFYING", "FAILED_SAFE"},
    "VERIFYING": {"DIAGNOSING", "WAITING_FEEDBACK", "FAILED_SAFE"},
    "WAITING_FEEDBACK": {"DIAGNOSING", "ASSESSING", "INCONCLUSIVE", "FAILED_SAFE"},
    "ASSESSING": {"DIAGNOSING", "REVIEW_PENDING", "INCONCLUSIVE", "FAILED_SAFE"},
    "REVIEW_PENDING": {"CLOSED"},
}

@dataclass
class Task:
    task_id: str
    case_id: str
    question: str
    backend: str
    status: str = "NEW"
    mode: str = "PARTIAL_DATA"
    evidence: list = field(default_factory=list)
    report: dict = field(default_factory=dict)
    history: list = field(default_factory=list)
    rounds: int = 0
    error: str = ""
    scenario_id: str = "oil_temperature"
    todos: list = field(default_factory=list)
    working_memory: list = field(default_factory=list)

    def transition(self, status):
        if status not in TRANSITIONS.get(self.status, set()):
            raise ValueError(f"Illegal transition: {self.status} -> {status}")
        self.history.append({"from": self.status, "to": status})
        self.status = status

    def add_evidence(self, kind, source, content, simulated=False, case_id=None):
        entry = {"evidence_id": f"E{len(self.evidence)+1:04d}", "task_id": self.task_id,
                 "case_id": case_id, "source_type": kind, "source_ref": source,
                 "content": content, "is_simulated": simulated}
        self.evidence.append(entry)
        return entry

    def get_evidence(self, evidence_id):
        for e in self.evidence:
            if e["evidence_id"] == evidence_id: return e
        raise ValueError("Unknown evidence ID: " + evidence_id)

class TaskStore:
    def __init__(self, root):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)

    def path(self, task_id):
        if not re.fullmatch(r"T-[0-9a-f]{12}", task_id): raise ValueError("Invalid task ID")
        return self.root / (task_id + ".json")

    def create(self, case_id, question, backend):
        task = Task("T-"+uuid4().hex[:12], case_id, question, backend)
        self.save(task)
        return task

    def save(self, task):
        p = self.path(task.task_id)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(task), ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
        tmp.replace(p)

    def load(self, task_id):
        return Task(**json.loads(self.path(task_id).read_text(encoding="utf-8")))
