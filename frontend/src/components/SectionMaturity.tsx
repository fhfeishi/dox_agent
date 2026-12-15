import { useQuery } from "@tanstack/react-query";
import { MATURITY_NAMES, sectionsQuery, type SectionLibrary, type SectionNode } from "../domains";
import { HelpTerm } from "./HelpTerm";
import { IndexNotice } from "./IndexNotice";

const short = (name: string) => name.replace(/^自然科学基金-/, "");
const pct = (n: number) => `${Math.round(n * 100)}%`;
const TIP = `技术条目按成熟度 0–5 档计：${MATURITY_NAMES.map((n, i) => `${i} ${n}`).join("、")}。`
  + "条带是各档条目占比；右侧是「4 档以上」，即已进入场景试验或示范转化的条目占比——按比例计，条目多的库不吃亏。";

function Distribution({ levels }: { levels: number[] }) {
  const total = levels.reduce((a, b) => a + b, 0);
  if (!total) return <span className="block h-2 rounded-full bg-[var(--track)]" />;
  return <span aria-hidden="true" className="flex h-2 overflow-hidden rounded-full bg-[var(--track)]"
    title={levels.map((c, i) => `${i} ${MATURITY_NAMES[i]}：${c} 条`).join("\n")}>
    {levels.map((c, i) => c ? <i key={i} className="block h-full border-r border-white last:border-r-0" style={{ flex: c, background: `var(--m-${i})` }} /> : null)}
  </span>;
}

function Legend() {
  return <span className="flex flex-wrap items-center gap-x-1.5 text-caption text-[var(--muted-cool)]">
    {MATURITY_NAMES.map((name, i) => <span key={i} className="flex items-center gap-0.5" title={`${i} ${name}`}>
      <i className="block size-2 rounded-sm" style={{ background: `var(--m-${i})` }} />{i}</span>)}
  </span>;
}

function SectionRow({ section }: { section: SectionNode }) {
  return <li className="col-span-full grid grid-cols-subgrid items-center rounded-md px-2 py-1.5">
    <span className="truncate pl-6 text-body text-[var(--text-2)]" title={section.name}>{section.name}</span>
    <span className="text-right text-caption tabular-nums text-[var(--text-3)]">{section.items} 条 · {section.projects} 项目</span>
    <Distribution levels={section.levels} />
    <span className="text-right text-body tabular-nums text-[var(--text-2)]">{pct(section.high_share)}</span>
  </li>;
}

function LibraryRow({ library }: { library: SectionLibrary }) {
  return <li className="col-span-full grid grid-cols-subgrid border-b border-[var(--line-cool-soft)] last:border-b-0">
    <div className="col-span-full grid grid-cols-subgrid items-center rounded-md px-2 py-2">
      <b className="truncate text-body font-semibold text-[var(--heading)]" title={short(library.name)}>{short(library.name)}</b>
      <span className="text-right text-caption tabular-nums text-[var(--text-3)]">{library.items.toLocaleString("zh-CN")} 条 · {library.projects} 项目</span>
      <Distribution levels={library.levels} />
      <span className="text-right text-body font-medium tabular-nums text-[var(--heading)]">{pct(library.high_share)}</span>
    </div>
    {library.sections.length ? <ul aria-label={`${short(library.name)} 各科室`} className="col-span-full grid grid-cols-subgrid">
      {[...library.sections].sort((a, b) => b.items - a.items).map((section) => <SectionRow key={section.section_id} section={section} />)}
    </ul> : null}
  </li>;
}

export function SectionMaturity({ compact = false }: { compact?: boolean }) {
  const result = useQuery({ ...sectionsQuery });
  const column = "mx-auto max-w-[var(--page-max)] px-5 py-7 sm:px-8";
  if (result.error) return <div className={column}><IndexNotice error={result.error} retry={() => { void result.refetch(); }} /></div>;
  if (!result.data) return <p role="status" className={`${column} text-[var(--steel)]`}>正在读取技术谱系成熟度…</p>;
  const { totals, libraries } = result.data;
  return <section aria-label="技术谱系成熟度" className={compact ? "" : column}>
    <div className="mb-3 flex flex-wrap items-baseline gap-x-4 gap-y-1">
      <h2 className="text-group font-semibold text-[var(--heading)]">技术谱系成熟度</h2>
      <span className="text-caption text-[var(--steel)]">{totals.libraries} 个领域 · {totals.items.toLocaleString("zh-CN")} 条技术 · {totals.projects} 个项目</span>
    </div>
    <div className="overflow-hidden rounded-2xl border border-[var(--line-cool)] bg-white">
      <div className="grid grid-cols-[minmax(6rem,1fr)_auto_minmax(5rem,1.6fr)_auto] gap-x-4 px-4 pt-3 @2xl:grid-cols-[minmax(8em,12em)_minmax(7em,auto)_minmax(8rem,1fr)_auto] @2xl:gap-x-6">
        <div aria-hidden="true" className="col-span-full grid grid-cols-subgrid items-end border-b border-[var(--line-cool)] px-2 pb-1.5 text-caption text-[var(--muted-cool)]">
          <span>领域 / 科室</span>
          <span className="text-right">技术条目</span>
          <span className="flex flex-wrap items-center gap-x-2">成熟度 <Legend /></span>
          <span className="text-right"><HelpTerm text={TIP}>4 档以上</HelpTerm></span>
        </div>
        <ul aria-label="各领域技术谱系成熟度" className="col-span-full grid grid-cols-subgrid">
          {libraries.map((library) => <LibraryRow key={library.id} library={library} />)}
        </ul>
      </div>
    </div>
  </section>;
}
