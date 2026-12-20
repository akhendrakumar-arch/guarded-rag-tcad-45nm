#!/usr/bin/env python3
"""Build a private, local SQLite FTS corpus from Sentaurus sources."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import tempfile
from pathlib import Path


MANUALS = (
    "sprocess_ug.pdf", "sdevice_ug.pdf", "sde_ug.pdf", "smesh_ug.pdf",
    "swb_ug.pdf", "advcal_ug.pdf", "utilities_ug.pdf", "sentaurus_relnote.pdf",
)
EXAMPLE_MODULES = ("sprocess", "sdevice", "sde", "smesh", "swb")
EXAMPLE_SUFFIXES = {".cmd", ".par", ".tcl", ".scm"}
RELEASE = "T-2022.03-SP2"


def normalized(text: str) -> str:
    text = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{4,}", "\n\n\n", text)
    return text.strip()


def chunks(text: str, target: int = 3600, overlap: int = 400) -> list[str]:
    text = normalized(text)
    if not text:
        return []
    result: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + target, len(text))
        if end < len(text):
            candidates = [text.rfind("\n\n", start + target // 2, end), text.rfind("\n", start + target // 2, end)]
            boundary = max(candidates)
            if boundary > start:
                end = boundary
        piece = text[start:end].strip()
        if len(piece) >= 80:
            result.append(piece)
        if end >= len(text):
            break
        start = max(start + 1, end - overlap)
    return result


def insert_chunk(db: sqlite3.Connection, *, title: str, tool: str, source_type: str,
                 source_path: str, locator: str, priority: str, content: str) -> None:
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    db.execute(
        "INSERT INTO chunks(title,tool,source_type,source_path,locator,release,priority,local_only,sha256,content) "
        "VALUES(?,?,?,?,?,?,?,?,?,?)",
        (title, tool, source_type, source_path, locator, RELEASE, priority, 1, digest, content),
    )


def manual_tool(filename: str) -> str:
    return filename.removesuffix("_ug.pdf").removesuffix(".pdf")


def ingest_manuals(db: sqlite3.Connection, manual_dir: Path) -> tuple[int, int]:
    document_count = chunk_count = 0
    for name in MANUALS:
        path = manual_dir / name
        if not path.is_file():
            print(f"WARNING missing manual: {path}")
            continue
        completed = subprocess.run(
            ["pdftotext", "-layout", "-enc", "UTF-8", str(path), "-"],
            check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        pages = completed.stdout.decode("utf-8", errors="replace").split("\f")
        for page_number, page in enumerate(pages, 1):
            for index, content in enumerate(chunks(page), 1):
                insert_chunk(
                    db, title=name, tool=manual_tool(name), source_type="installed_manual",
                    source_path=f"manuals/PDFManual/data/{name}",
                    locator=f"page {page_number}, chunk {index}", priority="primary", content=content,
                )
                chunk_count += 1
        document_count += 1
    return document_count, chunk_count


def ingest_examples(db: sqlite3.Connection, applications_dir: Path) -> tuple[int, int]:
    document_count = chunk_count = 0
    root = applications_dir / "GettingStarted"
    for module in EXAMPLE_MODULES:
        module_root = root / module
        if not module_root.is_dir():
            continue
        for path in sorted(module_root.rglob("*")):
            if not path.is_file() or path.suffix.casefold() not in EXAMPLE_SUFFIXES or path.stat().st_size > 2_000_000:
                continue
            content = path.read_text(encoding="utf-8", errors="replace")
            relative = path.relative_to(applications_dir).as_posix()
            pieces = chunks(content)
            for index, piece in enumerate(pieces, 1):
                insert_chunk(
                    db, title=path.name, tool=module, source_type="installed_example",
                    source_path=f"Applications_Library/{relative}", locator=f"chunk {index}",
                    priority="primary", content=piece,
                )
                chunk_count += 1
            if pieces:
                document_count += 1
    return document_count, chunk_count


def parse_front_matter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---\n"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) != 3:
        return {}, text
    data: dict[str, str] = {}
    for line in parts[1].splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            data[key.strip()] = value.strip().strip('"')
    return data, parts[2].strip()


def ingest_training(db: sqlite3.Connection, training_dir: Path) -> tuple[int, int]:
    document_count = chunk_count = 0
    for path in sorted(training_dir.rglob("*.md")):
        text = path.read_text(encoding="utf-8", errors="replace")
        meta, body = parse_front_matter(text)
        pieces = chunks(body)
        for index, piece in enumerate(pieces, 1):
            insert_chunk(
                db, title=meta.get("title", path.stem), tool=meta.get("tool", path.parent.name),
                source_type="training_html", source_path=meta.get("source_path", path.name),
                locator=f"chunk {index}", priority="secondary", content=piece,
            )
            chunk_count += 1
        if pieces:
            document_count += 1
    return document_count, chunk_count


def initialize(db: sqlite3.Connection) -> None:
    db.executescript("""
        PRAGMA journal_mode=DELETE;
        CREATE TABLE chunks (
            id INTEGER PRIMARY KEY, title TEXT NOT NULL, tool TEXT NOT NULL,
            source_type TEXT NOT NULL, source_path TEXT NOT NULL, locator TEXT NOT NULL,
            release TEXT NOT NULL, priority TEXT NOT NULL, local_only INTEGER NOT NULL,
            sha256 TEXT NOT NULL, content TEXT NOT NULL
        );
        CREATE VIRTUAL TABLE chunks_fts USING fts5(
            title, tool, source_path, content, content='chunks', content_rowid='id',
            tokenize='unicode61 tokenchars _'
        );
        CREATE TRIGGER chunks_ai AFTER INSERT ON chunks BEGIN
            INSERT INTO chunks_fts(rowid,title,tool,source_path,content)
            VALUES(new.id,new.title,new.tool,new.source_path,new.content);
        END;
        CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    """)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manual-dir", required=True, type=Path)
    parser.add_argument("--applications-dir", required=True, type=Path)
    parser.add_argument("--training-dir", type=Path, default=Path("knowledge_base/sentaurus_training/processed"))
    parser.add_argument("--output", type=Path, default=Path("knowledge_base/rag/sentaurus_rag.sqlite3"))
    args = parser.parse_args()
    for required in (args.manual_dir, args.applications_dir, args.training_dir):
        if not required.is_dir():
            parser.error(f"directory not found: {required}")
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{output.name}.", dir=output.parent)
    os.close(fd)
    temporary = Path(temporary_name)
    try:
        db = sqlite3.connect(temporary)
        initialize(db)
        manual_docs, manual_chunks = ingest_manuals(db, args.manual_dir.resolve())
        example_docs, example_chunks = ingest_examples(db, args.applications_dir.resolve())
        training_docs, training_chunks = ingest_training(db, args.training_dir.resolve())
        summary = {
            "release": RELEASE, "manual_documents": manual_docs, "manual_chunks": manual_chunks,
            "example_documents": example_docs, "example_chunks": example_chunks,
            "training_documents": training_docs, "training_chunks": training_chunks,
            "total_documents": manual_docs + example_docs + training_docs,
            "total_chunks": manual_chunks + example_chunks + training_chunks,
            "local_only": True,
        }
        for key, value in summary.items():
            db.execute("INSERT INTO metadata(key,value) VALUES(?,?)", (key, json.dumps(value)))
        db.commit()
        db.execute("INSERT INTO chunks_fts(chunks_fts) VALUES('optimize')")
        db.commit()
        db.close()
        temporary.replace(output)
        print(json.dumps(summary, indent=2))
        print(output)
        return 0
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
