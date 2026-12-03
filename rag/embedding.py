"""Local BGE-M3 dense encoder (CLS pooling + L2 normalization), CPU only."""
import hashlib
import json
import os
import re
import sys
from collections import Counter
from functools import lru_cache

def tokens(text):
    return re.findall(r"[a-z][a-z0-9]+", text.lower())

def counts(text):
    return Counter(tokens(text))


class BGEEncoder:
    def __init__(self, model_path, max_length=512):
        import torch
        from transformers import AutoModel, AutoTokenizer

        torch.set_num_threads(min(8, os.cpu_count() or 4))
        self.torch = torch
        self.max_length = max_length
        self.tokenizer = AutoTokenizer.from_pretrained(model_path, local_files_only=True)
        self.model = AutoModel.from_pretrained(
            model_path, local_files_only=True, trust_remote_code=False,
            attn_implementation="sdpa",
        ).eval().to("cpu")
        self.dimension = self.model.config.hidden_size
        pooling = json.loads((model_path / "1_Pooling/config.json").read_text(encoding="utf-8"))
        if self.dimension != 1024 or not pooling.get("pooling_mode_cls_token"):
            raise ValueError("Expected the downloaded BGE-M3 model with CLS pooling")
        weight = model_path / "pytorch_model.bin"
        self.identity = {
            "model": "BAAI/bge-m3", "dimension": self.dimension, "pooling": "cls",
            "normalized": True, "max_length": max_length,
            "weights_bytes": weight.stat().st_size,
            "config_sha256": hashlib.sha256((model_path / "config.json").read_bytes()).hexdigest(),
            "weights_mtime_ns": weight.stat().st_mtime_ns,
        }

    def encode(self, texts, batch_size=12, progress=False):
        import numpy as np

        if not texts:
            return np.empty((0, self.dimension), dtype="float32")
        result = []
        with self.torch.inference_mode():
            for start in range(0, len(texts), batch_size):
                batch = self.tokenizer(
                    texts[start:start + batch_size], padding=True, truncation=True,
                    max_length=self.max_length, return_tensors="pt",
                )
                vectors = self.model(**batch).last_hidden_state[:, 0]
                vectors = self.torch.nn.functional.normalize(vectors, p=2, dim=1)
                result.append(vectors.cpu().numpy().astype("float32"))
                if progress and (start % (batch_size * 10) == 0 or start + batch_size >= len(texts)):
                    print(f"BGE-M3 {min(start + batch_size, len(texts))}/{len(texts)}", file=sys.stderr, flush=True)
        return np.ascontiguousarray(np.concatenate(result), dtype="float32")


@lru_cache(maxsize=2)
def get_encoder(root):
    return BGEEncoder(root / "models/bge-m3")
