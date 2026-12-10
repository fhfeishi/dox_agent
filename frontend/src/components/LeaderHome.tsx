import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";
import { workCards } from "../navigation";
import { useAuth } from "../auth";
import { decideRequest, fetchRequests } from "../access";
import { Button } from "./ui";
import { RadarChart } from "./Charts";
import { Icon } from "./Icons";
import { MyWorkSection } from "./MyWorkSection";
import { HeroCarousel } from "./HeroCarousel";
import { libraryOverviewQuery } from "../libraryQueries";
import { LibraryPreviewDrawer } from "./LibraryPreviewDrawer";
import { useState } from "react";
import type { LibraryOverview } from "../api";
import { MATURITY_NAMES } from "../domains";
import { HelpTerm } from "./HelpTerm";
import { IndexNotice } from "./IndexNotice";

const short = (name: string) => name.replace(/^自然科学基金-/, "");
const wan = (yuan: string | number) => (Number(yuan) / 10000).toLocaleString("zh-CN", { maximumFractionDigits: 0 });
const span = (years: number[]) => years.length ? `${years[0]}–${years.at(-1)}` : "年份待核对";
const pct = (n: number) => `${n.toLocaleString("zh-CN", { maximumFractionDigits: 0 })}%`;
const MATURITY_TIP = `技术条目按成熟度 0–5 档计：${MATURITY_NAMES.map((n, i) => `${i} ${n}`).join("、")}。`
  + "条带是各档条目的占比；数字是「成熟 4 以上」，即已进入场景试验或示范转化的条目占比——按比例计，条目多的大库不吃亏。";


function SectionHead({ index, title, note }: { index: string; title: string; note?: string }) {
  return <div className="mb-3 flex flex-wrap items-baseline gap-x-3 gap-y-1">
    <span className="text-caption font-semibold tabular-nums text-[var(--muted-cool)]">{index}</span>
    <h2 className="text-group font-semibold text-[var(--heading)]">{title}</h2>
    {note ? <span className="text-caption text-[var(--steel)]">{note}</span> : null}
  </div>;
}

function MaturityCells({ row }: { row: LibraryOverview }) {
  const dist = row.lineage.maturity ?? [];
  if (!dist.some(Boolean)) return <>
    <span className="text-caption text-[var(--muted-cool-soft)]">未建谱系</span>
    <span className="text-right text-caption text-[var(--muted-cool-soft)]">—</span>
  </>;
  return <>
    <span aria-hidden="true" className="flex h-2 overflow-hidden rounded-full bg-[var(--track)]" title={dist.map((c, i) => `${i} ${MATURITY_NAMES[i]}：${c} 条`).join("\n")}>
      {dist.map((c, i) => c ? <i key={i} className="block h-full border-r border-white last:border-r-0" style={{ flex: c, background: `var(--m-${i})` }} /> : null)}
    </span>
    <span className="text-right text-body font-medium tabular-nums text-[var(--heading)]">{pct(row.lineage.high_share ?? 0)}</span>
  </>;
}

