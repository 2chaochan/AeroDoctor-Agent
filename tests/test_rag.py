"""Index integrity failures must never silently switch back to lexical retrieval."""
import json
from pathlib import Path

import pytest

faiss = pytest.importorskip("faiss")
import numpy as np

from rag.index import build_vector_indexes
from rag.retriever import Retriever


class SmallEncoder:
    dimension = 1024
    identity = {"model": "test-double", "dimension": 1024}

    def encode(self, texts, **kwargs):
        vectors = np.zeros((len(texts), 1024), dtype="float32")
        for i, text in enumerate(texts):
            vectors[i, 0 if "oil" in text else 1] = 1
        return vectors


@pytest.fixture
def corpus(tmp_path, monkeypatch):
    folder = tmp_path / "data/processed"
    folder.mkdir(parents=True)
    for name in ["manual_chunks", "maintenance_cases"]:
        docs = [{"id": "oil", "text": "oil cooling", "pdf_page": 247},
                {"id": "other", "text": "electrical wiring", "pdf_page": 100}]
        (folder / (name + ".jsonl")).write_text(
            "".join(json.dumps(d)+"\n" for d in docs), encoding="utf-8")
    monkeypatch.setattr("rag.embedding.get_encoder", lambda root: SmallEncoder())
    return tmp_path


def test_persisted_dense_retrieval_and_source_metadata(corpus):
    result = build_vector_indexes(corpus)
    retriever = Retriever(corpus/"data/processed/manual_chunks.jsonl", backend="dense")
    hits = retriever.search("oil temperature", 1)
    assert result["backend"] == "bge_m3_faiss"
    assert hits[0]["id"] == "oil" and hits[0]["pdf_page"] == 247
    assert hits[0]["retrieval"] == "bge_m3_faiss"
    assert hits[0]["score"] == pytest.approx(1)


def test_unchanged_indexes_are_reused(corpus):
    build_vector_indexes(corpus)
    result = build_vector_indexes(corpus)
    assert all(row["reused"] for row in result["indexes"].values())


def test_missing_dense_index_does_not_fall_back(corpus):
    with pytest.raises(ValueError, match="Dense indexes missing"):
        Retriever(corpus/"data/processed/manual_chunks.jsonl", backend="dense")


def test_changed_source_requires_rebuild(corpus):
    build_vector_indexes(corpus)
    source = corpus/"data/processed/manual_chunks.jsonl"
    with source.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"id": "new", "text": "changed source"})+"\n")
    with pytest.raises(ValueError, match="Stale dense index"):
        Retriever(source, backend="dense")


def test_corrupt_index_fails_before_loading(corpus):
    build_vector_indexes(corpus)
    index = corpus/"data/vector_store/manual_chunks.index"
    index.write_bytes(b"corrupted index")
    with pytest.raises(ValueError, match="checksum mismatch"):
        Retriever(corpus/"data/processed/manual_chunks.jsonl", backend="dense")


def test_changed_encoder_requires_rebuild(corpus, monkeypatch):
    build_vector_indexes(corpus)
    class Changed(SmallEncoder):
        identity = {"model": "different", "dimension": 1024}
    monkeypatch.setattr("rag.embedding.get_encoder", lambda root: Changed())
    with pytest.raises(ValueError, match="configuration changed"):
        Retriever(corpus/"data/processed/manual_chunks.jsonl", backend="dense")


def test_simulation_metadata_is_not_a_maintenance_search_term(corpus):
    build_vector_indexes(corpus)
    retriever=Retriever(corpus/"data/processed/manual_chunks.jsonl",backend="dense")
    hits=retriever.search("synthetic replay oil cooling",1)
    assert hits[0]["id"]=="oil"
    assert hits[0]["query"]=="oil cooling"
    assert hits[0]["original_query"]=="synthetic replay oil cooling"
