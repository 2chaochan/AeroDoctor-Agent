import json
import os
from pathlib import Path

import pytest

from evaluation.replay import ReplayClient
from evaluation.prepare import prepare_demo
from rag.index import build_indexes
from harness.workflow import Workflow
from harness.terminal import Terminal

ROOT=Path(__file__).resolve().parents[1]


class Router:
    def __init__(self,*intents):self.intents=list(intents)
    def parse(self,text,context):return self.intents.pop(0)


def intent(action,case_id="",after_ref="",normal=False,skill_id=""):
    return {"action":action,"case_id":case_id,"after_ref":after_ref,
            "measurement_normal":normal,"message":"","skill_id":skill_id}


class ConversationalReplay(ReplayClient):
    def chat(self,role,messages,tools,response_schema=None):
        if role=="conversation":
            payload=json.loads(messages[1]["content"])
            return {"role":"assistant","content":json.dumps({"answer":"目前只能确认统计趋势，候选原因仍待核实。",
                "evidence_ids":[payload["evidence"][0]["evidence_id"]]})}
        return super().chat(role,messages,tools)


@pytest.fixture
def terminal(tmp_path,monkeypatch):
    monkeypatch.setenv("AERODOCTOR_RETRIEVAL","lexical")
    prepare_demo(ROOT)
    build_indexes(ROOT)
    workflow=Workflow(ROOT,ConversationalReplay(),"replay",tmp_path/"runtime")
    lines=[]
    t=Terminal(workflow,Router(),input_fn=lambda prompt:"/exit",output_fn=lines.append)
    t.lines=lines
    return t


def test_prompt_case_clarification_preserves_original_question(terminal):
    terminal.router=Router(intent("start"),intent("select_case","SIM-OIL"))
    terminal.handle("请分析发动机滑油温度异常")
    assert terminal.current() is None
    assert terminal.session["pending_question"]=="请分析发动机滑油温度异常"
    terminal.handle("先用模拟数据")
    task=terminal.current()
    assert task.question=="请分析发动机滑油温度异常"
    assert task.status=="WAITING_FEEDBACK" and task.case_id=="SIM-OIL"


def test_terminal_full_interaction_and_explicit_confirmation(terminal):
    terminal.router=Router(intent("start","SIM-OIL"),intent("feedback",normal=True),
        intent("assess"),intent("assess",after_ref="SIM-OIL-AFTER"),intent("confirm"),intent("confirm"))
    terminal.handle("用模拟数据分析滑油温度异常")
    terminal.handle("专业人员已确认温度测量装置正常")
    assert terminal.current().rounds==2
    terminal.handle("已经处置，请评估维修后数据")
    assert terminal.current().status=="WAITING_FEEDBACK"
    terminal.handle("使用 SIM-OIL-AFTER")
    assert terminal.current().status=="REVIEW_PENDING"
    terminal.handle("现在可以关闭吗？")
    assert terminal.current().status=="REVIEW_PENDING"
    terminal.handle("确认关闭本次任务")
    assert terminal.current().status=="CLOSED"


def test_question_is_not_recorded_as_a_measurement_result(terminal):
    terminal.router=Router(intent("start","SIM-OIL"),intent("feedback",normal=True))
    terminal.handle("模拟数据滑油温度异常")
    before=len(terminal.current().evidence)
    terminal.handle("温度传感器是正常的吗？")
    assert len(terminal.current().evidence)==before
    assert terminal.current().rounds==1
    assert any("候选原因仍待核实" in line for line in terminal.lines)


def test_exit_saves_waiting_task_and_does_not_close(terminal):
    terminal.router=Router(intent("start","SIM-OIL"))
    terminal.handle("模拟滑油温度异常")
    task_id=terminal.current().task_id
    terminal.run()
    restored=Terminal(terminal.workflow,Router(),session_path=terminal.path,output_fn=lambda text:None)
    assert restored.current().task_id==task_id
    assert restored.current().status=="WAITING_FEEDBACK"
    assert restored.session["dialogue"]


