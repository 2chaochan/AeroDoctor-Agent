"""External historical experience; no implicit link to the current flight."""
from rag.retriever import Retriever
from functools import lru_cache

@lru_cache(maxsize=4)
def case_retriever(root):
    return Retriever(root/"data/processed/maintenance_cases.jsonl")
