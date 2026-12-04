import { AnalysisWorkspace } from "./AnalysisWorkspace";
import { droppedFiles } from "../folderUpload";
import { useAuth } from "../auth";
import { useNavigate, useSearchParams } from "react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type MouseEvent } from "react";
import { deleteCorpusFile, fetchCorpusFiles, fetchParseStages, ISSUE_KINDS, renameCorpusFile, reportIssue, searchCorpus, uploadCorpusFile, type CorpusFile, type DocIssue } from "../api";
import type { DocumentInfo } from "../useDocuments";
import { Icon } from "./Icons";
import { fetchLabels, fetchMetas, patchMeta, saveLabel } from "../access";
import { IngestDialog } from "./IngestDialog";
import { SECTION_NAME } from "../accessOrg";
import { useAccessProfile } from "../useAccessProfile";
import { LabelDialog } from "./LabelDialog";
import { RequestAccessDialog } from "./RequestAccessDialog";
import { fundMetaFromPath } from "../fundMeta";
import { projectQuery } from "../projects";
import { loadDocumentMarkdown } from "../documentText";
import { Button, Pill, Segmented } from "./ui";

// P0-4 stage values in a few characters; the tooltip carries the word (A3, 2026-11-04).
const STAGE_SHORT: Record<string, string> = {
  cached: "已缓存", parsed: "已解析", stale: "待更新", failed: "失败", none: "—",
  current: "当前", superseded: "已被替代", missing: "无", invalid: "无效",
};

const STATUS_LABEL: Record<string, string> = {
  new: "待导入",
  indexed: "已入库",
  pending: "待同步",
  error: "解析失败",
  removed: "源文件缺失",
};