def test_bad_after_record_does_not_mutate_task(terminal):
    terminal.router=Router(intent("start","SIM-OIL"),intent("assess",after_ref="not-a-record"))
    terminal.handle("模拟油温异常")
    before=len(terminal.current().evidence)
    with pytest.raises(ValueError,match="不是当前案例"):
        terminal.handle("使用未注册记录进行复检")
    assert len(terminal.current().evidence)==before


def test_explanation_keeps_diagnostic_state(terminal):
    terminal.router=Router(intent("start","SIM-OIL"),intent("explain"))
    terminal.handle("模拟油温异常")
    original=terminal.current()
    terminal.handle("为什么提出这个候选原因？")
    assert terminal.current().rounds==original.rounds
    assert terminal.current().status==original.status
    assert any(line.startswith("依据：") for line in terminal.lines)


def test_no_cli_command_enters_terminal(monkeypatch):
    import app
    invoked=[]
    monkeypatch.setattr("sys.argv",["app.py"])
    monkeypatch.setattr(Terminal,"run",lambda self:invoked.append(True))
    assert app.main()==0 and invoked==[True]


def test_unknown_case_never_falls_back_to_selected_case(terminal):
    terminal.router=Router(intent("start","SIM-OIL"))
    terminal.handle("模拟滑油温度异常")
    previous=terminal.current().task_id
    with pytest.raises(ValueError,match="未知案例"):
        terminal.handle("请分析 CASE-UNKNOWN 的油温异常")
    assert terminal.current().task_id==previous


def test_router_cannot_close_without_explicit_user_confirmation(terminal):
    terminal.router=Router(intent("start","SIM-OIL"),intent("assess",after_ref="SIM-OIL-AFTER"),intent("confirm"))
    terminal.handle("模拟滑油温度异常")
    terminal.handle("已处置，使用 SIM-OIL-AFTER 复检")
    assert terminal.current().status=="REVIEW_PENDING"
    terminal.handle("解释一下报告")
    assert terminal.current().status=="REVIEW_PENDING"


def test_oil_trend_definition_and_units_are_explicit(terminal):
    from tools.anomaly_analysis import summarize
    catalog=terminal.workflow.catalog
    rows=catalog.load("SIM-OIL-BEFORE",terminal.workflow.profile["channels"])
    result=summarize(rows,terminal.workflow.profile)
    assert 29<result["oil_temperature_delta"]<31
    assert result["oil_temperature_last_third_mean"]-result["oil_temperature_first_third_mean"]==pytest.approx(result["oil_temperature_delta"])
    assert "not a difference between different channels" in result["oil_temperature_delta_definition"]
    assert catalog.record("SIM-OIL-BEFORE")["channel_units"]["OAT"]=="degC"


def test_negative_confirmation_does_not_close(terminal):
    terminal.router=Router(intent("start","SIM-OIL"),intent("assess",after_ref="SIM-OIL-AFTER"),intent("confirm"))
    terminal.handle("模拟滑油温度异常")
    terminal.handle("已处置，使用 SIM-OIL-AFTER 复检")
    terminal.handle("我不确认关闭任务，先保留")
    assert terminal.current().status=="REVIEW_PENDING"


def test_terminal_keeps_selected_pressure_skill_while_asking_for_case(terminal):
    terminal.router=Router(intent("start",skill_id="oil-pressure"),intent("select_case","SIM-PRESSURE"))
    terminal.handle("滑油压力持续下降，请分析")
    assert terminal.current() is None and terminal.session["skill_id"]=="oil-pressure"
    terminal.handle("使用模拟压力案例")
    assert terminal.current().scenario_id=="oil_pressure"
    assert terminal.context()["skill_id"]=="oil-pressure"


def test_terminal_routes_rpm_without_temperature_skill(terminal):
    terminal.router=Router(intent("start","SIM-RPM",skill_id="engine-speed"))
    terminal.handle("使用模拟转速数据排查转速波动")
    assert terminal.current().scenario_id=="engine_speed"
    assert set(terminal.context()["skills"])=={"engine-temperature","oil-pressure","engine-speed"}
