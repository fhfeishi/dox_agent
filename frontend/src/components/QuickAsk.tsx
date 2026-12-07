import { useEffect, useRef, useState, type ReactNode } from "react";
import { composeQuestion, type ComposedQuestion } from "../api";
import { useApp } from "../store";
import { Icon } from "./Icons";

const TASKS: [string, string][] = [["task1", "精准问答"], ["task2", "对比分析"], ["task3", "技术研判"], ["task4", "专项报告生成"]];
const ELEMENTS = ["技术谱系", "场景", "问题", "关键技术", "成果"];
const INTENTS = [
  "这个领域有哪些研究路线",
  "已经实现了哪些工作",
  "哪些方向已进入示范应用或转化",
  "哪些方向还停留在理论与方法阶段",
  "关键技术还需要哪些配套技术",
  "还有哪些工作可以做",
  "有哪些代表性项目",
  "与国内外同类研究差在哪",
];
const MAX_INTENTS = 3;
const filled = new Set<string>();
const NOTE_MAX = 300;

const YEAR = new Date().getFullYear();
const TIMES: { key: string; label: string; from: number; to: number }[] = [
  { key: "", label: "不限时间", from: 0, to: 0 },
  { key: "near3", label: "近 3 年", from: YEAR - 2, to: YEAR },
  { key: "near5", label: "近 3–5 年", from: YEAR - 5, to: YEAR },
  { key: "near10", label: "近 5–10 年", from: YEAR - 10, to: YEAR },
  { key: "near15", label: "15 年内", from: YEAR - 15, to: YEAR },
];

export const DEFAULTS: Record<string, { elements: string[]; intents: string[] }> = {
  task1: { elements: ["关键技术"], intents: ["已经实现了哪些工作"] },
  task2: { elements: ["技术谱系", "成果"], intents: ["有哪些代表性项目"] },
  task3: { elements: ["技术谱系", "关键技术"], intents: ["这个领域有哪些研究路线", "还有哪些工作可以做"] },
  task4: { elements: ["场景", "问题", "关键技术", "成果"], intents: ["已经实现了哪些工作"] },
};

function Chip({ on, onClick, children, disabled, title }: {
  on: boolean; onClick: () => void; children: string; disabled?: boolean; title?: string;
}) {
  return <button type="button" aria-pressed={on} onClick={onClick} disabled={disabled} title={title}
    className={`rounded-full border px-[11px] py-[4px] text-caption transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-40 ${on
      ? "border-[var(--primary)] bg-[var(--primary-soft)] font-medium text-[var(--primary-pressed)]"
      : "border-[var(--hairline-strong)] text-[var(--slate)] hover:border-[var(--primary)] hover:bg-[var(--primary-soft-2)]"}`}>{children}</button>;
}

