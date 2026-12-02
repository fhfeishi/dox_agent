import { useState } from "react";
import { requestAccess } from "../access";
import { Button } from "./ui";

const DAYS = [7, 15, 30] as const;

/** 申请查阅：申请人自己选 7 / 15 / 30 天，审批人只决定同意与否（设计 §6）。 */
export function RequestAccessDialog({ docIds, renewOf, onClose, onDone }: {
  docIds: string[]; renewOf?: string; onClose: () => void; onDone: (days: number) => void;
}) {
  const [days, setDays] = useState<number>(15);
  const [reason, setReason] = useState("需要查阅这些资料");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const submit = async () => {
    setBusy(true); setError("");
    try {
      await requestAccess(docIds, days, reason.trim() || "需要查阅这些资料", renewOf);
      onDone(days);
      onClose();
    } catch (cause) {
      setError((cause as Error).message);
    } finally { setBusy(false); }
  };

  return <div role="dialog" aria-modal="true" aria-label="申请查阅"
    className="fixed inset-0 z-[60] grid place-items-center bg-[rgba(31,49,71,.18)] p-4">
    <div className="w-full max-w-[460px] rounded-2xl border border-[var(--hairline)] bg-[var(--canvas)] p-5">
      <h2 className="text-emphasis font-semibold">{renewOf ? "续期申请" : "申请查阅"}</h2>
      <p className="mt-1 text-caption text-[var(--steel)]">共 {docIds.length} 份资料。审批人只决定是否同意，期限由你选择。</p>

      <fieldset className="mt-4">
        <legend className="text-caption text-[var(--steel)]">查阅期限</legend>
        <div className="mt-1 flex gap-2">
          {DAYS.map((value) => <label key={value}
            className={`flex-1 cursor-pointer rounded-lg border px-3 py-2 text-center text-body ${days === value
              ? "border-[var(--primary)] bg-[var(--primary-soft)] font-medium text-[var(--primary-pressed)]"
              : "border-[var(--hairline-strong)] hover:bg-[var(--surface)]"}`}>
            <input type="radio" name="days" className="sr-only" checked={days === value} onChange={() => setDays(value)} />
            {value} 天
          </label>)}
        </div>
      </fieldset>

      <label className="mt-4 block text-caption text-[var(--steel)]">事由</label>
      <textarea aria-label="申请事由" rows={3} value={reason} onChange={(e) => setReason(e.target.value)}
        className="mt-1 w-full rounded-md border border-[var(--hairline-strong)] px-2 py-1.5 text-body" />

      {error ? <p role="alert" className="mt-2 text-body text-[var(--red)]">{error}</p> : null}
      <div className="mt-5 flex justify-end gap-2">
        <Button size="sm" variant="ghost" onClick={onClose}>取消</Button>
        <Button size="sm" variant="primary" disabled={busy || !reason.trim()} onClick={() => void submit()}>提交申请</Button>
      </div>
    </div>
  </div>;
}
