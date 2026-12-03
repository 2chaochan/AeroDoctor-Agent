"""FAA retrieval facade; originals, document pages and offsets stay attached."""
from rag.retriever import Retriever
from functools import lru_cache

@lru_cache(maxsize=4)
def manual_retriever(root):
    return Retriever(root/"data/processed/manual_chunks.jsonl")
