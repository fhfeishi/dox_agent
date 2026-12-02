import type { Source } from "./api";
import type { Attempt } from "./conversation";
import { fileStamp, sanitizeFileName } from "./exportFormat.ts";

export type TurnExportMeta = {
  question?: string;
  corpusName?: string;
  taskName?: string;
  /** ISO timestamp; injected for deterministic tests. */
  exportedAt?: string;
};

function sourceLines(sources: Source[]): string {
  return sources
    .map((s, i) => `${s.citation ?? i + 1}. ${s.title}${s.page ? ` · 第${s.page}页` : ""}`)
    .join("\n");
}

/** Pure Markdown serialization of one answered turn (no DOM). */
export function turnToMarkdown(meta: TurnExportMeta, attempt: Attempt): string {
  const stamp = meta.exportedAt ?? new Date().toISOString();
  const parts = [
    `# ${meta.question || "回答"}`,
    `> 导出时间：${stamp} · 资料库：${meta.corpusName || "未选择"} · 任务：${meta.taskName || "专业问答"}`,
    "## 回答",
    attempt.answer,
  ];
  if (attempt.sources.length) parts.push("## 引用来源", sourceLines(attempt.sources));
  return parts.join("\n\n") + "\n";
}

/**
 * Word-compatible HTML document (`.doc`). Pure string composition so it can be unit-tested;
 * `bodyHtml` is the already-rendered answer HTML.
 */
/** 一次问答的导出文件名（内容由服务端渲染成带水印 PDF）。 */
export function turnExportName(meta: TurnExportMeta): string {
  const base = sanitizeFileName(meta.question || "") || "dox-answer";
  return `${base}-${fileStamp(meta.exportedAt)}.pdf`;
}
