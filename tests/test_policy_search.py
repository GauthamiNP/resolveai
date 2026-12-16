import pytest

from resolveai import tools


def test_keyword_policy_search():
    r = tools.search_refund_policy("gift cards final sale")
    assert r["results"] and r["results"][0]["title"].startswith("4.")


def test_vector_policy_search(monkeypatch):
    pytest.importorskip("qdrant_client")
    pytest.importorskip("fastembed")
    from resolveai import policy_index
    monkeypatch.setenv("RESOLVEAI_POLICY_SEARCH", "vector")
    monkeypatch.setattr(policy_index, "_index", None)
    idx = policy_index.get_index()
    if idx is None:
        pytest.skip("embedding model could not be downloaded")
    r = tools.search_refund_policy("my parcel never showed up")
    assert r["method"] == "vector" and r["results"][0]["title"].startswith("5.")
    monkeypatch.setattr(policy_index, "_index", None)
