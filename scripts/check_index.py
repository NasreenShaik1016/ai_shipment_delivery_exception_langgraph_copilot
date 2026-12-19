import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import chromadb

from delivery_copilot.config import get_settings
from delivery_copilot.retrieval.playbook_index import read_pdf_pages

settings = get_settings()

pages = read_pdf_pages(settings.playbook_pdf_path)
print("PDF pages:", len(pages))
for number, text in pages[:5]:
    print(f"  page {number}: {len(text)} characters")

client = chromadb.PersistentClient(path=str(settings.chroma_dir))
collection = client.get_collection("playbook")
print("Chunks in index:", collection.count())