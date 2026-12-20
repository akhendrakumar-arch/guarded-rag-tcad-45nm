#!/usr/bin/env python3
"""Retrieve cited local Sentaurus context from the SQLite FTS corpus."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from pathlib import Path


def fts_query(query: str) -> str:
    terms = re.findall(r"[A-Za-z0-9_][A-Za-z0-9_.+-]*", query)
    if not terms:
        raise ValueError("query has no searchable terms")
    return " OR ".join('"' + term.replace('"', '""') + '"' for term in terms[:30])


def retrieve(database: Path, query: str, limit: int, tool: str | None = None) -> list[dict[str, object]]:
    db = sqlite3.connect(database)
    db.row_factory = sqlite3.Row
    sql = """
        SELECT c.id,c.title,c.tool,c.source_type,c.source_path,c.locator,c.release,
               c.priority,c.local_only,c.content,bm25(chunks_fts,2.0,1.5,1.0,1.0) AS score
        FROM chunks_fts JOIN chunks c ON c.id=chunks_fts.rowid
        WHERE chunks_fts MATCH ?
    """
    params: list[object] = [fts_query(query)]
    if tool:
        sql += " AND c.tool=?"
        params.append(tool)
    sql += " ORDER BY (CASE c.priority WHEN 'primary' THEN 0 ELSE 1 END), score LIMIT ?"
    params.append(limit)
    rows = [dict(row) for row in db.execute(sql, params)]
    db.close()
    return rows


def as_markdown(rows: list[dict[str, object]], query: str) -> str:
    lines = ["# Local Sentaurus RAG context", "", f"Query: `{query}`", ""]
    for index, row in enumerate(rows, 1):
        citation = f"{row['source_path']} ({row['locator']}, release {row['release']})"
        lines.extend([
            f"## Source {index}: {row['title']}", "",
            f"- Citation: `{citation}`", f"- Tool: `{row['tool']}`",
            f"- Source type: `{row['source_type']}`", f"- Priority: `{row['priority']}`",
            "- Local only: `true`", "", "```text", str(row["content"]), "```", "",
        ])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query")
    parser.add_argument("--database", type=Path, default=Path("knowledge_base/rag/sentaurus_rag.sqlite3"))
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--tool")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not args.database.is_file():
        parser.error(f"database not found: {args.database}")
    rows = retrieve(args.database, args.query, max(1, min(args.limit, 50)), args.tool)
    rendered = json.dumps(rows, indent=2, ensure_ascii=False) if args.format == "json" else as_markdown(rows, args.query)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
        print(args.output)
    else:
        print(rendered)
    return 0 if rows else 1


if __name__ == "__main__":
    raise SystemExit(main())
