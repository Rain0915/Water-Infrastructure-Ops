import re
from functools import lru_cache
from pathlib import Path

import numpy as np
import pymupdf

from database import db

MODEL = Path(__file__).resolve().parents[1] / "data/models/bge"


@lru_cache(maxsize=1)
def encoder():
    import onnxruntime as ort
    from tokenizers import Tokenizer
    tokenizer = Tokenizer.from_file(str(MODEL / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=512)
    tokenizer.enable_padding()
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 3
    session = ort.InferenceSession(str(MODEL / "model_quantized.onnx"), opts,
                                   providers=["CPUExecutionProvider"])
    return tokenizer, session


def encode(texts):
    tokenizer, model = encoder()
    tokens = tokenizer.encode_batch(texts)
    inputs = {"input_ids": [t.ids for t in tokens], "attention_mask": [t.attention_mask for t in tokens],
              "token_type_ids": [t.type_ids for t in tokens]}
    data = {i.name: np.asarray(inputs[i.name], dtype=np.int64) for i in model.get_inputs()}
    out = model.run(None, data)[0]
    if out.ndim == 3:
        out = out[:, 0]
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)


def split(text):
    text = text.strip()
    start = 0
    while start < len(text):
        end = min(len(text), start + 400)
        if end < len(text):
            breaks = list(re.finditer(r"[。！？；\n]", text[start+220:end]))
            if breaks:
                end = start + 220 + breaks[-1].end()
        if text[start:end].strip():
            yield text[start:end].strip()
        if end == len(text):
            break
        start = end - 48


def pages(doc):
    if doc["path"].lower().endswith(".pdf"):
        with pymupdf.open(db.ROOT / doc["path"]) as pdf:
            for page in pdf:
                yield page.number + 1, page.get_text()
    else:
        yield None, doc["body"]


def sync():
    with db.connection() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS rag_docs(asset INTEGER PRIMARY KEY, total INTEGER);
        CREATE TABLE IF NOT EXISTS chunks(id INTEGER PRIMARY KEY, asset INTEGER,
            page INTEGER, seq INTEGER, content TEXT, vector BLOB, UNIQUE(asset,seq));
        CREATE TABLE IF NOT EXISTS turns(id INTEGER PRIMARY KEY, thread TEXT,
            question TEXT, result TEXT, created TEXT DEFAULT(datetime('now','localtime')));
        """)
    errors = []
    for doc in db.query("""SELECT id,path,name,body FROM assets WHERE kind='documents'
                          AND id NOT IN (SELECT asset FROM rag_docs)"""):
        try:
            parts = [(page, chunk) for page, text in pages(doc) for chunk in split(text)]
        except (OSError, RuntimeError, ValueError):
            errors.append(doc["name"])
            continue
        with db.connection() as conn:
            if conn.execute("INSERT OR IGNORE INTO rag_docs VALUES (?,?)",
                            (doc["id"], len(parts))).rowcount:
                conn.executemany("INSERT INTO chunks(asset,page,seq,content) VALUES (?,?,?,?)",
                                 [(doc["id"], p, i, t) for i, (p,t) in enumerate(parts, 1)])
    return errors


def vectorize():
    while True:
        batch = db.query("SELECT id,content FROM chunks WHERE vector IS NULL LIMIT 8")
        if not batch:
            return
        vectors = encode([r["content"] for r in batch])
        with db.connection() as conn:
            conn.executemany("UPDATE chunks SET vector=? WHERE id=?",
                             [(v.astype('float32').tobytes(), r["id"]) for v,r in zip(vectors,batch)])
