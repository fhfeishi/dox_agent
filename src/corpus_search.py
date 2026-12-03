"""资料库内的文件名/正文检索（BM25），按可读范围过滤。

单独成模块的原因有两个：``api/library.py`` 已经贴着 800 行上限，而这段逻辑本身和路由无关；
另外过滤规则值得单独测——漏掉它就是把别的科室的摘要交出去（2026-12-03 实测漏了 17 份）。
"""

from __future__ import annotations

from collections.abc import Iterable

LIMIT = 100
SNIPPET = 400


def search(knowledge, query: str, visible: set[str] | None = None) -> dict:
    """在 ``knowledge`` 里检索 ``query``，只返回 ``visible`` 内的文档。

    ``visible`` 为 ``None`` 表示不设限（三员、或还没有任何标签的库）。不可读的条目整条
    不出现，而不是出现再打码：摘要本身就是内容。
    """
    from rank_bm25 import BM25Plus

    from .knowledge import tokens

    docs = knowledge.current()
    if visible is not None:
        docs = [doc for doc in docs if doc["doc_id"] in visible]
    current = {doc["doc_id"]: doc["version"] for doc in docs}
    chunks: dict[str, list[str]] = {doc["doc_id"]: [] for doc in docs}
    for row in knowledge.chunk_rows():
        if current.get(row["doc_id"]) == row["version"]:
            chunks[row["doc_id"]].append(row["text"])
    terms = set(tokens(query))
    if not docs or not terms:
        return {"hits": [], "limit": LIMIT}

    corpus = [tokens(doc["title"] + " " + " ".join(chunks[doc["doc_id"]])) or ["_empty_"]
              for doc in docs]
    scores = BM25Plus(corpus).get_scores(list(terms))
    ranked = sorted((i for i, words in enumerate(corpus) if terms.intersection(words)),
                    key=lambda i: (-scores[i], docs[i]["doc_id"]))[:LIMIT]
    # A file search must keep both the abstract and report of one project.
    # The research pipeline's project-level deduplication does not apply here.
    hits = []
    for i in ranked:
        doc = docs[i]
        best = max(chunks[doc["doc_id"]],
                   key=lambda text: len(terms.intersection(tokens(text))),
                   default=doc["title"])
        hits.append({"doc_id": doc["doc_id"], "version": doc["version"],
                     "snippet": best[:SNIPPET]})
    return {"hits": hits, "limit": LIMIT}


def readable_subset(store, profile, doc_ids: Iterable[str]) -> set[str] | None:
    """把 ``doc_ids`` 收窄到可读范围；没有权限服务时返回 ``None``（不设限）。"""
    if store is None or profile is None:
        return None
    return store.visible_doc_ids(profile, list(doc_ids))
