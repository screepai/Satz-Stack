"""Rebuild Misaki's shared teaching library from owner-selected local files."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.misaki_rag import DEFAULT_LIBRARY, MAX_CHARS, MAX_CHUNKS, MAX_LIBRARY_BYTES, validate_library


def pages(path):
    if path.stat().st_size > 25_000_000:
        raise ValueError(f"{path.name}: file exceeds 25 MB")
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise ValueError("PDF import needs: pip install -r backend/requirements-rag.txt") from exc
        reader = PdfReader(path)
        if reader.is_encrypted:
            raise ValueError(f"{path.name}: decrypt the PDF before importing")
        for number, page in enumerate(reader.pages, 1):
            yield number, page.extract_text() or ""
    elif suffix == ".docx":
        with ZipFile(path) as archive:
            if archive.getinfo("word/document.xml").file_size > 25_000_000:
                raise ValueError(f"{path.name}: document text exceeds 25 MB")
            root = ElementTree.fromstring(archive.read("word/document.xml"))
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        yield None, "\n".join("".join(p.itertext()) for p in root.findall(".//w:p", ns))
    elif suffix in {".txt", ".md"}:
        yield None, path.read_text(encoding="utf-8-sig")
    else:
        raise ValueError(f"{path.name}: use .pdf, .docx, .txt or .md")


def chunks(text):
    text = " ".join(text.split())
    while text:
        end = len(text) if len(text) <= MAX_CHARS else text.rfind(" ", MAX_CHARS // 2, MAX_CHARS + 1)
        if end < 1:
            end = MAX_CHARS
        yield text[:end]
        if end == len(text):
            break
        # Keep sentence context across boundaries without ever losing forward progress.
        start = text.rfind(" ", max(1, end - 160), end)
        text = text[start + 1 if start > 0 else end:].lstrip()


def build(paths):
    result = []
    names = set()
    for path in paths:
        if path.name.casefold() in names:
            raise ValueError(f"Duplicate source filename: {path.name}")
        names.add(path.name.casefold())
        before = len(result)
        for page, text in pages(path):
            for text in chunks(text):
                result.append({"kind": "document", "source": path.name, "title": path.stem,
                               "page": page, "text": text})
                if len(result) > MAX_CHUNKS:
                    raise ValueError("library has too many chunks")
        if len(result) == before:
            raise ValueError(f"{path.name}: no extractable text; scanned PDFs need OCR first")
    data = {"version": 1, "chunks": result}
    validate_library(data)
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+", help="Complete list of documents to include (replaces the library)")
    parser.add_argument("--out", type=Path, default=DEFAULT_LIBRARY)
    args = parser.parse_args(argv)
    try:
        data = build(args.files)
        raw = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        if len(raw) > MAX_LIBRARY_BYTES:
            raise ValueError("library exceeds 10 MB")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        pending = None
        try:
            with tempfile.NamedTemporaryFile(dir=args.out.parent, delete=False) as stream:
                pending = Path(stream.name)
                stream.write(raw)
            os.replace(pending, args.out)
        finally:
            if pending is not None:
                pending.unlink(missing_ok=True)
    except Exception as exc:
        parser.exit(1, f"Import failed: {exc}\n")
    print(f"Imported {len(args.files)} documents, {len(data['chunks'])} chunks into {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
