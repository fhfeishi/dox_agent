import { useEffect, useMemo, useState } from "react";
import { fetchGrants, revokeGrant, type GrantRow } from "../access";
import { Button, Pill } from "./ui";

const day = (value: number) => new Date(value * 1000).toLocaleDateString("zh-CN");
const STATE: Record<GrantRow["state"], { label: string; tone: "mint" | "gray" | "rose" }> = {
  active: { label: "生效中", tone: "mint" },
  expired: { label: "已到期", tone: "gray" },
  revoked: { label: "已收回", tone: "rose" },
};

/**
 * 资料查阅授权清单：授权管理员看谁在读什么、还剩几天，并能提前收回。
 * 收回是即时生效的——判定读的是 grants 表，不是缓存。
 */
export function GrantLedger({ onNotice }: { onNotice: (text: string) => void }) {
  const [rows, setRows] = useState<GrantRow[] | null>(null);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState("");
  const [onlyActive, setOnlyActive] = useState(true);
  const [busy, setBusy] = useState("");

  const load = async () => {
    setError("");
    try { setRows((await fetchGrants("all", onlyActive)).grants); }
    catch (cause) { setError((cause as Error).message); }
  };
  useEffect(() => { void load(); }, [onlyActive]);

  const shown = useMemo(() => (rows ?? []).filter((row) => {
    const needle = filter.trim();
    if (!needle) return true;
    return [row.account, row.doc_title, row.doc_id, row.section, row.approved_by]
      .some((value) => value?.includes(needle));
  }), [rows, filter]);

  const revoke = async (row: GrantRow) => {
    if (!window.confirm(`收回 ${row.account} 对「${row.doc_title}」的阅读权限？收回后立即失效。`)) return;
    setBusy(row.id);
    try {
      await revokeGrant(row.id, "授权管理员收回");
      onNotice(`已收回 ${row.account} 对「${row.doc_title}」的阅读权限`);
      await load();
    } catch (cause) { setError((cause as Error).message); } finally { setBusy(""); }
  };

  return <div className="space-y-3">
    <div className="flex flex-wrap items-center gap-2">
      <input aria-label="筛选授权" placeholder="按账户、资料、科室筛选" value={filter}
        onChange={(e) => setFilter(e.target.value)}
        className="h-8 w-[240px] rounded-md border border-[var(--hairline)] px-2 text-caption" />
      <label className="flex items-center gap-1.5 text-caption text-[var(--text-2)]">
        <input type="checkbox" checked={onlyActive} onChange={(e) => setOnlyActive(e.target.checked)} />
        只看生效中
      </label>
      <span className="flex-1" />
      <span className="text-caption text-[var(--steel)]">{shown.length} 条</span>
    </div>
    {error ? <p role="alert" className="text-body text-[var(--red)]">{error}</p> : null}
    {rows === null ? <p className="text-body text-[var(--steel)]">正在读取授权清单…</p> : null}
    {rows?.length === 0 ? <p className="text-body text-[var(--steel)]">
      {onlyActive ? "当前没有生效中的授权。" : "还没有任何授权记录。"}</p> : null}
    {shown.length ? <table className="w-full text-body">
      <thead><tr className="text-left text-caption text-[var(--steel)]">
        <th className="py-2">账户</th><th>资料</th><th>岗位</th><th>批准人</th>
        <th>到期</th><th>状态</th><th /></tr></thead>
      <tbody>{shown.map((row) => <tr key={row.id} className="border-t border-[var(--hairline-soft)]">
        <td className="py-2 align-top">
          <div className="font-semibold">{row.account}</div>
          <div className="text-caption text-[var(--steel)]">{[row.department, row.section].filter(Boolean).join(" · ")}</div>
        </td>
        <td className="max-w-[280px] align-top">
          <div className="truncate" title={row.doc_title}>{row.doc_title}</div>
          <div className="text-caption text-[var(--steel)]">
            {[row.doc_department, row.doc_section].filter(Boolean).join(" · ")}
            {row.classified ? <Pill tone="rose">保密</Pill> : null}
          </div>
        </td>
        <td className="align-top text-caption text-[var(--steel)]">{row.type_label}</td>
        <td className="align-top text-caption">{row.approved_by}</td>
        <td className="align-top whitespace-nowrap text-caption">
          {day(row.until)}
          {row.state === "active"
            ? <div className="whitespace-nowrap text-[var(--stone)]">
                剩 {Math.max(0, Math.ceil((row.until - Date.now() / 1000) / 86400))} 天</div>
            : null}
        </td>
        <td className="align-top"><Pill tone={STATE[row.state].tone}>{STATE[row.state].label}</Pill></td>
        <td className="align-top text-right">{row.state === "active"
          ? <Button size="sm" variant="ghost" disabled={busy === row.id}
              onClick={() => void revoke(row)}>{busy === row.id ? "收回中…" : "收回"}</Button>
          : null}</td>
      </tr>)}</tbody>
    </table> : null}
  </div>;
}
