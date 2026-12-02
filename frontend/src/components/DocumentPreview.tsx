import { useEffect, useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { DocumentPanel } from "./DocumentPanel";
import { PdfViewer } from "./PdfViewer";
import { documentMeta, isLegacyParser } from "../documentMeta";
import { loadPreviewText } from "../documentText";
import { downloadUrl, openTextInNewTab } from "../exportText";
import { markdownComponents } from "../markdownComponents";
import { TargetFocusedText } from "./TargetFocusedText";
import { Pill } from "./ui";
import type { DocumentInfo } from "../useDocuments";

/**
 * Preview shell. PDFs show the original file directly (browser-native `/file` + `#page=`),
 * which is what "预览文件" should mean; other kinds fall back to the normalized-text reader
 * (Markdown render / raw toggle). `page` lets a citation jump land on the right PDF page.
 */
export function DocumentPreview({
  doc,
  page,
  corpus,
  focus,
  onClose,
}: {
  doc: DocumentInfo | null;
  page?: number | null;
  corpus?: string;
  /** 证据引文：命中时在解析正文中定位，优先于按页码打开原文件。 */
  focus?: string | null;
  onClose: () => void;
}) {
  const quote = focus?.trim() ?? "";
  // 文本定位不能落在页码上：有引文时一律走规范化正文定位。
  const isPdf = !!doc && doc.kind === "pdf" && !quote;
  return (
    <DocumentPanel
      open={!!doc}
      onClose={onClose}
      header={doc?.title ?? ""}
      meta={
        doc ? (
          <p className="mt-[4px] break-all text-caption text-[var(--stone)]">
            {documentMeta(doc)}
            {isLegacyParser(doc.parser) ? (
              <span className="ml-2 inline-block">
                <Pill tone="yellow">旧解析（liteparse），建议重导入为 mineru</Pill>
              </span>
            ) : null}
          </p>
        ) : undefined
      }
    >
      {isPdf && doc ? (
        <PdfViewer docId={doc.doc_id} version={doc.version} page={page ?? null} pages={doc.pages} corpus={corpus} />
      ) : (
        // quote 非空不代表 doc 非空：两件都要成立才进入定位组件。
        doc && quote
          ? <TargetFocusedText doc={doc} corpus={corpus} quote={quote} />
          : <TextPreview doc={doc} corpus={corpus} />
      )}
    </DocumentPanel>
  );
}

/**
 * Non-PDF fallback: the normalized text reader. Its own download and new-window links serve the
 * enlarged reader; the side panel passes `tools={false}`, where the material card above already
 * offers asking, enlarging and downloading.
 */
export function TextPreview({ doc, corpus, tools = true }: { doc: DocumentInfo | null; corpus?: string; tools?: boolean }) {
  const [text, setText] = useState("");
  const [markdown, setMarkdown] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!doc) return;
    let cancelled = false;
    setLoading(true);
    setError("");
    setText("");
    setMarkdown(false);
    loadPreviewText(doc, corpus)
      .then((result) => {
        if (!cancelled) {
          setText(result.text);
          setMarkdown(result.markdown);
        }
      })
      .catch((e) => {
        if (!cancelled) setError((e as Error).message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [doc, corpus]);
  return (
    <>
      {loading ? <p className="text-body text-[var(--steel)]">正在读取正文…</p> : null}
      {error ? (
        <p role="alert" className="text-body text-[var(--red)]">
          {error}
        </p>
      ) : null}
      {!loading && !error ? (
        <>
          {tools ? <div className="mb-[12px] flex flex-wrap items-center justify-end gap-[12px] text-caption">
            <button
              type="button"
              className="text-[var(--link)] hover:underline"
              onClick={() => doc && downloadUrl(`/api/documents/${encodeURIComponent(doc.doc_id)}/file${corpus ? `?corpus=${encodeURIComponent(corpus)}` : ""}`)}
            >
              下载 PDF（带水印）
            </button>
            <button
              type="button"
              className="text-[var(--link)] hover:underline"
              onClick={() => openTextInNewTab(text, doc?.title || "文档预览", markdown)}
            >
              新窗口打开
            </button>
          </div> : null}
          {markdown ? (
            <div className="markdown">
              <Markdown remarkPlugins={[remarkGfm]} components={markdownComponents}>
                {text}
              </Markdown>
            </div>
          ) : (
            <pre className="font-code whitespace-pre-wrap break-words text-caption leading-[1.9] text-[var(--charcoal)]">
              {text}
            </pre>
          )}
          <p className="mt-[22px] border-t border-[var(--hairline)] pt-[10px] text-caption text-[var(--stone)]">
            这是资料库规范化正文预览，不等于原始 PDF 文件。
          </p>
        </>
      ) : null}
    </>
  );
}
