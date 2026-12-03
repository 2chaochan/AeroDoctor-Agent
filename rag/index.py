"""Build two source-preserving text indexes; no synthetic maintenance records."""
import csv
import json
import re
import hashlib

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
    return {"manual_chunks": len(manual), "maintenance_cases": len(cases), "stage": "source_documents"}


def build_vector_indexes(root):
    """Persist independent manual/case FAISS indexes and provenance manifests."""
    import faiss
    from .embedding import get_encoder

    encoder = get_encoder(root)
    output = root / "data/vector_store"
    output.mkdir(parents=True, exist_ok=True)
    summary = {}
    for name in ["manual_chunks", "maintenance_cases"]:
        source = root / "data/processed" / (name + ".jsonl")
        source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        docs = [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines()]
        meta_path = output / (name + ".meta.json")
        index_path = output / (name + ".index")
        if meta_path.exists() and index_path.exists():
            previous = json.loads(meta_path.read_text(encoding="utf-8"))
            if previous.get("source_sha256") == source_hash and previous.get("encoder") == encoder.identity:
                summary[name] = {"documents": len(docs), "reused": True}
                continue
        vectors = encoder.encode([d["text"] for d in docs], progress=True)
        index = faiss.IndexFlatIP(encoder.dimension)
        index.add(vectors)
        temporary = index_path.with_suffix(".tmp")
        temporary.write_bytes(faiss.serialize_index(index).tobytes())
        temporary.replace(index_path)
        meta_path.write_text(json.dumps({
            "backend": "bge_m3_faiss", "metric": "cosine_via_normalized_inner_product",
            "source_sha256": source_hash, "documents": len(docs), "encoder": encoder.identity,
            "index_sha256": hashlib.sha256(index_path.read_bytes()).hexdigest(),
        }, indent=2), encoding="utf-8")
        summary[name] = {"documents": len(docs), "reused": False}
    return {"backend": "bge_m3_faiss", "indexes": summary}
