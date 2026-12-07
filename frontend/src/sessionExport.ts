import type { Turn } from "./conversation";
import { fileStamp, sanitizeFileName } from "./exportFormat.ts";

export type SessionExportMeta = {
  title?: string;
  corpusName?: string;
  taskName?: string;
  exportedAt?: string;
  diagnostics?: { label: string; value: string }[];
};

export function sessionToMarkdown(meta: SessionExportMeta, turns: Turn[]): string {
  const done = turns.filter((turn) => turn.outcome === "completed" && turn.answer);
  const stamp = meta.exportedAt ?? new Date().toISOString();
  const header =
    `# ${meta.title || "会话导出"}\n\n> 导出时间：${stamp} · 资料库：以各轮记录为准 · ` +
    `任务：${meta.taskName || "专业问答"} · 共 ${done.length} 轮`;
  const blocks = done.map((turn, i) => {
    const sources = turn.sources.length
      ? "\n\n### 引用来源\n\n" +
        turn.sources
          .map((s, j) => `${s.citation ?? j + 1}. ${s.title}${s.page ? ` · 第${s.page}页` : ""}`)
          .join("\n")
      : "";
    const ids = turn.runInfo?.effective_corpus_ids ?? turn.options.corpus_ids ?? [];
    const scope = `资料范围（${turn.runInfo ? "服务端范围" : "请求范围"}）：${ids.join("、") || "未记录"}`;
    return `## 第 ${i + 1} 轮\n\n${scope}\n\n**提问**\n\n${turn.question}\n\n**回答**\n\n${turn.answer}${sources}`;
  });
  const appendix = meta.diagnostics?.length
    ? "\n\n---\n\n## 附录：本次会话的技术信息\n\n" +
      meta.diagnostics.map((row) => `- **${row.label}**：${row.value}`).join("\n")
    : "";
  return [header, ...blocks].join("\n\n---\n\n") + appendix + "\n";
}

export function sessionExportName(meta: SessionExportMeta): string {
  const base = sanitizeFileName(meta.title || "") || "dox-session";
  return `${base}-${fileStamp(meta.exportedAt)}.pdf`;
}

export function sessionDiagnostics(turns: Turn[], taskName?: string): { label: string; value: string }[] {
  const done = turns.filter((turn) => turn.outcome === "completed");
  const models = [...new Set(done.map((turn) => turn.runInfo?.model).filter(Boolean))] as string[];
  const rows: { label: string; value: string }[] = [
    { label: "任务", value: taskName || "专业问答" },
    { label: "已答轮次", value: `${done.length} / ${turns.length}` },
    { label: "模型", value: models.length ? models.join("、") : "未记录" },
  ];
  const scope = [...new Set(done.flatMap((turn) => turn.runInfo?.effective_corpus_ids ?? []))];
  rows.push({ label: "检索资料库", value: scope.length ? scope.join("、") : "未记录" });
  const runs = done.map((turn) => turn.runInfo?.run_id).filter(Boolean);
  if (runs.length) rows.push({ label: "运行编号", value: runs.join("、") });
  return rows;
}
