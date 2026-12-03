"""Explicit scripted model double for reproducible harness acceptance, not LLM inference."""
import json

class ReplayClient:
    def chat(self,role,messages,tools):
        prompt=json.loads(messages[1]["content"])
        seen={m["tool_name"]:json.loads(m["content"]) for m in messages if m["role"]=="tool"}
        def call(tool,**args):
            return {"role":"assistant","content":"","tool_calls":[{"function":{"name":tool,"arguments":args}}]}
        def final(value):return {"role":"assistant","content":json.dumps(value,ensure_ascii=False)}
        if role=="verifier":return final({"approved":True,"issues":[]})
        if role=="decision":
            if "load_skill" not in seen:return call("load_skill",name=prompt.get("skill_id","engine-temperature"))
            if "run_subagent" not in seen:return call("run_subagent",role="diagnosis")
            if not seen["run_subagent"]["ok"]:raise ValueError(seen["run_subagent"]["error"])
            report=seen["run_subagent"]["result"]
            if "request_human_feedback" not in seen:
                return call("request_human_feedback",question="；".join(report["pending_checks"]))
            return final(report)
        prior=prompt.get("prior_evidence",[])
        reuse=bool(prompt.get("feedback")) and {"sensor_analysis","manual","historical_case"}<={e["source_type"] for e in prior}
        if reuse:
            seen={"analyze_sensor_data":{"ok":True,"result":next(e for e in reversed(prior) if e["source_type"]=="sensor_analysis")},
                  "search_manual":{"ok":True,"result":[e for e in prior if e["source_type"]=="manual"]},
                  "search_fault_cases":{"ok":True,"result":[e for e in prior if e["source_type"]=="historical_case"]}}
        for name in ([] if reuse else ["query_sensor_data","analyze_sensor_data","search_manual","search_fault_cases"]):
            if name not in seen:
                if name=="query_sensor_data":return call(name,case_id=prompt["case_id"],channels=prompt["channels"])
                if name=="analyze_sensor_data":
                    if not seen["query_sensor_data"]["ok"]:raise ValueError("Replay sensor query failed")
                    return call(name,data_ref=seen["query_sensor_data"]["result"]["evidence_id"])
                return call(name,query=prompt.get("analysis_profile",{}).get("retrieval_query","oil temperature lubrication cooling"))
        if any(not result["ok"] for result in seen.values()):raise ValueError("Replay tool failed")
        evidence=[]
        for name in ["analyze_sensor_data","search_manual","search_fault_cases"]:
            value=seen[name]["result"];evidence.extend(value if isinstance(value,list) else [value])
        ids=[e["evidence_id"] for e in evidence]
        analysis=seen["analyze_sensor_data"]["result"]
        manual_ids=[e["evidence_id"] for e in evidence if e["source_type"]=="manual"]
        checks={c for e in prompt.get("feedback",[]) for c in e["content"].get("completed_checks",[])}
        feedback_ids=[e["evidence_id"] for e in prompt.get("feedback",[])]
        flag=analysis["content"]["statistical_flag"]
        summary=("当前片段检出选定 Profile 的探索性统计模式。" if flag else
                 "当前数据未检出预设统计模式，或有效数据不足；不能据此排除故障。")
        hypotheses=[{"description":"所选系统的相关因素仍待专业检查，通用资料不能确认当前部件故障。",
                     "status":"unconfirmed","evidence_ids":[analysis["evidence_id"],*manual_ids[:1]]}]
        pending=["请补充专业人员对相关系统的检查结果。"]
        if "measurement_normal" not in checks:
            hypotheses.append({"description":"当前参数测量可靠性尚待核实。","status":"unconfirmed","evidence_ids":manual_ids[:1]})
            pending.insert(0,"请补充当前参数测量可靠性的专业检查结果。")
        else:
            summary+="用户报告测量装置正常，测量相关假设已降低优先级；其他原因仍未确认。"
        return final({"summary":summary,"hypotheses":hypotheses,"pending_checks":pending,"evidence_ids":ids+feedback_ids})
