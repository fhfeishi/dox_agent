import { useQuery } from "@tanstack/react-query";
import { libraryOverviewQuery } from "../libraryQueries";
import { IndexNotice } from "./IndexNotice";
import { SectionMaturity } from "./SectionMaturity";

const short = (name: string) => name.replace(/^自然科学基金-/, "");
const day = (value?: string | null) => value ? value.slice(0, 10) : "未生成";

export function LeaderConstruction({ onOpen }: { onOpen: (corpusId: string) => void }) {
  const result = useQuery({ ...libraryOverviewQuery() });
  const column = "mx-auto max-w-[var(--page-max)] px-5 py-7 text-body sm:px-8";
  if (result.error) return <div className={column}><IndexNotice error={result.error} retry={() => { void result.refetch(); }} /></div>;
  if (!result.data) return <p role="status" className={`${column} text-[var(--steel)]`}>正在读取资料库概况…</p>;
  const rows = [...result.data].sort((a, b) => b.projects - a.projects);
  return <div className="mx-auto max-w-[var(--page-max)] space-y-6 px-5 py-7 sm:px-8">
    <IndexNotice state={rows.find(row => row.index?.state === "refreshing")?.index} />
    <header>
      <p className="text-caption text-[var(--steel)]">资料覆盖与归纳状态</p>
      <h1 className="mt-2 text-page font-semibold">资料库建设情况</h1>
    </header>
    <SectionMaturity compact />
    <section aria-label="各资料库" className="overflow-x-auto rounded-xl border border-[var(--hairline)]">
      <table className="w-full min-w-[760px] text-left text-body">
        <thead className="bg-[var(--surface)] text-body text-[var(--steel)]"><tr>
          {["领域", "资料 / 项目", "技术研判", "场景 / 问题", "技术条目", "立项年份", "最近归纳"].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h}</th>)}
        </tr></thead>
        <tbody>{rows.map((row) => {
          const facets = ["场景", "问题", "技术", "成果"].map(key => key + " " + (row.dimensions[key] ?? 0)).join(" · ");
          return <tr key={row.corpus_id} className="cursor-pointer border-t border-[var(--hairline)] hover:bg-[var(--surface)]" onClick={() => onOpen(row.corpus_id)}>
            <td className="px-4 py-2.5"><button type="button" className="text-left font-semibold text-[var(--link)] hover:underline">{short(row.name)}</button></td>
            <td className="px-4 py-2.5">{row.files} 份 / {row.projects} 个</td>
            <td className="px-4 py-2.5">{facets}</td>
            <td className="px-4 py-2.5">{row.hierarchy.scenes ? `${row.hierarchy.scenes} / ${row.hierarchy.issues}` : "未生成"}</td>
            <td className="px-4 py-2.5">{row.lineage.items ? `${row.lineage.items} 条 · ${row.lineage.systems} 个体系` : "未生成"}</td>
            <td className="px-4 py-2.5">{row.start_years.length ? `${row.start_years[0]}–${row.start_years.at(-1)}` : "待核对"}</td>
            <td className="px-4 py-2.5 text-[var(--steel)]">{day(row.lineage.generated_at ?? row.hierarchy.generated_at)}</td>

          </tr>;
        })}</tbody>
      </table>
    </section>
    <p className="text-caption leading-5 text-[var(--stone)]">项目在各库内按批准号去重；跨库合计未去重。“技术研判”分别列出四个维度的项目数，不代表四维同时齐备；场景、问题与技术条目由模型归纳，需人工核对。点一行在右侧查看详情。</p>
  </div>;
}
