import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from delivery_copilot.agents.runner import LangChainRunner
from delivery_copilot.config import get_settings
from delivery_copilot.data.repositories import (
    CustomerRepository, LockerRepository, group_by_shipment, read_delivery_logs,
)
from delivery_copilot.graph.builder import build_langgraph, build_nodes, process_shipment, run_local
from delivery_copilot.logging_config import configure_logging
from delivery_copilot.retrieval.playbook_index import read_pdf_pages
from delivery_copilot.tools.gateway import LocalTools

parser = argparse.ArgumentParser()
parser.add_argument("shipment_id", nargs="?")
parser.add_argument("--retriever", choices=["dense", "bm25"], default="dense")
parser.add_argument("--engine", choices=["local", "langgraph"], default="local")
args = parser.parse_args()

settings = get_settings()
configure_logging("WARNING")
if settings.openai_api_key is None:
    sys.exit("Set OPENAI_API_KEY in .env first")

shipments = group_by_shipment(read_delivery_logs(settings.delivery_logs_path))
if not args.shipment_id:
    sys.exit("Pass a shipment id. Available: " + ", ".join(sorted(shipments)))
if args.shipment_id not in shipments:
    sys.exit(f"Unknown shipment {args.shipment_id!r}")

pages = read_pdf_pages(settings.playbook_pdf_path)
if args.retriever == "dense":
    from delivery_copilot.retrieval.playbook_index import PlaybookIndex, SentenceTransformerEmbedder

    playbook = PlaybookIndex(settings.chroma_dir, SentenceTransformerEmbedder(settings.embedding_model))
    playbook.build(pages)
else:
    from delivery_copilot.retrieval.bm25_index import Bm25Index

    playbook = Bm25Index()
    playbook.build(pages)

tools = LocalTools(CustomerRepository(settings.customers_db_path),
                   LockerRepository(settings.customers_db_path), playbook)
key = settings.openai_api_key.get_secret_value()
base_url = getattr(settings, "openai_base_url", None)
gen = LangChainRunner(settings.gen_model, key, settings.llm_timeout_sec, base_url=base_url)
critic = LangChainRunner(settings.eval_model, key, settings.llm_timeout_sec, base_url=base_url)

nodes = build_nodes(tools, gen, critic, settings.llm_max_retries)
invoke = build_langgraph(nodes).invoke if args.engine == "langgraph" else (lambda s: run_local(nodes, s))
result = process_shipment(invoke, tools, args.shipment_id, shipments[args.shipment_id], settings.max_revision_loops)

print(json.dumps(result["final"], indent=2))
print("\nAudit trail:")
for line in result["state"]["trajectory_log"]:
    print("  -", line)