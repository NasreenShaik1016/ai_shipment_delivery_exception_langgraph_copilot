import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from delivery_copilot.config import get_settings
from delivery_copilot.logging_config import configure_logging
from delivery_copilot.retrieval.playbook_index import (
    PlaybookIndex, SentenceTransformerEmbedder, read_pdf_pages,
)

settings = get_settings()
configure_logging(settings.log_level)

index = PlaybookIndex(settings.chroma_dir, SentenceTransformerEmbedder(settings.embedding_model))
written = index.build(read_pdf_pages(settings.playbook_pdf_path))
print(f"Chunks written: {written} (0 means the index was already current)")

for hit in index.search("perishable package damaged replacement", k=3):
    print(f"[page {hit['page']}] score={hit['score']}  {hit['content'][:100]!r}")