"""Task-scoped adaptation of learn-claude-code s05 TodoManager (MIT)."""
from copy import deepcopy


class TodoManager:
    def __init__(self,task):self.task=task

    def update(self,todos):
        if not isinstance(todos,list) or len(todos)>20:raise ValueError("Max 20 todos")
        for item in todos:
            if not isinstance(item,dict) or set(item)!={"content","status"}:raise ValueError("Invalid todo fields")
            if not isinstance(item["content"],str) or not 1<=len(item["content"].strip())<=300:raise ValueError("Invalid todo content")
            if item["status"] not in ("pending","in_progress","completed"):raise ValueError("Invalid todo status")
        if sum(item["status"]=="in_progress" for item in todos)>1:raise ValueError("Only one todo can be in_progress")
        self.task.todos=deepcopy(todos)
        return self.read()

    def read(self):return deepcopy(self.task.todos)
