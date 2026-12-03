"""BGE-M3 + FAISS retrieval; lexical mode is an explicit test baseline only."""
import hashlib
import json
import math
import os
import re
from collections import Counter
from .embedding import counts

class Retriever:
    def __init__(self, path, backend=None):
        self.backend = backend or os.getenv("AERODOCTOR_RETRIEVAL", "dense")
        self.docs = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        if self.backend == "dense":
            import faiss
            import numpy as np
            from .embedding import get_encoder

            root = path.parents[2]
            folder = root / "data/vector_store"
            meta_path = folder / (path.stem + ".meta.json")
            index_path = folder / (path.stem + ".index")
            if not meta_path.exists() or not index_path.exists():
                raise ValueError("Dense indexes missing; run app.py prepare --vectors")
            self.encoder = get_encoder(root)
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if meta["source_sha256"] != hashlib.sha256(path.read_bytes()).hexdigest():
                raise ValueError("Stale dense index: source changed; rebuild with prepare --vectors")
            if meta["encoder"] != self.encoder.identity:
                raise ValueError("Dense encoder configuration changed; rebuild indexes")
            if meta["index_sha256"] != hashlib.sha256(index_path.read_bytes()).hexdigest():
                raise ValueError("Dense index checksum mismatch")
            self.index = faiss.deserialize_index(np.frombuffer(index_path.read_bytes(), dtype="uint8").copy())
            if self.index.ntotal != len(self.docs) or self.index.d != 1024:
                raise ValueError("Dense index shape mismatch")
            return
        if self.backend != "lexical":
            raise ValueError("Unknown retrieval backend")
        self.vectors = [counts(d["text"]) for d in self.docs]
        df = Counter(k for v in self.vectors for k in v)
        self.idf = {k: math.log((len(self.docs)+1)/(n+1))+1 for k,n in df.items()}
        self.norms = [math.sqrt(sum((n*self.idf[k])**2 for k,n in v.items())) for v in self.vectors]

    def search(self, query, top_k=3):
        if not query.strip():
            return []
        original_query = query
        # Scenario provenance is not the maintenance phenomenon being retrieved.
        query = re.sub(r"\b(synthetic|simulated|simulation|replay|exploratory|trace)\b", " ", query, flags=re.I)
        query = " ".join(query.split())
        if not query:
            return []
        if self.backend == "dense":
            scores, positions = self.index.search(self.encoder.encode([query]), min(top_k, len(self.docs)))
            return [{**self.docs[int(i)], "score": round(float(score), 5),
                     "retrieval": "bge_m3_faiss", "query": query, "original_query": original_query}
                    for i, score in zip(positions[0], scores[0]) if i >= 0]
        q = counts(query)
        qnorm = math.sqrt(sum((n*self.idf.get(k, 0))**2 for k,n in q.items()))
        if not qnorm: return []
        scored = []
        for doc,v,norm in zip(self.docs,self.vectors,self.norms):
            dot = sum(n*v.get(k,0)*self.idf.get(k,0)**2 for k,n in q.items())
            score = dot/(qnorm*norm) if norm else 0
            if score>0: scored.append({**doc,"score":round(score,5),"retrieval":"lexical_tfidf"})
        return sorted(scored,key=lambda d:(-d["score"],d["id"]))[:top_k]
