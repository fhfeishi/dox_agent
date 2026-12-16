import { useState } from "react";
import { useParams, useSearchParams } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { useAuth } from "../auth";
import { buildBoard, buildMatrix, libraryInsights, tierOf } from "../briefing";
import { hierarchyQuery, lineageQuery, projectQuery } from "../projects";
import { useApp } from "../store";
import { FocusRadars } from "./Charts";
import { LeaderConstruction } from "./LeaderConstruction";
import { LineageRoadmap } from "./LineageRoadmap";
import { LineageTree } from "./LineageTree";
import { ProjectGraph } from "./ProjectGraph";
import { YearDistribution } from "./YearDistribution";
import { useLayout } from "../layout";
import { DomainAtlas } from "./atlas/DomainAtlas";
import { SectionMaturity } from "./SectionMaturity";
import type { LineageSection } from "../projects";
import { CORPORA_COPY } from "../copy";
import { Button } from "./ui";

const short = (name: string) => name.replace(/^自然科学基金-/, "");

export type OverviewArea = "build" | "domains";
export const OVERVIEW_AREAS: { key: OverviewArea; label: string }[] = [
  { key: "build", label: "资料库建设" }, { key: "domains", label: "领域分析" }];
type View = "panorama" | "overview" | "lineage" | "roadmap" | "relations" | "years" | "tech";
const VIEWS: { key: View; label: string; admin?: boolean }[] = [{ key: "panorama", label: "全景" },
  { key: "overview", label: "领域总览" }, { key: "lineage", label: "技术谱系" },
  { key: "roadmap", label: "路网形式" }, { key: "relations", label: "项目关系" }, { key: "years", label: "年度分布" },
  { key: "tech", label: "关键技术", admin: true }];

export function Overview() {
  const { area: requestedArea = "build" } = useParams();
  const { can } = useAuth();
  const { corpora, corporaLoaded, corporaError, refreshCorpora } = useApp();
  const { showInspector } = useLayout();
  const [search, setSearch] = useSearchParams();
  const admin = can("manage_system");
  const area = requestedArea === "domains" ? "domains" : "build";
  const domains = corpora.filter((c) => !c.missing && (c.indexed_count ?? 0) > 0)
    .sort((a, b) => (b.indexed_count ?? 0) - (a.indexed_count ?? 0));
  const current = domains.find((c) => c.id === search.get("domain")) ?? domains[0];
  const views = VIEWS.filter((v) => !v.admin || admin);
  const view = views.find((v) => v.key === search.get("view"))?.key ?? "panorama";
  const set = (next: Record<string, string>) => setSearch((old) => {
    const value = new URLSearchParams(old);
    for (const [key, v] of Object.entries(next)) { if (v) value.set(key, v); else value.delete(key); }
    return value;
  }, { replace: true });
  if (area === "domains" && (corporaError || !corporaLoaded)) return <main className="min-h-0 flex-1 overflow-y-auto p-8">
    {corporaError ? <div role="alert" className="flex items-center gap-3 text-body text-[var(--red)]">
      <span>{CORPORA_COPY.error}：{corporaError}</span><Button size="sm" variant="ghost" onClick={refreshCorpora}>{CORPORA_COPY.retry}</Button>
    </div> : <p role="status" className="text-body text-[var(--steel)]">{CORPORA_COPY.loading}</p>}
  </main>;
  return <main className="min-h-0 flex-1 overflow-y-auto">

    {area === "domains" && view !== "panorama" ? <div className="sticky top-0 z-10 border-b border-[var(--hairline)] bg-[var(--canvas)]/95 backdrop-blur">

      <div className="mx-auto flex w-full max-w-[var(--page-max)] flex-wrap items-center gap-4 px-5 py-2.5 sm:px-8">
      <button type="button" onClick={() => setSearch({}, { replace: false })}
        className="rounded-lg px-2 py-1.5 text-body text-[var(--link)] hover:bg-[var(--surface)]">← 返回全景</button>
      <label className="flex items-center gap-2 text-body text-[var(--steel)]">领域
        <select aria-label="选择领域" value={current?.id ?? ""} onChange={(e) => set({ domain: e.target.value })}
          className="rounded-lg border border-[var(--hairline-strong)] bg-[var(--canvas)] px-2 py-1.5 text-body font-semibold text-[var(--ink)]">
          {domains.map((c) => <option key={c.id} value={c.id}>{short(c.name)}</option>)}
        </select></label>
      <label className="flex items-center gap-2 text-body text-[var(--steel)]">分析视角
        <select aria-label="分析视角" value={view} onChange={(e) => set({ view: e.target.value === "panorama" ? "" : e.target.value })}
          className="max-w-full rounded-lg border border-[var(--hairline-strong)] bg-[var(--canvas)] px-3 py-1.5 text-body text-[var(--ink)]">
          {views.map((v) => <option key={v.key} value={v.key}>{v.label}</option>)}
        </select>
      </label>
      </div>
    </div> : null}
    {area === "build" ? <>

      <LeaderConstruction onOpen={(id) => showInspector({ kind: "corpus", corpusId: id })} />
    </>
      : !current ? <p className="p-8 text-body text-[var(--steel)]">{CORPORA_COPY.emptyDomains}</p>
      : view === "panorama" ? <><div className="px-5 pt-5 sm:px-8"><SectionMaturity compact /></div><DomainAtlas /></>
      : view === "overview" ? <Domain key={current.id} corpusId={current.id} name={short(current.name)} />
      : view === "tech" ? <KeyTechnology key={current.id} corpusId={current.id} name={short(current.name)} />
      : <div className={view === "lineage" ? "px-5 py-4" : "mx-auto max-w-[var(--page-max)] px-5 py-7 sm:px-8"}><DomainView key={current.id + view} corpusId={current.id} name={short(current.name)} view={view} /></div>}
  </main>;
}

