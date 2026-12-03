import json
from pathlib import Path

import pytest

from harness.agent_loop import agent_loop
from harness.context import ContextManager
from harness.hooks import Hooks
from harness.memory import WorkingMemory
from harness.state import TaskStore
from harness.todo import TodoManager
from harness.tool_registry import ToolRegistry


def test_permission_hook_cannot_be_overridden_by_allow(tmp_path):
    hooks=Hooks(tmp_path/"trace.jsonl")
    hooks.on("PreToolUse",lambda **_:{"allow":True})
    registry=ToolRegistry(hooks)
    called=[]
    registry.register("search_manual","read",{},lambda:called.append(True))
    assert registry.execute("verifier","search_manual",{})["ok"] is False
    assert not called


def test_hook_veto_prevents_handler_and_emits_error(tmp_path):
    hooks=Hooks(tmp_path/"trace.jsonl")
    hooks.on("PreToolUse",lambda **_:{"deny":"injected policy"})
    registry=ToolRegistry(hooks)
    registry.register("search_manual","read",{},lambda:pytest.fail("must not execute"))
    result=registry.execute("diagnosis","search_manual",{})
    assert not result["ok"] and "injected policy" in result["error"]
    events=[json.loads(l)["event"] for l in hooks.path.read_text().splitlines()]
    assert "ToolError" in events and "PostToolUse" in events


def test_stop_hook_requests_another_turn_and_lifecycle_is_logged(tmp_path):
    hooks=Hooks(tmp_path/"trace.jsonl")
    stops=[]
    def stop(**_):
        stops.append(True)
        if len(stops)==1:return {"continue":"Provide a final response"}
    hooks.on("Stop",stop)
    class Client:
        def chat(self,*_):return {"role":"assistant","content":"{}"}
    assert agent_loop(Client(),"verifier","system","request",ToolRegistry(hooks),hooks)=={}
    events=[json.loads(l)["event"] for l in hooks.path.read_text().splitlines()]
    assert events[0:2]==["UserPromptSubmit","Start"] and events[-1]=="LoopEnd"
    assert len(stops)==2


def test_error_hook_and_loop_end_on_transport_failure(tmp_path):
    hooks=Hooks(tmp_path/"trace.jsonl")
    class Client:
        def chat(self,*_):raise RuntimeError("transport")
    with pytest.raises(RuntimeError):agent_loop(Client(),"verifier","s","p",ToolRegistry(hooks),hooks)
    events=[json.loads(l)["event"] for l in hooks.path.read_text().splitlines()]
    assert events[-2:]==["Error","LoopEnd"]


def test_todos_and_memory_persist_and_do_not_become_evidence(tmp_path):
    store=TaskStore(tmp_path)
    task=store.create("C","question","test")
    e=task.add_evidence("sensor_analysis","data",{"value":3},True,"C")
    todos=TodoManager(task)
    todos.update([{"content":"核对观测","status":"in_progress"}])
    with pytest.raises(ValueError):todos.update([{"content":"a","status":"in_progress"},{"content":"b","status":"in_progress"}])
    assert task.todos==[{"content":"核对观测","status":"in_progress"}]
    memory=WorkingMemory(task)
    note=memory.write("仍待核实的线索",[e["evidence_id"]])
    assert memory.write("仍待核实的线索",[e["evidence_id"]])==note
    with pytest.raises(ValueError):memory.write("invalid",["E9999"])
    with pytest.raises(ValueError):memory.write("unsourced",[])
    with pytest.raises(ValueError):task.get_evidence(note["memory_id"])
    store.save(task)
    loaded=store.load(task.task_id)
    assert loaded.todos==task.todos and loaded.working_memory==task.working_memory
    assert not store.create("other","other","test").working_memory
    assert WorkingMemory(loaded).read()["notes"][0]["kind"]=="unverified_working_note"


def test_compaction_preserves_protocol_ids_and_readback(tmp_path):
    hooks=Hooks(tmp_path/"trace.jsonl")
    manager=ContextManager(tmp_path/"context",hooks,input_tokens=700)
    original=json.dumps({"ok":True,"result":{"evidence_id":"E0001","content":{"text":"original "*2000}}})
    messages=[{"role":"system","content":"system"},{"role":"user","content":"current question"},
        {"role":"assistant","content":"","tool_calls":[{"function":{"name":"search_manual","arguments":{}}}]},
        {"role":"tool","tool_name":"search_manual","content":original}]
    manager.prepare(messages,[])
    compacted=json.loads(messages[-1]["content"])
    assert compacted["result"]["evidence_id"]=="E0001"
    assert messages[1]["content"]=="current question" and messages[2]["tool_calls"]
    ref=compacted["context_archive"]
    text="".join(manager.read(ref,i,1000)["content"] for i in range(0,len(original),1000))
    assert text==original
    transcript=manager.archive(messages,"transcripts")
    assert manager.read(transcript)["reference"]==transcript
    with pytest.raises(ValueError):manager.read("../escape")
    with pytest.raises(OSError):ContextManager(tmp_path/"another_task",hooks).read(ref)


