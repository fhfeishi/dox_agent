"""专业审查的检索范围（2026-12-07）。

专业审查要对照库内相近项目。检索必须收在提交者可读的范围内，否则科室成员跑一次审查，
别的科室的资料就会被检索进报告。这里把「谁能检索到哪些资料」集中到一处。
"""


def review_scope(settings, corpus_ids, owner, access) -> list[str] | None:
    """本次专业审查能检索到的库内资料：``owner`` 的可读范围。

    ``None`` 表示不加限制——只有在没有权限存储（未接入权限系统）或 owner 未知时才这样，
    那与系统原有行为一致。
    """
    if access is None or not owner:
        return None
    from ..agent.corpora import scan_corpora
    from ..knowledge import Knowledge
    try:
        profile = access.profile(owner)
    except (KeyError, ValueError):
        return None
    registry = {c.id: c for c in scan_corpora(settings)}
    visible: list[str] = []
    for cid in corpus_ids:
        info = registry.get(cid)
        if info is None or info.missing or info.sqlite is None:
            continue
        known = [doc["doc_id"] for doc in Knowledge(info.sqlite, settings=settings,
                                                    source_root=info.source_dir).current()]
        visible.extend(sorted(access.visible_doc_ids(profile, known)))
    return visible or None


def retrieval_title(current: dict, snapshot: dict) -> str:
    """拿来做库内检索的标题：真实项目名，不要文件名。

    元数据抽取慢时标题会退化成上传文件名（``申请书_xxx``），它不含任何主题词，
    检索必然为空。这里退一步从正文开头找一行像标题的（长度合适、不含扩展名）。
    """
    candidates = [(current.get("metadata") or {}).get("title"),
                  (snapshot.get("metadata") or {}).get("title")]
    if current.get("proposal_text"):
        for line in str(current["proposal_text"])[:600].splitlines():
            text = line.strip()
            if 8 <= len(text) <= 60 and not text.endswith((".docx", ".pdf", ".doc")):
                candidates.append(text)
    for text in candidates:
        name = str(text or "").strip()
        if not name or name.endswith((".docx", ".pdf", ".doc")):
            continue
        # 文件名式标题：以「申请书」开头且没有主题词，跳过。
        if name.startswith(("申请书", "附件")) and len(name) <= 24 and "_" in name:
            continue
        return name
    return "申报技术方案"
