import copy
import json
import os
from pathlib import Path
from threading import Thread
from http.server import BaseHTTPRequestHandler, HTTPServer
import pytest
from evaluation.replay import ReplayClient
from evaluation.prepare import prepare_demo
from harness.workflow import Workflow
from harness.state import TaskStore
from harness.agent_loop import agent_loop, BudgetExceeded
from harness.hooks import Hooks
from harness.tool_registry import ToolRegistry
from harness.llm_client import OllamaClient
from tools.anomaly_analysis import summarize
from tools.state_comparison import compare_states
from agents.verifier import check_report
from rag.index import build_indexes

ROOT=Path(__file__).resolve().parents[1]

@pytest.fixture(scope="session",autouse=True)
def prepared():
    previous=os.environ.get("AERODOCTOR_RETRIEVAL")
    os.environ["AERODOCTOR_RETRIEVAL"]="lexical"
    prepare_demo(ROOT)
    build_indexes(ROOT)
    yield
    if previous is None:os.environ.pop("AERODOCTOR_RETRIEVAL",None)
    else:os.environ["AERODOCTOR_RETRIEVAL"]=previous

@pytest.fixture
def workflow(tmp_path):
    return Workflow(ROOT,ReplayClient(),"replay",tmp_path/"runtime")

def start(workflow):
    task=workflow.start("SIM-OIL","请分析发动机滑油温度异常")
    assert task.status=="WAITING_FEEDBACK",task.error
    return task

def test_full_loop_and_restart(workflow):
    task=start(workflow)
    first_ids={e["evidence_id"] for e in task.evidence}
    # A fresh Workflow instance resumes durable state, not Python-local history.
    resumed=Workflow(ROOT,ReplayClient(),"replay",workflow.runtime)
    task=resumed.feedback(task.task_id,"模拟：测量装置正常",["measurement_normal"],True)
    assert task.status=="WAITING_FEEDBACK"
    assert first_ids.issubset({e["evidence_id"] for e in task.evidence})
    assert len(task.report["hypotheses"])==1
    assert not any("测量" in c for c in task.report["pending_checks"])
    task=resumed.assess(task.task_id,"SIM-OIL-AFTER","模拟专业检查及处置已完成",True)
    assert task.status=="REVIEW_PENDING"
    task=resumed.confirm(task.task_id,"人工确认模拟数据比较结果")
    assert task.status=="CLOSED"
    assert task.report["assessment"]["content"]["outcome"]=="NOT_REDETECTED"
    assert resumed.store.load(task.task_id).status=="CLOSED"
    trace=workflow.runtime/"traces"/(task.task_id+".jsonl")
    events=[json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines()]
    assert any(e["event"]=="PreToolUse" and e["tool"]=="run_subagent" for e in events)
    sources={e["source_type"] for e in task.evidence}
    assert {"manual","historical_case","sensor_analysis","human_feedback","state_comparison"}<=sources

def test_persistent_anomaly_returns_to_diagnosis(workflow):
    task=start(workflow)
    task=workflow.assess(task.task_id,"SIM-OIL-PERSIST","模拟已处置，异常仍在",True)
    assert task.status=="WAITING_FEEDBACK"
    assert task.rounds==2
    assert any(e["source_type"]=="state_comparison" and e["content"]["outcome"]=="PERSISTENT" for e in task.evidence)

def test_unpaired_records_are_inconclusive(workflow):
    task=start(workflow)
    workflow.catalog.catalog["records"]["SIM-OIL-AFTER"]["comparison_group"]=None
    task=workflow.assess(task.task_id,"SIM-OIL-AFTER","模拟反馈",True)
    assert task.status=="INCONCLUSIVE"

def test_same_record_is_not_a_post_trace(workflow):
    result=compare_states(workflow.catalog,"SIM-OIL-BEFORE","SIM-OIL-BEFORE",workflow.profile)
    assert result["outcome"]=="INCONCLUSIVE"

def test_noncomparable_conditions(workflow):
    profile=copy.deepcopy(workflow.profile)
    profile["operating_tolerances"]["E1 RPM"]=-1
    result=compare_states(workflow.catalog,"SIM-OIL-BEFORE","SIM-OIL-AFTER",profile)
    assert result["outcome"]=="INCONCLUSIVE"

def test_real_simulated_mixture_rejected(workflow):
    workflow.catalog.catalog["records"]["SIM-OIL-AFTER"]["simulated"]=False
    assert compare_states(workflow.catalog,"SIM-OIL-BEFORE","SIM-OIL-AFTER",workflow.profile)["outcome"]=="INCONCLUSIVE"

