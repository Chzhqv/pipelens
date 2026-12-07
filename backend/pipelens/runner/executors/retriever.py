"""Retriever node: keyword search (BM25) over a named collection."""

from __future__ import annotations

import re
from typing import Any

from rank_bm25 import BM25Plus

from pipelens.flow.schema import RetrieverNode
from pipelens.runner.context import RunContext
from pipelens.runner.errors import NodeError
from pipelens.store.collections import Document, load_collection


def words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def search(documents: list[Document], query: str, top_k: int) -> list[dict[str, Any]]:
    """The best `top_k` documents that share at least one word with the query."""
    corpus = [words(d.text) for d in documents]
    query_words = words(query)
    if not query_words or not any(corpus):
        return []
    # BM25Plus, because plain BM25 gives zero scores in very small collections.
    scores = BM25Plus(corpus).get_scores(query_words)
    hits = [
        {"id": d.id, "text": d.text, "score": round(float(score), 4), "meta": d.meta}
        for d, doc_words, score in zip(documents, corpus, scores)
        if set(query_words) & set(doc_words)
    ]
    return sorted(hits, key=lambda hit: hit["score"], reverse=True)[:top_k]


async def run(node: RetrieverNode, inputs: dict[str, Any], ctx: RunContext) -> dict[str, Any]:
    name = node.settings.collection
    documents = load_collection(ctx.settings.collections_dir, name)
    if documents is None:
        raise NodeError("validation", f"No collection named '{name}'. Upload it with PUT /api/collections/{name}.")
    return {"documents": search(documents, str(inputs["query"]), node.settings.top_k)}
