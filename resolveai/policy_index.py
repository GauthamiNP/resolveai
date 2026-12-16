"""Vector search over the refund policy with Qdrant (embedded, local, free).

Each policy section is embedded with a small open model (BAAI/bge-small-en-v1.5 via fastembed,
runs on CPU, ~70 MB, downloaded once) and stored in an embedded Qdrant collection on disk.
No Qdrant server is needed; set QDRANT_URL to use one instead.

If qdrant-client or fastembed aren't installed, search falls back to keyword matching.
"""
from __future__ import annotations

import hashlib
import os
import re
import threading

from .config import ROOT, settings

COLLECTION = "refund_policy"
MODEL = os.environ.get("RESOLVEAI_EMBED_MODEL", "BAAI/bge-small-en-v1.5")
_lock = threading.Lock()
_index = None


def policy_sections() -> list[dict]:
    text = (ROOT / "data" / "refund_policy.md").read_text()
    parts = re.split(r"^## ", text, flags=re.M)[1:]
    return [{"title": p.splitlines()[0].strip(), "text": " ".join(p.splitlines()[1:]).strip()} for p in parts]


class QdrantPolicyIndex:
    def __init__(self):
        from fastembed import TextEmbedding
        from qdrant_client import QdrantClient, models

        self.models = models
        self.embedder = TextEmbedding(MODEL)
        url = os.environ.get("QDRANT_URL")
        if url:
            self.client = QdrantClient(url=url, api_key=os.environ.get("QDRANT_API_KEY"))
        else:
            path = settings.db_path.parent / "qdrant"
            path.mkdir(parents=True, exist_ok=True)
            self.client = QdrantClient(path=str(path))
        self.sections = policy_sections()
        self._build()
        import atexit
        atexit.register(self.client.close)

    def _build(self) -> None:
        m = self.models
        digest = hashlib.sha256(repr(self.sections).encode()).hexdigest()[:16]
        if self.client.collection_exists(COLLECTION):
            info = self.client.retrieve(COLLECTION, ids=[0], with_payload=True)
            if info and info[0].payload.get("digest") == digest:
                return  # index is current
            self.client.delete_collection(COLLECTION)
        vecs = list(self.embedder.embed([f"{s['title']}. {s['text']}" for s in self.sections]))
        self.client.create_collection(COLLECTION, vectors_config=m.VectorParams(size=len(vecs[0]),
                                                                                distance=m.Distance.COSINE))
        self.client.upsert(COLLECTION, points=[
            m.PointStruct(id=i, vector=v.tolist(), payload={**s, "digest": digest})
            for i, (s, v) in enumerate(zip(self.sections, vecs))])

    def search(self, query: str, top_k: int = 3) -> list[dict]:
        qv = next(iter(self.embedder.query_embed(query))).tolist()
        hits = self.client.query_points(COLLECTION, query=qv, limit=top_k).points
        return [{"title": h.payload["title"], "text": h.payload["text"], "score": round(h.score, 3)} for h in hits]


def get_index():
    """The shared index, or None if vector search is unavailable (then callers use keywords)."""
    global _index
    if os.environ.get("RESOLVEAI_POLICY_SEARCH", "vector") != "vector":
        return None
    with _lock:
        if _index is None:
            try:
                _index = QdrantPolicyIndex()
            except Exception:  # noqa: BLE001 - missing deps or no network for the first model download
                _index = False
    return _index or None
