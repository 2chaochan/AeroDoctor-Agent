"""External historical experience; no implicit link to the current flight."""
from rag.retriever import Retriever
from functools import lru_cache
import os

def case_retriever(root):
    return _retriever(root, os.getenv("AERODOCTOR_RETRIEVAL", "dense"))

@lru_cache(maxsize=4)
def _retriever(root, backend):
    return Retriever(root/"data/processed/maintenance_cases.jsonl", backend=backend)