/** K7: source-file list / upload / rename / delete for one corpus. */
export function CorpusFiles({
  corpusId,
  onChanged,
  onRetryImport,
  documents = [],
  corpusName = "",
  onPreview,
  connected = true,
}: {
  corpusId: string;
  onChanged: () => void;
  onRetryImport: () => Promise<void>;
  documents?: DocumentInfo[];
  corpusName?: string;
  onPreview?: (document: DocumentInfo) => void;
  connected?: boolean;
}) {
  type UploadState = "waiting" | "uploading" | "indexed" | "parse-error" | "upload-error" | "stopped";
  type UploadItem = { file: File; path: string; state: UploadState; detail?: string };
  const client = useQueryClient();
  // A system library's files are the administrator's to add, rename and delete (D-20261027-1).
  const admin = useAuth().role === "admin";
  const showPath = admin;
  const result = useQuery({ queryKey: ["library", corpusId, "files"],
    queryFn: ({ signal }) => fetchCorpusFiles(corpusId, signal), enabled: connected });
  const listing = result.data;
  const files: CorpusFile[] = listing?.files ?? [];
  // A3: the per-document stage view, read once per library. It is a hint beside the status column:
  // a failed request or a document without a row simply shows nothing, never blocking the list.
  const stagesResult = useQuery({ queryKey: ["library", corpusId, "parse-stages"],
    queryFn: ({ signal }) => fetchParseStages(corpusId, signal), enabled: connected, staleTime: 60000,
    retry: false });
  const stageRows = new Map((stagesResult.data?.rows ?? []).map((row) => [row.rel_path, row]));
  const [notice, setNotice] = useState("");
  const profile = useAccessProfile();
  const [labeling, setLabeling] = useState<{ docId: string; title: string } | null>(null);
  const [requesting, setRequesting] = useState<string[] | null>(null);
  const [pending, setPending] = useState<{ file: File; path: string }[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState<{ rel: string; name: string } | null>(null);
  const [params, setParams] = useSearchParams();
  // P7 (Owner query 2026-1106 1012): an upload leaves a way into 资料入库, where the parse is reviewed.
  const navigate = useNavigate();
  const reviewParse = (rel?: string) => {
    const query = new URLSearchParams({ corpus: corpusId });
    if (rel) query.set("rel", rel);
    void navigate(`/ingest?${query.toString()}`);
  };
  // Status is upkeep: only the administrator filters by it (前端审查 2026-1030).
  const filter = admin ? params.get("status") ?? "all" : "all";
  const search = params.get("q") ?? "";
  function updateFilter(key: string, value: string) {
    setParams((current) => { const next = new URLSearchParams(current);
      if (value && value !== "all") next.set(key, value); else next.delete(key);
      return next;
    }, { replace: key === "q" });
  }
  const [uploads, setUploads] = useState<UploadItem[]>([]);
  const stopAfterCurrent = useRef(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const folderRef = useRef<HTMLInputElement>(null);
  // What is ticked survives a reload in this tab (upgrade plan F2): a page refreshed mid-comparison
  // keeps its materials. Per viewer and per library; the page works the same without storage.
  const pickedKey = "dox-picked:" + corpusId;
  const [selectedIds, setSelectedIds] = useState<string[]>(() => {
    try { const saved = JSON.parse(sessionStorage.getItem(pickedKey) ?? "[]"); return Array.isArray(saved) ? saved.filter((id) => typeof id === "string").slice(0, 20) : []; }
    catch { return []; }
  });
  useEffect(() => {
    try { if (selectedIds.length) sessionStorage.setItem(pickedKey, JSON.stringify(selectedIds)); else sessionStorage.removeItem(pickedKey); }
    catch { /* storage unavailable: the selection simply does not outlive the page */ }
  }, [pickedKey, selectedIds]);
  const [chatBusy, setChatBusy] = useState(false);
  // The workspace opens from a link (?workspace=1), and with &session= on the conversation 会话历史 reopened.
  const [chatOpen, setChatOpen] = useState(() => params.get("workspace") === "1");
  // 报告资料问题（设计 §7.1.2）：记下正在报哪一份、什么类型、说明。
  const [issueFor, setIssueFor] = useState<string | null>(null);
  const [issueKind, setIssueKind] = useState<DocIssue["kind"]>("label");
  const [issueNote, setIssueNote] = useState("");
  const workspaceTask = params.get("task") ?? "";
  // 一个项目只留一份资料（既定设置），列表只按文件呈现；分组由左侧的“时间 / 科室”决定。
  const projectsResult = useQuery({ ...projectQuery(corpusId), enabled: connected });
  const allProjects = projectsResult.data?.projects ?? [];
  // 前端审查 A1/A2: narrow the projects by start year, or to what still needs a look. The funding figures
  // leave out a project for one of three reasons, each its own filter (前端复审 P1-1): no approved amount,
  // an amount in conflict, or no start year.
  const projects = allProjects;
  const pendingDocs = new Set(allProjects.filter((p) => p.identity_status === "pending").flatMap((p) => p.files.map((f) => f.document.doc_id)));
  const [page, setPage] = useState(0);
  const [group, setGroup] = useState<"time" | "section">("time");
  const [yearFilter, setYearFilter] = useState("");
  const [sectionFilter, setSectionFilter] = useState("");
  const [mode, setMode] = useState("name");
  const [bodyQuery, setBodyQuery] = useState("");
  const [hovered, setHovered] = useState<DocumentInfo | null>(null);
  const [dragging, setDragging] = useState(false);
  const selectedDocs = selectedIds.flatMap((id) => documents.filter((d) => d.doc_id === id));
  // 只有可读资料能进 LLM 对话；不可读的选中只用于“批量申请查阅”。
  const chatDocs = selectedDocs.filter((d) => d.readable !== false);
  const lockedIds = new Set(files.filter((f) => f.readable === false && f.doc_id).map((f) => f.doc_id!));
  const lockedSelected = selectedIds.filter((id) => lockedIds.has(id) || documents.find((d) => d.doc_id === id)?.readable === false);
  useEffect(() => {
    const timer = window.setTimeout(() => setBodyQuery(search.trim()), 350);
    return () => window.clearTimeout(timer);
  }, [search]);
  useEffect(() => setPage(0), [search, filter, mode, yearFilter, sectionFilter, group]);
  const matches = useQuery({ queryKey: ["library", corpusId, "search", bodyQuery],
    enabled: mode === "content" && bodyQuery.length >= 2,
    queryFn: ({ signal }) => searchCorpus(corpusId, bodyQuery, signal), staleTime: 30000 });
  const excerpt = useQuery({ queryKey: ["library", corpusId, "excerpt", hovered?.doc_id, hovered?.version],
    enabled: !!hovered,
    queryFn: async ({ signal }) => (await loadDocumentMarkdown(hovered!, corpusId, signal)).text
      .replace(/^---[\s\S]*?\n---\s*/, "").replace(/[#*|]/g, "").trim().slice(0, 260), staleTime: 60000 });
  function select(id: string) {
    if (selectedIds.includes(id)) setSelectedIds((old) => old.filter((item) => item !== id));
    else if (selectedIds.length >= 20) setNotice("一次最多选择 20 份资料，请先移除部分选择。");
    else setSelectedIds((old) => [...old, id]);
  }
  // 整行可点：普通点击=只选它，Ctrl/⌘=加选，Shift=从锚点到这里的整段（按列表从上到下）。
  const anchor = useRef("");
  function pickRow(id: string, event: MouseEvent<HTMLLIElement>) {
    if ((event.target as HTMLElement).closest("button,a,input,label,summary,form")) return;
    if (event.shiftKey && anchor.current) {
      const order = searchedRows.flatMap((row) => (row.file.doc_id ? [row.file.doc_id] : row.document ? [row.document.doc_id] : []));
      const from = order.indexOf(anchor.current), to = order.indexOf(id);
      if (from >= 0 && to >= 0) {
        const [low, high] = from < to ? [from, to] : [to, from];
        setSelectedIds(order.slice(low, high + 1).slice(0, 20));
        return;
      }
    }
    anchor.current = id;
    // Windows 习惯：普通点击=只选它；再点一次已选中的唯一一行=取消选择。
    if (!event.ctrlKey && !event.metaKey) {
      if (selectedIds.length === 1 && selectedIds[0] === id) setSelectedIds([]);
      else setSelectedIds([id]);
      return;
    }
    select(id);
  }
  async function load() {
    await client.invalidateQueries({ queryKey: ["library", corpusId] });
  }
  async function run(action: () => Promise<void>) {
    setBusy(true);
    try {
      await action();
      await load();
      onChanged();
    } catch (e) {
      setNotice((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function uploadFiles(input: { file: File; path: string }[], meta?: { section: string; classified: boolean }) {
    const selected = input.filter((item) => /\.(md|markdown|txt|pdf|docx)$/i.test(item.file.name));
    if (!selected.length) { setNotice("没有可上传的支持格式文件"); return; }
    setBusy(true);
    setNotice("");
    const failures: string[] = [];
    stopAfterCurrent.current = false;
    setUploads(selected.map((item) => ({ ...item, state: "waiting" })));
    try {
      for (const [index, { file, path }] of selected.entries()) {
        if (stopAfterCurrent.current) {
          setUploads((current) => current.map((item, i) => i >= index ? { ...item, state: "stopped" } : item));
          break;
        }
        setUploads((current) => current.map((item, i) => i === index ? { ...item, state: "uploading" } : item));
        try {
          const result = await uploadCorpusFile(corpusId, file, path.includes("/") ? path : undefined);
          if (result.errors.length) {
            const detail = result.errors.map((item) => item.error).join("、");
            failures.push(`${file.name}：已保存，解析失败`);
            setUploads((current) => current.map((item, i) => i === index ? { ...item, state: "parse-error", detail } : item));
          } else {
            setUploads((current) => current.map((item, i) => i === index ? { ...item, state: "indexed" } : item));
            // 入库即录（P2）：同一次请求里把科室、保密与文件名能给出的字段写进系统。
            if (meta && profile?.department_id) {
              try {
                const after = await fetchCorpusFiles(corpusId);
                const docId = after.files.find((entry) => entry.rel_path === path)?.doc_id;
                if (docId) {
                  await saveLabel({ doc_id: docId, department_id: profile.department_id,
                                    section_id: meta.section, classified: meta.classified });
                  const parsed = fundMetaFromPath(path || file.name);
                  if (parsed) await patchMeta(docId, { title: parsed.title, pi: parsed.pi,
                                                       project_no: parsed.projectNo,
                                                       year_from: parsed.yearFrom, year_to: parsed.yearTo });
                }
              } catch (cause) {
                failures.push(`${file.name}：已入库，标记未写入（${(cause as Error).message}）`);
              }
            }
          }
        } catch (e) {
          failures.push(`${file.name}：${(e as Error).message}`);
          setUploads((current) => current.map((item, i) => i === index ? { ...item, state: "upload-error", detail: (e as Error).message } : item));
        }
      }
      await load();
      onChanged();
      if (failures.length) setNotice(`部分文件未能入库，其余文件已继续处理：${failures.join("；")}`);
      else if (stopAfterCurrent.current) setNotice("已停止后续未上传文件；当前文件处理结果已如实保存。");
    } finally {
      setBusy(false);
    }
  }
  const docsById = new Map(documents.map((document) => [document.doc_id, document]));
  const represented = new Set<string>();
  const rows = files.map((file) => {
    const document = (file.doc_id ? docsById.get(file.doc_id) : undefined) ?? documents.find((item) =>
      item.rel_path === `${corpusName}/source/${file.rel_path}` || item.rel_path?.endsWith(`/${corpusName}/source/${file.rel_path}`));
    if (document) represented.add(document.doc_id);
    return { key: "file:" + file.rel_path, file, document, status: file.status };
  });
  for (const document of documents) {
    if (!represented.has(document.doc_id)) {
      // Keyed by document: a report's Markdown and PDF versions share a title (query 2026-1015 1553).
      rows.push({ key: "doc:" + document.doc_id, file: { rel_path: document.title, size: 0, status: "indexed", doc_id: document.doc_id }, document, status: "indexed" });
    }
  }
  const counts = {
    all: rows.length,
    pending: rows.filter((row) => row.status === "new" || row.status === "removed").length,
    indexed: rows.filter((row) => row.status === "indexed").length,
    failed: rows.filter((row) => row.status === "error").length,
  };
  // 科室归属由 doc_labels 提供；整库一次取回，用于分组与「按科室」筛选。
  const rowDocIds = rows.flatMap((row) => (row.file.doc_id ? [row.file.doc_id] : row.document ? [row.document.doc_id] : []));
  const labelsResult = useQuery({ queryKey: ["access-labels", corpusId, "all", rowDocIds.length],
    enabled: rowDocIds.length > 0, queryFn: () => fetchLabels(rowDocIds), staleTime: 60000 });
  const metasResult = useQuery({ queryKey: ["doc-metas", corpusId, rowDocIds.length],
    enabled: rowDocIds.length > 0, queryFn: () => fetchMetas(rowDocIds), staleTime: 60000 });
  const metaOf = (row: (typeof rows)[number]) => {
    const id = row.file.doc_id ?? row.document?.doc_id ?? "";
    return metasResult.data?.[id] ?? null;
  };
  const yearOf = (row: (typeof rows)[number]) => fundMetaFromPath(row.file.rel_path)?.yearFrom ?? metaOf(row)?.year_from ?? null;
  const sectionOf = (row: (typeof rows)[number]) => {
    // 文档列表已经带科室（2026-12-03）；标签接口还没回来时也能分组。
    const own = row.document?.section_id;
    if (own) return SECTION_NAME[own] ?? own;
    const id = row.file.doc_id ?? row.document?.doc_id ?? "";
    const label = labelsResult.data?.[id];
    return label ? (SECTION_NAME[label.section_id] ?? label.section_id) : "未标注科室";
  };
  const years = [...new Set(rows.flatMap((row) => { const year = yearOf(row); return year ? [year] : []; }))].sort((a, b) => b - a);
  const sections = [...new Set(rows.map(sectionOf))].sort((a, b) => a.localeCompare(b, "zh"));
  const visibleRows = rows.filter((row) => filter === "all" ||
    (filter === "pending" && (row.status === "new" || row.status === "removed")) ||
    (filter === "indexed" && row.status === "indexed") || (filter === "failed" && row.status === "error"));
  const needle = search.trim().toLowerCase();
  const namedRows = needle
    ? visibleRows.filter((row) => `${row.file.rel_path} ${row.document?.title ?? ""}`.toLowerCase().includes(needle))
    : visibleRows;
  // 「按时间 / 按科室」既是分组，也是筛选：点某一年或某一科室就只看它。
  const scopedRows = namedRows.filter((row) =>
    (!yearFilter || String(yearOf(row) ?? "") === yearFilter) && (!sectionFilter || sectionOf(row) === sectionFilter));
  const matchIds = new Set(matches.data?.hits.map((hit) => hit.doc_id) ?? []);
  const searchedRows = mode === "content" && needle
    ? scopedRows.filter((row) => row.document && matchIds.has(row.document.doc_id)) : scopedRows;
  const currentPage = Math.min(page, Math.max(0, Math.ceil(searchedRows.length / 40) - 1));
  const pageRows = searchedRows.slice(currentPage * 40, (currentPage + 1) * 40);
  const groupOf = (row: (typeof rows)[number]) => group === "time"
    ? `${yearOf(row) ?? "未知"} 年` : sectionOf(row);
  const grouped = new Map<string, typeof pageRows>();
  for (const row of pageRows) {
    const header = groupOf(row);
    grouped.set(header, [...(grouped.get(header) ?? []), row]);
  }
  // 分组标题要报这一组在**整个筛选结果**里的份数，不是当前页切到的那几份。
  // 同时带上可读情况：红 => 这一组整体需要申请，绿 => 可以直接读。
  const isLocked = (row: (typeof rows)[number]) => row.document?.readable === false || row.file.readable === false;
  const groupTotal = new Map<string, { count: number; locked: number }>();
  for (const row of searchedRows) {
    const header = groupOf(row);
    const seen = groupTotal.get(header) ?? { count: 0, locked: 0 };
    groupTotal.set(header, { count: seen.count + 1, locked: seen.locked + (isLocked(row) ? 1 : 0) });
  }
  const displayRows: Array<{ header: string; count: number; locked: number } | (typeof pageRows)[number]> =
    [...grouped].flatMap(([header, rows]) => [{ header, ...(groupTotal.get(header) ?? { count: rows.length, locked: 0 }) }, ...rows]);

  // 前端审查 2026-1030 (版本 B): filters with their counts in a left column, reading on the right; the
  // library's upkeep (status, upload) is the administrator's and sits at the column's foot.
  const facet = (active: boolean) => `flex w-full items-center justify-between gap-2 rounded-md px-2 py-1 text-left text-body transition-colors duration-[var(--dur-quick)] ${active
    ? "bg-[var(--primary-soft)] font-semibold text-[var(--primary-pressed)]" : "text-[var(--text-2)] hover:bg-[var(--surface)]"}`;
  const railHead = "mb-1.5 px-2 text-caption font-semibold text-[var(--text-3)]";
  return (
    <div className={`relative mt-[14px] grid gap-5 lg:grid-cols-[232px_minmax(0,1fr)] lg:items-start ${dragging ? "rounded-xl outline-2 outline-dashed outline-[var(--primary)]" : ""}`}
      onDragOver={(e) => { if (busy || !connected || !admin) return; e.preventDefault(); setDragging(true); }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragging(false); }}
      onDrop={(e) => { e.preventDefault(); setDragging(false);
        if (!busy && connected && admin) void droppedFiles(e.dataTransfer.items, e.dataTransfer.files).then(setPending).catch((error) => setNotice(error.message));
      }}>
      {dragging ? <div aria-hidden="true" className="pointer-events-none absolute inset-0 z-20 grid place-items-center rounded-xl bg-[var(--primary-soft)]/90 text-body font-medium text-[var(--primary-pressed)]">松开即上传到本资料库</div> : null}
      <aside aria-label="筛选资料" className="flex flex-col gap-5 lg:sticky lg:top-4">
        {/* 资料入库只属于“科室成员-资料管理”（设计 §2）：系统资料库的写入不再向所有人开放，
            个人资料库的上传与“从资料库加入”在个人资料库页完成。 */}
        {profile?.post === "handler" ? <section aria-label="资料入库" className="rounded-xl border border-[var(--hairline)] bg-[var(--surface-soft)] p-3">
          <h3 className="mb-1 text-body font-semibold text-[var(--ink)]">资料入库</h3>
          <p className="mb-2 text-caption text-[var(--text-3)]">上传到本资料库；入库后自动带部门、科室与本账户水印。</p>
          <div className="grid grid-cols-2 gap-2">
            <Button variant="primary" icon="upload" className="justify-center" disabled={busy || !connected} onClick={() => inputRef.current?.click()}>上传文件</Button>
            <Button variant="outline" className="justify-center" disabled={busy || !connected} onClick={() => folderRef.current?.click()}>上传文件夹</Button>
          </div>
          <button type="button" onClick={() => reviewParse()}
            className="mt-2 w-full text-left text-caption text-[var(--link)] hover:underline"
            title="打开资料入库工作台，逐页核对刚上传资料的解析结果">审核解析结果 →</button>
          <input ref={folderRef} type="file" aria-label="上传文件夹" multiple {...{ webkitdirectory: "" }} className="sr-only"
            onChange={(e) => { const files = Array.from(e.target.files ?? []); e.target.value = "";
              setPending(files.map((file) => ({ file, path: file.webkitRelativePath || file.name }))); }} />
          <input ref={inputRef} type="file" aria-label="上传源文件" multiple accept=".md,.markdown,.txt,.pdf,.docx" disabled={busy || !connected} className="sr-only"
            onChange={(e) => {
              const selected = Array.from(e.target.files ?? []);
              e.target.value = "";
              if (selected.length) setPending(selected.map((file) => ({ file, path: file.name })));
            }} />
          <p className="mt-2 px-1 text-caption text-[var(--text-3)]" title="支持 md / markdown / txt / pdf / docx 多选；每个文件独立上传并增量导入，失败项不会阻断后续文件。">也可把文件或文件夹拖到列表上</p>
          {showPath && listing?.source_dir ? <details className="mt-1 break-all px-1 text-caption text-[var(--text-3)]"><summary className="cursor-pointer">本地资料目录</summary><p>
            <code>{listing.source_dir}</code>
            <button type="button" className="ml-[7px] text-[var(--link)] hover:underline" onClick={() => void navigator.clipboard?.writeText(listing.source_dir)}>复制路径</button>
          </p></details> : null}
        </section> : null}
        <div role="group" aria-label="分组方式">
          <h3 className={railHead}>分组</h3>
          <button type="button" aria-pressed={group === "time"} className={facet(group === "time")} onClick={() => { setGroup("time"); setSectionFilter(""); }}>按时间</button>
          <button type="button" aria-pressed={group === "section"} className={facet(group === "section")} onClick={() => { setGroup("section"); setYearFilter(""); }}>按科室</button>
          {group === "time" ? <>
            <button type="button" aria-pressed={!yearFilter} className={facet(!yearFilter)} onClick={() => setYearFilter("")}>全部<span className="tabular-nums text-[var(--text-3)]">{rows.length}</span></button>
            {years.map((year) => <button key={year} type="button" aria-pressed={yearFilter === String(year)} className={facet(yearFilter === String(year))}
              onClick={() => setYearFilter(yearFilter === String(year) ? "" : String(year))}>
              {year} 年<span className="tabular-nums text-[var(--text-3)]">{rows.filter((row) => yearOf(row) === year).length}</span></button>)}
          </> : <>
            <button type="button" aria-pressed={!sectionFilter} className={facet(!sectionFilter)} onClick={() => setSectionFilter("")}>全部<span className="tabular-nums text-[var(--text-3)]">{rows.length}</span></button>
            {sections.map((name) => <button key={name} type="button" aria-pressed={sectionFilter === name} className={facet(sectionFilter === name)}
              onClick={() => setSectionFilter(sectionFilter === name ? "" : name)}>
              {name}<span className="tabular-nums text-[var(--text-3)]">{rows.filter((row) => sectionOf(row) === name).length}</span></button>)}
          </>}
        </div>
        {admin ? <div className="border-t border-[var(--hairline)] pt-4">
          <h3 className={railHead}>入库状态</h3>
          <div role="group" aria-label="筛选文档状态" className="flex flex-wrap gap-1 px-1">
            {(["all", "pending", "indexed", "failed"] as const).map((key) => <button key={key} type="button" aria-pressed={filter === key} onClick={() => updateFilter("status", key)}
              className={`rounded-full px-[9px] py-[3px] text-caption ${filter === key ? "bg-[var(--primary-soft)] text-[var(--primary-pressed)]" : "text-[var(--text-2)] hover:bg-[var(--surface)]"}`}>
              {{ all: "全部", pending: "待处理", indexed: "已入库", failed: "失败" }[key]} <span className={key === "failed" && counts.failed ? "text-[var(--danger-fg)]" : "text-[var(--text-3)]"}>{counts[key]}</span>
            </button>)}
          </div>
        </div> : null}
      </aside>
      <div className="min-w-0 space-y-[10px] text-body">
        {listing?.misplaced_files.length ? <p role="status" className="rounded-lg bg-[var(--warn-bg)] px-[10px] py-[8px] text-caption text-[var(--warn-fg)]">
          在资料库根目录发现未放入资料目录的文件：{listing.misplaced_files.join("、")}。请移入 source/ 目录后刷新；系统不会自动移动文件。
        </p> : null}
        {busy ? <button type="button" className="text-caption text-[var(--red)] hover:underline" onClick={() => { stopAfterCurrent.current = true; }}>停止后续未上传文件</button> : null}
        {uploads.length ? <ul aria-label="本次添加进度" className="space-y-[3px] rounded-lg bg-[var(--surface-soft)] p-[8px] text-caption">
          {uploads.map((item) => <li key={item.path} className="flex gap-[8px]">
            <span className="min-w-0 flex-1 truncate" title={item.file.name}>{item.file.name}</span>
            <span className="shrink-0 text-[var(--stone)]">{{ waiting: "等待", uploading: "上传并处理", indexed: "已入库", "parse-error": "已保存，解析失败", "upload-error": "上传失败", stopped: "已停止，未上传" }[item.state]}</span>
            {item.detail ? <span className="max-w-[180px] truncate text-[var(--red)]" title={item.detail}>{item.detail}</span> : null}
            {item.state === "indexed" || item.state === "parse-error" ? <button type="button"
              className="shrink-0 text-[var(--link)] hover:underline"
              title={`在资料入库中核对 ${item.path} 的解析结果`}
              onClick={() => reviewParse(item.path)}>审核解析结果 →</button> : null}
          </li>)}
        </ul> : null}
        <div className="flex flex-wrap items-center gap-2">
          <label className="flex min-w-[240px] flex-1 items-center gap-[6px] rounded-lg border border-[var(--hairline-strong)] bg-[var(--canvas)] py-[3px] pr-[3px] pl-[10px] text-[var(--stone)] focus-within:border-[var(--primary)]">
            <Icon name="search" size={12} />
            <input
              aria-label="搜索资料"
              value={search}
              onChange={(event) => updateFilter("q", event.target.value)}
              placeholder={mode === "content" ? "输入正文主题（至少两个字）" : "搜索项目名、批准号、负责人或文件名"}
              className="font-app min-w-0 flex-1 border-0 bg-transparent py-[3px] text-body text-[var(--ink)] outline-none placeholder:text-[var(--stone)]"
            />
            <Segmented label="搜索方式" value={mode} onChange={setMode} options={[["name", "名称"], ["content", "正文"]]} />
          </label>
        </div>
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <span role="status" className="text-caption text-[var(--text-3)]">
            <b className="mr-1 text-emphasis font-semibold text-[var(--ink)]">{searchedRows.length}</b>份资料
            {mode === "content" ? "（正文检索最多返回 100 份相关资料）" : ""}</span>
          {needle && searchedRows.some((row) => row.document && row.status === "indexed") ? <button type="button" className="text-caption text-[var(--link)]"
            onClick={() => setSelectedIds([...new Set([...selectedIds, ...searchedRows.flatMap((row) => row.document && row.status === "indexed" && row.document.readable !== false ? [row.document.doc_id] : [])])].slice(0, 20))}>
            勾选搜索结果（最多 20 份）</button> : null}
          {matches.isFetching && mode === "content" ? <span role="status" className="text-caption">正在检索正文…</span> : null}
          {mode === "content" && matches.error ? <span role="alert" className="text-caption text-[var(--red)]">{matches.error.message}</span> : null}
        </div>
        <>
        <ul aria-label="资料列表" className="space-y-1 rounded-xl border border-[var(--hairline)] p-1">
          {displayRows.map((entry) => {
            if ("header" in entry) return <li key={"h:" + entry.header}
              className="flex flex-wrap items-baseline gap-2 px-2 pt-2 pb-1 text-caption font-semibold text-[var(--text-3)]">
              {entry.header}<span className="font-normal tabular-nums">{entry.count}</span>
              {entry.locked === 0
                ? <span className="rounded-sm bg-[var(--ok-bg)] px-1.5 font-normal text-[var(--ok-fg)]">全部可读</span>
                : entry.locked === entry.count
                  ? <span className="rounded-sm bg-[var(--danger-bg)] px-1.5 font-normal text-[var(--danger-fg)]">需申请查阅</span>
                  : <span className="rounded-sm bg-[var(--warn-bg)] px-1.5 font-normal text-[var(--warn-fg)]">可读 {entry.count - entry.locked} / {entry.count}</span>}
            </li>;
            const { key, file, document, status } = entry;
            // 可读性以文件行为准：文档列表可能被分页/缓存挡住，文件清单始终完整。
            const locked = document?.readable === false || file.readable === false;
            const sectionId = file.doc_id ?? document?.doc_id ?? "";
            const label = labelsResult.data?.[sectionId];
            const section = label ? (SECTION_NAME[label.section_id] ?? label.section_id) : "未标注科室";
            return (
            <li key={key} onClick={(event) => { const id = file.doc_id ?? document?.doc_id; if (id) pickRow(id, event); }}
              onMouseDown={(event) => { if (event.shiftKey) event.preventDefault(); }}
              onMouseEnter={() => setHovered(document ?? null)} onMouseLeave={() => setHovered(null)}
              className={`group relative flex min-h-[58px] cursor-pointer flex-wrap items-center gap-3 rounded-lg border border-l-4 px-3 py-2 text-caption transition-[background-color,border-color] duration-150 ${locked
                ? "border-[var(--danger-line)] border-l-[var(--danger-fg)] bg-[var(--danger-bg)]/40"
                : document && selectedIds.includes(document.doc_id)
                  ? "border-[var(--primary)] border-l-[var(--primary)] bg-[var(--primary-soft)]"
                  : "border-transparent border-l-[var(--ok-line)] hover:border-[var(--hairline)] hover:bg-[var(--surface)]"}`}>
              <input type="checkbox" aria-label={`选择 ${file.rel_path}`}
                disabled={!document || status !== "indexed"}
                title={locked ? "无查阅权限：可选中后批量申请" : undefined}
                className={locked ? "accent-[var(--danger-fg)]" : "accent-[var(--green)]"}
                checked={!!document && selectedIds.includes(document.doc_id)} onChange={() => document && select(document.doc_id)} />
              {hovered?.doc_id === document?.doc_id && document ? <div role="tooltip" className="pointer-events-none absolute left-9 right-4 top-full z-10 hidden rounded-lg border bg-[var(--canvas)] p-3 leading-6 shadow-lg group-hover:block">
                <b>原文摘录</b><p>{excerpt.data || excerpt.error?.message || "正在读取…"}</p></div> : null}
              {editing?.rel === file.rel_path ? (
                <form
                  className="flex min-w-0 flex-1 gap-[6px]"
                  onSubmit={(e) => {
                    e.preventDefault();
                    void run(async () => {
                      await renameCorpusFile(corpusId, file.rel_path, editing.name.trim());
                      setEditing(null);
                    });
                  }}
                >
                  <input
                    autoFocus
                    aria-label="文件名"
                    className="font-app min-w-0 flex-1 rounded-md border border-[var(--hairline-strong)] bg-[var(--canvas)] px-[8px] py-[5px] text-caption outline-none focus:border-[var(--primary)]"
                    value={editing.name}
                    onChange={(e) => setEditing({ ...editing, name: e.target.value })}
                  />
                  <Button type="submit" size="sm">保存</Button>
                  <button type="button" className="px-[4px]" onClick={() => setEditing(null)}>
                    取消
                  </button>
                </form>
              ) : (
                <>
                  {/* A row reads like a track: the project title first, its years, number and lead below. */}
                  {(() => {
                    const meta = fundMetaFromPath(file.rel_path);
                    const folder = file.rel_path.includes("/") ? file.rel_path.split("/").slice(0, -1).join("/") : "";
                    return <span className="min-w-0 flex-1" title={file.rel_path}>
                      <span className="block truncate text-body font-medium text-[var(--ink)]">{meta?.title || file.rel_path.split("/").at(-1)}</span>
                      <span className="block truncate text-caption text-[var(--stone)]">
                        {meta ? `${meta.yearFrom}–${meta.yearTo} · ${meta.projectNo} · ${meta.pi}` : file.rel_path.split(".").at(-1)?.toUpperCase()}
                        {section !== "未标注科室" ? ` · ${section}` : ""}
                        {folder ? ` · ${folder}` : ""}</span>
                    </span>;
                  })()}
                  <span className="shrink-0 text-[var(--stone)]">
                    {status === "error" ? "已保存，未入库 · 解析失败" : STATUS_LABEL[status] ?? status}
                  </span>
                  {/* The one state a person reads (2026-11-09): 处理中 / 待核对 / 已入库 / 失败.
                      The per-stage badges stay as the administrator's diagnostic detail. */}
                  {(() => {
                    const stages = stageRows.get(file.rel_path);
                    if (!stages?.lifecycle) return null;
                    const tone = stages.lifecycle === "已入库" ? "mint" : stages.lifecycle === "待核对" ? "yellow"
                      : stages.lifecycle === "失败" ? "rose" : "gray";
                    return <span className="shrink-0" title={(stages.lifecycle_reasons ?? []).join("；")}>
                      <Pill tone={tone}>{stages.lifecycle}</Pill></span>;
                  })()}
                  {/* 解析 / 检索 / 提取: three independent stages, so one merged word cannot hide a
                      parse that failed while its published text is still searchable. */}
                  {admin ? (() => {
                    const stages = stageRows.get(file.rel_path);
                    return stages ? <span className="flex shrink-0 gap-1 text-caption">
                      {([["解析", stages.parse, stages.parse_reason], ["检索", stages.search, ""],
                        ["提取", stages.extract, ""]] as const).map(([label, value, reason]) =>
                        <span key={label} className="rounded bg-[var(--line-cool-soft)] px-1.5 py-0.5 text-[var(--stone)]"
                          title={`${label}：${value}${reason ? "（" + reason + "）" : ""}`}>
                          {label} {STAGE_SHORT[value] ?? value}</span>)}
                    </span> : null;
                  })() : null}
                  {file.reason ? <span className="max-w-[220px] truncate text-[var(--red)]" title={file.reason}>{file.reason}</span> : null}
                  {file.duplicate_of ? <span className="shrink-0 rounded bg-[var(--danger-bg)] px-1.5 py-0.5 text-caption text-[var(--danger-fg)]" title={file.duplicate_of}>与 {file.duplicate_of.split("/").at(-1)} 内容相同</span> : null}
                  {document && pendingDocs.has(document.doc_id) ? <span className="shrink-0 rounded bg-[var(--warn-bg)] px-1.5 py-0.5 text-caption text-[var(--warn-fg)]">项目待核对</span> : null}
                  {locked && (file.doc_id || document) ? <>
                    <Pill tone="gray">无查阅权限</Pill>
                    <button type="button" className="shrink-0 text-[var(--link)] hover:underline"
                      onClick={() => setRequesting([(file.doc_id ?? document!.doc_id)!])}>
                      申请查阅
                    </button>
                  </> : null}
                  {status === "indexed" && document && document.readable !== false && onPreview ? <button type="button" className="shrink-0 text-[var(--link)] hover:underline" onClick={() => onPreview(document)}>预览</button> : null}
                  {/* 报告资料问题（设计 §7.1.2）：成员发现标注错、解析错、内容不对时的入口。 */}
                  {document ? <button type="button" className="shrink-0 text-[var(--stone)] hover:text-[var(--link)] hover:underline"
                    title="标注错了 / 解析错了 / 内容不对——报给本科室的资料管理成员"
                    onClick={() => { setIssueFor(document.doc_id); setIssueKind("label"); setIssueNote(""); }}>报告问题</button> : null}
                  {profile?.post === "handler" && document && !locked ? <button type="button" className="shrink-0 text-[var(--link)] hover:underline"
                    onClick={() => setLabeling({ docId: document.doc_id, title: (file.rel_path || document.title).split("/").at(-1) || document.title })}>标注</button> : null}
                  {!locked && (status === "indexed" || status === "error")
                    ? <button type="button" className="shrink-0 text-[var(--link)] hover:underline"
                      onClick={() => reviewParse(file.rel_path)} title={`在资料入库中核对 ${file.rel_path} 的解析结果`}>审核解析</button>
                    : null}
                  {status === "error" && admin ? (
                    <Button size="sm" disabled={busy || !connected} onClick={() => void run(onRetryImport)}>重试本库待处理项</Button>
                  ) : null}
                  {admin ? <>
                  <button
                    type="button"
                    aria-label={`重命名 ${file.rel_path}`}
                    disabled={busy || chatBusy}
                    className="grid size-[22px] shrink-0 place-items-center rounded-sm text-[var(--steel)] hover:bg-[var(--surface)]"
                    onClick={() => setEditing({ rel: file.rel_path, name: file.rel_path.split("/").at(-1) ?? file.rel_path })}
                  >
                    <Icon name="edit" size={12} />
                  </button>
                  <button
                    type="button"
                    aria-label={`删除 ${file.rel_path}`}
                    disabled={busy || chatBusy}
                    className="grid size-[22px] shrink-0 place-items-center rounded-sm text-[var(--red)] hover:bg-[var(--surface)]"
                    onClick={() => {
                      if (window.confirm(`删除源文件「${file.rel_path}」并从索引移除？`)) {
                        void run(async () => {
                          await deleteCorpusFile(corpusId, file.rel_path);
                        });
                      }
                    }}
                  >
                    <Icon name="trash" size={12} />
                  </button>
                  </> : null}
                </>
              )}
            </li>
            );
          })}
          {!searchedRows.length ? <li className="text-caption text-[var(--stone)]">{needle ? "没有匹配的资料。" : "此筛选下没有文档。"}</li> : null}
        </ul>
        <div className="flex items-center justify-between text-caption">
          <button disabled={currentPage === 0} onClick={() => setPage(currentPage - 1)} className="rounded border px-3 py-2 disabled:opacity-40">上一页</button>
          <span>第 {currentPage + 1} / {Math.max(1, Math.ceil(searchedRows.length / 40))} 页 · 每页 40 份</span>
          <button disabled={(currentPage + 1) * 40 >= searchedRows.length} onClick={() => setPage(currentPage + 1)} className="rounded border px-3 py-2 disabled:opacity-40">下一页</button>
        </div>
        </>
        {issueFor ? <div role="dialog" aria-label="报告资料问题" className="fixed inset-0 z-[80] grid place-items-center bg-black/25 p-4">
          <form className="w-full max-w-[420px] rounded-xl border border-[var(--hairline)] bg-[var(--canvas)] p-4 shadow-xl"
            onSubmit={(e) => { e.preventDefault();
              void reportIssue(issueFor, issueKind, issueNote).then(() => { setIssueFor(null); setNotice("已报给资料管理成员"); },
                (err: Error) => setNotice(err.message)); }}>
            <h2 className="text-body font-semibold">报告资料问题</h2>
            <p className="mt-1 text-caption text-[var(--stone)]">报给本科室的资料管理成员，他们处理后这条就消失。</p>
            <fieldset className="mt-3 flex flex-wrap gap-2">
              {(Object.keys(ISSUE_KINDS) as DocIssue["kind"][]).map((kind) =>
                <label key={kind} className="flex items-center gap-1 text-caption">
                  <input type="radio" name="issue-kind" className="accent-[var(--primary)]"
                    checked={issueKind === kind} onChange={() => setIssueKind(kind)} />{ISSUE_KINDS[kind]}
                </label>)}
            </fieldset>
            <textarea aria-label="问题说明" rows={3} value={issueNote} onChange={(e) => setIssueNote(e.target.value)}
              placeholder="哪一处不对？例如「负责人写成了另一个人」「摘要和原文对不上」"
              className="mt-2 w-full rounded-md border border-[var(--hairline)] px-2 py-1 text-caption" />
            <div className="mt-3 flex justify-end gap-2">
              <Button type="button" size="sm" variant="quiet" onClick={() => setIssueFor(null)}>取消</Button>
              <Button type="submit" size="sm" variant="primary">提交</Button>
            </div>
          </form>
        </div> : null}
        {chatOpen ? <AnalysisWorkspace corpusId={corpusId} corpusName={corpusName} documents={chatDocs}
          scopeReadable={documents.filter((doc) => doc.readable !== false).length}
          scopeTotal={documents.length} onBusy={setChatBusy} projects={projects} task={workspaceTask}
          sessionId={params.get("session") ?? undefined} onRestore={(ids) => setSelectedIds(ids.slice(0, 20))}
          onRemove={(ids) => setSelectedIds((old) => old.filter((item) => !ids.includes(item)))} onClear={() => setSelectedIds([])} onClose={() => setChatOpen(false)} />
          // What to do with ticked files is said in one place: this bar.
          : selectedDocs.length ? <div role="region" aria-label="已选资料"
            className="fixed bottom-6 left-1/2 z-[55] flex -translate-x-1/2 items-center gap-1 rounded-full border border-[var(--hairline)] bg-[var(--canvas)] py-1.5 pr-1.5 pl-2 text-body shadow-[0_16px_40px_-16px_rgba(15,23,42,0.45)]">
            {/* 不可读的资料只用于批量申请；对话只吃可读资料。 */}
            {lockedSelected.length ? <button type="button" onClick={() => setRequesting(lockedSelected)}
              className="whitespace-nowrap rounded-full px-3 py-1 text-body font-medium text-[var(--danger-fg)] hover:bg-[var(--danger-bg)]">
              申请查阅 {lockedSelected.length} 份
            </button> : null}
            <button type="button" disabled={!chatDocs.length} onClick={() => setChatOpen(true)}
              title={chatDocs.length ? "用已勾选的可读资料提问" : "所选资料都不可读，请先申请查阅"}
              className="flex items-center gap-2 rounded-full py-1 pr-3 pl-3 text-body hover:bg-[var(--primary-soft)] disabled:cursor-not-allowed disabled:opacity-50">
              <span className="whitespace-nowrap text-[var(--slate)]">已选 <b className="text-[var(--ink)]">{selectedDocs.length}</b> 份</span>
              <span className="whitespace-nowrap font-medium text-[var(--primary)]">与所选对话 ›</span>
            </button>
            <button type="button" aria-label="清空已选资料" title="清空"
              onClick={() => setSelectedIds([])}
              className="grid size-7 place-items-center rounded-full text-[var(--stone)] hover:bg-[var(--surface)] hover:text-[var(--ink)]">✕</button>
          </div> : null}
        {notice || result.error ? (
          <p role="alert" className="text-caption text-[var(--red)]">
            {notice || result.error?.message}
          </p>
        ) : null}
        {labeling ? <LabelDialog docId={labeling.docId} title={labeling.title}
          onClose={() => setLabeling(null)} onSaved={() => { setNotice("已更新资料标签"); void client.invalidateQueries({ queryKey: ["library", corpusId] }); }} /> : null}
        {pending ? <IngestDialog files={pending} onClose={() => setPending(null)}
          onConfirm={(meta) => { const files = pending; setPending(null); if (files) void uploadFiles(files, meta); }} /> : null}
        {requesting ? <RequestAccessDialog docIds={requesting}
          onClose={() => setRequesting(null)}
          onDone={(days) => setNotice(`已提交 ${requesting.length} 份资料的查阅申请（${days} 天），等待授权管理员审批`)} /> : null}
      </div>
    </div>
  );
}
