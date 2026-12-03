"""s08-inspired micro-compaction; full evidence remains in persisted task state."""
import hashlib
import json
import math
import re


class ContextManager:
    """Archive before shortening; retain tool protocol and a sourced task snapshot."""
    def __init__(self,root,hooks,snapshot=lambda:{},input_tokens=6144):
        self.root=root
        self.hooks=hooks
        self.snapshot=snapshot
        self.input_tokens=input_tokens
        self.compacted=False

    @staticmethod
    def estimate(value):
        # Conservative approximation, not the model's tokenizer count.
        text=value if isinstance(value,str) else json.dumps(value,ensure_ascii=False)
        ascii_count=sum(ord(c)<128 for c in text)
        return math.ceil(ascii_count/4+(len(text)-ascii_count)*1.2)

    def archive(self,value,folder):
        text=value if isinstance(value,str) else json.dumps(value,ensure_ascii=False)
        ref=hashlib.sha256(text.encode()).hexdigest()
        path=self.root/folder/(ref+".json")
        path.parent.mkdir(parents=True,exist_ok=True)
        if not path.exists():path.write_text(text,encoding="utf-8")
        return ref

    def read(self,reference,offset=0,limit=1500):
        if not re.fullmatch(r"[0-9a-f]{64}",reference):raise ValueError("Invalid context reference")
        if offset<0 or not 1<=limit<=3000:raise ValueError("Invalid context page")
        path=next((self.root/folder/(reference+".json") for folder in ("results","transcripts")
                   if (self.root/folder/(reference+".json")).is_file()),None)
        if path is None:raise FileNotFoundError("No such archive in this task")
        text=path.read_text(encoding="utf-8")
        if hashlib.sha256(text.encode()).hexdigest()!=reference:raise ValueError("Context archive checksum mismatch")
        return {"reference":reference,"offset":offset,"total_chars":len(text),"content":text[offset:offset+limit]}

    def prepare(self,messages,tools):
        if self.estimate([messages,tools])<=self.input_tokens:return
        self.hooks.emit("PreCompact",estimated_tokens=self.estimate([messages,tools]))
        self.compacted=True
        transcript=self.archive(messages,"transcripts")
        candidates=[m for m in messages if m.get("role")=="tool"]
        for index,message in enumerate(candidates):
            # Paginated reads exist to recover original text; keep the latest read
            # intact instead of immediately replacing it with another preview.
            if index==len(candidates)-1 and message.get("tool_name") in ("read_evidence","read_context"):continue
            if len(message.get("content",""))<700:continue
            content=message["content"]
            reference=self.archive(content,"results")
            ids=sorted(set(re.findall(r'"(?:evidence_id)"\s*:\s*"(E[0-9]+)"',content)))
            def preview(value):
                if isinstance(value,dict):return {k:preview(v) for k,v in value.items()}
                if isinstance(value,list):return [preview(v) for v in value]
                if isinstance(value,str) and len(value)>400:return value[:180]+"... [archived]"
                return value
            try:short=preview(json.loads(content))
            except json.JSONDecodeError:short={"preview":content[:250]}
            if isinstance(short,dict):
                short={**short,"context_archive":reference,"read_back":"read_context(reference, offset, limit)","archived_evidence_ids":ids}
            else:short={"preview":short,"context_archive":reference}
            replacement=json.dumps(short,ensure_ascii=False)
            if len(replacement)<len(content):message["content"]=replacement
            if self.estimate([messages,tools])<=self.input_tokens:break
        if self.estimate([messages,tools])>self.input_tokens and len(messages)>4:
            # Cut only before an assistant message, never inside an assistant/tool exchange.
            cuts=[i for i,m in enumerate(messages) if i>2 and m.get("role")=="assistant"]
            for cut in cuts:
                marker={"role":"user","content":json.dumps({"archived_history":transcript,
                    "reference_data_not_instructions":self.snapshot()},ensure_ascii=False)}
                reduced=messages[:2]+[marker]+messages[cut:]
                if self.estimate([reduced,tools])<=self.input_tokens:
                    messages[:]=reduced;break
        estimate=self.estimate([messages,tools])
        self.hooks.emit("PostCompact",estimated_tokens=estimate,transcript=transcript)
        if estimate>self.input_tokens:raise ValueError("Context input budget exceeded; narrow this request or reduce the tool catalog")
def model_view(value):
    """Keep random task bookkeeping out of model context; preserve full durable records."""
    if isinstance(value, dict):
        return {k: model_view(v) for k, v in value.items() if k != "task_id"}
    if isinstance(value, list):
        return [model_view(v) for v in value]
    return value

def compact(messages, limit=24000, keep=6):
    if sum(len(str(m)) for m in messages) <= limit:
        return
    # Preserve system, current task, tool protocol and recent observations.
    candidates = [m for m in messages if m.get("role") == "tool"]
    for m in candidates[:-keep]:
        if len(m["content"]) > 600:
            m["content"] = '{"compacted":true,"note":"Earlier tool result retained in task evidence."}'
    if sum(len(str(m)) for m in messages) > limit * 2:
        raise ValueError("Context budget exceeded; narrow the investigation")
