import { GenerationProgress } from "./GenerationProgress";
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import Markdown from "react-markdown";
import { useApp } from "../store";
import { analyzeIntelligence, copyTemplate, fetchIntelligenceInput, fetchIntelligencePurposes, fetchTemplate, fetchTemplates, publishTemplate, saveTemplateDraft, templateArea, uploadIntelligenceInput, type IntelligenceInput } from "../api";
import { Button } from "./ui";
import { TemplateLibrary } from "./TemplateLibrary";
import { useLayout } from "../layout";
import { useDocuments } from "../useDocuments";
import { SECTION_NAME } from "../accessOrg";

export function IntelligenceView({ mode = "intelligence" }: { mode?: "intelligence" | "proposal" } = {}) {
  const isProposal = mode === "proposal";
  const { corpora, corpusIds, workspace } = useApp();
  const { showInspector } = useLayout();
  const [inputs, setInputs] = useState<IntelligenceInput[]>([]);
  const [purpose, setPurpose] = useState("comprehensive");
  const [corpus, setCorpus] = useState("");
  const [template, setTemplate] = useState("");
  const [templateId, setTemplateId] = useState("");
  const [templateVersion, setTemplateVersion] = useState<number | undefined>(0);
  const templates = useQuery({ queryKey: ["templates", "published"], queryFn: () => fetchTemplates() });
  const chosenCorpus = corpus || corpusIds[0] || [...corpora].filter((c) => !c.missing).sort((a, b) => (b.docs_count ?? 0) - (a.docs_count ?? 0))[0]?.id || "";
  const libraryDocs = useDocuments(Boolean(chosenCorpus), chosenCorpus);
  const [sectionIds, setSectionIds] = useState<string[] | null>(null);
  const sectionRows = (() => {
    const map = new Map<string, { name: string; readable: number; total: number }>();
    for (const doc of libraryDocs.documents) {
      const id = doc.section_id;
      if (!id) continue;
      const row = map.get(id) ?? { name: SECTION_NAME[id] ?? id, readable: 0, total: 0 };
      row.total += 1;
      if (doc.readable !== false) row.readable += 1;
      map.set(id, row);
    }
    return [...map.entries()].sort((a, b) => b[1].readable - a[1].readable || b[1].total - a[1].total);
  })();
  const inScopeDocs = sectionIds === null
    ? libraryDocs.documents
    : libraryDocs.documents.filter((doc) => doc.section_id && sectionIds.includes(doc.section_id));
  const readableDocs = inScopeDocs.filter((doc) => doc.readable !== false).length;
  const allDocs = inScopeDocs.length;
  const purposes = useQuery({ queryKey: ["intelligence", "purposes"], queryFn: ({ signal }) => fetchIntelligencePurposes(signal) });
  async function choosePurpose(key: string) {
    const chosen = purposes.data?.find((item) => item.key === key);
    setPurpose(key);
    if (!chosen) return;
    try {
      const value = await fetchTemplate(chosen.template_id);
      setTemplateId(value.id); setTemplateVersion(value.version); setTemplate(value.content); setTemplateInput(null);
    } catch (cause) { setError((cause as Error).message); }
  }
  useEffect(() => { if (purposes.data && !templateId && !template) void choosePurpose(purpose); }, [purposes.data]);
  const templateName = (templates.data ?? []).find((item) => item.id === templateId)?.name;
  const [templateInput, setTemplateInput] = useState<IntelligenceInput | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [resultId, setResultId] = useState("");
  async function upload(files: FileList | null, isTemplate = false) {
    if (!files) return;
    if (!isTemplate && inputs.length + files.length > 6) { setError("一次最多选择 6 份外部材料"); return; }
    setBusy("保存并读取材料"); setError("");
    try {
      for (const file of Array.from(files)) {
        const saved = await uploadIntelligenceInput(file, isTemplate);
        if (isTemplate) { setTemplate(saved.text); setTemplateInput(saved); setTemplateId(""); setTemplateVersion(undefined); }
        else setInputs((old) => [...old, saved]);
      }
    } catch (error) { setError((error as Error).message); }
    finally { setBusy(""); }
  }
  async function analyze() {
    setBusy("正在核对外部材料与资料库，完成后自动保存报告"); setError("");
    try {
      const result = await analyzeIntelligence({ input_ids: inputs.map((item) => item.input_id), corpus_id: chosenCorpus,
        purpose, template, template_id: templateId || null, template_version: templateVersion ?? null, input_template_id: templateInput?.input_id ?? null, session_key: workspace.active || "",
        section_ids: sectionIds });
      setResultId(result.artifact_id);
      window.dispatchEvent(new Event("dox-artifacts-changed"));
      showInspector({ kind: "artifact", artifactId: result.artifact_id });
    } catch (error) { setError((error as Error).message); }
    finally { setBusy(""); }
  }
  async function saveTemplate() {
    setBusy("保存我的报告模版"); setError("");
    try {
      const copied = await copyTemplate("intelligence");
      const draft = await saveTemplateDraft(copied.id, copied.revision, { name: "我的情报报告模版", content: template, variables: [] });
      const published = await publishTemplate(draft.id, draft.revision);
      setTemplateId(published.id); setTemplateVersion(published.version);
      await templates.refetch();
    } catch (error) { setError((error as Error).message); }
    finally { setBusy(""); }
  }
  return <section className="min-h-0 flex-1 overflow-y-auto bg-[var(--canvas)]">
    <div className="mx-auto max-w-5xl space-y-6 px-8 py-8">
      <header><p className="text-caption font-semibold tracking-widest text-[var(--primary)]">{isProposal ? "立项依据 × 已有项目" : "外部信息 × 已有项目"}</p><h1 className="mt-2 text-stat font-semibold">{isProposal ? "立项报告" : "情报分析"}</h1><p className="mt-3 text-body leading-6 text-[var(--steel)]">{isProposal ? "上传立项材料，对照资料库，按立项报告模版生成论证。材料不会自动进入资料库。" : "上传技术说明或方案，选择一个分析目的，得到有依据的整理报告。外部材料不会自动进入资料库。"}</p></header>
      <div className="grid gap-5 lg:grid-cols-2">
        <section className="rounded-2xl border border-[var(--hairline)] bg-[var(--surface)] p-6">
          <h2 className="font-semibold">{isProposal ? "1 · 选择立项材料" : "1 · 选择外部材料"}</h2><p className="my-3 text-caption leading-6 text-[var(--steel)]">支持多份 PDF、Word、Markdown 或文本；替换文件保留旧报告引用的版本。未被报告引用的暂存材料保留 7 天。</p>
          <label className="block cursor-pointer rounded-xl border border-dashed border-[var(--primary)] bg-[var(--primary-soft)] p-6 text-center text-body font-medium text-[var(--primary)]">点击选择文件<input aria-label="上传外部材料" className="sr-only" type="file" multiple accept=".pdf,.doc,.docx,.md,.txt" disabled={Boolean(busy)} onChange={(e) => { void upload(e.target.files); e.target.value = ""; }} /></label>
          <div className="mt-4 space-y-2">{inputs.map((input) => <div key={input.input_id} className="rounded-lg border p-3"><div className="flex items-center justify-between gap-3"><button className="text-left text-body text-[var(--primary)]" onClick={() => showInspector({ kind: "input", inputId: input.input_id })}>{input.filename}</button><button className="text-caption text-[var(--steel)]" disabled={Boolean(busy)} onClick={() => setInputs((old) => old.filter((item) => item.input_id !== input.input_id))}>移出本次选择</button></div><p className="mt-1 text-caption text-[var(--steel)]">{input.text.length.toLocaleString()} 字符 · 点击核对正文</p></div>)}</div>
        </section>
        <section className="rounded-2xl border border-[var(--hairline)] bg-[var(--surface)] p-6">
          <h2 className="font-semibold">{isProposal ? "2 · 选择对照资料库" : "2 · 选择分析目的"}</h2>
          {isProposal ? null : <p className="mt-1 text-caption text-[var(--steel)]">每个目的有自己的报告模版：展开的尺度、维度与方向不同。</p>}
          <div className={isProposal ? "hidden" : "my-4 grid grid-cols-1 gap-2 sm:grid-cols-2"}>{(purposes.data ?? []).map((item) => <button key={item.key} aria-pressed={purpose === item.key} disabled={Boolean(busy)} onClick={() => void choosePurpose(item.key)}
            className="rounded-xl border p-3 text-left" style={{ borderColor: purpose === item.key ? "var(--primary)" : "var(--hairline)", background: purpose === item.key ? "var(--primary-soft)" : "transparent" }}>
            <span className="block text-body font-medium">{item.label}</span>
            <span className="mt-0.5 block text-caption leading-5 text-[var(--steel)]">{item.focus}</span>
          </button>)}</div>
          <label className="block text-body">对照资料库<select aria-label="情报分析资料库" className="mt-2 w-full rounded-lg border border-[var(--hairline)] bg-[var(--canvas)] p-3" value={chosenCorpus} disabled={Boolean(busy)} onChange={(e) => { setCorpus(e.target.value); setSectionIds(null); }}>{corpora.filter((item) => !item.missing).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
          {sectionRows.length ? <fieldset className="mt-3 rounded-lg border border-[var(--hairline)] bg-[var(--canvas)] p-3">
            <legend className="px-1 text-caption text-[var(--steel)]">对照范围</legend>
            <label className="flex items-center gap-2 py-1 text-body">
              <input type="radio" name="intel-scope" className="accent-[var(--primary)]"
                aria-label="对照完整资料库" checked={sectionIds === null} disabled={Boolean(busy)}
                onChange={() => setSectionIds(null)} />
              <span className="flex-1">完整资料库</span>
              <span className="text-caption text-[var(--steel)]">可读 {libraryDocs.documents.filter((doc) => doc.readable !== false).length} 份</span>
            </label>
            {sectionRows.map(([id, row]) => <label key={id} className="flex items-center gap-2 py-1 text-body">
              <input type="radio" name="intel-scope" className="accent-[var(--primary)]"
                aria-label={`对照科室资料 ${row.name}`}
                disabled={Boolean(busy) || !row.readable}
                checked={sectionIds?.length === 1 && sectionIds[0] === id}
                onChange={() => setSectionIds([id])} />
              <span className={`flex-1 ${row.readable ? "" : "text-[var(--stone)]"}`}>科室资料 {row.name}</span>
              <span className={`text-caption ${row.readable ? "text-[var(--steel)]" : "text-[var(--danger-fg)]"}`}>
                {row.readable} / {row.total}{row.readable ? "" : " 不可读"}
              </span>
            </label>)}
          </fieldset> : null}

          {allDocs ? <p className={`mt-2 rounded-lg border px-3 py-2 text-caption leading-6 ${readableDocs < allDocs ? "border-[var(--warn-line)] bg-[var(--warn-bg)] text-[var(--warn-fg)]" : "border-[var(--ok-line)] bg-[var(--ok-bg)] text-[var(--ok-fg)]"}`}>
            {readableDocs < allDocs
              ? <>本次只对照你<b>可读</b>的 {readableDocs} 份；另外 {allDocs - readableDocs} 份属于其他科室，检索不到。需要时先在资料库申请查阅。</>
              : <>将对照本库全部 {allDocs} 份资料。</>}
          </p> : null}
          <p className="mt-3 text-caption leading-6 text-[var(--steel)]">本次材料自述与库内证据分别呈现。没有国外资料或相近项目时会明确提示，不据此判断原创或领先。</p>
        </section>
      </div>
      <section className="rounded-2xl border border-[var(--hairline)] bg-[var(--surface)] p-6"><div className="flex flex-wrap justify-between gap-3"><h2 className="font-semibold">{isProposal ? "3 · 确认立项报告模版" : "3 · 确认报告模版"}</h2><label className="cursor-pointer text-body text-[var(--primary)]">上传自己的模版<input aria-label="上传情报报告模版" className="sr-only" type="file" accept=".docx,.doc,.pdf,.md,.txt" disabled={Boolean(busy)} onChange={(e) => { void upload(e.target.files, true); e.target.value = ""; }} /></label></div>
        <div className="my-4 flex flex-wrap gap-3">
          <select aria-label="选择报告模版" className="rounded border p-2 text-body" value={templateId} disabled={Boolean(busy)} onChange={(e) => {
            const ident = e.target.value; if (!ident) return; setBusy("读取报告模版");
            void fetchTemplate(ident).then((value) => { setTemplateId(value.id); setTemplateVersion(value.version); setTemplate(value.content); setTemplateInput(null); })
              .catch((error) => setError(error.message)).finally(() => setBusy(""));
          }}><option value="">本次临时章节</option>{(templates.data ?? []).filter((item) => item.status === "published" && templateArea(item) === "intelligence").map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select>
          <Button size="sm" variant="ghost" disabled={Boolean(busy) || !template.trim()} onClick={() => void saveTemplate()}>保存为我的模版</Button>
        </div>
        <p className="my-3 text-caption text-[var(--steel)]">{templateInput ? templateInput.filename : templateName ?? (templateId ? templateId : "本次临时章节")} · {template.split("\n").filter((line) => line.startsWith("## ")).length} 节 · 正文与模版版本随本次结果保存。</p>
        <details><summary className="cursor-pointer text-body text-[var(--primary)]">预览和调整报告章节</summary><textarea aria-label="情报报告模版" disabled={Boolean(busy)} value={template} onChange={(e) => { setTemplate(e.target.value); setTemplateId(""); setTemplateVersion(undefined); }} className="mt-3 min-h-52 w-full rounded-lg border border-[var(--hairline)] bg-[var(--canvas)] p-3 text-body" /></details>

        <details className="mt-3" onToggle={() => void templates.refetch()}><summary className="cursor-pointer text-body text-[var(--primary)]">{isProposal ? "管理立项报告模版（新建、上传提取、修改、删除）" : "管理情报分析模版（新建、上传提取、修改、删除）"}</summary>
          <div className="mt-3"><TemplateLibrary area="intelligence" /></div></details>
      </section>
      {error ? <p role="alert" className="rounded-lg bg-red-50 p-4 text-body text-red-800">{error}</p> : null}
      {busy ? <GenerationProgress status="generating" stage_label={busy} /> : null}
      <div className="flex flex-wrap items-center gap-4"><Button disabled={Boolean(busy) || !inputs.length || !chosenCorpus || !template.trim()} onClick={() => void analyze()}>{isProposal ? "生成立项报告" : "生成分析报告"}</Button><p role="status" className="text-body text-[var(--steel)]">{busy || (!inputs.length
        ? isProposal ? "先选择立项材料，再生成报告。" : "先选择外部材料，再生成报告。" : !template.trim() ? "请先确认报告模版。" : "完成后自动保存到报告中心")}</p>{resultId ? <Button variant="ghost" onClick={() => showInspector({ kind: "artifact", artifactId: resultId })}>查看本次报告</Button> : null}</div>
    </div>
  </section>;
}

export function ExternalInputView({ inputId }: { inputId: string }) {
  const result = useQuery({ queryKey: ["external-input", inputId], queryFn: ({ signal }) => fetchIntelligenceInput(inputId, signal) });
  return <div className="p-4">{result.error ? <p role="alert">{result.error.message}</p> : result.data ? <>
    <h3 className="font-semibold">{result.data.filename}</h3><p className="my-2 text-caption text-[var(--steel)]">外部材料自述 · 原输入版本保留</p>
    <div className="markdown"><Markdown>{result.data.text}</Markdown></div></> : <p>正在读取原输入…</p>}</div>;
}

export function ProposalView() {
  return <IntelligenceView mode="proposal" />;
}