def test_missing_samples_do_not_pass(workflow):
    rows=[{c:None for c in workflow.profile["channels"]} for _ in range(40)]
    assert summarize(rows,workflow.profile)["valid"] is False
    assert summarize(rows,workflow.profile)["statistical_flag"] is None

def test_out_of_scope_stops_before_model(workflow):
    class Never:
        def chat(self,*args):raise AssertionError("Model must not run")
    workflow.client=Never()
    task=workflow.start("SIM-OIL","左翼裂纹")
    assert task.status=="UNSUPPORTED" and not task.evidence

def test_unknown_case_does_not_fabricate(workflow):
    with pytest.raises(ValueError,match="Unknown case"):
        workflow.start("made-up","油温异常")

def test_unknown_evidence_is_rejected(workflow):
    task=start(workflow)
    report=copy.deepcopy(task.report)
    for key in ["feedback_question","verification","scope","backend","retrieval"]:report.pop(key)
    report["evidence_ids"].append("E9999")
    with pytest.raises(ValueError,match="Unknown evidence"):
        check_report(task,report)

def test_cross_case_and_permission_and_schema(workflow):
    task=start(workflow)
    reg=workflow._registry(task,workflow._hooks(task))
    assert not reg.execute("diagnosis","load_skill",{"name":"engine-temperature"})["ok"]
    assert not reg.execute("diagnosis","query_sensor_data",{"case_id":"OTHER","channels":["E1 OilT"]})["ok"]
    assert not reg.execute("diagnosis","query_sensor_data",{"case_id":"SIM-OIL","channels":["E1 OilT"],"start":-1})["ok"]
    assert not reg.execute("diagnosis","search_manual",{"query":"oil","top_k":True})["ok"]
    assert not reg.execute("diagnosis","search_manual",{"query":"oil","path":"secret"})["ok"]
    assert not reg.execute("diagnosis","bash",{"command":"echo invalid"})["ok"]
    assert not reg.execute("decision","run_subagent",{"role":"diagnosis"})["ok"]

def test_cross_case_evidence_rejected(workflow):
    task=start(workflow)
    task.evidence[1]["case_id"]="OTHER"
    report={k:task.report[k] for k in ["summary","hypotheses","pending_checks","evidence_ids"]}
    with pytest.raises(ValueError,match="Cross-case"):
        check_report(task,report)

def test_cannot_confirm_before_assessment(workflow):
    task=start(workflow)
    with pytest.raises(ValueError,match="REVIEW_PENDING"):
        workflow.confirm(task.task_id,"premature")

def test_task_round_budget(workflow):
    task=start(workflow)
    task.rounds=4;workflow.store.save(task)
    task=workflow.feedback(task.task_id,"继续检查")
    assert task.status=="FAILED_SAFE"

def test_task_id_path_traversal(tmp_path):
    store=TaskStore(tmp_path)
    with pytest.raises(ValueError):store.load("../../other")

def test_model_failure_is_saved(workflow):
    class Broken:
        def chat(self,*_):raise RuntimeError("injected transport failure")
    workflow.client=Broken()
    task=workflow.start("SIM-OIL","油温异常")
    assert task.status=="FAILED_SAFE" and "transport" in task.error
    assert workflow.store.load(task.task_id).status=="FAILED_SAFE"

def test_fabricated_model_report_is_bounded(workflow):
    class Bad(ReplayClient):
        def chat(self,role,messages,tools):
            response=super().chat(role,messages,tools)
            if role=="decision" and not response.get("tool_calls"):
                report=json.loads(response["content"]);report["evidence_ids"].append("E9999")
                response["content"]=json.dumps(report)
            return response
    workflow.client=Bad()
    task=workflow.start("SIM-OIL","油温异常")
    assert task.status=="FAILED_SAFE" and "Unknown evidence" in task.error
    assert task.history.count({"from":"VERIFYING","to":"DIAGNOSING"})<=1

def test_tool_order_can_be_changed_by_model(workflow):
    class SearchFirst(ReplayClient):
        def chat(self,role,messages,tools):
            if role=="diagnosis" and not any(m["role"]=="tool" for m in messages):
                return {"role":"assistant","content":"","tool_calls":[{"function":{
                    "name":"search_manual","arguments":{"query":"oil temperature cooling"}}}]}
            return super().chat(role,messages,tools)
    workflow.client=SearchFirst()
    assert start(workflow).status=="WAITING_FEEDBACK"

def test_infinite_tool_loop_has_budget(tmp_path):
    class Infinite:
        def chat(self,*_):return {"role":"assistant","content":"","tool_calls":[{"function":{"name":"none","arguments":{}}}]}
    hooks=Hooks(tmp_path/"trace.jsonl")
    with pytest.raises(BudgetExceeded):
        agent_loop(Infinite(),"diagnosis","system","{}",ToolRegistry(hooks),hooks,max_steps=2)