function Row({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  return <div className="grid grid-cols-[60px_minmax(0,1fr)] items-start gap-x-[10px]">
    <span className="pt-[5px] text-caption text-[var(--stone)]">{label}</span>
    <div className="min-w-0">
      <div className="flex flex-wrap gap-[6px]">{children}</div>
      {hint ? <p className="mt-[5px] text-caption leading-[1.5] text-[var(--stone)]">{hint}</p> : null}
    </div>
  </div>;
}

export function QuickAsk({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { taskId, corpusIds, askInTask, busy, sessionBusy, input } = useApp();
  const [task, setTask] = useState(TASKS.some(([id]) => id === taskId) ? taskId : "task1");
  useEffect(() => { if (TASKS.some(([id]) => id === taskId)) setTask(taskId); }, [taskId]);
  const [elements, setElements] = useState<string[]>(() => DEFAULTS[task].elements);
  const [intents, setIntents] = useState<string[]>(() => DEFAULTS[task].intents);
  useEffect(() => { setElements(DEFAULTS[task].elements); setIntents(DEFAULTS[task].intents); }, [task]);
  const [time, setTime] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [drafts, setDrafts] = useState<ComposedQuestion[]>([]);
  const [shown, setShown] = useState(0);
  const panel = useRef<HTMLDivElement>(null);
  const scopeKey = corpusIds.join("|");

  useEffect(() => {
    if (!open) return;
    const onClick = (event: MouseEvent) => {
      const path = event.composedPath();
      if (panel.current && path.includes(panel.current)) return;
      if (path.some((node) => node instanceof Element && (node.getAttribute("aria-controls") === "quick-ask-panel" || node.closest('[aria-modal="true"]')))) return;
      onClose();
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") { onClose(); document.querySelector<HTMLButtonElement>('[aria-controls="quick-ask-panel"]')?.focus(); }
    };
    document.addEventListener("click", onClick);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("click", onClick);
      document.removeEventListener("keydown", onKey);
    };
  }, [open, onClose]);

  const toggle = (list: string[], value: string, set: (next: string[]) => void) =>
    set(list.includes(value) ? list.filter((item) => item !== value) : [...list, value]);
  const toggleIntent = (value: string) => {
    if (value === "综合分析") {
      if (intents.includes(value)) setIntents([]);
      else { setIntents([value]); setElements(ELEMENTS); }
      return;
    }
    const focused = intents.filter((item) => item !== "综合分析");
    if (!focused.includes(value) && focused.length >= MAX_INTENTS) return;
    toggle(focused, value, setIntents);
  };

  const span = TIMES.find((item) => item.key === time);
  const period = span && span.from ? `${span.from}—${span.to}` : "";
  const picked = elements.length + intents.length + (time ? 1 : 0);
  const typed = input.trim();
  const note = filled.has(typed) ? "" : typed.slice(0, NOTE_MAX);
  const sparse = !intents.includes("综合分析") && !note && elements.length + intents.length <= 2;
  const picks = JSON.stringify([task, scopeKey, elements, intents, time, note]);
  useEffect(() => { setDrafts([]); setShown(0); }, [picks]);
  const draft = drafts[shown];

  function reset() {
    setElements(DEFAULTS[task].elements);
    setIntents(DEFAULTS[task].intents);
    setTime("");
    setError("");
  }

  async function generate() {
    setPending(true); setError("");
    const earlier = [...drafts.map((item) => item.question), ...(typed && !note ? [typed] : [])];
    try {
      const next = await composeQuestion({
        task: TASKS.find(([id]) => id === task)![1], elements, intents, corpus_ids: corpusIds,
        period, note, avoid: [...new Set(earlier)].slice(-5),
      });
      setDrafts((list) => [...list, next]);
      setShown(drafts.length);
    } catch (e) { setError((e as Error).message); }
    finally { setPending(false); }
  }

  async function use() {
    if (!draft) return;
    filled.add(draft.question);
    await askInTask(task, draft.question);
    onClose();
    requestAnimationFrame(() => document.querySelector<HTMLTextAreaElement>('[data-guide="chat-input"]')?.focus());
  }

  return (
    <div id="quick-ask-panel" ref={panel} role="dialog" aria-label="点选提问" data-guide="chat-quick"
      className="quick-ask composer-panel" style={open ? undefined : { display: "none" }}>
      <div className="flex shrink-0 items-center gap-[8px] border-b border-[var(--hairline-soft)] px-[14px] py-[10px]">
        <span className="grid size-[24px] shrink-0 place-items-center rounded-md bg-[var(--primary-soft)] text-[var(--primary)]">
          <Icon name="checklist" size={14} strokeWidth={1.9} />
        </span>
        <span className="text-body font-semibold text-[var(--ink)]">点选提问</span>
        <span className="min-w-0 flex-1 truncate text-caption text-[var(--stone)]">选好后生成问题，填入输入框，可再改</span>
        <button type="button" aria-label="关闭点选提问" onClick={onClose}
          className="grid size-[24px] shrink-0 place-items-center rounded-md text-[var(--stone)] transition-colors hover:bg-[var(--surface)] hover:text-[var(--ink)]">
          <Icon name="close" size={13} strokeWidth={2.1} />
        </button>
      </div>

      <div className="scrollbar-thin min-h-0 flex-1 space-y-[11px] overflow-y-auto px-[14px] py-[12px]">
        {note ? <Row label="已输入" hint="生成的问题以这段文字为核心，点选的条件围绕它展开">
          <span className="min-w-0 max-w-full truncate rounded-md bg-[var(--surface)] px-[9px] py-[4px] text-caption text-[var(--ink)]" title={note}>{note}</span>
        </Row> : null}
        <Row label="任务">
          {TASKS.map(([id, name]) => <Chip key={id} on={task === id} onClick={() => setTask(id)}>{name}</Chip>)}
        </Row>
        <Row label="关注要素">
          {ELEMENTS.map((item) => <Chip key={item} on={elements.includes(item)} onClick={() => {
            toggle(elements, item, setElements);
            if (intents.includes("综合分析")) setIntents([]);
          }}>{item}</Chip>)}
        </Row>
        <Row label="时间"
          hint={period
            ? <>检索时按项目起止年份与 <b className="font-medium text-[var(--slate)]">{period}</b> 相交筛选，年份取自文件名</>
            : "不选则覆盖全部年份；选了会把年份区间写进问题，检索与报告一起收敛"}>
          {TIMES.map((item) => <Chip key={item.key} on={time === item.key} onClick={() => setTime(time === item.key ? "" : item.key)}
            title={item.from ? `${item.from}—${item.to}` : "全部立项年份"}>{item.label}</Chip>)}
        </Row>
        <Row label="附带问题"
          hint={intents.includes("综合分析") ? "覆盖研究路线、进展、成果、投入与缺口；也可改选具体问题" : `最多 ${MAX_INTENTS} 项`}>
          <Chip on={intents.includes("综合分析")} onClick={() => toggleIntent("综合分析")}>综合分析</Chip>
          {INTENTS.map((item) => {
            const on = intents.includes(item);
            return <Chip key={item} on={on} disabled={!on && intents.length >= MAX_INTENTS} onClick={() => toggleIntent(item)}>{item}</Chip>;
          })}
        </Row>
      </div>

      {draft ? <div aria-live="polite" className="quick-ask-draft shrink-0 border-t border-[var(--hairline-soft)] px-[14px] py-[10px]">
        <div className="mb-[5px] flex items-center gap-[6px] text-caption text-[var(--stone)]">
          <span className="font-medium text-[var(--slate)]">生成的问题</span>
          {drafts.length > 1 ? <span className="inline-flex items-center gap-[2px]">
            <button type="button" aria-label="上一版" disabled={shown === 0} onClick={() => setShown(shown - 1)}
              className="grid size-[18px] place-items-center rounded-sm hover:bg-[var(--surface)] disabled:opacity-30">‹</button>
            <span className="tabular-nums">{shown + 1} / {drafts.length}</span>
            <button type="button" aria-label="下一版" disabled={shown === drafts.length - 1} onClick={() => setShown(shown + 1)}
              className="grid size-[18px] place-items-center rounded-sm hover:bg-[var(--surface)] disabled:opacity-30">›</button>
          </span> : null}
        </div>
        <p className="text-body leading-[1.65] text-[var(--ink)]">{draft.question}</p>
        {draft.added.length ? <p className="mt-[4px] text-caption text-[var(--stone)]">
          补充了本资料库中的：{draft.added.map((name) => <b key={name} className="font-medium text-[var(--primary-pressed)]">「{name}」</b>)}
        </p> : null}
      </div> : null}

      <div className="flex shrink-0 flex-wrap items-center gap-[8px] border-t border-[var(--hairline-soft)] bg-[var(--surface-soft)] px-[14px] py-[9px]">
        <span className="min-w-0 text-caption text-[var(--stone)]">
          {picked || note
            ? `${note ? "已输入文字 · " : ""}已选 ${picked} 项${period ? ` · ${period}` : ""}${sparse ? " · 选得较少，会借用本库的场景或问题补一个角度" : ""}`
            : "先选条件，或直接在上方输入框提问"}
        </span>
        <span className="flex-1" />
        <button type="button" onClick={reset}
          className="rounded-md px-[9px] py-[5px] text-caption text-[var(--slate)] transition-colors hover:bg-[var(--surface)]">重置</button>
        {draft ? <>
          <button type="button" disabled={pending || busy || sessionBusy} onClick={() => void generate()}
            className="inline-flex items-center gap-[5px] rounded-md border border-[var(--hairline-strong)] bg-[var(--canvas)] px-[11px] py-[5px] text-body text-[var(--slate)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary-pressed)] disabled:opacity-45">
            {pending ? "正在换角度…" : "换一个角度"}
          </button>
          <button type="button" disabled={pending || busy || sessionBusy} onClick={() => void use()}
            className="inline-flex items-center gap-[5px] rounded-md bg-[var(--primary)] px-[13px] py-[6px] text-body text-white transition-colors hover:bg-[var(--primary-pressed)] disabled:opacity-45">
            填入输入框<i className="not-italic" aria-hidden="true">→</i>
          </button>
        </> : <button type="button" disabled={pending || busy || sessionBusy || !(picked || note)} onClick={() => void generate()}
          className="inline-flex items-center gap-[5px] rounded-md bg-[var(--primary)] px-[13px] py-[6px] text-body text-white transition-colors hover:bg-[var(--primary-pressed)] disabled:opacity-45">
          {pending ? "正在生成问题…" : "生成问题"}
          {pending ? null : <i className="not-italic" aria-hidden="true">→</i>}
        </button>}
        {task !== taskId ? <span className="w-full text-caption text-[var(--stone)]">将新建「{TASKS.find(([id]) => id === task)![1]}」会话，沿用当前资料库</span> : null}
        {error ? <span role="alert" className="w-full text-caption text-[var(--red)]">{error}</span> : null}
      </div>
    </div>
  );
}
