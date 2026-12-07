"""资料标题解析（2026-12-07）。

授权清单、申请单、用户卡片都要显示「哪份资料」，而标题有两个来源：整理员登记的
``doc_meta``，以及资料库导入时留下的原始标题。前者只有登记过的资料才有，只查它就会把
doc_id 当标题显示，界面上是一串哈希。这里统一成一处，先登记值、再回落到库里的标题。
"""

from ..agent.corpora import scan_corpora


def resolve(store, ctx, doc_ids: list[str]) -> dict[str, str]:
    """每份资料的显示标题。整库扫一次建索引，不要逐份去问——清单上可能有几十份。"""
    found = {doc_id: (store.meta(doc_id) or {}).get("title") or "" for doc_id in doc_ids}
    missing = {doc_id for doc_id, title in found.items() if not title}
    if missing:
        for info in scan_corpora(ctx.settings):
            if not missing:
                break
            if info.missing or info.sqlite is None:
                continue
            try:
                known = {doc["doc_id"]: doc.get("title") or ""
                         for doc in ctx.knowledge_for(info).current()}
            except Exception:  # noqa: BLE001 - 一个库读不了不该让整张清单失败
                continue
            for doc_id in list(missing):
                if known.get(doc_id):
                    found[doc_id] = known[doc_id]
                    missing.discard(doc_id)
    return {doc_id: title or doc_id for doc_id, title in found.items()}