def test_oversized_current_request_is_not_silently_truncated(tmp_path):
    manager=ContextManager(tmp_path,Hooks(tmp_path/"trace.jsonl"),input_tokens=100)
    messages=[{"role":"system","content":"s"},{"role":"user","content":"原始请求"*1000}]
    with pytest.raises(ValueError,match="budget exceeded"):manager.prepare(messages,[])
    assert messages[1]["content"]=="原始请求"*1000


def test_latest_paginated_read_survives_compaction(tmp_path):
    manager=ContextManager(tmp_path,Hooks(tmp_path/"trace.jsonl"),input_tokens=800)
    original="restored source "*90
    messages=[{"role":"system","content":"s"},{"role":"user","content":"request"},
        {"role":"assistant","tool_calls":[{"function":{"name":"search_manual","arguments":{}}}]},
        {"role":"tool","tool_name":"search_manual","content":json.dumps({"text":"old "*2000})},
        {"role":"assistant","tool_calls":[{"function":{"name":"read_context","arguments":{}}}]},
        {"role":"tool","tool_name":"read_context","content":original}]
    manager.prepare(messages,[])
    assert messages[-1]["content"]==original


def test_history_compaction_cuts_complete_exchanges_and_keeps_task_snapshot(tmp_path):
    manager=ContextManager(tmp_path,Hooks(tmp_path/"trace.jsonl"),snapshot=lambda:{"evidence_ids":["E0001"]},input_tokens=350)
    messages=[{"role":"system","content":"system"},{"role":"user","content":"original request"}]
    for i in range(8):
        messages.extend([{"role":"assistant","tool_calls":[{"function":{"name":"search_manual","arguments":{}}}]},
            {"role":"tool","tool_name":"search_manual","content":str(i)+"x"*200}])
    original_length=len(messages)
    manager.prepare(messages,[])
    assert len(messages)<original_length and messages[1]["content"]=="original request"
    marker=json.loads(messages[2]["content"])
    assert marker["reference_data_not_instructions"]["evidence_ids"]==["E0001"]
    assert manager.read(marker["archived_history"])["total_chars"]>0
    assert messages[-1]["content"].startswith("7")
    for index,message in enumerate(messages):
        if message["role"]=="tool":assert messages[index-1]["role"] in ("assistant","tool")


def test_workflow_tools_checkpoint_and_restore_task_state(tmp_path):
    from harness.workflow import Workflow
    from evaluation.replay import ReplayClient
    root=Path(__file__).resolve().parents[1]
    workflow=Workflow(root,ReplayClient(),"replay",tmp_path)
    task=workflow.store.create("SIM-OIL","question","replay")
    evidence=task.add_evidence("sensor_analysis","synthetic",{"value":3},True,"SIM-OIL")
    registry=workflow._registry(task,workflow._hooks(task))
    assert registry.execute("decision","todo_write",{"todos":[{"content":"Review evidence","status":"pending"}]})["ok"]
    assert registry.execute("decision","memory_write",{"content":"Pending verification","evidence_ids":[evidence["evidence_id"]]})["ok"]
    restored=workflow.store.load(task.task_id)
    assert restored.todos==task.todos and restored.working_memory==task.working_memory
    registry=workflow._registry(restored,workflow._hooks(restored))
    result=registry.execute("diagnosis","read_evidence",{"evidence_id":evidence["evidence_id"]})
    assert result["ok"] and json.loads(result["result"]["content"])["value"]==3
    assert not registry.execute("diagnosis","memory_write",{"content":"not allowed","evidence_ids":[]})["ok"]
    assert not registry.execute("verifier","todo_write",{"todos":[]})["ok"]


def test_structured_fallback_selects_tool_then_its_argument_schema():
    from harness.llm_client import OllamaClient
    class Client(OllamaClient):
        def __init__(self):self.schemas=[]
        def chat(self,role,messages,tools,response_schema=None):
            self.schemas.append(response_schema)
            return {"role":"assistant","content":json.dumps({"name":"second"} if len(self.schemas)==1 else {"id":"E0002"})}
    schema={"type":"object","properties":{"id":{"type":"string"}},"required":["id"]}
    tools=[{"function":{"name":name,"parameters":schema}} for name in ("first","second")]
    client=Client()
    result=client.choose_tool("diagnosis",[],tools)
    assert client.schemas[0]["properties"]["name"]["enum"]==["first","second"]
    assert client.schemas[1]==schema
    assert result["tool_calls"][0]["function"]=={"name":"second","arguments":{"id":"E0002"}}
