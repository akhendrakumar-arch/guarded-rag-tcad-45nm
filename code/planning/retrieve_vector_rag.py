#!/usr/bin/env python3
"""Retrieve semantically similar Sentaurus chunks using local embeddings."""

from __future__ import annotations

import argparse
import array
import json
import math
import sqlite3
import urllib.request
from pathlib import Path

from retrieve_rag import as_markdown


def query_embedding(url: str, model: str, text: str) -> array.array:
    payload = json.dumps({"model": model, "input": text}).encode("utf-8")
    request = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=300) as response:
        result = json.loads(response.read().decode("utf-8"))
    vectors = result.get("embeddings")
    if not vectors or not isinstance(vectors[0], list):
        raise RuntimeError("Ollama returned an unexpected embedding response")
    return array.array("f", vectors[0])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query")
    parser.add_argument("--database", type=Path, default=Path("knowledge_base/rag/sentaurus_rag.sqlite3"))
    parser.add_argument("--model", default="nomic-embed-text:latest")
    parser.add_argument("--url", default="http://127.0.0.1:11434/api/embed")
    parser.add_argument("--tool")
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    query = query_embedding(args.url, args.model, args.query)
    query_norm = math.sqrt(sum(value * value for value in query))
    db = sqlite3.connect(args.database)
    db.row_factory = sqlite3.Row
    sql = """
        SELECT c.id,c.title,c.tool,c.source_type,c.source_path,c.locator,c.release,
               c.priority,c.local_only,c.content,e.norm,e.vector,e.dimensions
        FROM embeddings e JOIN chunks c ON c.id=e.chunk_id WHERE e.model=?
    """
    params: list[object] = [args.model]
    if args.tool:
        sql += " AND c.tool=?"
        params.append(args.tool)
    scored = []
    for row in db.execute(sql, params):
        vector = array.array("f"); vector.frombytes(row["vector"])
        if len(vector) != len(query) or not row["norm"] or not query_norm:
            continue
        similarity = sum(a * b for a, b in zip(query, vector)) / (query_norm * row["norm"])
        item = {key: row[key] for key in ("id", "title", "tool", "source_type", "source_path", "locator", "release", "priority", "local_only", "content")}
        item["score"] = similarity
        scored.append(item)
    db.close()
    scored.sort(key=lambda item: (item["score"], item["priority"] == "primary"), reverse=True)
    rows = scored[:max(1, min(args.limit, 50))]
    rendered = as_markdown(rows, args.query)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
        print(args.output)
    else:
        print(rendered)
    return 0 if rows else 1


if __name__ == "__main__":
    raise SystemExit(main())
