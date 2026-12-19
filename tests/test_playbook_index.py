import hashlib
import math

import pytest

pytest.importorskip("chromadb")
pytest.importorskip("langchain_text_splitters")

from delivery_copilot.retrieval.playbook_index import PlaybookIndex


class FakeEmbedder:
    """Deterministic bag-of-words embedder, so tests need no model download."""

    name = "fake-embedder"

    def __call__(self, texts):
        vectors = []
        for text in texts:
            vec = [0.0] * 32
            for word in text.lower().split():
                vec[int(hashlib.md5(word.encode()).hexdigest(), 16) % 32] += 1.0
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vectors.append([v / norm for v in vec])
        return vectors


PAGES = [
    (1, "Locker rerouting requires an eligible locker in the customer zip code."),
    (2, "Damaged perishable packages must be replaced and escalated immediately."),
]


def test_build_and_search(tmp_path):
    index = PlaybookIndex(tmp_path / "chroma", FakeEmbedder())
    assert index.build(PAGES) == 2
    hits = index.search("damaged perishable replaced", k=1)
    assert hits[0]["page"] == 2


def test_second_build_is_skipped(tmp_path):
    index = PlaybookIndex(tmp_path / "chroma", FakeEmbedder())
    index.build(PAGES)
    assert index.build(PAGES) == 0


def test_changed_pages_trigger_rebuild(tmp_path):
    index = PlaybookIndex(tmp_path / "chroma", FakeEmbedder())
    index.build(PAGES)
    assert index.build(PAGES + [(3, "Third attempt failures escalate to a supervisor.")]) == 3

def test_failed_embedding_does_not_leave_a_fake_current_index(tmp_path):
    class BrokenEmbedder(FakeEmbedder):
        def __call__(self, texts):
            raise RuntimeError("embedding failed")

    with pytest.raises(RuntimeError):
        PlaybookIndex(tmp_path / "chroma", BrokenEmbedder()).build(PAGES)

    # A later run with a working embedder must actually build the index.
    assert PlaybookIndex(tmp_path / "chroma", FakeEmbedder()).build(PAGES) == 2