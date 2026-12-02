import { useState } from "react";
import { patchAccount, type AccountRow } from "../access";
import { DEPARTMENTS, sectionsOf } from "../accessOrg";
import { Button } from "./ui";

const POSTS = [
  { id: "member", label: "科室成员-技术向" },
  { id: "handler", label: "科室成员-资料管理" },
  { id: "leader", label: "部门领导" },
] as const;

/** 调岗：改部门、科室、岗位；保存后立即按新归属判定。 */
export function MoveUserDialog({ row, onClose, onDone }: {
  row: AccountRow; onClose: () => void; onDone: () => void;
}) {
  const [department, setDepartment] = useState(row.department_id ?? "robot");
  const [section, setSection] = useState(row.section_id ?? sectionsOf("robot")[0]?.[0] ?? "");
  const [post, setPost] = useState(row.post ?? "member");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const save = async () => {
    setBusy(true); setError("");
    try {
      await patchAccount(row.username, { post, department_id: department, section_id: section });
      onDone(); onClose();
    } catch (cause) { setError((cause as Error).message); } finally { setBusy(false); }
  };

  return <div role="dialog" aria-modal="true" aria-label="调整岗位"
    className="fixed inset-0 z-[70] grid place-items-center bg-[rgba(31,49,71,.18)] p-4">
    <div className="w-full max-w-[420px] rounded-2xl border border-[var(--hairline)] bg-[var(--canvas)] p-5">
      <h2 className="text-emphasis font-semibold">调整 {row.username}</h2>
      <label className="mt-4 block text-caption text-[var(--steel)]">部门</label>
      <select aria-label="部门" className="mt-1 w-full rounded-md border border-[var(--hairline-strong)] px-2 py-1.5 text-body"
        value={department} onChange={(e) => { setDepartment(e.target.value); setSection(sectionsOf(e.target.value)[0]?.[0] ?? ""); }}>
        {DEPARTMENTS.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select>
      <label className="mt-3 block text-caption text-[var(--steel)]">科室</label>
      <select aria-label="科室" className="mt-1 w-full rounded-md border border-[var(--hairline-strong)] px-2 py-1.5 text-body"
        value={section} onChange={(e) => setSection(e.target.value)}>
        {sectionsOf(department).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
      </select>
      <label className="mt-3 block text-caption text-[var(--steel)]">岗位</label>
      <select aria-label="岗位" className="mt-1 w-full rounded-md border border-[var(--hairline-strong)] px-2 py-1.5 text-body"
        value={post} onChange={(e) => setPost(e.target.value as typeof post)}>
        {POSTS.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
      </select>
      {error ? <p role="alert" className="mt-2 text-body text-[var(--red)]">{error}</p> : null}
      <div className="mt-5 flex justify-end gap-2">
        <Button size="sm" variant="ghost" onClick={onClose}>取消</Button>
        <Button size="sm" variant="primary" disabled={busy} onClick={() => void save()}>保存</Button>
      </div>
    </div>
  </div>;
}
