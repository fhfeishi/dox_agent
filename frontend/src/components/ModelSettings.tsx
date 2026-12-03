import { useEffect, useState } from "react";
import { fetchModelSettings, saveModelSettings, type ModelSettings as Settings, type TaskModel } from "../access";
import { Button, Pill } from "./ui";

const contextLabel = (value: number | null) =>
  value ? `${Math.round(value / 1000)}K 上下文` : "上下文未标注";

/**
 * 模型接入：三类任务各用哪个型号。目录只有两个（qwen3.8-27b / deepseek-flash）。
 * 两家都有思考开关，只是字段名不同（qwen 用 enable_thinking，DeepSeek 用 thinking.type），
 * 所以这里不按供应商写死，一律看接口返回的 thinking_supported。
 */
export function ModelSettingsPanel({ onNotice }: { onNotice: (text: string) => void }) {
  const [data, setData] = useState<Settings | null>(null);
  const [draft, setDraft] = useState<Record<string, TaskModel>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = async () => {
    setError("");
    try {
      const payload = await fetchModelSettings();
      setData(payload);
      setDraft(Object.fromEntries(payload.tasks.map((item) => [item.task, item])));
    } catch (cause) { setError((cause as Error).message); }
  };
  useEffect(() => { void load(); }, []);

  const update = (task: string, patch: Partial<TaskModel>) =>
    setDraft((current) => ({ ...current, [task]: { ...current[task], ...patch } }));

  const save = async () => {
    setBusy(true); setError("");
    try {
      const tasks = Object.fromEntries(Object.entries(draft).map(([key, item]) => [key, {
        provider: item.provider, model: item.model,
        // DeepSeek 不接受思考参数：存 true 只是为了下次换回 qwen 时还记得原来的选择。
        thinking: item.thinking ?? true,
      }]));
      const payload = await saveModelSettings(tasks);
      setData(payload);
      setDraft(Object.fromEntries(payload.tasks.map((item) => [item.task, item])));
      onNotice("模型接入已保存，三类任务立即生效");
    } catch (cause) { setError((cause as Error).message); } finally { setBusy(false); }
  };

  if (error && !data) return <p role="alert" className="text-body text-[var(--red)]">{error}</p>;
  if (!data) return <p className="text-body text-[var(--steel)]">正在读取模型接入…</p>;

  return <div className="space-y-4">
    <div className="rounded-xl border border-[var(--hairline)] p-4">
      <h2 className="text-body font-semibold">已接入的模型</h2>
      <p className="mt-1 text-caption text-[var(--steel)]">
        一期只接这两个型号。端点与密钥来自部署配置（.env），界面只决定用哪一个。
      </p>
      <ul className="mt-3 grid gap-2 sm:grid-cols-2">
        {data.models.map((model) => <li key={`${model.provider}/${model.model}`}
          className="rounded-lg border border-[var(--hairline)] px-3 py-2">
          <div className="flex items-center gap-2">
            <b className="text-body">{model.label}</b>
            <Pill tone="lav">{model.provider_label}</Pill>
            {model.thinking_supported
              ? <Pill tone="mint">可开思考</Pill>
              : <Pill tone="gray">无思考参数</Pill>}
          </div>
          <p className="mt-1 text-caption text-[var(--steel)]">
            {model.model} · {contextLabel(model.context)}
            {model.max_output ? ` · 最多写 ${Math.round(model.max_output / 1000)}K` : ""}
          </p>
        </li>)}
      </ul>
    </div>

    <div className="rounded-xl border border-[var(--hairline)] p-4">
      <h2 className="text-body font-semibold">三类任务各用哪个</h2>
      <p className="mt-1 text-caption text-[var(--steel)]">
        这些任务的默认模型。资料审查与存量分析用同一份设置，同一批材料两次跑的结果才可比。
      </p>
      <div className="mt-3 space-y-3">
        {data.tasks.map((row) => {
          const item = draft[row.task] ?? row;
          const chosen = data.models.find((m) => m.provider === item.provider && m.model === item.model);
          const thinkingSupported = chosen?.thinking_supported ?? item.thinking_supported;
          return <div key={row.task} className="rounded-lg border border-[var(--hairline)] p-3">
            <div className="flex flex-wrap items-center gap-2">
              <b className="text-body">{row.label}</b>
              <span className="flex-1" />
              <select aria-label={`${row.label}的模型`} className="rounded-md border border-[var(--hairline)] px-2 py-1 text-caption"
                value={`${item.provider}/${item.model}`}
                onChange={(e) => {
                  const [provider, model] = e.target.value.split("/");
                  const target = data.models.find((m) => m.provider === provider && m.model === model);
                  update(row.task, {
                    provider, model,
                    thinking_supported: target?.thinking_supported ?? false,
                    thinking: target?.thinking_supported ? (item.thinking ?? true) : null,
                  });
                }}>
                {data.models.map((model) => <option key={`${model.provider}/${model.model}`}
                  value={`${model.provider}/${model.model}`}>{model.label}</option>)}
              </select>
            </div>
            {thinkingSupported ? <label className="mt-2 flex items-center gap-2 text-caption">
              <input type="checkbox" checked={item.thinking ?? true}
                onChange={(e) => update(row.task, { thinking: e.target.checked })} />
              使用思考模式（更慢，结论更稳）
            </label> : <p className="mt-2 text-caption text-[var(--stone)]">
              两家都有思考开关，字段名不同；关闭后不再返回推理过程，回答更快。
            </p>}
          </div>;
        })}
      </div>
      {error ? <p role="alert" className="mt-2 text-body text-[var(--red)]">{error}</p> : null}
      <div className="mt-3 flex justify-end gap-2">
        <Button size="sm" variant="ghost" onClick={() => void load()}>放弃改动</Button>
        <Button size="sm" variant="primary" disabled={busy} onClick={() => void save()}>
          {busy ? "保存中…" : "保存设置"}</Button>
      </div>
    </div>
  </div>;
}