function DomainView({ corpusId, name, view }: { corpusId: string; name: string; view: Exclude<View, "overview" | "tech"> }) {
  const { showInspector } = useLayout();
  const [node, setNode] = useState("");
  const [section, setSection] = useState("");
  const { data: lineage } = useQuery({ ...lineageQuery(corpusId, section || undefined),
    enabled: view === "roadmap" || view === "lineage" });
  const { data: library } = useQuery({ ...projectQuery(corpusId), enabled: view === "relations" });
  const sections = lineage?.sections ?? [];
  if (view === "lineage") return <div className="px-5 pt-3 sm:px-8">
    <SectionPicker sections={sections} value={section} onChange={(id) => { setSection(id); setNode(""); }} />
    <LineageTree corpusId={corpusId} section={section || undefined} focus={node} onFocus={setNode} onIssue={() => undefined} />
  </div>;
  if (view === "years") return <YearDistribution corpusId={corpusId} />;
  if (view === "roadmap") return <div>
    <div className="px-5 pt-3 sm:px-8"><SectionPicker sections={sections} value={section} onChange={(id) => { setSection(id); setNode(""); }} /></div>
    {lineage?.categories.length ? <LineageRoadmap lineage={lineage} title={name} selected={node} onSelect={setNode} />
      : <p role="status" className="p-8 text-body text-[var(--steel)]">{lineage ? "该领域尚未生成技术谱系。" : "正在读取…"}</p>}
  </div>;
  return library ? <ProjectGraph corpusId={corpusId} projects={library.projects.filter((p) => p.identity_status === "identified")} title={name}
    onOpen={(id) => showInspector({ kind: "project", corpusId, projectId: id, facet: "成果" })} />
    : <p role="status" className="text-body text-[var(--steel)]">正在读取…</p>;
}

