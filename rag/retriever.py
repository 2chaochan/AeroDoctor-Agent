"""Positive-match TF-IDF retrieval with original text and page/row references."""
import json
import math
from collections import Counter
from .embedding import counts

class Retriever:
    def __init__(self, path):
        self.docs = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        self.vectors = [counts(d["text"]) for d in self.docs]
        df = Counter(k for v in self.vectors for k in v)
        self.idf = {k: math.log((len(self.docs)+1)/(n+1))+1 for k,n in df.items()}
        self.norms = [math.sqrt(sum((n*self.idf[k])**2 for k,n in v.items())) for v in self.vectors]

    def search(self, query, top_k=3):
        q = counts(query)
        qnorm = math.sqrt(sum((n*self.idf.get(k, 0))**2 for k,n in q.items()))
        if not qnorm: return []
        scored = []
        for doc,v,norm in zip(self.docs,self.vectors,self.norms):
            dot = sum(n*v.get(k,0)*self.idf.get(k,0)**2 for k,n in q.items())
            score = dot/(qnorm*norm) if norm else 0
            if score>0: scored.append({**doc,"score":round(score,5),"retrieval":"lexical_tfidf"})
        return sorted(scored,key=lambda d:(-d["score"],d["id"]))[:top_k]
