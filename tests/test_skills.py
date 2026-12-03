import json
from pathlib import Path

import pytest

from evaluation.prepare import prepare_demo
from evaluation.replay import ReplayClient
from harness.workflow import Workflow
from tools.anomaly_analysis import summarize

ROOT=Path(__file__).resolve().parents[1]
SCENARIOS=[("SIM-PRESSURE","oil-pressure","oil_pressure","滑油压力持续下降","E1 OilP"),
           ("SIM-RPM","engine-speed","engine_speed","发动机转速波动","E1 RPM")]


@pytest.fixture
def workflow(tmp_path,monkeypatch):
    monkeypatch.setenv("AERODOCTOR_RETRIEVAL","lexical")
    prepare_demo(ROOT)
    return Workflow(ROOT,ReplayClient(),"replay",tmp_path/"runtime")


@pytest.mark.parametrize("case_id,skill,scenario,question,channel",SCENARIOS)
def test_new_skill_complete_loop_and_persistent_feedback(workflow,case_id,skill,scenario,question,channel):
    task=workflow.start(case_id,question,skill)
    assert task.status=="WAITING_FEEDBACK",task.error
    assert task.scenario_id==scenario
    analysis=next(e["content"] for e in task.evidence if e["source_type"]=="sensor_analysis")
    assert analysis["metric"]["channel"]==channel and analysis["statistical_flag"] is True
    task=workflow.feedback(task.task_id,"模拟：测量装置正常",["measurement_normal"],True)
    assert task.status=="WAITING_FEEDBACK"
    task=workflow.assess(task.task_id,case_id+"-PERSIST","模拟：处置后异常仍在",True)
    assert task.status=="WAITING_FEEDBACK"
    task=workflow.assess(task.task_id,case_id+"-AFTER","模拟：提供新的复检记录",True)
    assert task.status=="REVIEW_PENDING"
    task=workflow.confirm(task.task_id,"确认关闭模拟任务")
    assert task.status=="CLOSED"
    assert workflow.store.load(task.task_id).scenario_id==scenario
    trace=workflow.runtime/"traces"/(task.task_id+".jsonl")
    events=[json.loads(l) for l in trace.read_text(encoding="utf-8").splitlines()]
    assert any(e.get("tool")=="load_skill" and e.get("arguments",{}).get("name")==skill for e in events)


@pytest.mark.parametrize("case_id,skill,scenario,question,channel",SCENARIOS)
def test_existing_api_routes_registered_profiles(workflow,case_id,skill,scenario,question,channel):
    task=workflow.start(case_id,question)
    assert task.status=="WAITING_FEEDBACK" and task.scenario_id==scenario


def test_resuming_interleaved_tasks_keeps_each_profile(workflow):
    pressure=workflow.start("SIM-PRESSURE","油压下降")
    rpm=workflow.start("SIM-RPM","转速波动")
    pressure=workflow.feedback(pressure.task_id,"模拟：补充检查反馈")
    assert pressure.scenario_id=="oil_pressure" and pressure.status=="WAITING_FEEDBACK"
    assert workflow.profile_for(pressure)["metric"]["channel"]=="E1 OilP"
    assert workflow.profile_for(rpm)["metric"]["channel"]=="E1 RPM"
    reg=workflow._registry(pressure,workflow._hooks(pressure))
    assert not reg.execute("decision","load_skill",{"name":"engine-speed"})["ok"]


def test_multiple_topics_require_explicit_skill(workflow):
    task=workflow.start("SIM-PRESSURE","油压下降且发动机转速波动")
    assert task.status=="UNSUPPORTED"
    selected=workflow.start("SIM-PRESSURE","油压下降且发动机转速波动","oil-pressure")
    assert selected.status=="WAITING_FEEDBACK"


def test_rpm_variation_is_dimensionless_and_pressure_delta_has_direction(workflow):
    pressure=workflow.profiles["oil_pressure"]
    rpm=workflow.profiles["engine_speed"]
    p=summarize(workflow.catalog.load("SIM-PRESSURE-BEFORE",pressure["channels"]),pressure)
    r=summarize(workflow.catalog.load("SIM-RPM-BEFORE",rpm["channels"]),rpm)
    assert p["oil_pressure_delta"] < -20
    assert 0.05 < r["rpm_coefficient_of_variation"] < 0.08
    assert r["metric"]["standard_deviation"] > 100


def test_legacy_task_snapshot_defaults_to_temperature(workflow):
    task=workflow.start("SIM-OIL","油温异常")
    path=workflow.store.path(task.task_id)
    snapshot=json.loads(path.read_text(encoding="utf-8"));snapshot.pop("scenario_id")
    path.write_text(json.dumps(snapshot,ensure_ascii=False),encoding="utf-8")
    assert workflow.profile_for(workflow.store.load(task.task_id))["skill_id"]=="engine-temperature"


def test_invalid_draft_can_recover_with_model_selected_tools(workflow):
    class StalledNative(ReplayClient):
        choices=0
        def chat(self,role,messages,tools):
            if role=="diagnosis" and not any(m["role"]=="tool" for m in messages):
                return {"role":"assistant","content":json.dumps({"summary":"unobserved draft",
                    "hypotheses":[{"description":"unconfirmed","status":"unconfirmed","evidence_ids":["E9999"]}],
                    "pending_checks":["collect observations"],"evidence_ids":["E9999"]})}
            return super().chat(role,messages,tools)
        def choose_tool(self,role,messages,tools):
            self.choices+=1
            assert not any("E9999" in m.get("content","") for m in messages if m["role"]=="assistant")
            return super().chat(role,messages,tools)
    workflow.client=StalledNative()
    task=workflow.start("SIM-PRESSURE","油压下降")
    assert task.status=="WAITING_FEEDBACK",task.error
    assert workflow.client.choices>=4
    assert all(e["evidence_id"]!="E9999" for e in task.evidence)