function SectionPicker({ sections, value, onChange }: { sections: LineageSection[]; value: string; onChange: (id: string) => void }) {
  if (sections.length < 2) return null;
  return <label className="mb-2 flex items-center gap-2 text-body text-[var(--steel)]">科室
    <select aria-label="选择科室" value={value} onChange={(e) => onChange(e.target.value)}
      className="rounded-lg border border-[var(--hairline-strong)] bg-[var(--canvas)] px-2 py-1 text-body text-[var(--ink)]">
      <option value="">全部科室（汇总）</option>
      {sections.map((section) => <option key={section.section_id} value={section.section_id}>{section.name} · {section.items} 条</option>)}
    </select>
  </label>;
}

function Domain({ corpusId, name }: { corpusId: string; name: string }) {
  const { data: hierarchy, error } = useQuery(hierarchyQuery(corpusId));
  const { data: lineage } = useQuery(lineageQuery(corpusId));
  const { data: library } = useQuery(projectQuery(corpusId));
  const [open, setOpen] = useState<string>("");
  const toggle = (key: string) => setOpen(open === key ? "" : key);
  if (error) return <p role="alert" className="p-8 text-body text-[var(--red)]">{(error as Error).message}</p>;
  if (!hierarchy || !lineage) return <p role="status" className="p-8 text-body text-[var(--steel)]">正在读取…</p>;
  if (!hierarchy.scenes.length || !lineage.categories.length) return <p className="p-8 text-body text-[var(--steel)]">该领域尚未完成场景与技术谱系归纳。</p>;
  const board = buildBoard(hierarchy, lineage);
  const insights = libraryInsights(board, buildMatrix(lineage), lineage, (library?.projects ?? []).map((p) => ({ start: p.start_year, end: p.end_year })));
  const projectsOf = (ids: string[]) => new Set(ids.map((id) => lineage.items[id]?.project_id).filter(Boolean)).size;
  const systems = lineage.categories.filter((c) => !c.unplaced).map((c) => ({ ...c,
    projects: projectsOf(c.children.flatMap((d) => d.themes.flatMap((t) => t.items))) })).sort((a, b) => b.projects - a.projects);
  const card = (on: boolean) => `w-full rounded-xl border text-left ${on ? "border-[var(--primary)] bg-[var(--primary-soft)]" : "border-[var(--hairline)] bg-[var(--surface)] hover:border-[var(--primary)]"}`;

  return <div className="mx-auto max-w-[var(--page-max)] space-y-7 px-5 py-7 sm:px-8">
    <div>
      <h1 className="text-page font-semibold">{name}</h1>
      <p className="mt-1 text-body text-[var(--steel)]">{board.projects} 个项目 · {hierarchy.scenes.length} 个应用场景 · {systems.length} 个技术体系</p>
    </div>

    <FocusRadars fields={lineage.fields ?? []} items={lineage.items} stages={lineage.stages ?? []} />

    <section aria-label="要点结论">
      <h2 className="mb-2 text-body font-semibold text-[var(--steel)]">要点结论</h2>
      <div className="grid gap-2 sm:grid-cols-[repeat(auto-fit,minmax(200px,1fr))]">{insights.map((i) => {
        const key = "i:" + i.title;
        return <button key={i.title} type="button" aria-expanded={open === key} onClick={() => toggle(key)} className={`${card(open === key)} p-3`}>
          <span className="block text-caption text-[var(--stone)]">{i.title}</span>
          <span className="mt-1 block text-body font-semibold leading-6">{i.headline}</span>
          {open === key ? <span className="mt-1.5 block space-y-0.5 text-caption leading-5 text-[var(--steel)]">{i.points.map((p) => <span key={p} className="block">{p}</span>)}</span> : null}
        </button>;
      })}</div>
    </section>

    <section aria-label="场景与问题">
      <h2 className="mb-2 text-body font-semibold text-[var(--steel)]">场景与核心问题</h2>
      <div className="grid gap-2 md:grid-cols-2">{hierarchy.scenes.map((scene) => {
        const key = "s:" + scene.name;
        return <div key={scene.name} className={card(open === key)}>
          <button type="button" aria-expanded={open === key} onClick={() => toggle(key)} className="flex w-full items-center gap-3 p-3 text-left">
            <b className="min-w-0 flex-1 text-body">{scene.name}</b>
            <span className="text-caption text-[var(--stone)]">{scene.project_ids.length} 个项目 · 问题 {scene.issues.length} 个</span>
          </button>
          {open === key ? <ul className="space-y-2 border-t border-[var(--hairline)] px-3 py-3">{scene.issues.map((issue) =>
            <li key={issue.name} className="text-body">
              <span className="flex gap-1.5"><span className={issue.state === "已解决" ? "text-[var(--ok-fg)]" : "text-[var(--steel)]"}>{issue.state === "已解决" ? "✔" : "➜"}</span><b className="font-medium">{issue.name}</b></span>
              {issue.routes.length ? <span className="mt-1 flex flex-wrap gap-1 pl-5">{issue.routes.map((r) =>
                <span key={r.title} className="rounded-md bg-[var(--canvas)] px-2 py-0.5 text-caption text-[var(--slate)]">{r.title}</span>)}</span>
                : <span className="block pl-5 text-caption text-[var(--stone)]">本库暂无对应技术路线</span>}
            </li>)}</ul> : null}
        </div>;
      })}</div>
    </section>

    <section aria-label="技术路线">
      <div className="mb-2 flex items-center gap-3">
        <h2 className="text-body font-semibold text-[var(--steel)]">技术体系与路线</h2>
      </div>
      <div className="grid gap-2 md:grid-cols-2">{systems.map((system) => {
        const key = "t:" + system.name;
        return <div key={system.name} className={card(open === key)}>
          <button type="button" aria-expanded={open === key} onClick={() => toggle(key)} className="flex w-full items-center gap-3 p-3 text-left">
            <span className="min-w-0 flex-1"><b className="block text-body">{system.name}</b>
              {system.plain ? <span className="block truncate text-caption text-[var(--steel)]">{system.plain}</span> : null}</span>
            <span className="text-caption text-[var(--stone)]">{system.projects} 个项目</span>
          </button>
          {open === key ? <div className="flex flex-wrap gap-1.5 border-t border-[var(--hairline)] px-3 py-3">{system.children.map((d) =>
            <span key={d.name} className="rounded-md bg-[var(--canvas)] px-2 py-0.5 text-caption" title={d.plain}>{d.name}
              <span className="ml-1 text-[var(--stone)]">{projectsOf(d.themes.flatMap((t) => t.items))}</span></span>)}</div> : null}
        </div>;
      })}</div>
    </section>
    <p className="text-caption text-[var(--stone)]">结论由本库项目报告归纳计算；阶段为报告所述，不是正式技术成熟度评定。</p>
  </div>;
}
function KeyTechnology({ corpusId, name }: { corpusId: string; name: string }) {
  const [, setSearch] = useSearchParams();
  const { data: lineage } = useQuery(lineageQuery(corpusId));
  const { data: hierarchy } = useQuery(hierarchyQuery(corpusId));
  if (!lineage || !hierarchy) return <p role="status" className="p-8 text-body text-[var(--steel)]">正在读取…</p>;
  if (!lineage.categories.length) return <p className="p-8 text-body text-[var(--steel)]">该领域尚未生成技术谱系。</p>;
  const projectsOf = (ids: string[]) => new Set(ids.map((id) => lineage.items[id]?.project_id).filter(Boolean)).size;
  const directions = lineage.categories.filter((c) => !c.unplaced).flatMap((c) => c.children.map((d) => {
    const ids = d.themes.flatMap((t) => t.items);
    const shaped = ids.filter((id) => (lineage.items[id]?.maturity ?? 0) >= 4);
    return { system: c.name, name: d.name, plain: d.plain ?? "", foundation: Boolean(d.foundation), projects: projectsOf(ids), shaped: projectsOf(shaped),
      themes: [...d.themes].sort((a, b) => b.items.length - a.items.length).slice(0, 3).map((t) => t.name) };
  })).sort((a, b) => b.projects - a.projects);
  const board = hierarchy.scenes.length ? buildBoard(hierarchy, lineage) : null;
  const issues = hierarchy.scenes.flatMap((s) => s.issues.map((i) => ({ scene: s.name, ...i })));
  const noRoute = issues.filter((i) => !i.routes.length);
  return <div className="mx-auto max-w-[var(--page-max)] space-y-6 px-5 py-7 sm:px-8">
    <div className="flex flex-wrap items-baseline gap-3"><h1 className="text-group font-semibold">{name} · 关键技术</h1>
      <button type="button" className="text-body text-[var(--link)]" onClick={() => setSearch({ domain: corpusId, view: "lineage" }, { replace: true })}>查看技术谱系 →</button></div>
    <section aria-label="关键技术方向" className="overflow-x-auto rounded-xl border border-[var(--hairline)]">
      <table className="w-full min-w-[720px] text-left text-body">
        <thead className="bg-[var(--surface)] text-body text-[var(--steel)]"><tr>
          {["技术方向", "所属体系", "项目", `${tierOf(4).label}及以上`, "主要主题"].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h}</th>)}</tr></thead>
        <tbody>{directions.slice(0, 12).map((d) => <tr key={d.system + d.name} className="border-t border-[var(--hairline)]">
          <td className="px-4 py-2.5"><b className="font-medium">{d.name}</b>{d.foundation ? <span className="ml-2 rounded bg-[var(--lav-tint)] px-1.5 text-caption text-[var(--lav-fg)]">共性</span> : null}
            {d.plain ? <span className="block text-caption text-[var(--steel)]">{d.plain}</span> : null}</td>
          <td className="px-4 py-2.5">{d.system}</td><td className="px-4 py-2.5">{d.projects}</td>
          <td className="px-4 py-2.5">{d.shaped} 个项目</td><td className="px-4 py-2.5 text-[var(--steel)]">{d.themes.join("、")}</td>
        </tr>)}</tbody>
      </table>
    </section>
    {board?.foundations.length ? <section aria-label="共性与配套技术">
      <h2 className="mb-2 text-emphasis font-semibold">共性与配套技术</h2>
      <div className="grid gap-2 sm:grid-cols-2">{board.foundations.map((f) => <div key={f.key} className="rounded-xl border border-[var(--hairline)] bg-[var(--surface)] p-3 text-body">
        <b>{f.name}</b><span className="ml-2 text-caption text-[var(--steel)]">{f.projects} 个项目 · 覆盖 {f.scenes.length}/{board.scenes.length} 个场景</span>
        {f.plain ? <p className="mt-1 text-caption text-[var(--steel)]">{f.plain}</p> : null}</div>)}</div>
    </section> : null}
    <section aria-label="问题与技术路线">
      <h2 className="mb-2 text-emphasis font-semibold">问题与技术路线 · {issues.length} 个问题{noRoute.length ? `，${noRoute.length} 个缺少对应技术路线` : ""}</h2>
      <div className="space-y-1.5">{issues.map((i) => <div key={i.scene + i.name} className="flex flex-wrap items-center gap-2 rounded-xl border border-[var(--hairline)] bg-[var(--surface)] px-4 py-2 text-body">
        <span className={i.state === "已解决" ? "text-[var(--ok-fg)]" : "text-[var(--steel)]"}>{i.state === "已解决" ? "✔ 报告所述已解决" : "➜ 待研究"}</span>
        <b className="font-medium">{i.name}</b><span className="text-caption text-[var(--stone)]">{i.scene}</span>
        <span className="flex-1" />
        {i.routes.length ? <span className="text-caption text-[var(--steel)]">{i.routes.map((r) => r.title).slice(0, 3).join("、")}{i.routes.length > 3 ? ` 等 ${i.routes.length} 条` : ""}</span>
          : <span className="text-caption text-[var(--warn-fg)]">本库暂无对应技术路线</span>}
      </div>)}</div>
    </section>
    <p className="text-caption leading-5 text-[var(--stone)]">方向按项目数排序；“{tierOf(4).label}及以上”为至少有一条技术报告达到该阶段的项目数；技术方向与问题由模型归纳，需人工核对。</p>
  </div>;
}
