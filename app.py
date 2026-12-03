"""One CLI for preparation, oil-temperature investigation, feedback and replay."""
import argparse
import json
from pathlib import Path
from dataclasses import asdict

ROOT=Path(__file__).resolve().parent

def output(value):
    print(json.dumps(value,ensure_ascii=False,indent=2))

def prepare(real=False, vectors=False):
    from evaluation.prepare import prepare_demo,prepare_real
    from rag.index import build_indexes
    prepare_demo(ROOT)
    result=build_indexes(ROOT)
    if real:result["real_case"]=prepare_real(ROOT)
    if vectors:
        from rag.index import build_vector_indexes
        result["vectors"]=build_vector_indexes(ROOT)
    return result

def check():
    resources=json.loads((ROOT/"config/resources.json").read_text(encoding="utf-8"))
    keys=["maintnet","ngafid_header","ngafid_stats","ngafid_flight_data","manual_rag_text",
          "manual_pages","manual_chapters","embedding_model","qwen_gguf","vision_projector"]
    missing=[resources[k] for k in keys if not (ROOT/resources[k]).exists()]
    output({"resource_paths_ok":not missing,"missing":missing,
            "prepared":(ROOT/"data/processed/case_registry.json").exists()})
    return bool(missing)

def main():
    parser=argparse.ArgumentParser(description="AeroDoctor：发动机温度、压力与转速交互排障")
    parser.add_argument("--check",action="store_true")
    sub=parser.add_subparsers(dest="command")
    chat=sub.add_parser("chat",help="启动持续交互的 Harness 终端")
    chat.add_argument("--session",default="terminal",help="会话名称，默认恢复上次终端任务")
    prep=sub.add_parser("prepare",help="构建本地文本索引和模拟数据；可选提取真实航班")
    prep.add_argument("--real",action="store_true")
    prep.add_argument("--vectors",action="store_true",help="构建 BGE-M3 + FAISS 向量索引")
    demo=sub.add_parser("demo",help="使用明确标记的模拟数据跑完反馈与复检闭环")
    demo.add_argument("--backend",choices=["replay","ollama"],default="ollama")
    start=sub.add_parser("start")
    start.add_argument("--case",required=True);start.add_argument("--message",required=True)
    start.add_argument("--skill",choices=["engine-temperature","oil-pressure","engine-speed"])
    start.add_argument("--backend",choices=["replay","ollama"],default="ollama")
    for name in ["feedback","assess","confirm","status"]:
        cmd=sub.add_parser(name);cmd.add_argument("task_id")
        if name!="status":cmd.add_argument("--backend",choices=["replay","ollama"])
        if name=="feedback":
            cmd.add_argument("--text",required=True)
            cmd.add_argument("--measurement-normal",action="store_true")
            cmd.add_argument("--simulated",action="store_true")
        if name=="assess":
            cmd.add_argument("--after",required=True);cmd.add_argument("--disposition",required=True)
            cmd.add_argument("--simulated",action="store_true")
        if name=="confirm":cmd.add_argument("--note",required=True)
    args=parser.parse_args()
    if args.check:return int(check())
    if args.command=="prepare":output(prepare(args.real,args.vectors));return 0
    if args.command is None:args.command="chat";args.session="terminal"
    from harness.state import TaskStore
    store=TaskStore(ROOT/"runtime/tasks")
    if args.command=="status":output(asdict(store.load(args.task_id)));return 0
    if not (ROOT/"data/processed/case_registry.json").exists():prepare()
    if not (ROOT/"data/processed/manual_chunks.jsonl").exists():prepare()
    if args.command=="chat":
        import re
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}",args.session):raise ValueError("Invalid session name")
        from harness.llm_client import OllamaClient
        from harness.workflow import Workflow
        from harness.terminal import Terminal
        Terminal(Workflow(ROOT,OllamaClient(),"ollama"),
                 session_path=ROOT/"runtime"/(args.session+"-session.json")).run()
        return 0
    backend=args.backend
    if backend is None:backend=store.load(args.task_id).backend
    if backend=="replay":
        from evaluation.replay import ReplayClient
        client=ReplayClient()
    else:
        from harness.llm_client import OllamaClient
        client=OllamaClient()
    from harness.workflow import Workflow
    workflow=Workflow(ROOT,client,backend)
    if args.command=="demo":
        task=workflow.start("SIM-OIL","请分析发动机滑油温度异常")
        statuses=[task.status]
        if task.status=="WAITING_FEEDBACK":
            task=workflow.feedback(task.task_id,"模拟：专业人员报告温度测量装置正常。",
                                   ["measurement_normal"],simulated=True);statuses.append(task.status)
        if task.status=="WAITING_FEEDBACK":
            task=workflow.assess(task.task_id,"SIM-OIL-AFTER","模拟：已完成专业检查及处置，提供模拟复检数据。",
                                 simulated=True);statuses.append(task.status)
        if task.status=="REVIEW_PENDING":
            task=workflow.confirm(task.task_id,"人工确认模拟回放结果；仅结束演示任务，不代表维修或放行。")
            statuses.append(task.status)
        output({"task_id":task.task_id,"backend":backend,"is_simulated":True,"statuses":statuses,
                "status":task.status,"error":task.error,"report":task.report,
                "state_file":str(store.path(task.task_id)),"trace_file":str(ROOT/"runtime/traces"/(task.task_id+".jsonl"))})
        return 0 if task.status=="CLOSED" else 1
    if args.command=="start":task=workflow.start(args.case,args.message,args.skill)
    elif args.command=="feedback":
        task=workflow.feedback(args.task_id,args.text,["measurement_normal"] if args.measurement_normal else [],args.simulated)
    elif args.command=="assess":task=workflow.assess(args.task_id,args.after,args.disposition,args.simulated)
    else:task=workflow.confirm(args.task_id,args.note)
    output(asdict(task))
    return 1 if task.status=="FAILED_SAFE" else 0

if __name__=="__main__":
    try:raise SystemExit(main())
    except (ValueError,OSError,RuntimeError) as exc:
        output({"error":str(exc)});raise SystemExit(1)