function LibraryOverviewPanel({ rows, chosen, choose, open, previewing }: {
  rows: LibraryOverview[]; chosen: LibraryOverview; choose: (id: string) => void; open: (id: string) => void; previewing: string;
}) {
  const most = Math.max(1, ...rows.map((r) => r.projects));
  const fields = (chosen.fields ?? []).slice(0, 8);
  return <div className="overflow-hidden rounded-2xl border border-[var(--line-cool)] bg-white">
    <div className="grid @3xl:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
      <div role="group" aria-label="各领域项目数" className="p-5">
        <h3 className="mb-3 text-body font-semibold text-[var(--heading)]">各领域项目数</h3>
        <ul className="space-y-0.5">{rows.map((r) => {
          const on = r.corpus_id === chosen.corpus_id;
          return <li key={r.corpus_id}>
            <button type="button" aria-pressed={on} onClick={() => choose(r.corpus_id)}
              className={`relative grid w-full grid-cols-[minmax(84px,9em)_1fr_auto] items-center gap-3 rounded-lg py-1.5 pr-2 pl-3 text-left text-body transition-colors focus-visible:outline-2 focus-visible:outline-[var(--primary)] ${on ? "bg-[var(--selected-cool)]" : "hover:bg-[var(--surface-cool)]"}`}>
              <span aria-hidden="true" className={`absolute inset-y-1.5 left-0 w-0.5 rounded-full transition-colors ${on ? "bg-[var(--primary)]" : "bg-transparent"}`} />
              <span className={`truncate ${on ? "font-semibold text-[var(--heading)]" : "text-[var(--text-2)]"}`} title={short(r.name)}>{short(r.name)}</span>
              <span className="h-1.5 overflow-hidden rounded-full bg-[var(--track)]"><span className="block h-full rounded-full transition-[width,background-color] duration-300"
                style={{ width: `${Math.max(2, r.projects / most * 100)}%`, background: on ? "var(--banner-3)" : "var(--bar-soft)" }} /></span>
              <span className={`w-10 text-right tabular-nums ${on ? "text-[var(--heading)]" : "text-[var(--text-3)]"}`}>{r.projects}</span>
            </button></li>;
        })}</ul>
      </div>
      <div aria-label="所选领域" role="group" aria-live="polite" className="flex flex-col border-t border-[var(--line-cool-soft)] p-5 @3xl:border-t-0 @3xl:border-l">
        <p className="text-caption text-[var(--text-3)]">
          <b className="font-semibold tabular-nums text-[var(--heading)]">{chosen.projects}</b> 个项目 · 立项 {span(chosen.start_years)}
          {chosen.funding.projects
            ? <> · 已知{chosen.funding.label ?? "经费"} <b className="font-semibold tabular-nums text-[var(--heading)]">{wan(chosen.funding.total_yuan)}</b> 万元（{chosen.funding.projects} 个项目给出）</>
            : " · 报告未给出经费"}
        </p>
        <h3 className="mt-1 text-group font-semibold text-[var(--heading)]">{short(chosen.name)}<span className="font-normal text-[var(--text-3)]"> · 应用方向</span></h3>
        <div className="flex-1 pt-2">
          {fields.length ? <RadarChart spec={{ type: "radar", title: `${short(chosen.name)}应用方向分布`, labels: fields.map(([n]) => n), values: fields.map(([, v]) => v), unit: " 个项目", max: chosen.projects,
            note: "有技术服务于该方向的项目数，一个项目可计入多个方向；方向由模型归纳，需人工核对" }} />
            : <p className="py-10 text-center text-body text-[var(--text-3)]">该领域尚未归纳应用方向。</p>}
        </div>
      </div>
    </div>


    <div className="border-t border-[var(--line-cool-soft)] px-5 pt-4 pb-3">
      <h3 className="pb-2 text-body font-semibold text-[var(--heading)]">资料库预览</h3>
      <div className="grid grid-cols-[minmax(5.5em,1fr)_auto_minmax(4rem,1.4fr)_auto] gap-x-4 @2xl:grid-cols-[minmax(7em,10em)_auto_auto_minmax(8rem,1fr)_auto_auto] @2xl:gap-x-6">
        <div aria-hidden="true" className="col-span-full grid grid-cols-subgrid items-end border-b border-[var(--line-cool)] px-2 pb-1.5 text-caption text-[var(--muted-cool)]">
          <span>资料库</span>
          <span className="hidden text-right @2xl:block">技术条目 · 体系</span>
          <span className="text-right">项目</span>
          <span className="flex flex-wrap items-center gap-x-2">成熟度
            <span className="flex flex-wrap items-center gap-x-1">{MATURITY_NAMES.map((_, i) =>
              <span key={i} className="flex items-center gap-0.5 tabular-nums" title={`${i} ${MATURITY_NAMES[i]}`}><i className="block size-2 rounded-sm" style={{ background: `var(--m-${i})` }} />{i}</span>)}
            </span>
          </span>
          <span className="text-right"><HelpTerm text={MATURITY_TIP}>4 档以上</HelpTerm></span>
          <span className="hidden @2xl:block" />
        </div>
        <ul aria-label="资料库预览" className="col-span-full grid grid-cols-subgrid">{rows.map((r) => {
          const on = r.corpus_id === previewing;
          const tech = r.lineage.items ? `${r.lineage.items.toLocaleString("zh-CN")} 条技术 · ${r.lineage.systems} 个体系` : "未建谱系";
          return <li key={r.corpus_id} className="col-span-full grid grid-cols-subgrid border-b border-[var(--line-cool-soft)] last:border-b-0">
            <button type="button" onClick={() => open(r.corpus_id)} aria-label={`预览 ${short(r.name)}：${r.projects} 个项目，${tech}`}
              className={`group col-span-full grid grid-cols-subgrid items-center rounded-md px-2 py-2 text-left transition-colors focus-visible:outline-2 focus-visible:outline-[var(--primary)] ${on ? "bg-[var(--selected-cool)]" : "hover:bg-[var(--surface-cool)]"}`}>
              <b className={`truncate text-body ${on ? "font-semibold" : "font-medium"} text-[var(--heading)]`} title={short(r.name)}>{short(r.name)}</b>
              <span className="hidden text-right text-caption tabular-nums text-[var(--text-3)] @2xl:block">{r.lineage.items ? <><span className="text-[var(--text-2)]">{r.lineage.items.toLocaleString("zh-CN")}</span> 条 · {r.lineage.systems} 个</> : "—"}</span>
              <span className="text-right text-body font-semibold tabular-nums text-[var(--heading)]">{r.projects}</span>
              <MaturityCells row={r} />
              <span aria-hidden="true" className="hidden items-center gap-0.5 text-caption font-medium text-[var(--link)] @2xl:flex">预览<span className={`transition-transform group-hover:translate-x-0.5 ${on ? "translate-x-0.5" : ""}`}>›</span></span>
            </button>
          </li>;
        })}</ul>
      </div>
    </div>
  </div>;
}

