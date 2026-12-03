"""Real local Qwen + BGE-M3/FAISS acceptance, with explicitly simulated feedback."""
import argparse
import json
import os
import time
from pathlib import Path


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--persistent",action="store_true",help="Also test persistent anomaly re-diagnosis")
    parser.add_argument("--skill",default="engine-temperature",choices=["engine-temperature","oil-pressure","engine-speed"])
    args=parser.parse_args()
    os.environ["AERODOCTOR_RETRIEVAL"]="dense"
    from harness.llm_client import OllamaClient
    from harness.workflow import Workflow
    from tools.manual_retrieval import manual_retriever
    from tools.case_retrieval import case_retriever
    import numpy as np

    root=Path(__file__).resolve().parents[1]
    trace=root/"runtime/live-check-llm.jsonl"
    workflow=Workflow(root,OllamaClient(trace_path=trace),"ollama")
    profile=next(p for p in workflow.profiles.values() if p["skill_id"]==args.skill)
    case_id=next(key for key,case in workflow.catalog.catalog["cases"].items()
                 if case.get("simulated") and case.get("scenario_id")==profile["scenario_id"])
    stages=[]
    started=time.monotonic()

    def expect(task,status,stage):
        stages.append({"stage":stage,"status":task.status})
        print(stage,task.task_id,task.status,flush=True)
        if task.status!=status:
            raise RuntimeError(f"{stage}: expected {status}, got {task.status}: {task.error}")

    task=workflow.start(case_id,"请分析发动机"+profile["title"]+"异常",args.skill)
    expect(task,"WAITING_FEEDBACK","diagnosis")
    task=workflow.feedback(task.task_id,"模拟反馈：专业人员报告本参数测量装置正常，其他部件尚未确认。",
                           ["measurement_normal"],simulated=True)
    expect(task,"WAITING_FEEDBACK","human_feedback_and_resume")
    if args.persistent:
        task=workflow.assess(task.task_id,case_id+"-PERSIST","模拟反馈：已做专业检查及处置，提供仍有异常的模拟复检曲线。",True)
        expect(task,"WAITING_FEEDBACK","persistent_anomaly_returns_to_diagnosis")
    task=workflow.assess(task.task_id,case_id+"-AFTER","模拟反馈：再次检查及处置后，提供新的模拟复检曲线。",True)
    expect(task,"REVIEW_PENDING","post_action_comparison")
    task=workflow.confirm(task.task_id,"人工确认：仅关闭本次模拟回放任务，不代表真实维修成功或放行。")
    expect(task,"CLOSED","human_confirmation")

    source_evidence=[e for e in task.evidence if e["source_type"] in ("manual","historical_case")]
    assert source_evidence and all(e["content"]["retrieval"]=="bge_m3_faiss" for e in source_evidence)
    calls=[json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines()]
    calls=[c for c in calls if c.get("task_id")==task.task_id]
    assert {"decision","diagnosis","verifier"}<={c["role"] for c in calls}
    task_llm_trace=root/"runtime/traces"/(task.task_id+".llm.jsonl")
    task_llm_trace.write_text("".join(json.dumps(c,ensure_ascii=False)+"\n" for c in calls),encoding="utf-8")
    retriever=manual_retriever(root)
    query=profile["title"]+"异常的原理与检查"
    vectors=retriever.encoder.encode([query])
    norm=float(np.linalg.norm(vectors[0]))
    assert vectors.shape==(1,1024) and abs(norm-1)<1e-4
    cross_language=retriever.search(query,3)
    assert cross_language and all(h.get("pdf_page") for h in cross_language)
    report={
        "passed":True,"task_id":task.task_id,"model":workflow.client.model,
        "skill_id":args.skill,"scenario_id":task.scenario_id,
        "llm_backend":"ollama","retrieval":"bge_m3_faiss","embedding_model":"BAAI/bge-m3",
        "embedding_device":"cpu","embedding_dimension":1024,"query_vector_norm":norm,
        "sensor_data":"explicitly synthetic","human_feedback":"preset simulated reports plus explicit confirmation",
        "stages":stages,"diagnostic_rounds":task.rounds,"llm_calls":len(calls),
        "model_roles":sorted({c["role"] for c in calls}),
        "prompt_tokens":sum(c.get("prompt_eval_count") or 0 for c in calls),
        "generated_tokens":sum(c.get("eval_count") or 0 for c in calls),
        "elapsed_seconds":round(time.monotonic()-started,2),
        "manual_vectors":retriever.index.ntotal,"case_vectors":case_retriever(root).index.ntotal,
        "retrieved_evidence":len(source_evidence),
        "cross_language_hits":[{"id":h["id"],"pdf_page":h["pdf_page"],"chapter":h["chapter"],"score":h["score"]} for h in cross_language],
        "cross_language_query":query,
        "assessment":task.report["assessment"]["content"]["outcome"],
        "state_file":f"runtime/tasks/{task.task_id}.json",
        "tool_trace":f"runtime/traces/{task.task_id}.jsonl","llm_trace":f"runtime/traces/{task.task_id}.llm.jsonl",
        "limits":["Not a real maintenance validation","No verified historical before/after pairing","No diagnostic accuracy claimed"],
    }
    output_name={"oil_temperature":"acceptance"}.get(task.scenario_id,task.scenario_id+"_acceptance")
    (root/"evaluation"/(output_name+".json")).write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
