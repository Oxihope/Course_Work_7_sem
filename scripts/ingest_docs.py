"""Ingest reference documentation into the configured vector store."""

from __future__ import annotations

import argparse
import asyncio

from app.core.config import get_settings
from app.core.logging import setup_logging
from app.core.dependencies import build_services


async def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest reference documentation for DocForge")
    parser.add_argument("path", nargs="?", default="knowledge/reference_docs")
    parser.add_argument("--no-reset", action="store_true", help="Do not reset the collection")
    args = parser.parse_args()

    settings = get_settings()
    setup_logging(settings.log_level)
    services = build_services(settings)
    report = await services.orchestrator.ingest(args.path, reset=not args.no_reset)
    print(f"Ingested {report.chunks} chunks from {report.docs_path}")


if __name__ == "__main__":
    asyncio.run(main())
