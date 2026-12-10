#!/usr/bin/env python3
"""Loopback-only UI preview fixture for the fictional Noordlicht pack.

NOT the BRI API and not acceptance evidence for authorization. It serves the
read endpoints the protected Knowledge Base and Decision Support screens call,
built from demo/noordlicht CSV documents (entirely fictional), and answers
search with BRI's real deterministic `answer_question`. Every record is
presented as an approved fixture so layouts, states and exports can be
checked in a browser without credentials, a database or a network.

Run: PYTHONPATH=src python scripts/overnight/ui_fixture_api.py [--port 8000]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request

from bri.access.policy import AccessGrant, Principal
from bri.knowledge.query import KnowledgeItem, answer_question

ROOT = Path(__file__).resolve().parents[2]
TENANT = "tenant-synth-noordlicht"


def load():
    municipalities = json.loads((ROOT / "tests/fixtures/synthetic_municipalities.json").read_text())
    tenant = next(t for t in municipalities["tenants"] if t["tenant_id"] == TENANT)
    nodes = [{"node_id": n["node_id"], "node_type": n["node_type"], "display_name": n["display_name"],
              "parent_node_id": n["parent_id"]} for n in tenant["org_nodes"]]
    relationships = tenant["relationships"]
    manifest = json.loads((ROOT / "demo/noordlicht/manifest.json").read_text())
    items: list[KnowledgeItem] = []
    for doc in manifest["documents"]:
        if doc["format"] != "csv":
            continue  # XLSX is not searchable through CSV mode; not presented.
        raw = (ROOT / "demo/noordlicht" / doc["path"]).read_bytes()
        original = hashlib.sha256(raw).hexdigest()
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8")))
        for index, row in enumerate(reader):
            line = reader.line_num
            content = row["knowledge"]
            title = f'{doc["proposed_metadata_template"]["title"]} · {row["section"]}'
            rid = f'fixture-{doc["document_id"].lower()}-{index + 1}'
            items.append(KnowledgeItem(
                record_id=rid, tenant_id=TENANT, scope_id=row["responsible_unit"], validation_state="approved",
                title=title, source_version="v1", source_location=f'{doc["path"]}#row={index + 1}', content=content,
                source_id=f'source-{doc["document_id"].lower()}', source_version_id=f'sv-{doc["document_id"].lower()}-v1',
                extraction_id=f'extract-{doc["document_id"].lower()}-v1', content_sha256=hashlib.sha256(content.encode()).hexdigest(),
                extractor_name="bri-csv", extractor_version="fixture", original_sha256=original, csv_first_line=line, csv_last_line=line))
    return nodes, relationships, items


NODES, RELATIONSHIPS, ITEMS = load()
SCOPES = {item.scope_id for item in ITEMS}
PRINCIPAL = Principal(subject_id="fixture-reader", tenant_ids=frozenset({TENANT}),
                      grants=tuple(AccessGrant(TENANT, "knowledge:read", scope) for scope in sorted(SCOPES)))
FIELDS = ("record_id", "title", "scope_id", "validation_state", "source_id", "source_version_id", "source_version",
          "extraction_id", "content_sha256", "original_sha256", "csv_first_line", "csv_last_line", "extractor_name",
          "extractor_version", "source_location", "content")
app = FastAPI(title="BRI UI fixture (fictional, loopback only)")


@app.middleware("http")
async def loopback_only(request: Request, call_next):
    if request.client is None or request.client.host not in {"127.0.0.1", "::1"}:
        raise HTTPException(status_code=403)
    return await call_next(request)


def record(item: KnowledgeItem) -> dict:
    return {key: getattr(item, key) for key in FIELDS}


@app.get("/live")
def live():
    return {"status": "ok", "fixture": "fictional-noordlicht"}


@app.get("/v1/organizations/structure")
def structure():
    return {"nodes": NODES, "relationships": RELATIONSHIPS}


@app.get("/v1/knowledge")
def knowledge():
    return [record(item) for item in ITEMS]


@app.get("/v1/knowledge/search")
def search(q: str = Query(min_length=1, max_length=512)):
    result = answer_question(PRINCIPAL, q, ITEMS)
    by_id = {item.record_id: item for item in ITEMS}
    return {"status": result.status, "answer": result.answer, "citations": [
        {**{k: v for k, v in record(by_id[c.record_id]).items() if k not in ("content", "scope_id", "validation_state")}, "excerpt": c.excerpt}
        for c in result.citations]}


@app.get("/v1/knowledge/{record_id}")
def detail(record_id: str):
    for item in ITEMS:
        if item.record_id == record_id:
            return record(item)
    raise HTTPException(status_code=404, detail="Knowledge record not found")


@app.get("/v1/sources/{record_id}")
def source(record_id: str):
    data = detail(record_id)
    return {k: v for k, v in data.items() if k not in ("content", "scope_id", "validation_state")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    uvicorn.run(app, host="127.0.0.1", port=parser.parse_args().port)
