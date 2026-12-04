import { QuickAsk } from "./QuickAsk";
import { scopeProblem } from "../scopeEligibility";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { useApp } from "../store";
import { confirmWeb, previewSearchResult, previewWeb, searchWeb, webSearchCapability, type WebPreview, type WebSearch } from "../api";
import { Icon } from "./Icons";
import { CorpusPicker } from "./CorpusPicker";
import { ScopeSelector } from "./ScopeSelector";
import { ModelPanel } from "./ModelPanel";
import { fetchMyModels } from "../api";
import { useAuth } from "../auth";
import { useLayout } from "../layout";
import { Button } from "./ui";
import { CORPORA_COPY } from "../copy";
import { ModelStatus } from "./ModelStatus";

function PopItem({
  title,
  description,
  tone,
  onClick,
  icon,
}: {
  title: string;
  description: string;
  tone?: string;
  icon?: ReactNode;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="font-app flex w-full items-start gap-[10px] rounded-md px-[9px] py-[8px] text-left hover:bg-[var(--surface)]"
    >
      <span
        className="grid size-[26px] shrink-0 place-items-center rounded-md bg-[var(--tint-lavender)] text-[var(--purple)]"
        style={tone ? { background: tone } : undefined}
      >
        {icon ?? <Icon name="tasks" size={14} strokeWidth={1.9} />}
      </span>
      <span className="min-w-0">
        <span className="block text-body leading-[1.35] font-medium text-[var(--ink)]">{title}</span>
        <span className="mt-[1px] block text-caption leading-[1.4] text-[var(--stone)]">
          {description}
        </span>
      </span>
    </button>
  );
}

