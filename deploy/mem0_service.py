"""Private Mem0 index for user-confirmed Slipstream facts."""

import os
from secrets import compare_digest
from threading import RLock

from fastapi import Depends, FastAPI, Header, HTTPException
from mem0 import Memory
from pydantic import BaseModel, Field

TOKEN = os.environ["MEM0_TOKEN"]
USER = "slipstream-owner"
lock = RLock()
memory = Memory.from_config({
    "history_db_path": "/data/history.db",
    "llm": {"provider": "openai", "config": {"model": os.getenv("OPENAI_FAST_MODEL", "gpt-5.4-nano")}},
    "embedder": {"provider": "openai", "config": {"model": "text-embedding-3-small"}},
    "vector_store": {"provider": "qdrant", "config": {
        "collection_name": "slipstream", "embedding_model_dims": 1536, "path": "/data/qdrant", "on_disk": True,
    }},
})
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


class Text(BaseModel):
    text: str = Field(min_length=1, max_length=20000)


def auth(x_mem0_token: str = Header(default="")):
    if not compare_digest(x_mem0_token.encode(), TOKEN.encode()):
        raise HTTPException(401)


@app.get("/health")
def health():
    return {"ok": True}


@app.put("/facts/{fact_id}", dependencies=[Depends(auth)])
def put_fact(fact_id: str, body: Text):
    with lock:
        found = memory.get_all(filters={"user_id": USER, "slipstream_id": fact_id}, top_k=1)["results"]
        if not found:
            memory.add(body.text, user_id=USER, metadata={"slipstream_id": fact_id}, infer=False)
    return {"ok": True}


@app.delete("/facts/{fact_id}", dependencies=[Depends(auth)])
def delete_fact(fact_id: str):
    with lock:
        entries = memory.get_all(filters={"user_id": USER, "slipstream_id": fact_id})["results"]
        for entry in entries:
            memory.delete(entry["id"])
    return {"ok": True}


@app.post("/search", dependencies=[Depends(auth)])
def search(body: Text):
    with lock:
        hits = memory.search(body.text, filters={"user_id": USER}, top_k=6, threshold=0.65)["results"]
    return {"ids": [hit["metadata"]["slipstream_id"] for hit in hits if (hit.get("metadata") or {}).get("slipstream_id")]}
