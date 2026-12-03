"""s09-inspired sourced working notes; no automatic cross-task diagnostic learning."""
from copy import deepcopy


class WorkingMemory:
    def __init__(self,task):self.task=task

    def write(self,content,evidence_ids):
        if not isinstance(content,str) or not 1<=len(content.strip())<=1200:raise ValueError("Invalid memory content")
        if not isinstance(evidence_ids,list) or not 1<=len(evidence_ids)<=10:raise ValueError("Memory needs 1-10 evidence references")
        for eid in evidence_ids:self.task.get_evidence(eid)
        for record in self.task.working_memory:
            if record["content"]==content and record["evidence_ids"]==evidence_ids:return deepcopy(record)
        if len(self.task.working_memory)>=20:raise ValueError("Working memory limit reached")
        record={"memory_id":f"N{len(self.task.working_memory)+1:04d}","content":content,
                "evidence_ids":list(evidence_ids),"kind":"unverified_working_note",
                "scope":"current_task_only"}
        self.task.working_memory.append(record)
        return deepcopy(record)

    def read(self,offset=0,limit=5):
        if offset<0 or not 1<=limit<=5:raise ValueError("Invalid memory page")
        return {"total":len(self.task.working_memory),"notes":deepcopy(self.task.working_memory[offset:offset+limit])}
