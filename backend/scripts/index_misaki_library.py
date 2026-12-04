"""Build/rebuild only the shared teaching index; learner messages and profiles never enter it."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import misaki_embeddings as embeddings, misaki_rag


def build(out, *, request=httpx.post):
    out = Path(out)
    if out.exists():
        # Refuse unrelated databases before doing any paid provider work.
        with closing(sqlite3.connect(out.resolve().as_uri() + "?mode=ro", uri=True)) as con:
            if dict(con.execute("SELECT key, value FROM metadata")) != {"version": "1", "model": embeddings.MODEL, "dimensions": str(embeddings.DIMENSIONS)}:
                raise ValueError("destination is not a Misaki embedding index")
            con.execute("SELECT id, vector FROM embeddings LIMIT 1")
    key = os.getenv("SYNTAX_STACK_GEMINI_API_KEY")
    if not key:
        raise ValueError("SYNTAX_STACK_GEMINI_API_KEY is required for indexing")
    docs = {embeddings.document_key(doc): doc for lang in ("vi", "en") for doc in misaki_rag.documents(lang)}
    if len(docs) > 10000:
        raise ValueError("too many teaching chunks")
    existing = embeddings.vectors() if out.resolve() == embeddings.index_path().resolve() else {}
    collected = {key: existing[key] for key in docs if key in existing}
    # Embedding 2 aggregates one content's parts; each document needs its own request in the batch.
    missing = [(digest, doc) for digest, doc in docs.items() if digest not in collected]
    for offset in range(0, len(missing), 50):
        group = missing[offset:offset + 50]
        response = request(embeddings.ENDPOINT + ":batchEmbedContents", headers={"x-goog-api-key": key}, timeout=60, trust_env=False,
                           json={"requests": [{"model": "models/" + embeddings.MODEL, "outputDimensionality": embeddings.DIMENSIONS,
                                                "content": {"parts": [{"text": f"title: {doc['title']} | text: {doc['text']}"}]}}
                                               for _, doc in group]})
        response.raise_for_status()
        values = response.json().get("embeddings", [])
        if not isinstance(values, list) or len(values) != len(group):
            raise ValueError("incomplete embedding batch")
        for (digest, _), value in zip(group, values):
            collected[digest] = embeddings.normalized(value["values"])
    out.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(prefix="misaki-embedding-", suffix=".sqlite", dir=out.parent)
    os.close(handle)
    pending = Path(name)
    try:
        with closing(sqlite3.connect(pending)) as con, con:
            con.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            con.executemany("INSERT INTO metadata VALUES (?, ?)", {"version": "1", "model": embeddings.MODEL, "dimensions": str(embeddings.DIMENSIONS)}.items())
            con.execute("CREATE TABLE embeddings (id TEXT PRIMARY KEY, vector BLOB NOT NULL)")
            con.executemany("INSERT INTO embeddings VALUES (?, ?)", ((key, embeddings.encode(vector)) for key, vector in collected.items()))
        pending.replace(out)
    finally:
        pending.unlink(missing_ok=True)
    return len(collected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=embeddings.index_path())
    args = parser.parse_args()
    print(json.dumps({"indexed_chunks": build(args.out), "model": embeddings.MODEL, "dimensions": embeddings.DIMENSIONS}))


if __name__ == "__main__":
    main()
