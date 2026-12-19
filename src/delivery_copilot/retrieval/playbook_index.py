"""Persistent playbook index. Built once, rebuilt only when inputs change."""
import hashlib
import json
import logging
from pathlib import Path
from typing import Callable, Protocol

logger = logging.getLogger(__name__)


class Embedder(Protocol):
    name: str

    def __call__(self, texts: list[str]) -> list[list[float]]: ...


class SentenceTransformerEmbedder:
    """Loads the model on first use, so importing this module stays cheap."""

    def __init__(self, model_name: str):
        self.name = model_name
        self._model = None

    def __call__(self, texts: list[str]) -> list[list[float]]:
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.name, model_kwargs={"use_kernels": False})
        return self._model.encode(texts, normalize_embeddings=True).tolist()


def read_pdf_pages(pdf_path: Path | str) -> list[tuple[int, str]]:
    """Return (page_number, text) pairs. Page numbers are 1-based."""
    from pypdf import PdfReader

    path = Path(pdf_path)
    if not path.exists():
        raise FileNotFoundError(f"Playbook PDF not found: {path}")
    reader = PdfReader(str(path))
    return [(i, page.extract_text() or "") for i, page in enumerate(reader.pages, start=1)]


def chunk_pages(
    pages: list[tuple[int, str]], chunk_size: int = 1000, chunk_overlap: int = 150
) -> list[dict]:
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", " ", ""],
    )
    chunks: list[dict] = []
    for page, text in pages:
        for i, piece in enumerate(splitter.split_text(text)):
            if piece.strip():
                chunks.append({"id": f"p{page}-c{i}", "page": page, "content": piece})
    return chunks


class PlaybookIndex:
    def __init__(
        self,
        persist_dir: Path | str,
        embedder: Embedder,
        collection_name: str = "playbook",
        chunk_size: int = 1000,
        chunk_overlap: int = 150,
    ):
        import chromadb

        self._client = chromadb.PersistentClient(path=str(persist_dir))
        self._embedder = embedder
        self._name = collection_name
        self._chunk_size = chunk_size
        self._chunk_overlap = chunk_overlap

    def _fingerprint(self, pages: list[tuple[int, str]]) -> str:
        payload = json.dumps(
            [pages, self._chunk_size, self._chunk_overlap, self._embedder.name],
            ensure_ascii=False,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _existing_fingerprint(self) -> str | None:
        try:
            collection = self._client.get_collection(self._name)
        except Exception:
            return None
        if collection.count() == 0:  # an empty index is never "current"
            return None
        return (collection.metadata or {}).get("fingerprint")

    def build(self, pages: list[tuple[int, str]]) -> int:
        """Index the pages. Returns chunks written, or 0 if the index is already current."""
        fingerprint = self._fingerprint(pages)
        if self._existing_fingerprint() == fingerprint:
            logger.info("Playbook index is up to date; skipping rebuild")
            return 0

        chunks = chunk_pages(pages, self._chunk_size, self._chunk_overlap)
        if not chunks:
            raise ValueError("No text could be extracted from the playbook; refusing to build an empty index")
        # Embed first: if this fails, the existing index is left untouched.
        embeddings = self._embedder([c["content"] for c in chunks])

        try:
            self._client.delete_collection(self._name)
        except Exception:
            pass
        collection = self._client.create_collection(
            self._name, metadata={"hnsw:space": "cosine", "fingerprint": fingerprint}
        )
        collection.add(
            ids=[c["id"] for c in chunks],
            documents=[c["content"] for c in chunks],
            metadatas=[{"page": c["page"]} for c in chunks],
            embeddings=embeddings,
        )
        logger.info("Playbook index built with %d chunks", len(chunks))
        return len(chunks)
    def search(self, query: str, k: int = 3) -> list[dict]:
        collection = self._client.get_collection(self._name)
        result = collection.query(
            query_embeddings=self._embedder([query]),
            n_results=k,
            include=["documents", "metadatas", "distances"],
        )
        return [
            {"content": doc, "page": meta.get("page"), "score": round(1 - dist, 4)}
            for doc, meta, dist in zip(
                result["documents"][0], result["metadatas"][0], result["distances"][0]
            )
        ]