import { useEffect, useState } from "react";
import { fetchMyModels, resetMyModels, saveMyModels, type CatalogueModel, type ModelChoice, type MyModel } from "../api";
import { Button } from "./ui";

/**
 * 我的模型配置（设计 §7.8，2026-12-04）。
 *
 * 三层职责分清：管理员定「接入了什么」（在系统管理里），用户定「我怎么用」。这个面板只管后者——
 * 三类任务各用哪个模型、开不开思考。没改过的任务标「默认」，改了标「已改」并可以一键还原。
 *
 * 为什么允许每个用户自己配：报告页脚会写本次实际用的模型与思考设置，所以结果可复现、可对比。
 */
export function ModelPanel({ compact = false }: { compact?: boolean }) {
  const [tasks, setTasks] = useState<MyModel[]>([]);
  const [catalogue, setCatalogue] = useState<CatalogueModel[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  // GET 一次就带回两样：我的三项配置 + 可用型号清单（接入层由管理员定，这里只读）。
  useEffect(() => {
    void fetchMyModels().then((data) => { setTasks(data.tasks); setCatalogue(data.models); },
      (e: Error) => setError(e.message));
  }, []);

  async function change(task: string, patch: Partial<ModelChoice>) {
    const row = tasks.find((item) => item.task === task);
    if (!row) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const next = await saveMyModels({ [task]: { provider: row.provider, model: row.model, thinking: row.thinking, ...patch } });
      setTasks(next.tasks); setCatalogue(next.models); setNotice("已保存");
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  const options = catalogue.length ? catalogue : [];
  const input = "min-w-0 rounded-md border border-[var(--hairline-strong)] bg-[var(--canvas)] px-2 py-1 text-caption";

  return <section aria-label="我的模型" className={compact ? "" : "mt-[22px]"}>
    {!compact ? <h3 className="text-body font-semibold text-[var(--ink)]">我的模型</h3> : null}
    <p className="mt-1 text-caption leading-[1.6] text-[var(--stone)]">
      三类任务各用哪个模型、开不开思考，由你自己定。报告页脚会写明本次实际用的模型与设置，
      所以同一份资料两个人跑出不同结果是可追溯的。
    </p>
    {error ? <p role="alert" className="mt-2 rounded border border-[var(--danger-line)] bg-[var(--danger-bg)] px-2 py-1 text-caption text-[var(--danger-fg)]">{error}</p> : null}
    {notice ? <p role="status" className="mt-2 text-caption text-[var(--ok-fg)]">{notice}</p> : null}
    <ul className="mt-2">
      {tasks.map((row) => <li key={row.task} className="flex flex-wrap items-center gap-2 border-b border-[var(--hairline)] py-[9px]">
        <span className="w-[76px] shrink-0 text-body font-medium">{row.label}</span>
        <select aria-label={`${row.label}用哪个模型`} className={input} value={`${row.provider}/${row.model}`}
          disabled={busy || !options.length}
          onChange={(e) => { const [provider, model] = e.target.value.split("/"); void change(row.task, { provider, model }); }}>
          {options.length ? options.map((item) => <option key={`${item.provider}/${item.model}`} value={`${item.provider}/${item.model}`}>
            {item.label}{item.context ? `（${Math.round(item.context / 1000)}k 上下文）` : ""}
          </option>) : <option value={`${row.provider}/${row.model}`}>{row.model}</option>}
        </select>
        <label className="flex items-center gap-1 text-caption text-[var(--steel)]">
          <input type="checkbox" className="accent-[var(--primary)]" checked={row.thinking}
            disabled={busy} onChange={(e) => void change(row.task, { thinking: e.target.checked })} />
          思考
        </label>
        <span className="ml-auto shrink-0 text-caption text-[var(--stone)]">{row.overridden ? "已改" : "默认"}</span>
      </li>)}
    </ul>
    {tasks.length && tasks.some((row) => row.overridden)
      ? <Button className="mt-2" variant="quiet" disabled={busy}
          onClick={() => { setBusy(true); void resetMyModels()
            .then((next) => { setTasks(next.tasks); setNotice("已还原为默认"); }, (e: Error) => setError(e.message))
            .finally(() => setBusy(false)); }}>全部还原为默认</Button>
      : null}
  </section>;
}
