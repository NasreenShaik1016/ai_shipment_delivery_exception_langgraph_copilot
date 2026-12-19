"""Demo API around the shipment pipeline. Mirrors scripts/run_shipment.py."""
import asyncio
import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

from fastapi import FastAPI, Header, HTTPException

from delivery_copilot.agents.runner import LangChainRunner
from delivery_copilot.config import get_settings
from delivery_copilot.data.repositories import (
    CustomerRepository, LockerRepository, group_by_shipment, read_delivery_logs,
)
from delivery_copilot.graph.builder import build_nodes, process_shipment, run_local
from delivery_copilot.logging_config import configure_logging
from delivery_copilot.retrieval.playbook_index import (
    PlaybookIndex, SentenceTransformerEmbedder, read_pdf_pages,
)
from delivery_copilot.tools.gateway import LocalTools

configure_logging("WARNING")
app = FastAPI(title="Delivery Exception Copilot (demo)")

# One thread builds and runs the pipeline, so database connections are never
# shared across threads. Requests are processed one at a time (fine for a demo).
worker = ThreadPoolExecutor(max_workers=1)


@lru_cache
def pipeline():
    settings = get_settings()
    if settings.openai_api_key is None:
        raise RuntimeError("OPENAI_API_KEY is not set")

    shipments = group_by_shipment(read_delivery_logs(settings.delivery_logs_path))
    playbook = PlaybookIndex(settings.chroma_dir, SentenceTransformerEmbedder(settings.embedding_model))
    playbook.build(read_pdf_pages(settings.playbook_pdf_path))

    tools = LocalTools(CustomerRepository(settings.customers_db_path),
                       LockerRepository(settings.customers_db_path), playbook)
    key = settings.openai_api_key.get_secret_value()
    base_url = getattr(settings, "openai_base_url", None)
    gen = LangChainRunner(settings.gen_model, key, settings.llm_timeout_sec, base_url=base_url)
    critic = LangChainRunner(settings.eval_model, key, settings.llm_timeout_sec, base_url=base_url)
    nodes = build_nodes(tools, gen, critic, settings.llm_max_retries)
    return settings, shipments, tools, nodes


def run(shipment_id: str) -> dict:
    settings, shipments, tools, nodes = pipeline()
    if shipment_id not in shipments:
        raise KeyError(shipment_id)
    result = process_shipment(lambda s: run_local(nodes, s), tools, shipment_id,
                              shipments[shipment_id], settings.max_revision_loops)
    return {"result": result["final"], "audit_trail": result["state"]["trajectory_log"]}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/shipments/{shipment_id}")
async def process(shipment_id: str, x_api_key: str = Header(default="")):
    expected = os.environ.get("DEMO_API_KEY", "")
    if not expected or not secrets.compare_digest(x_api_key.encode(), expected.encode()):
        raise HTTPException(401, "Missing or wrong API key")
    try:
        return await asyncio.get_running_loop().run_in_executor(worker, run, shipment_id)
    except KeyError as exc:
        if exc.args == (shipment_id,):
            raise HTTPException(404, "Unknown shipment id")
        raise