export function LeaderHome() {
  const { capabilities } = useAuth();
  const queries = useQueryClient();
  const approvals = useQuery({ queryKey: ["leader-approvals"], queryFn: () => fetchRequests("pending") });
  const decide = async (id: string, approve: boolean) => {
    const note = approve ? "" : (window.prompt("驳回理由") ?? "");
    if (!approve && !note.trim()) return;
    await decideRequest(id, approve, note);
    await queries.invalidateQueries({ queryKey: ["leader-approvals"] });
  };
  const [preview, setPreview] = useState("");
  const [search, setSearch] = useSearchParams();
  const overview = useQuery({ ...libraryOverviewQuery() });
  const rows = [...(overview.data ?? [])].filter((r) => r.projects > 0).sort((a, b) => b.projects - a.projects);
  const chosen = rows.find((r) => r.corpus_id === search.get("domain")) ?? rows[0];
  const choose = (id: string) => setSearch((old) => { const next = new URLSearchParams(old); next.set("domain", id); return next; }, { replace: true });
  const openLibrary = (id: string) => { choose(id); setPreview(id); };

  return <main className="min-h-0 flex-1 overflow-y-auto bg-[var(--page-cool)]">
    <div className="mx-auto max-w-[var(--page-max)] space-y-9 px-5 py-7 sm:px-8">
      {overview.data ? <HeroCarousel rows={rows} />
        : <div className="h-[300px] rounded-2xl bg-gradient-to-br from-[var(--banner-1)] via-[var(--banner-2)] to-[var(--banner-3)]" aria-hidden="true" />}

      {approvals.data?.requests?.length ? <section aria-label="待我审核" className="@container">
        <SectionHead index="00" title="待我审核" />
        <ul className="space-y-3">
          {approvals.data.requests.map((r) => <li key={r.id} className="rounded-2xl border border-[var(--line-cool)] bg-white p-4">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <b className="text-body text-[var(--heading)]">{r.requester} · {r.requester_section || "未分科室"}</b>
              <span className="text-caption text-[var(--steel)]">{r.docs?.length ?? r.doc_ids.length} 份 · {r.days} 天</span>
            </div>
            <p className="mt-1 text-body leading-6 text-[var(--steel)]">{r.reason}</p>
            <div className="mt-3 flex gap-2">
              <Button size="sm" variant="primary" onClick={() => void decide(r.id, true)}>同意</Button>
              <Button size="sm" variant="ghost" onClick={() => void decide(r.id, false)}>驳回</Button>
            </div>
          </li>)}
        </ul>
      </section> : null}

      <section aria-label="工作台" className="@container">
        <SectionHead index="01" title="工作台" />
        <div className="grid grid-cols-2 gap-4 @5xl:grid-cols-5">
          {workCards("leader", capabilities).map((w) => <Link key={w.to} to={w.to}
            className="group relative flex min-h-[158px] flex-col overflow-hidden rounded-2xl border border-[var(--line-cool)] bg-white p-5 transition-[border-color,box-shadow] hover:border-[var(--line-cool-strong)] hover:shadow-md focus-visible:outline-2 focus-visible:outline-[var(--primary)]">
            <span aria-hidden="true" className="pointer-events-none absolute -right-3 -bottom-4 opacity-[0.06]" style={{ color: w.accent }}><Icon name={w.icon} size={112} /></span>
            <span className="relative flex items-center gap-3">
              <span className="grid size-11 place-items-center rounded-xl" style={{ color: w.accent, background: `color-mix(in srgb, ${w.accent} 8%, transparent)` }}><Icon name={w.icon} size={22} /></span>
              <b className="text-group text-[var(--heading)]">{w.title}</b>
            </span>
            <span className="relative mt-3 text-body leading-5 text-[var(--steel)]">{w.text}</span>
            <span className="relative mt-auto text-caption text-[var(--link)] opacity-60 transition-opacity group-hover:opacity-100">进入 →</span>
          </Link>)}
        </div>
      </section>


      <section aria-label="资料库概览" className="@container">
        <SectionHead index="02" title="资料库概览" />
        {overview.error ? <IndexNotice error={overview.error} retry={() => { void overview.refetch(); }} />
          : !overview.data ? <p role="status" className="text-body text-[var(--steel)]">正在读取资料库概况…</p>
          : !chosen ? <p className="text-body text-[var(--steel)]">尚无已入库资料。</p>
          : <><IndexNotice state={rows.find(r => r.index?.state === "refreshing")?.index} />
            <LibraryOverviewPanel rows={rows} chosen={chosen} choose={choose} open={openLibrary} previewing={preview} />
          </>}
      </section>

      <LibraryPreviewDrawer row={rows.find((r) => r.corpus_id === preview) ?? null} onClose={() => setPreview("")} />

      <div>
        <SectionHead index="03" title="我的工作" />
        <MyWorkSection bare />
      </div>
    </div>
  </main>;
}
