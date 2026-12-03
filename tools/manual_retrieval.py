"""FAA retrieval facade; originals, document pages and offsets stay attached."""
from rag.retriever import Retriever
from functools import lru_cache
import os

def manual_retriever(root):
    return _retriever(root, os.getenv("AERODOCTOR_RETRIEVAL", "dense"))

@lru_cache(maxsize=4)
def _retriever(root, backend):
    return Retriever(root/"data/processed/manual_chunks.jsonl", backend=backend)
