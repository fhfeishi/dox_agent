import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { fetchIssues, ISSUE_KINDS, resolveIssue, type DocIssue } from "../api";
import { Button } from "./ui";

export function IssueList({ limit = 20 }: { limit?: number }) {
  const client = useQueryClient();
  const issues = useQuery({ queryKey: ["issues", "open"], queryFn: ({ signal }) => fetchIssues("open", signal), staleTime: 15_000 });
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState("");

  const rows = (issues.data?.issues ?? []).slice(0, limit);
  async function resolve(row: DocIssue) {
    setBusy(row.id); setError("");
    try {
      await resolveIssue(row.id);
      await client.invalidateQueries({ queryKey: ["issues"] });
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(null); }
  }

  if (issues.isPending) return <p className="text-caption text-[var(--steel)]">正在读取…</p>;
  if (issues.error) return <p role="alert" className="text-caption text-[var(--danger-fg)]">{issues.error.message}</p>;
  if (!rows.length) return <p className="text-caption text-[var(--stone)]">没有待处理的资料问题。</p>;

  return <div>
    {error ? <p role="alert" className="mb-1 text-caption text-[var(--danger-fg)]">{error}</p> : null}
    <ul>
      {rows.map((row) => <li key={row.id} className="flex items-baseline gap-2 border-b border-[var(--hairline)] py-[7px] text-caption">
        <span className="shrink-0 rounded bg-[var(--surface-soft)] px-1.5 py-0.5 text-[var(--steel)]">{ISSUE_KINDS[row.kind]}</span>
        <span className="min-w-0 flex-1 truncate" title={row.note || row.doc_id}>
          {row.note || "（未填写说明）"}
          <span className="ml-1 text-[var(--stone)]">· {row.reporter}</span>
        </span>
        <Button size="sm" variant="quiet" disabled={busy === row.id} onClick={() => void resolve(row)}>
          {busy === row.id ? "处理中…" : "已处理"}
        </Button>
      </li>)}
    </ul>
  </div>;
}
