"""Build two source-preserving text indexes; no synthetic maintenance records."""
import csv
import json
import re

def build_indexes(root):
    out = root / "data/processed"
    out.mkdir(parents=True, exist_ok=True)
    manual = []
    with (root / "data/raw/manuals/FAA-H-8083-32B_Powerplant_pages.jsonl").open(encoding="utf-8") as f:
        for line in f:
            page = json.loads(line)
            if not re.match(r"^Chapter (1|2|6|10):", str(page.get("chapter", ""))): continue
            text = page.get("text", "")
            if len(text.strip()) < 100: continue
            for start in range(0, len(text), 1000):
                chunk = text[start:start+1200]
                if len(chunk.strip()) < 80: continue
                manual.append({"id": f"FAA-p{page['pdf_page']}-{start}", "text": chunk,
                    "source": page["source_url"], "pdf_page": page["pdf_page"],
                    "printed_page": page.get("printed_page"), "chapter": page.get("chapter"),
                    "offset": start, "source_type": "manual"})
    cases = []
    with (root / "data/raw/maintnet/maintenance.csv").open(encoding="utf-8-sig", newline="") as f:
        for n, row in enumerate(csv.DictReader(f), 1):
            problem = row.get("PROBLEM", "").strip()
            if not problem: continue
            cases.append({"id": f"MaintNet-{n}", "text": problem,
                          "action": row.get("ACTION", ""), "source_type": "historical_case",
                          "source": "data/raw/maintnet/maintenance.csv", "row": n})
    for name, docs in [("manual_chunks", manual), ("maintenance_cases", cases)]:
        (out / (name + ".jsonl")).write_text(
            "".join(json.dumps(d, ensure_ascii=False)+"\n" for d in docs), encoding="utf-8")
    return {"manual_chunks": len(manual), "maintenance_cases": len(cases), "backend": "lexical_tfidf"}