def test_ollama_native_http_contract():
    received=[]
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            body=json.dumps({"message":{"role":"assistant","content":"{}"},"done":True}).encode()
            self.send_response(200);self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
        def log_message(self,*_):pass
    server=HTTPServer(("127.0.0.1",0),Handler)
    thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        client=OllamaClient("test",f"http://127.0.0.1:{server.server_port}")
        response=client.chat("verifier",[{"role":"user","content":"check"}],[])
        assert response["content"]=="{}"
        assert received[0]["stream"] is False
        assert received[0]["format"]["anyOf"][0]["properties"]["approved"]["enum"]==[True]
        assert received[0]["format"]["anyOf"][0]["properties"]["issues"]["maxItems"]==0
        assert received[0]["model"]=="test"
    finally:
        server.shutdown();thread.join();server.server_close()


def test_manual_results_exclude_toc_and_have_real_pages(workflow):
    from tools.manual_retrieval import manual_retriever
    hits=manual_retriever(ROOT).search("oil temperature lubrication cooling")
    assert hits
    assert all(h["chapter"].startswith("Chapter ") and h["pdf_page"]>21 for h in hits)
    assert any("Chapter 6:" in h["chapter"] for h in hits)

def test_unresolved_semantic_issues_cannot_pass(workflow):
    class Reject(ReplayClient):
        def chat(self,role,messages,tools):
            if role=="verifier":return {"role":"assistant","content":json.dumps({"approved":True,"issues":["unsupported"]})}
            return super().chat(role,messages,tools)
    workflow.client=Reject()
    task=workflow.start("SIM-OIL","油温异常")
    assert task.status=="FAILED_SAFE"


@pytest.mark.parametrize("summary",[
    "A statistically significant thermal rise was detected.",
    "No statistically significant conclusion can be drawn from this exploratory profile.",
    "目前不能认为该变化具有统计显著性。",
])
def test_structure_validator_does_not_judge_report_wording(workflow,summary):
    # Semantic support is assessed separately by the verifier agent, not a phrase blacklist.
    task=start(workflow)
    report={k:task.report[k] for k in ["summary","hypotheses","pending_checks","evidence_ids"]}
    report["summary"]=summary
    check_report(task,report)


def test_structure_validator_allows_contextual_rechecks(workflow):
    task=start(workflow)
    task.add_evidence("human_feedback","user",{"completed_checks":["measurement_normal"]},True,task.case_id)
    report={k:task.report[k] for k in ["summary","hypotheses","pending_checks","evidence_ids"]}
    report["pending_checks"]=["Recheck oil temperature sensor calibration because new readings conflict with the earlier reported check."]
    check_report(task,report)


def test_ollama_host_accepts_native_host_port(monkeypatch):
    monkeypatch.setenv("OLLAMA_HOST","127.0.0.1:11434")
    assert OllamaClient().base_url=="http://127.0.0.1:11434"


def test_resume_includes_prior_validated_evidence(workflow):
    observed=[]
    class Inspect(ReplayClient):
        def chat(self,role,messages,tools):
            if role=="diagnosis" and len(messages)==2:
                prompt=json.loads(messages[1]["content"])
                if prompt.get("feedback"):
                    kinds={e["source_type"] for e in prompt["prior_evidence"]}
                    assert {"sensor_analysis","manual","historical_case"}<=kinds
                    assert all("task_id" not in e for e in prompt["prior_evidence"])
                    observed.append(True)
            return super().chat(role,messages,tools)
    workflow.client=Inspect()
    task=start(workflow)
    task=workflow.feedback(task.task_id,"模拟：测量装置正常",["measurement_normal"],True)
    assert task.status=="WAITING_FEEDBACK" and observed
    assert all(e["task_id"]==task.task_id for e in task.evidence)


def test_invalid_subagent_final_is_repaired_in_its_own_loop(workflow):
    class OnceInvalid(ReplayClient):
        invalid_sent=False
        def chat(self,role,messages,tools):
            response=super().chat(role,messages,tools)
            if role=="diagnosis" and not response.get("tool_calls") and not self.invalid_sent:
                report=json.loads(response["content"])
                report["evidence_ids"].append("E9999")
                response["content"]=json.dumps(report)
                self.invalid_sent=True
            return response
    workflow.client=OnceInvalid()
    task=start(workflow)
    assert workflow.client.invalid_sent
    assert "E9999" not in task.report["evidence_ids"]
    assert task.history.count({"from":"VERIFYING","to":"DIAGNOSING"})==0
