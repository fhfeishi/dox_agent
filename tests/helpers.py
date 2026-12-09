"""Shared test fixtures."""
import hashlib

from src.knowledge import Document, Knowledge


def put_listed(store: Knowledge, doc: Document, **kwargs) -> dict:
    """Publish a fixture document with a manifest entry, as every real import does (P0-3 B1).

    Fixture origins name no file under the corpus ``source/``, so the entry is a virtual one
    (``manual:<doc_id>``): it is current without a disk check, exactly as unlisted fixtures were
    before B1. Tests about local files pass a real ``source_file`` instead; tests about the
    unlisted case use ``put_unlisted``.
    """
    doc_id = kwargs.pop("doc_id", None) or hashlib.sha256(doc.origin.encode()).hexdigest()[:20]
    body = "\n".join(page.text for page in doc.pages).encode()
    return store.put(doc, doc_id=doc_id, source_file=("manual:" + doc_id, len(body), 0,
                                                      hashlib.sha256(body).hexdigest()), **kwargs)


def put_unlisted(store: Knowledge, doc: Document) -> dict:
    """A pre-B1 history row: the document is stored but has no manifest entry (never current)."""
    result = put_listed(store, doc)
    with store.connect() as db:
        db.execute("DELETE FROM files WHERE doc_id=?", (result["doc_id"],))
    return result


def strip_watermark(text: str) -> str:
    """Drop the "> 水印：…" banner an export prepends; the body after it is the source Markdown."""
    if text.startswith("> 水印："):
        return text.split("\n\n", 1)[1] if "\n\n" in text else ""
    return text


def pdf_text(data: bytes) -> str:
    """提取 PDF 文本层：水印与正文都在里面，用来断言导出内容。"""
    import io

    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def bind_corpus(access, department_id: str, corpus_name: str) -> None:
    """把磁盘上的库绑到部门——未绑定的库按设计只给所级账户，普通用例要先用这个绑上。"""
    with access.connect() as db:
        db.execute("UPDATE departments SET corpus_name=? WHERE id=?", (corpus_name, department_id))
