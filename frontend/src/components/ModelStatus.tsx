import { useEffect, useRef, useState } from "react";
import { fetchModel, type ContextBreakdown, type ModelInfo, type Usage } from "../api";

export function ModelStatus({ usage, context }: { usage?: Usage; context?: ContextBreakdown }) {
  const [open, setOpen] = useState(false);
  const [info, setInfo] = useState<ModelInfo | null>(null);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;
    void fetchModel().then((data) => { if (!cancelled) setInfo(data); }).catch(() => {});
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    void fetchModel().then((data) => { if (!cancelled) setInfo(data); }).catch(() => {});
    const close = (event: MouseEvent) => {
      if (!box.current?.contains(event.target as Node)) setOpen(false);
    };
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", escape);
    return () => {
      cancelled = true;
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);

  const current = info?.current;
  const modelName = current?.model ?? context?.model ?? "";
  const window = current?.context ?? context?.window ?? null;
  const used = usage?.input_tokens ?? null;
  const ratio = used !== null && window ? Math.min(1, used / window) : null;
  const thousand = (value: number) => `${(value / 1000).toFixed(1)}k`;
  const total = context ? context.system + context.material + context.history : 0;

  return <div ref={box} className="relative">
    <button type="button" onClick={() => setOpen((value) => !value)} aria-expanded={open}
      aria-label={modelName ? `模型与上下文：${modelName}` : "模型与上下文"}
      title={modelName ? `${modelName}${window ? ` · ${thousand(window)} 窗口` : " · 窗口未知"}` : "选择模型"}
      className="flex h-[30px] items-center gap-[6px] rounded-md px-[8px] text-body text-[var(--text-2)] transition-colors duration-[var(--dur-quick)] hover:bg-[var(--surface)]">
      {/* 模型前面那个点是「当前用的是哪个模型」的标记，不是连通性灯（连通性是点开后的 Light）。
          原来没用量时画一个空心圈，看起来像白点、像没选中——2026-12-04 实机反馈。
          现在恒为实心绿；有用量时在它后面再加一圈比例环，两者不互相顶替。 */}
      <span aria-hidden="true" className="size-[8px] shrink-0 rounded-full bg-[var(--green)]" />
      {ratio !== null ? <Ring ratio={ratio} /> : null}
      <span className="max-w-[150px] truncate">{modelName || "选择模型"}</span>
      {used !== null ? <span className="tabular-nums text-[var(--text-3)]">{window ? `${thousand(used)} / ${thousand(window)}` : thousand(used)}</span> : null}
      <span aria-hidden="true" className="text-caption text-[var(--text-3)]">{open ? "▴" : "▾"}</span>
    </button>

    {open ? <div role="dialog" aria-label="模型与上下文"
      className="absolute bottom-[calc(100%+8px)] right-0 z-30 w-[290px] rounded-xl border border-[var(--line-cool)] bg-[var(--canvas)] p-[14px] shadow-lg">
      {context ? <>
        <p className="mb-[6px] text-caption font-semibold text-[var(--heading)]">本轮上下文</p>
        <Row label="系统提示" value={thousand(context.system)} />
        <Row label="资料" value={thousand(context.material)} />
        <Row label="历史对话" value={thousand(context.history)} />
        <Row label="分段合计（估算）" value={thousand(total)} muted />
        <div className="my-[8px] border-t border-[var(--line-cool-soft)]" />
      </> : null}
      {used !== null ? <Row label="模型回报输入" value={thousand(used)} /> : null}
      {window ? <Row label="窗口上限" value={thousand(window)} /> : null}
      {context ? <p className="mt-[6px] text-caption text-[var(--text-3)]">
        {window ? "分段为估算，合计与输入以模型回报为准。" : "这个模型的窗口大小未核实，因此不画比例。"}
      </p> : null}

      <p className="mt-[8px] border-t border-[var(--line-cool-soft)] pt-[8px] text-caption text-[var(--text-3)]">
        换模型在右上角头像 → 模型配置里改，三类任务各一处。
      </p>
    </div> : null}
  </div>;
}

function Row({ label, value, muted }: { label: string; value: string; muted?: boolean }) {
  return <div className={`flex items-baseline justify-between gap-3 text-caption ${muted ? "text-[var(--text-3)]" : "text-[var(--text-2)]"}`}>
    <span>{label}</span>
    <span className="tabular-nums text-[var(--heading)]">{value}</span>
  </div>;
}

function Ring({ ratio }: { ratio: number }) {
  const size = 12, stroke = 2.5, radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  return <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true" className="shrink-0">
    <circle cx={size / 2} cy={size / 2} r={radius} fill="none" stroke="var(--line-cool-strong)" strokeWidth={stroke} />
    <circle cx={size / 2} cy={size / 2} r={radius} fill="none" stroke="var(--primary)" strokeWidth={stroke}
      strokeDasharray={`${circumference * ratio} ${circumference}`} strokeLinecap="round"
      transform={`rotate(-90 ${size / 2} ${size / 2})`} />
  </svg>;
}