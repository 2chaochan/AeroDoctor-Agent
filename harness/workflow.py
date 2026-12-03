"""Shared business stages around dynamic tool loops and registered Skill profiles."""
import json
import os
from dataclasses import asdict
from .state import TaskStore, TRANSITIONS
from .hooks import Hooks
from .skill_loader import SkillLoader
from .tool_registry import ToolRegistry
from .subagent import run_subagent
from .agent_loop import agent_loop
from .context import model_view, ContextManager
from .todo import TodoManager
from .memory import WorkingMemory
from .scenarios import load_scenarios
from agents.decision import SYSTEM
from agents.verifier import check_report
from tools.sensor_query import SensorCatalog
from tools.anomaly_analysis import summarize
from tools.state_comparison import compare_states
from tools.manual_retrieval import manual_retriever
from tools.case_retrieval import case_retriever

STRING={"type":"string","minLength":1,"maxLength":2000}

class Workflow:
    def __init__(self,root,client,backend="ollama",runtime=None):
        self.root=root
        self.client=client
        self.backend=backend
        self.runtime=runtime or root/"runtime"
        self.store=TaskStore(self.runtime/"tasks")
        self.profiles=load_scenarios(root)
        self.profile=self.profiles["oil_temperature"]  # Backward-compatible default for callers inspecting it.
        self.catalog=SensorCatalog(root)
        self.skills=SkillLoader(root/"skills")
        self.observer=None

    def _hooks(self,task):
        self.client.task_id=task.task_id
        hooks=Hooks(self.runtime/"traces"/(task.task_id+".jsonl"))
        hooks.on("PostToolUse",lambda **_:self.store.save(task))
        hooks.on("Stop",lambda **_:self.store.save(task))
        if self.observer:
            hooks.on("PreToolUse",lambda **data:self.observer(data))
        return hooks

    def _evidence(self,task,kind,source,content,simulated=False,current=False):
        e=task.add_evidence(kind,source,content,simulated,task.case_id if current else None)
        self.store.save(task)
        return e

    def profile_for(self,task):
        return self.profiles[task.scenario_id]

    def start(self,case_id,question,skill_id=None):
        self.catalog.case(case_id)
        if not question.strip() or len(question)>4000:raise ValueError("Invalid question")
        task=self.store.create(case_id,question,self.backend)
        matches=[p for p in self.profiles.values() if p["skill_id"]==skill_id] if skill_id else [
            p for p in self.profiles.values() if any(alias in question.lower() for alias in p["aliases"])]
        if len(matches)!=1:
            task.transition("UNSUPPORTED")
            task.error="请明确一个分析主题：滑油温度、滑油压力或发动机转速；也可显式选择 Skill。"
            self.store.save(task)
            return task
        task.scenario_id=matches[0]["scenario_id"]
        task.mode="SIMULATED_REPLAY" if self.catalog.case(case_id)["simulated"] else "PARTIAL_DATA"
        task.transition("ROUTING");self.store.save(task)
        return self._diagnose(task)

    def _registry(self,task,hooks,correction=""):
        profile=self.profile_for(task)
        registry=ToolRegistry(hooks)
        registry.context=ContextManager(self.runtime/"context"/task.task_id,hooks,
            snapshot=lambda:{"case_id":task.case_id,"scenario_id":task.scenario_id,"status":task.status,
                "todos":task.todos,"working_notes":task.working_memory[-3:],
                "evidence_ids":[e["evidence_id"] for e in task.evidence]})
        todos=TodoManager(task)
        memory=WorkingMemory(task)
        def read_evidence(evidence_id,offset=0,limit=1500):
            e=task.get_evidence(evidence_id)
            content=json.dumps(e["content"],ensure_ascii=False)
            return {"evidence_id":evidence_id,"source_type":e["source_type"],"source_ref":e["source_ref"],
                "case_id":e["case_id"],"is_simulated":e["is_simulated"],"offset":offset,
                "total_chars":len(content),"content":content[offset:offset+limit]}
        page={"offset":{"type":"integer","minimum":0,"maximum":10000000},
              "limit":{"type":"integer","minimum":1,"maximum":3000}}
        before_ref=self.catalog.case(task.case_id)["before_ref"]
        record=self.catalog.record(before_ref)
        loaded=set()
        initial_evidence=len(task.evidence)
        diagnosis_finished=False
        feedback_requested=False
        def ready(role):
            if role=="decision":return diagnosis_finished and feedback_requested
            kinds={e["source_type"] for e in task.evidence[initial_evidence:]}
            return role=="diagnosis" and {"sensor_analysis","manual","historical_case"}<=kinds
        registry.ready=ready
        registry.validate_final=lambda role,result: check_report(task,result) if role in ("diagnosis","decision") else None
        def load_skill(name):
            if name!=profile["skill_id"]:raise ValueError("Skill does not match this task's registered scenario")
            loaded.add(name)
            return self.skills.load(name)
        def query(case_id,channels,start=0,end=1000000):
            if case_id!=task.case_id:raise ValueError("Cross-case query blocked")
            if not set(channels).issubset(profile["channels"]):raise ValueError("Unregistered sensor channel")
            rows=self.catalog.load(before_ref,channels,start,end)
            return self._evidence(task,"sensor_query",before_ref,{"data_ref":before_ref,
                "channels":channels,"start":start,"end":end,"samples":len(rows),
                "units":record["units"],"channel_units":record.get("channel_units",{}),
                "provenance":record["provenance"]},record["simulated"],True)
        def analyze(data_ref):
            e=task.get_evidence(data_ref)
            if e["source_type"]!="sensor_query" or e["case_id"]!=task.case_id:
                raise ValueError("Analysis requires a current-case query evidence ID")
            c=e["content"]
            if not set(profile["channels"]).issubset(c["channels"]):raise ValueError("Query all profile channels first")
            rows=self.catalog.load(c["data_ref"],c["channels"],c["start"],c["end"])
            return self._evidence(task,"sensor_analysis",before_ref,summarize(rows,profile),record["simulated"],True)
        def search(kind,query,top_k=3):
            retriever=manual_retriever(self.root) if kind=="manual" else case_retriever(self.root)
            hits=retriever.search(query,top_k)
            return [self._evidence(task,kind,h["id"],h) for h in hits]
        def diagnose(role):
            nonlocal diagnosis_finished
            if profile["skill_id"] not in loaded:raise ValueError("Load the registered Skill first")
            prior_ids=task.report.get("evidence_ids",[])
            prior_evidence=[]
            for eid in prior_ids:
                item=model_view(task.get_evidence(eid))
                content=dict(item["content"])
                for key in ("text","action"):
                    if isinstance(content.get(key),str):content[key]=content[key][:180]
                item={**item,"content":content}
                prior_evidence.append(item)
            result=run_subagent(role,self.client,{"case_id":task.case_id,"question":task.question,"mode":task.mode,
                "skill":self.skills.load(profile["skill_id"]),"skill_id":profile["skill_id"],
                "analysis_profile":profile,"channels":profile["channels"],
                "verification_feedback":correction,
                "previous_report":{k:task.report[k] for k in ("summary","hypotheses","pending_checks","evidence_ids") if k in task.report},
                "todos":task.todos,"working_memory":task.working_memory[-5:],
                "prior_evidence":prior_evidence,
                "feedback":[e for e in task.evidence if e["source_type"]=="human_feedback"]},registry,hooks)
            diagnosis_finished=True
            return result
        def request_feedback(question):
            nonlocal feedback_requested
            feedback_requested=True
            task.report["feedback_question"]=question
            return {"waiting_for_human":True,"question":question}
        registry.register("load_skill","Load full instructions for the selected Skill",{"name":{**STRING,"enum":[profile["skill_id"]]}},load_skill)
        registry.register("run_subagent","Delegate diagnosis with isolated context",
                          {"role":{"type":"string","enum":["diagnosis"]}},diagnose)
        registry.register("request_human_feedback","Record the question to ask after report verification",
                          {"question":STRING},request_feedback)
        registry.register("query_sensor_data","Query current-case sensor channels; row window is half-open",
            {"case_id":{**STRING,"enum":[task.case_id]},"channels":{"type":"array","maxItems":5,"items":{**STRING,"enum":profile["channels"]}},
             "start":{"type":"integer","minimum":0,"maximum":1000000},
             "end":{"type":"integer","minimum":1,"maximum":1000000}},query,["case_id","channels"])
        registry.register("analyze_sensor_data","Compute trend from the query result evidence_id (E0001 etc.), not the source data_ref",
            {"data_ref":{**STRING,"description":"sensor_query evidence_id, e.g. E0001; never SIM-OIL-BEFORE"}},analyze)
        for name,kind in [("search_manual","manual"),("search_fault_cases","historical_case")]:
            registry.register(name,"Retrieve original source evidence (English query)",
                {"query":STRING,"top_k":{"type":"integer","minimum":1,"maximum":5}},
                lambda query,top_k=3,kind=kind:search(kind,query,top_k),["query"])
        registry.register("read_evidence","Read original current-task evidence by ID, paginated",
            {"evidence_id":STRING,**page},read_evidence,["evidence_id"])
        registry.register("read_context","Read an archived current-task tool result or history, paginated",
            {"reference":STRING,**page},registry.context.read,["reference"])
        registry.register("todo_read","Read this task's agent work plan",{},todos.read)
        registry.register("todo_write","Replace this task's work plan; statuses do not confirm physical inspections",
            {"todos":{"type":"array","maxItems":20,"items":{"type":"object","additionalProperties":False,
                "required":["content","status"],"properties":{"content":{"type":"string","minLength":1,"maxLength":300},
                "status":{"type":"string","enum":["pending","in_progress","completed"]}}}}},todos.update)
        registry.register("memory_write","Save a sourced, unverified working note for this task only",
            {"content":{"type":"string","minLength":1,"maxLength":1200},
             "evidence_ids":{"type":"array","minItems":1,"maxItems":10,"items":STRING}},memory.write)
        registry.register("memory_read","Read current-task working notes, not verified evidence",
            {"offset":{"type":"integer","minimum":0,"maximum":20},"limit":{"type":"integer","minimum":1,"maximum":5}},
            memory.read,[])
        return registry

    def _diagnose(self,task):
        if task.rounds>=4:
            task.transition("FAILED_SAFE");task.error="Task round budget exhausted";self.store.save(task);return task
        task.rounds+=1
        task.transition("DIAGNOSING");self.store.save(task)
        hooks=self._hooks(task)
        try:
            correction=""
            for attempt in range(2):
                registry=self._registry(task,hooks,correction)
                report=agent_loop(self.client,"decision",SYSTEM,json.dumps({"case_id":task.case_id,
                    "skill_id":self.profile_for(task)["skill_id"],"scenario":self.profile_for(task)["title"],
                    "todos":task.todos,"working_memory":task.working_memory[-5:],
                    "question":task.question,"round":task.rounds,"verification_feedback":correction,"feedback":model_view([e for e in task.evidence
                    if e["source_type"]=="human_feedback"])},ensure_ascii=False),registry,hooks)
                task.transition("VERIFYING");self.store.save(task)
                try:
                    check_report(task,report)
                    verdict=run_subagent("verifier",self.client,{"report":report,"mode":task.mode,
                        "analysis_profile":self.profile_for(task),"evidence":
                        [task.get_evidence(eid) for eid in report["evidence_ids"]]},registry,hooks)
                    if verdict.get("approved") is not True or verdict.get("issues") != []:
                        raise ValueError("Semantic verification rejected report: "+str(verdict))
                    question=task.report.get("feedback_question")
                    if not question:raise ValueError("Controller did not request feedback")
                    task.report={**report,"feedback_question":question,"verification":verdict,
                        "scope":"辅助分析；候选原因尚未确认，不构成实际维修指令或适航放行结论。",
                        "backend":self.backend,"retrieval":
                        "bge_m3_faiss" if os.getenv("AERODOCTOR_RETRIEVAL", "dense")=="dense" else "lexical_tfidf"}
                    task.transition("WAITING_FEEDBACK")
                    break
                except ValueError as exc:
                    hooks.emit("verification_rejected",attempt=attempt,error=str(exc))
                    if attempt:raise
                    task.transition("DIAGNOSING")
                    # The correction request is data in the next controller context.
                    correction=str(exc)
            self.store.save(task)
        except Exception as exc:
            if "FAILED_SAFE" in TRANSITIONS.get(task.status,set()):
                task.transition("FAILED_SAFE")
            task.error=str(exc);self.store.save(task);hooks.emit("failed_safe",error=str(exc))
        return task

    def _resume(self,task_id,status):
        task=self.store.load(task_id)
        if task.backend!=self.backend:raise ValueError("Resume with the original backend")
        if task.status!=status:raise ValueError(f"Expected {status}, got {task.status}")
        return task

    def feedback(self,task_id,text,checks=(),simulated=False):
        task=self._resume(task_id,"WAITING_FEEDBACK")
        if not text.strip() or len(text)>4000:raise ValueError("Invalid feedback text")
        if not set(checks).issubset({"measurement_normal"}):raise ValueError("Unknown completed check")
        self._evidence(task,"human_feedback","user",{"text":text,"completed_checks":list(checks)},simulated or task.mode=="SIMULATED_REPLAY",True)
        return self._diagnose(task)

    def assess(self,task_id,after_ref,disposition,simulated=False):
        task=self._resume(task_id,"WAITING_FEEDBACK")
        if not disposition.strip():raise ValueError("Provide a reported disposition; agent does not perform repair")
        self._evidence(task,"human_feedback","user",{"text":disposition,"after_ref":after_ref},simulated or task.mode=="SIMULATED_REPLAY",True)
        task.transition("ASSESSING");self.store.save(task)
        try:
            before=self.catalog.case(task.case_id)["before_ref"]
            comparison=compare_states(self.catalog,before,after_ref,self.profile_for(task))
            e=self._evidence(task,"state_comparison",before+" -> "+after_ref,comparison,
                self.catalog.record(before)["simulated"],True)
            task.report["assessment"]=e
            if comparison["outcome"]=="PERSISTENT":
                # Include assessment in the next diagnosis as new evidence, not a hidden automatic repair.
                self._evidence(task,"human_feedback","comparison",{"text":comparison},e["is_simulated"],True)
                return self._diagnose(task)
            task.transition("REVIEW_PENDING" if comparison["outcome"]=="NOT_REDETECTED" else "INCONCLUSIVE")
        except (ValueError,OSError) as exc:
            task.transition("INCONCLUSIVE");task.error=str(exc)
        self.store.save(task)
        return task

    def confirm(self,task_id,note):
        task=self._resume(task_id,"REVIEW_PENDING")
        if not note.strip():raise ValueError("Human confirmation note required")
        self._evidence(task,"human_confirmation","user",{"text":note},task.mode=="SIMULATED_REPLAY",True)
        task.transition("CLOSED");self.store.save(task)
        return task
