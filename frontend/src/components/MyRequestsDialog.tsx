import { useEffect, useState } from "react";
import { fetchGrants, fetchRequests, type AccessRequest, type GrantRow } from "../access";
import { Button, Pill } from "./ui";
import { RequestAccessDialog } from "./RequestAccessDialog";

const STATE: Record<string, { label: string; tone: "mint" | "yellow" | "rose" | "gray" }> = {
  pending: { label: "待审批", tone: "yellow" },
  granted: { label: "已开通", tone: "mint" },
  rejected: { label: "已驳回", tone: "rose" },
  expired: { label: "已过期", tone: "gray" },
};

const day = (value: number | null) => value ? new Date(value * 1000).toLocaleDateString("zh-CN") : "—";

/**
 * 我的申请与授权：上面是我现在能读什么（含剩余天数），下面是我提交过的申请。
 * 审批结果与收回都会反映在这里——授权清单和用户视图读的是同一张 grants 表。
 */
export function MyRequestsDialog({ onClose }: { onClose: () => void }) {
  const [items, setItems] = useState<AccessRequest[] | null>(null);
  const [grants, setGrants] = useState<GrantRow[] | null>(null);
  const [renew, setRenew] = useState<AccessRequest | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const load = async () => {
    setError("");
    try {
      const [requests, held] = await Promise.all([fetchRequests("mine"), fetchGrants("mine", true)]);
      setItems(requests.requests); setGrants(held.grants);
    } catch (cause) { setError((cause as Error).message); }
  };
  useEffect(() => { void load(); }, []);

  return <div role="dialog" aria-modal="true" aria-label="我的申请与授权"
    className="fixed inset-0 z-[70] grid place-items-center bg-[rgba(31,49,71,.18)] p-4">
    <div className="max-h-[86vh] w-full max-w-[720px] overflow-auto rounded-2xl border border-[var(--hairline)] bg-[var(--canvas)] p-5">
      <div className="flex items-center gap-2">
        <h2 className="text-emphasis font-semibold">我的申请与授权</h2>
        <span className="flex-1" />
        <Button size="sm" variant="ghost" onClick={onClose}>关闭</Button>
      </div>
      {notice ? <p role="status" className="mt-2 text-body text-[var(--ok-fg)]">{notice}</p> : null}
      {error ? <p role="alert" className="mt-2 text-body text-[var(--red)]">{error}</p> : null}

      <h3 className="mt-4 text-body font-semibold">我现在能读的</h3>
      {grants === null ? <p className="mt-2 text-body text-[var(--steel)]">正在读取…</p> : null}
      {grants?.length === 0 ? <p className="mt-2 text-body text-[var(--steel)]">
        没有跨科室授权。本科室资料与宣传管理科资料按岗位直接可读，不需要申请。</p> : null}
      {grants?.length ? <ul className="mt-2 divide-y divide-[var(--hairline-soft)]">
        {grants.map((row) => <li key={row.id} className="flex items-center gap-2 py-2 text-body">
          <span className="min-w-0 flex-1 truncate" title={row.doc_title}>{row.doc_title}</span>
          {row.classified ? <Pill tone="rose">保密</Pill> : null}
          <span className="shrink-0 text-caption text-[var(--steel)]">至 {day(row.until)}</span>
        </li>)}
      </ul> : null}

      <h3 className="mt-5 text-body font-semibold">我提交的申请</h3>
      {items === null ? <p className="mt-2 text-body text-[var(--steel)]">正在读取…</p> : null}
      {items?.length === 0 ? <p className="mt-2 text-body text-[var(--steel)]">还没有提交过申请。</p> : null}
      {items?.length ? <table className="mt-2 w-full text-body">
        <thead><tr className="text-left text-caption text-[var(--steel)]">
          <th className="py-2">资料</th><th>期限</th><th>状态</th><th>到期</th><th /></tr></thead>
        <tbody>{items.map((item) => <tr key={item.id} className="border-t border-[var(--hairline-soft)]">
          <td className="py-2">{item.doc_ids.length} 份</td>
          <td>{item.days} 天</td>
          <td>{item.revoked
            ? <Pill tone="rose">已收回</Pill>
            : <Pill tone={STATE[item.state]?.tone ?? "gray"}>{STATE[item.state]?.label ?? item.state}</Pill>}</td>
          <td>{day(item.expire_at)}</td>
          <td className="text-right">{item.state === "granted" && !item.revoked
            ? <button type="button" className="text-caption text-[var(--link)] hover:underline"
                onClick={() => setRenew(item)}>续期</button> : null}</td>
        </tr>)}</tbody>
      </table> : null}

      {renew ? <RequestAccessDialog docIds={renew.doc_ids} renewOf={renew.id}
        onClose={() => setRenew(null)}
        onDone={(days) => { setNotice(`已提交续期申请（${days} 天），等待授权管理员审批`); void load(); }} /> : null}
    </div>
  </div>;
}