export function Composer({ guideTarget }: { guideTarget?: string }) {
  const { role } = useAuth();
  const {
    input,
    setInput,
    send,
    stop,
    busy,
    ready,
    connected,
    workspace,
    editing,
    setEditing,
    confirmEdit,
    options,
    setOptions,
    scopeDocuments,
    scopeDocumentsError,
    corpora,
    corporaError,
    corporaLoaded,
    refreshCorpora,
    tasks,
    tasksError,
    taskId,
    activeTask,
    taskVersionState,
    taskVersionError,
    upgradeTaskVersion,
    startTask,
    corpusIds,
    autoCorpus,
    setAutoCorpus,
    setSearchCorpusIds,
    runCorpusIngest,
    ingestBusy,
    status,
    model,
    turns,
    replyTarget,
    setReplyTarget,
  } = useApp();
  const {
    setNewCorpusOpen,
    setNav,
    openCorpus,
    showToast,
  } = useLayout();
  // 点选提问 belongs to the start of a conversation; afterwards it is one button away, so the answers
  // keep the screen (query 2026-1020 1719: the composer took half the page while reading).
  const empty = turns.length === 0;
  // The newest turn is what the context ring describes: an older turn's sizes no longer apply.
  const latest = turns[turns.length - 1];
  const [panel, setPanel] = useState<"quick" | "corpus" | "scope" | "model" | null>(null);
  const quickOpen = panel === "quick", corpusOpen = panel === "corpus", scopeOpen = panel === "scope",
    modelOpen = panel === "model";
  const setQuickOpen = (open: boolean | ((value: boolean) => boolean)) => setPanel((current) =>
    (typeof open === "function" ? open(current === "quick") : open) ? "quick" : current === "quick" ? null : current);
  const setCorpusOpen = (open: boolean | ((value: boolean) => boolean)) => setPanel((current) =>
    (typeof open === "function" ? open(current === "corpus") : open) ? "corpus" : current === "corpus" ? null : current);
  // 当前生效的模型名：读一次自己的配置，取存量分析那一项；没读到就先显示默认。
  const myModels = useQuery({ queryKey: ["my-models"], queryFn: ({ signal }) => fetchMyModels(signal), staleTime: 60_000 });
  const modelLabel = myModels.data?.tasks.find((row) => row.task === "analysis")?.label
    ?? myModels.data?.tasks.find((row) => row.task === "analysis")?.model
    ?? "Qwen3.8 27B";
  const setModelOpen = (open: boolean | ((value: boolean) => boolean)) => setPanel((current) =>
    (typeof open === "function" ? open(current === "model") : open) ? "model" : current === "model" ? null : current);
  const setScopeOpen = (open: boolean | ((value: boolean) => boolean)) => setPanel((current) =>
    (typeof open === "function" ? open(current === "scope") : open) ? "scope" : current === "scope" ? null : current);
  useEffect(() => { setPanel(null); }, [workspace.active]);
  useEffect(() => {
    if (guideTarget !== undefined) setPanel(guideTarget === "chat-quick" ? "quick" : guideTarget === "chat-libraries" ? "corpus" : null);
  }, [guideTarget]);

  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploadTarget, setUploadTarget] = useState("");
  const corpusButton = useRef<HTMLButtonElement>(null);
  const scopeButton = useRef<HTMLButtonElement>(null);
  const [popOpen, setPopOpen] = useState(false);
  const [webOpen, setWebOpen] = useState(false);
  const [webMode, setWebMode] = useState<"url" | "search">("url");
  const [webUrl, setWebUrl] = useState("");
  const [webPreviews, setWebPreviews] = useState<WebPreview[]>([]);
  const [webTarget, setWebTarget] = useState("");
  const [webBusy, setWebBusy] = useState(false);
  const [webError, setWebError] = useState("");
  const [searchAvailable, setSearchAvailable] = useState<boolean | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchDomains, setSearchDomains] = useState("");
  const [searchTime, setSearchTime] = useState<"any" | "month" | "year">("any");
  const [searchResult, setSearchResult] = useState<WebSearch | null>(null);
  const [searchSelected, setSearchSelected] = useState<string[]>([]);
  const [searchPreviewed, setSearchPreviewed] = useState<string[]>([]);
  const taRef = useRef<HTMLTextAreaElement>(null);
  const popRef = useRef<HTMLDivElement>(null);
  const corpusRef = useRef<HTMLDivElement>(null);
  const scopeRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = taRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 180)}px`;
  }, [input]);

  // P10b: choosing a follow-up target moves the caret to the composer, so the reader types the
  // continuation immediately instead of hunting for the input.
  useEffect(() => {
    if (replyTarget) taRef.current?.focus();
  }, [replyTarget]);

  useEffect(() => {
    if (!webOpen || webMode !== "search") return;
    void webSearchCapability().then((value) => setSearchAvailable(value.available), () => setSearchAvailable(false));
  }, [webOpen, webMode]);

  // One dismiss handler for every composer popover: click outside closes that popover,
  // Escape closes all of them. It closes on click, not mousedown: the library menu sits in the page
  // flow above the input, so closing it on mousedown moved everything below before the mouse came
  // up, and the first click on 重试保存 or 发送 was lost (found by browser_artifacts_live, 2026-10-19).
  // The event path is used because a click inside a popover may remove its own target.
  useEffect(() => {
    if (!popOpen && !corpusOpen && !scopeOpen) return;
    const onDown = (e: MouseEvent) => {
      const path = e.composedPath();
      if (path.some((node) => node instanceof Element && node.closest('[aria-modal="true"]'))) return;
      const inside = (node: Element | null) => Boolean(node && path.includes(node));
      if (popOpen && !inside(popRef.current)) setPopOpen(false);
      if (corpusOpen && !inside(corpusRef.current) && !inside(corpusButton.current)) setCorpusOpen(false);
      if (scopeOpen && !inside(scopeRef.current) && !inside(scopeButton.current)) setScopeOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setPopOpen(false);
      setCorpusOpen(false);
      if (corpusOpen) corpusButton.current?.focus();
      setScopeOpen(false);
    };
    document.addEventListener("click", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("click", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [popOpen, corpusOpen, scopeOpen]);

  const problem = scopeProblem(corpusIds, corpora, options, corporaLoaded, corporaError, scopeDocumentsError);
  // 深度思考 (2026-11-27): starts as the task's own default — on for 技术研判, off elsewhere,
  // because reasoning sharpened a judgment answer (24 s) but multiplied the wait on long reports.
  // An explicit toggle in this conversation overrides it; switching task returns to that task's
  // default rather than carrying a choice made for a different kind of work.
  const taskThinking = tasks.find((t) => t.id === taskId)?.thinking ?? false;
  const deepThink = options.thinking ?? taskThinking;
  const thinkingFor = useRef(taskId);
  useEffect(() => {
    if (thinkingFor.current === taskId) return;
    thinkingFor.current = taskId;
    setOptions((current) => (current.thinking === undefined ? current : { ...current, thinking: undefined }));
  }, [taskId, setOptions]);
  const scopeReady = !problem && workspace.saveState === "saved";
  const emptyScopeCorpus = corpora.find((item) => corpusIds.includes(item.id) && item.preparation !== "ready");
  const repairScope = !corpusIds.length || corpusIds.length > 6 ||
    corpusIds.some((id) => !corpora.some((item) => item.id === id && !item.missing));
  const taskParams = options.task_params ?? {};
  const taskFields = activeTask?.parameters ?? [];
  const taskInputsValid = taskFields.every((field) => {
    const value = taskParams[field.key] ?? field.default;
    if (value == null || value === "") return !field.required;
    if (field.type === "integer") return typeof value === "number" && Number.isInteger(value) && Math.abs(value) <= 1_000_000;
    if (field.type === "enum") return field.options?.includes(String(value));
    if (field.type === "boolean") return typeof value === "boolean";
    if (field.type === "year_range") {
      const years = value as { from?: number; to?: number };
      return Number.isInteger(years?.from) && Number.isInteger(years?.to) &&
        (years.from ?? 0) >= 1900 && (years.to ?? 0) <= 2100 && (years.from ?? 0) <= (years.to ?? 0);
    }
    return typeof value === "string" && value.length <= 500;
  });
  const listedTask = tasks.find((task) => task.id === taskId);
  const customTask = listedTask?.kind === "custom";
  const missingCustomTask = tasks.length > 0 && !listedTask && taskId.startsWith("custom-");
  const taskReady = !customTask && !missingCustomTask || (taskVersionState === "ready" && Boolean(activeTask));
  const latestVersion = listedTask?.version;
  const versionUpdateAvailable = customTask && Boolean(workspace.taskVersion && latestVersion && workspace.taskVersion < latestVersion);
  const canSend = input.trim().length > 0 && !busy && ready && workspace.loaded && connected && scopeReady && taskInputsValid && taskReady;
  function setTaskParam(key: string, value: unknown) {
    setOptions((current) => {
      const next = { ...current.task_params };
      if (value === undefined) delete next[key];
      else next[key] = value;
      return { ...current, task_params: next };
    });
  }
  const scoped = options.allowed_doc_ids?.length ?? 0;
  async function addWebPreview() {
    setWebBusy(true); setWebError("");
    try {
      const preview = await previewWeb(webUrl.trim());
      setWebPreviews((items) => [...items, preview]);
      setWebUrl("");
    } catch (error) {
      setWebError(error instanceof Error ? error.message : "网页预览失败");
    } finally { setWebBusy(false); }
  }
  async function acceptWeb(previewId: string, destination: "run" | "corpus") {
    if (destination === "corpus" && !webTarget) { setWebError("请选择目标资料库"); return; }
    setWebBusy(true); setWebError("");
    try {
      const result = await confirmWeb(previewId, destination === "run"
        ? { save_for_run: true } : { target_corpus_id: webTarget });
      setWebPreviews((items) => items.filter((item) => item.preview_id !== previewId));
      if (destination === "run") {
        setOptions((current) => ({ ...current,
          web_snapshot_ids: [...new Set([...(current.web_snapshot_ids ?? []), result.web_snapshot_id])] }));
        showToast("网页快照已加入本次运行范围");
      } else {
        void refreshCorpora();
        showToast("网页资料已加入所选资料库");
      }
    } catch (error) {
      setWebError(error instanceof Error ? error.message : "网页确认失败");
    } finally { setWebBusy(false); }
  }
  async function runSearch() {
    setWebBusy(true); setWebError(""); setSearchResult(null); setSearchSelected([]); setSearchPreviewed([]);
    try {
      const domains = searchDomains.split(/[，,\s]+/).map((item) => item.trim()).filter(Boolean);
      const result = await searchWeb(searchQuery.trim(), domains, searchTime);
      setSearchResult(result);
    } catch (error) {
      setWebError(error instanceof Error ? error.message : "网络搜索失败");
    } finally { setWebBusy(false); }
  }
  async function previewSelected() {
    if (!searchResult || !searchSelected.length) return;
    setWebBusy(true); setWebError("");
    const failed: string[] = [];
    for (const resultId of searchSelected) {
      try {
        const preview = await previewSearchResult(searchResult.search_id, resultId);
        setWebPreviews((items) => [...items, preview]);
        setSearchPreviewed((items) => [...items, resultId]);
      } catch (error) {
        failed.push(error instanceof Error ? error.message : "预览失败");
      }
    }
    setSearchSelected([]);
    if (failed.length) setWebError(failed.join("；"));
    setWebBusy(false);
  }

  const shortName = (id: string) => (corpora.find((c) => c.id === id)?.name ?? `不可用（${id}）`).replace(/^自然科学基金-/, "");
  const libraryNames = corpusIds.map((id) => corpora.find((item) => item.id === id)?.name ?? id).join("、");
  // What the next send will use, in one line; shown on the task label rather than as a row of its own.
  const runConfig = `本次配置：${activeTask?.name ?? taskId} · ${libraryNames || "未选择资料库"} · ${options.allowed_doc_ids !== null ? `限定 ${scoped} 份资料` : "全部已入库资料"} · ${options.web_snapshot_ids?.length ? `本地资料 + ${options.web_snapshot_ids.length} 个指定网址快照` : "本地资料 · 网络关闭"}${role === "admin" ? ` · ${model || "模型未记录"}` : ""} · ${taskId === "task4" || activeTask?.engine_task_id === "task4" ? "中文 Markdown 报告" : "中文回答，保留引用"}`;

  return (
    <div className="chat-composer shrink-0 bg-gradient-to-t from-[var(--canvas)] via-[var(--canvas)] to-transparent px-[24px] pb-[14px]">
      {/* 点选提问 anchors to this column: it opens above the composer instead of pushing the page. */}
      <div className="relative mx-auto w-full max-w-[960px]">
        {!scopeReady ? (
          <div role="status" className="mb-[8px] flex items-center gap-[10px] rounded-lg border border-[var(--hairline)] bg-[var(--surface-soft)] px-[11px] py-[8px] text-caption text-[var(--slate)]">
            <span className="min-w-0 flex-1">
              {corporaError
                ? `资料库列表读取失败：${corporaError}`
                : !corporaLoaded
                  ? CORPORA_COPY.loading
                  : !corpora.length
                  ? "尚无资料库，可新建资料库或刷新列表。"
                  : !corpusIds.length
                    ? "请选择当前对话使用的 1 至 6 个资料库。"
                    : corpusIds.length > 6
                      ? `此会话原范围包含 ${corpusIds.length} 个资料库，超过 6 个上限，请修复范围后再发送。`
                      : corpusIds.some((id) => !corpora.some((item) => item.id === id))
                        ? "此会话原范围含未知资料库，请修复范围后再发送。"
                        : corpusIds.some((id) => corpora.find((item) => item.id === id)?.missing)
                          ? "此会话原范围含目录缺失的资料库，请移除或重新关联。"
                          : "当前对话使用的范围不可用。"}
            </span>
            {corporaError ? <Button size="sm" onClick={() => refreshCorpora()}>重试刷新</Button> : null}
            {!corporaError && corporaLoaded && repairScope ? (
              <Button size="sm" onClick={() => { if (corpora.length) setCorpusOpen(true); else { setNav("library"); setNewCorpusOpen(true); } }}>
                {corpora.length ? "选择资料库" : "新建资料库"}
              </Button>
            ) : null}
          </div>
        ) : null}
        {editing ? (
          <div className="mb-[8px] flex items-center gap-[8px] rounded-lg border border-[var(--lav-line)] bg-[var(--primary-soft)] px-[10px] py-[7px] text-caption text-[var(--primary-pressed)]">
            <Icon name="edit" size={13} strokeWidth={1.9} />
            <span className="flex-1">
              正在编辑第 {editing.index + 1} 轮的提问 · 确认后将从这条消息重新生成回答
            </span>
            <button
              type="button"
              className="font-app rounded-sm px-[7px] py-[2px] text-caption font-medium hover:bg-[var(--lav-bg)]"
              onClick={() => setEditing(null)}
            >
              取消
            </button>
          </div>
        ) : null}
        {(customTask || missingCustomTask) && !taskReady ? (
          <div role="status" className="mb-[8px] rounded-lg border border-[var(--hairline)] bg-[var(--surface-soft)] px-[10px] py-[7px] text-caption text-[var(--steel)]">
            {taskVersionState === "missing" ? "此旧会话未记录任务版本，已阻止发送。" : taskVersionState === "failed" ? `${taskVersionError} 可从成组状态备份恢复，或新建最新版会话。` : "正在读取此会话固定的任务版本…"}
            {latestVersion ? <div className="mt-[5px] flex flex-wrap items-center gap-[7px]">
              {workspace.taskVersion ? <span>当前 v{workspace.taskVersion} / 最新 v{latestVersion}</span> : <span>最新 v{latestVersion}</span>}
              {workspace.taskVersion ? <Button size="sm" onClick={() => {
                if (window.confirm(`将此会话从任务 v${workspace.taskVersion} 升级到 v${latestVersion}？`)) void upgradeTaskVersion();
              }}>升级到最新版</Button> : null}
              <Button size="sm" onClick={() => void startTask(taskId)}>新建最新版会话</Button>
            </div> : null}
          </div>
        ) : null}

        {emptyScopeCorpus ? (
          <p className="mb-[8px] flex flex-wrap items-center gap-[6px] text-caption text-[var(--warn-fg)]">
            「{emptyScopeCorpus.name}」暂无已入库文档
            <button type="button" className="text-[var(--link)] hover:underline" onClick={() => openCorpus(emptyScopeCorpus.id, "files")}>
              添加文档
            </button>
            <button type="button" className="text-[var(--link)] hover:underline disabled:opacity-50" disabled={ingestBusy} onClick={() => void runCorpusIngest(emptyScopeCorpus.id)}>
              刷新本库
            </button>
          </p>
        ) : null}

        {!editing ? <QuickAsk key={workspace.active} open={quickOpen} onClose={() => setQuickOpen(false)} /> : null}

        {webOpen ? <div className="mb-[8px] rounded-lg border border-[var(--hairline)] bg-[var(--canvas)] p-[10px] text-caption">
          <div className="mb-[7px] flex gap-[5px]">
            <button type="button" onClick={() => setWebMode("url")} className={webMode === "url" ? "font-semibold text-[var(--primary)]" : "text-[var(--stone)]"}>指定网址</button>
            <span>·</span>
            <button type="button" onClick={() => setWebMode("search")} className={webMode === "search" ? "font-semibold text-[var(--primary)]" : "text-[var(--stone)]"}>受控搜索</button>
          </div>
          {webMode === "url" ? <div className="flex gap-[6px]">
            <input aria-label="指定网址" type="url" value={webUrl} onChange={(event) => setWebUrl(event.target.value)} placeholder="https://example.com/article"
              className="min-w-0 flex-1 rounded border border-[var(--hairline)] px-[7px] py-[5px]" />
            <button type="button" disabled={webBusy || !webUrl.trim()} onClick={() => void addWebPreview()} className="rounded bg-[var(--primary)] px-[9px] text-white disabled:opacity-50">预览网页</button>
          </div> : <div className="space-y-[6px]">
            <p className="text-[var(--stone)]">先搜索指定域名，再勾选最多 3 条结果抓取；搜索不会自动进入回答。</p>
            {searchAvailable === false ? <p role="status" className="text-[var(--red)]">网络搜索未配置 FIRECRAWL_API_KEY</p> : null}
            <div className="flex gap-[6px]">
              <input aria-label="搜索问题" value={searchQuery} onChange={(event) => setSearchQuery(event.target.value)} placeholder="要查找的主题" className="min-w-0 flex-1 rounded border px-[7px] py-[5px]" />
              <input aria-label="允许的域名" value={searchDomains} onChange={(event) => setSearchDomains(event.target.value)} placeholder="example.org，最多 3 个" className="min-w-0 flex-1 rounded border px-[7px] py-[5px]" />
            </div>
            <div className="flex items-center gap-[7px]">
              <select aria-label="搜索时间范围" value={searchTime} onChange={(event) => setSearchTime(event.target.value as "any" | "month" | "year")} className="rounded border px-[5px] py-[4px]">
                <option value="any">不限时间</option><option value="month">近一月</option><option value="year">近一年</option>
              </select>
              <span className="text-[var(--stone)]">最多返回 5 条 · 每次最多预览 3 条</span>
              <button type="button" disabled={webBusy || searchAvailable === false || !searchQuery.trim() || !searchDomains.trim()} onClick={() => void runSearch()} className="ml-auto rounded bg-[var(--primary)] px-[9px] py-[4px] text-white disabled:opacity-50">搜索</button>
            </div>
            {searchResult ? <div aria-label="搜索结果" className="space-y-[4px]">
              <p className="text-[var(--stone)]">{searchResult.results.length} 条域内结果 · 有效至 {searchResult.expires_at}</p>
              {searchResult.results.map((item) => <label key={item.result_id} className="flex items-start gap-[6px] rounded border p-[5px]">
                <input type="checkbox" aria-label={`选择 ${item.title}`} checked={searchSelected.includes(item.result_id)} disabled={webBusy || searchPreviewed.includes(item.result_id) || (!searchSelected.includes(item.result_id) && searchSelected.length + searchPreviewed.length >= 3)} onChange={(event) => setSearchSelected((current) => event.target.checked ? [...current, item.result_id] : current.filter((id) => id !== item.result_id))} />
                <span><strong>{item.title}</strong><span className="block break-all text-[var(--stone)]">{item.url}</span>{item.snippet}</span>
              </label>)}
              {searchSelected.length ? <button type="button" disabled={webBusy} onClick={() => void previewSelected()} className="rounded border px-[7px] py-[4px]">预览所选 {searchSelected.length} 条</button> : null}
            </div> : null}
          </div>}
          {webError ? <p role="alert" className="mt-[5px] text-[var(--red)]">{webError}</p> : null}
          {webPreviews.map((item) => <div key={item.preview_id} className="mt-[8px] rounded border border-[var(--hairline)] p-[7px]">
            <p className="font-medium">{item.title} · {item.origin}</p>
            <p className="mt-[2px] max-h-[75px] overflow-auto text-[var(--steel)]">{item.markdown || item.pages.map((page) => page.text).join("\n").slice(0, 700)}</p>
            <p className="mt-[2px] text-[var(--stone)]">预览有效至 {item.expires_at}</p>
            <div className="mt-[5px] flex flex-wrap items-center gap-[6px]">
              <button type="button" disabled={webBusy} onClick={() => void acceptWeb(item.preview_id, "run")} className="rounded border px-[7px] py-[3px]">仅用于本次运行</button>
              {/* Adding to a system library is the administrator's (D-20261027-1). */}
              {role === "admin" ? <>
              <select aria-label="网页目标资料库" value={webTarget} onChange={(event) => setWebTarget(event.target.value)} className="rounded border px-[5px] py-[3px]">
                <option value="">选择目标库</option>{corpora.filter((corpus) => !corpus.missing).map((corpus) => <option key={corpus.id} value={corpus.id}>{corpus.name}</option>)}
              </select>
              <button type="button" disabled={webBusy || !webTarget} onClick={() => void acceptWeb(item.preview_id, "corpus")} className="rounded border px-[7px] py-[3px] disabled:opacity-50">加入所选资料库</button>
              </> : null}
            </div>
          </div>)}
        </div> : null}

        {corpusOpen ? (
          <div ref={corpusRef} role="dialog" aria-label="对话资料库" data-guide="chat-libraries" className="composer-panel library-panel">
            <div className="composer-panel-heading">
              <strong>对话资料库</strong>
              <span className="flex-1" />
              <button type="button" aria-label="关闭资料库选择" onClick={() => setCorpusOpen(false)} className="panel-close"><Icon name="close" size={16} /></button>
            </div>
            <div className="flex items-center gap-[8px] border-b border-[var(--hairline-soft)] px-[16px] py-[10px] text-body text-[var(--steel)]">
              <label className="inline-flex items-center gap-1" title="开启后每次提问按问题内容自动选择最相关的资料库；手动选择资料库会关闭此项">
                <input type="checkbox" checked={autoCorpus} onChange={(e) => setAutoCorpus(e.target.checked)} />按问题自动选择</label>
              <span className="flex-1" />
              <span>{autoCorpus ? "自动选库" : `已选 ${corpusIds.length}/6`}</span>
            </div>
            <CorpusPicker
              corpora={corpora}
              selectedIds={corpusIds}
              disabled={busy}
              onToggle={(id, selected) => setSearchCorpusIds(selected ? [...corpusIds, id] : corpusIds.filter((entry) => entry !== id))}
              onUseOnly={(id) => setSearchCorpusIds([id])}
              onDetails={openCorpus}
            />
            <div className="composer-panel-footer"><button type="button" className="text-[var(--link)]" onClick={() => setNav("library")}>管理资料库 ↗</button><span className="flex-1" /><Button variant="primary" size="sm" onClick={() => setCorpusOpen(false)}>完成</Button></div>
          </div>
        ) : null}

        {modelOpen ? (
          <div className="composer-panel p-[16px]">
            <ModelPanel compact />
            <p className="mt-2 text-caption text-[var(--stone)]">
              这里改的是你自己三类任务的默认搭配，与右上角「模型配置」是同一份设置。
            </p>
          </div>
        ) : null}

        {scopeOpen ? (
          <div ref={scopeRef} className="composer-panel p-[16px]">
            <ScopeSelector
              documents={scopeDocuments}
              selected={options.allowed_doc_ids}
              change={(ids) => setOptions((o) => ({ ...o, allowed_doc_ids: ids }))}
              disabled={busy || !connected || Boolean(scopeDocumentsError)}
            />
            {scopeDocumentsError ? <p role="alert" className="mt-[6px] text-caption text-[var(--red)]">{scopeDocumentsError}</p> : null}
          </div>
        ) : null}

        {activeTask?.kind === "custom" ? (
          <div className="mb-[8px] rounded-lg border border-[var(--hairline)] bg-[var(--surface-soft)] px-[11px] py-[8px] text-caption text-[var(--slate)]">
            <div className="flex flex-wrap items-center gap-[7px]">
              <span>{versionUpdateAvailable ? `当前 v${workspace.taskVersion} / 最新 v${latestVersion}` : `任务 v${workspace.taskVersion ?? activeTask.version}`} · {corpusIds.length} 个资料库 · {options.allowed_doc_ids !== null ? `${scoped} 份指定资料` : "全部资料"} · 网络关闭 · {activeTask.output_hint || "文本回答"}</span>
              {versionUpdateAvailable ? <Button size="sm" onClick={() => {
                if (window.confirm(`将此会话从任务 v${workspace.taskVersion} 升级到 v${latestVersion}？`)) void upgradeTaskVersion();
              }}>升级到最新版</Button> : null}
            </div>
            {Object.entries(activeTask.parameter_defaults ?? {}).length ? <div className="mt-[3px]">文本默认：{Object.entries(activeTask.parameter_defaults ?? {}).map(([key, value]) => `${key}=${value}`).join("；")}</div> : null}
            {taskFields.length ? <div className="mt-[8px] flex flex-wrap gap-[8px]">{taskFields.map((field) => {
              const value = taskParams[field.key] ?? field.default;
              const year = (value ?? {}) as { from?: number; to?: number };
              return <label key={field.key} className="min-w-[130px] text-caption">{field.label}{field.required ? " *" : ""}
                {field.type === "enum" ? <select aria-label={field.label} value={String(value ?? "")}
                  onChange={(event) => setTaskParam(field.key, event.target.value || undefined)}
                  className="mt-[3px] block w-full rounded border border-[var(--hairline)] bg-[var(--canvas)] p-[5px]">
                    <option value="">请选择</option>{field.options?.map((option) => <option key={option} value={option}>{option}</option>)}
                  </select> : field.type === "boolean" ? <select aria-label={field.label} value={value === true ? "true" : value === false ? "false" : ""}
                    onChange={(event) => setTaskParam(field.key, event.target.value ? event.target.value === "true" : undefined)}
                    className="mt-[3px] block w-full rounded border border-[var(--hairline)] bg-[var(--canvas)] p-[5px]">
                    <option value="">请选择</option><option value="true">是</option><option value="false">否</option>
                  </select> : field.type === "year_range" ? <span className="mt-[3px] flex gap-[4px]">
                    <input aria-label={`${field.label}起`} type="number" min={1900} max={2100} value={year.from ?? ""}
                      onChange={(event) => setTaskParam(field.key, { ...year, from: event.target.value ? Number(event.target.value) : undefined })}
                      className="w-[72px] rounded border border-[var(--hairline)] bg-[var(--canvas)] p-[5px]" />
                    <input aria-label={`${field.label}止`} type="number" min={1900} max={2100} value={year.to ?? ""}
                      onChange={(event) => setTaskParam(field.key, { ...year, to: event.target.value ? Number(event.target.value) : undefined })}
                      className="w-[72px] rounded border border-[var(--hairline)] bg-[var(--canvas)] p-[5px]" />
                  </span> : <input aria-label={field.label} type={field.type === "integer" ? "number" : "text"}
                    value={String(value ?? "")} title={field.help}
                    onChange={(event) => setTaskParam(field.key, event.target.value === "" ? undefined : field.type === "integer" ? Number(event.target.value) : event.target.value)}
                    className="mt-[3px] block w-full rounded border border-[var(--hairline)] bg-[var(--canvas)] p-[5px]" />}
                {Object.hasOwn(taskParams, field.key) ? <button type="button" className="text-[var(--link)]" onClick={() => setTaskParam(field.key, undefined)}>使用默认</button> : null}
              </label>;
            })}</div> : null}
            {!taskInputsValid ? <p role="alert" className="mt-[5px] text-[var(--red)]">请填写有效的任务参数后发送。</p> : null}
          </div>
        ) : null}

        {problem ? <p role="status" className="my-2 text-body text-[var(--red)]">{problem}{options.allowed_doc_ids?.length === 0 && <button onClick={() => setOptions(o => ({ ...o, allowed_doc_ids: null }))}>使用所选库全部资料</button>}</p> : null}
        {workspace.saveState !== "saved" ? <p role="status" className="my-2 text-body">{workspace.saveState === "saving" ? "正在保存范围…" : "范围未保存"}{workspace.saveState === "failed" && <button onClick={() => void workspace.retrySave().catch(() => undefined)}>重试保存</button>}</p> : null}
        {uploadOpen ? <div className="my-2 rounded border p-3"><label>保存到：<select aria-label="上传目标资料库" value={uploadTarget} onChange={e => setUploadTarget(e.target.value)}><option value="">请选择目标资料库</option>{corpora.filter(c => !c.missing).map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
          {uploadTarget && !corpusIds.includes(uploadTarget) && <p>此库未用于当前对话</p>}
          <button disabled={!uploadTarget} onClick={() => { openCorpus(uploadTarget, "files"); setUploadOpen(false); }}>前往添加资料</button><button onClick={() => setUploadOpen(false)}>取消</button></div> : null}
        {/* P10b: while a follow-up is pending, the composer says which answer it is about, so the
            question is not mistaken for a fresh one. */}
        {replyTarget ? <div className="mb-[6px] flex items-start gap-[8px] rounded-lg border border-[var(--primary)] bg-[var(--primary-soft)] px-[10px] py-[6px]">
          <div className="min-w-0 flex-1 text-caption text-[var(--text-2)]">
            <p className="font-semibold text-[var(--heading)]">
              追问 · 针对第 {replyTarget.index} 个回答
              <span className="ml-[6px] font-normal text-[var(--text-3)]">
                {replyTarget.question.slice(0, 40)}{replyTarget.question.length > 40 ? "…" : ""}
              </span>
            </p>
            {replyTarget.quote ? <p className="mt-[2px] line-clamp-2 text-[var(--text-3)]"
              title={replyTarget.quote}>引用：{replyTarget.quote}</p> : null}
          </div>
          <button type="button" aria-label="取消追问" onClick={() => setReplyTarget(null)}
            className="shrink-0 rounded-md px-[6px] py-[2px] text-caption text-[var(--text-3)] hover:bg-[var(--canvas)]">×</button>
        </div> : null}
        {/* input */}
        <div className="rounded-xl border border-[var(--hairline-strong)] bg-[var(--canvas)] shadow-[0_1px_2px_rgba(15,15,15,0.04)] transition-[border-color,box-shadow] focus-within:border-[var(--primary)] focus-within:shadow-[0_0_0_3px_var(--primary-soft)]">
          <textarea
            data-guide="chat-input"
            ref={taRef}
            rows={1}
            aria-label={editing ? "编辑历史问题" : "问题"}
            value={editing ? editing.text : input}
            disabled={!connected}
            maxLength={12000}
            onChange={(e) =>
              editing
                ? setEditing((cur) => (cur ? { ...cur, text: e.target.value } : cur))
                : setInput(e.target.value)
            }
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                if (editing) void confirmEdit();
                else if (canSend) void send();
              }
              if (e.key === "Escape" && editing) setEditing(null);
            }}
            placeholder={
              editing
                ? "修改后按 Enter 重新发送…"
                : taskId === "task4"
                  ? "描述报告需求：领域、年份范围、模版（成果/热点/未来/综合）…"
                  : "基于当前资料库提问，或点击 + 选择一项任务…"
            }
            className="font-app max-h-[180px] w-full resize-none border-0 bg-transparent px-[15px] pt-[13px] pb-[4px] text-body leading-[1.6] text-[var(--ink)] outline-none placeholder:text-[var(--stone)] disabled:bg-white"
          />

          <div className="flex flex-wrap items-center gap-[4px] px-[9px] pt-[7px] pb-[9px]">
            <div ref={popRef} className="relative">
              <button
                type="button"
                title="任务 / 附件"
                aria-expanded={popOpen}
                onClick={() => setPopOpen((v) => !v)}
                className="grid size-[30px] place-items-center rounded-md border border-[var(--hairline)] text-[var(--slate)] hover:bg-[var(--surface)]"
              >
                <Icon name="plus" size={16} strokeWidth={1.9} />
              </button>
              {popOpen ? (
                <div className="absolute bottom-[calc(100%+8px)] left-0 z-[60] w-[296px] rounded-xl border border-[var(--hairline)] bg-[var(--canvas)] p-[6px] shadow-[0_16px_48px_-8px_rgba(15,15,15,0.16)]">
                  <div className="px-[9px] pt-[8px] pb-[5px] text-caption font-semibold tracking-[0.6px] text-[var(--stone)] uppercase">
                    任务模版
                  </div>
                  {tasksError ? (
                    <p role="alert" className="px-[9px] py-[6px] text-caption text-[var(--red)]">
                      {tasksError}
                    </p>
                  ) : null}
                  {tasks.length ? (
                    tasks.filter((task) => !task.archived && (task.kind !== "custom" || Boolean(task.version))).map((task) => (
                      <PopItem
                        key={task.id}
                        title={task.name}
                        description={`${task.description} 示例：${task.example ?? task.output_hint ?? ""}`}
                        onClick={() => {
                          setPopOpen(false);
                          void startTask(task.id);
                        }}
                      />
                    ))
                  ) : (
                    <PopItem
                      title="新的问答"
                      description="直接提问，由服务端按固定专业流程作答"
                      icon={<Icon name="chat" size={14} strokeWidth={1.9} />}
                      onClick={() => {
                        setPopOpen(false);
                        void startTask("task1");
                      }}
                    />
                  )}
                  <span className="mx-[2px] my-[5px] block h-px bg-[var(--hairline-soft)]" />
                  {role === "admin" ? <PopItem
                    title="导入文件"
                    description="PDF / Word / Markdown / TXT"
                    icon={<Icon name="upload" size={14} strokeWidth={1.9} />}
                    onClick={() => {
                      setPopOpen(false);
                      setUploadTarget(corpusIds.length === 1 ? corpusIds[0] : ""); setUploadOpen(true);
                    }}
                  /> : null}
                  <PopItem title="指定网址" description={role === "admin" ? "先预览，再选择本次运行或一个资料库" : "先预览，再用于本次运行"} onClick={() => {
                    setPopOpen(false); setWebMode("url"); setWebOpen(true);
                  }} />
                  <PopItem title="受控搜索" description="限定域名与时间，勾选结果后再抓取" onClick={() => {
                    setPopOpen(false); setWebMode("search"); setWebOpen(true);
                  }} />
                </div>
              ) : null}
            </div>

            <button ref={corpusButton} type="button" data-guide="chat-scope" aria-expanded={corpusOpen}
              aria-label={`对话资料库：${libraryNames || "未选择"}`} title={libraryNames || "选择对话资料库"}
              onClick={() => { setCorpusOpen((v) => !v); setPopOpen(false); }}
              className="font-app inline-flex h-[30px] max-w-[260px] items-center gap-[6px] rounded-md px-[9px] text-body text-[var(--slate)] transition-colors hover:bg-[var(--surface)]">
              <Icon name="library" size={15} />
              <span className="truncate">{autoCorpus ? "自动 · " : ""}{corpusIds.length
                ? `${shortName(corpusIds[0])}${corpusIds.length > 1 ? ` 等 ${corpusIds.length} 个` : ""}` : "选择资料库"}</span>
            </button>

            <button
              ref={scopeButton}
              type="button"
              onClick={() => { setScopeOpen((v) => !v); setPopOpen(false); }}
              aria-expanded={scopeOpen}
              className="font-app inline-flex h-[30px] items-center gap-[6px] rounded-md px-[9px] text-body text-[var(--slate)] transition-colors hover:bg-[var(--surface)]"
            >
              <Icon name="list" size={15} />
              资料范围：
              <b className="font-semibold text-[var(--primary)]">{options.allowed_doc_ids !== null ? `${scoped} 份` : "全部"}</b>
            </button>

            {/* 模型就地切换（设计 §7.8）：默认 Qwen3.8 27B 思考开启，点开可换，不用跳出去。
                会话开跑后不换——换了会让同一会话前后两轮的模型不一致，报告页脚也说不清。 */}
            <button
              type="button"
              onClick={() => { setModelOpen((v) => !v); setPopOpen(false); }}
              aria-expanded={modelOpen}
              className="font-app inline-flex h-[30px] items-center gap-[6px] rounded-md px-[9px] text-body text-[var(--slate)] transition-colors hover:bg-[var(--surface)]"
            >
              <Icon name="settings" size={15} />
              模型：
              <b className="font-semibold text-[var(--primary)]">{modelLabel}</b>
            </button>

            {options.web_snapshot_ids?.length ? (
              <span className="inline-flex h-[30px] items-center gap-[4px] rounded-md bg-[var(--tint-sky)] px-[9px] text-caption text-[var(--info-fg)]">
                {options.web_snapshot_ids.length} 个指定网址快照
                <button type="button" aria-label="清除本次网页范围" className="ml-[2px] hover:text-[var(--ink)]"
                  onClick={() => setOptions((current) => ({ ...current, web_snapshot_ids: [] }))}>×</button>
              </span>
            ) : null}

            {!editing ? (
              <button type="button" onClick={() => { setQuickOpen((open) => !open); setPopOpen(false); }}
                aria-expanded={quickOpen} aria-controls="quick-ask-panel"
                className={`font-app inline-flex h-[30px] items-center gap-[5px] rounded-md px-[9px] text-body transition-colors ${quickOpen
                  ? "bg-[var(--primary-soft)] font-medium text-[var(--primary-pressed)]"
                  : "text-[var(--slate)] hover:bg-[var(--surface)]"}`}>
                <Icon name="checklist" size={15} />
                点选提问
              </button>
            ) : null}

            <button type="button" aria-pressed={deepThink}
              onClick={() => setOptions((current) => ({ ...current, thinking: !deepThink }))}
              title={deepThink ? "深度思考：已开启，模型先推理再作答（更慢、更严谨）" : "深度思考：已关闭，直接作答（更快）"}
              className={`font-app inline-flex h-[30px] items-center gap-[5px] rounded-md px-[9px] text-body transition-colors ${deepThink
                ? "bg-[var(--primary-soft)] font-medium text-[var(--primary-pressed)]"
                : "text-[var(--slate)] hover:bg-[var(--surface)]"}`}>
              <Icon name="forecast" size={15} />
              深度思考
              <span aria-hidden="true" className={`size-[6px] rounded-full ${deepThink ? "bg-[var(--primary)]" : "border border-[var(--line-cool-strong)]"}`} />
            </button>

            <span className="flex-1" />

            {/* 2026-11-25: the context block sits between 点选提问 and the task name, as asked —
                the task name is a run setting, this is a run reading, and they belong together. */}
            <ModelStatus usage={latest?.usage} context={latest?.context} />

            <span
              className="font-app hidden h-[30px] items-center gap-[6px] rounded-md px-[9px] text-body text-[var(--stone)] sm:inline-flex"
              aria-label="本次运行配置"
              title={runConfig}
            >
              <Icon name="info" size={14} />
              {tasks.find((t) => t.id === taskId)?.name ?? "任务"}
            </span>

            {busy ? (
              <button
                type="button"
                title="停止"
                aria-label="停止"
                onClick={stop}
                className="grid size-[32px] place-items-center rounded-lg bg-[var(--charcoal)] text-white transition-colors hover:bg-[var(--ink)]"
              >
                <Icon name="close" size={15} strokeWidth={2.2} />
              </button>
            ) : editing ? (
              <button
                type="button"
                title="确认修改并重新询问"
                aria-label="确认修改并重新询问"
                disabled={!editing.text.trim()}
                onClick={() => void confirmEdit()}
                className="grid size-[32px] place-items-center rounded-lg bg-[var(--primary)] text-white transition-colors hover:bg-[var(--primary-pressed)] disabled:bg-[var(--hairline)] disabled:text-[var(--muted)]"
              >
                <Icon name="send" size={15} strokeWidth={2.1} />
              </button>
            ) : (
              <button
                type="button"
                title="发送 (Enter)"
                aria-label="发送 ↑"
                disabled={!canSend}
                onClick={() => void send()}
                className="grid size-[32px] place-items-center rounded-lg bg-[var(--primary)] text-white transition-colors hover:bg-[var(--primary-pressed)] disabled:bg-[var(--hairline)] disabled:text-[var(--muted)]"
              >
                <Icon name="send" size={15} strokeWidth={2.1} />
              </button>
            )}
          </div>
        </div>

        <p className="mt-[6px] min-h-[18px] text-center text-caption text-[var(--stone)]" role="status">
          {status || (empty ? "DoxAgent 会基于当前资料库作答并标注来源；重要结论建议核对原文" : "")}
        </p>
      </div>
    </div>
  );
}
