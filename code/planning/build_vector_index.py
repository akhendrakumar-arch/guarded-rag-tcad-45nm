#!/usr/bin/env python3
"""Add local Ollama embeddings to the private Sentaurus SQLite corpus."""

from __future__ import annotations

import argparse
import array
import json
import math
import os
import shutil
import sqlite3
import tempfile
import urllib.request
from pathlib import Path


def embed(url: str, model: str, texts: list[str], timeout: int) -> list[list[float]]:
    payload = json.dumps({"model": model, "input": texts}).encode("utf-8")
    request = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        result = json.loads(response.read().decode("utf-8"))
    vectors = result.get("embeddings")
    if not isinstance(vectors, list) or len(vectors) != len(texts):
        raise RuntimeError("Ollama returned an unexpected embedding response")
    return vectors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path("knowledge_base/rag/sentaurus_rag.sqlite3"))
    parser.add_argument("--model", default="nomic-embed-text:latest")
    parser.add_argument("--url", default="http://127.0.0.1:11434/api/embed")
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--source-type", action="append",
                        help="Source type to embed (repeatable; default: installed_example)")
    args = parser.parse_args()
    source = args.database.resolve()
    if not source.is_file():
        parser.error(f"database not found: {source}")
    fd, name = tempfile.mkstemp(prefix=f".{source.name}.vector-", dir=source.parent)
    os.close(fd)
    Path(name).unlink(missing_ok=True)
    temporary = Path(name)
    try:
        shutil.copy2(source, temporary)
        db = sqlite3.connect(temporary)
        db.executescript("""
            DROP TABLE IF EXISTS embeddings;
            CREATE TABLE embeddings (
                chunk_id INTEGER PRIMARY KEY REFERENCES chunks(id), model TEXT NOT NULL,
                dimensions INTEGER NOT NULL, norm REAL NOT NULL, vector BLOB NOT NULL
            );
        """)
        source_types = list(dict.fromkeys(args.source_type or ["installed_example"]))
        placeholders = ",".join("?" for _ in source_types)
        rows = db.execute(
            f"SELECT id,content FROM chunks WHERE source_type IN ({placeholders}) ORDER BY id",
            source_types,
        ).fetchall()
        batch_size = max(1, min(args.batch_size, 128))
        dimensions = 0
        for offset in range(0, len(rows), batch_size):
            batch = rows[offset:offset + batch_size]
            vectors = embed(args.url, args.model, [row[1] for row in batch], args.timeout)
            inserts = []
            for (chunk_id, _), values in zip(batch, vectors):
                vector = array.array("f", (float(value) for value in values))
                dimensions = len(vector)
                norm = math.sqrt(sum(value * value for value in vector))
                inserts.append((chunk_id, args.model, dimensions, norm, vector.tobytes()))
            db.executemany("INSERT INTO embeddings(chunk_id,model,dimensions,norm,vector) VALUES(?,?,?,?,?)", inserts)
            db.commit()
            print(f"embedded {min(offset + len(batch), len(rows))}/{len(rows)}", flush=True)
        db.execute("INSERT OR REPLACE INTO metadata(key,value) VALUES('embedding_model',?)", (json.dumps(args.model),))
        db.execute("INSERT OR REPLACE INTO metadata(key,value) VALUES('embedding_dimensions',?)", (json.dumps(dimensions),))
        db.execute("INSERT OR REPLACE INTO metadata(key,value) VALUES('embedded_chunks',?)", (json.dumps(len(rows)),))
        db.execute("INSERT OR REPLACE INTO metadata(key,value) VALUES('embedding_source_types',?)", (json.dumps(source_types),))
        db.commit()
        db.close()
        temporary.replace(source)
        print(json.dumps({"database": str(source), "model": args.model, "chunks": len(rows), "dimensions": dimensions,
                          "source_types": source_types}, indent=2))
        return 0
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
