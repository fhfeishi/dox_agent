import { useState } from "react";
import { SECTION_NAME } from "../accessOrg";
import type { DocumentInfo } from "../useDocuments";

const MAX_SCOPE = 20;

export function ScopeSelector({
  documents,
  selected,
  change,
  disabled,
}: {
  documents: DocumentInfo[];
  selected: string[] | null;
  change: (ids: string[] | null) => void;
  disabled: boolean;
}) {
  const [filter, setFilter] = useState("");
  const [sectionOpen, setSectionOpen] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);
  // 按科室统计：可读多少、共多少。不可读的科室勾了也没用，所以要显示出来。
  const sections = (() => {
    const rows = new Map<string, { id: string; name: string; total: number; readable: number }>();
    for (const doc of documents) {
      const id = doc.section_id;
      if (!id) continue;
      const row = rows.get(id) ?? { id, name: SECTION_NAME[id] ?? id, total: 0, readable: 0 };
      row.total += 1;
      if (doc.readable !== false) row.readable += 1;
      rows.set(id, row);
    }
    return [...rows.values()].sort((a, b) => b.readable - a.readable || b.total - a.total);
  })();
  const lockedCount = documents.filter((doc) => doc.readable === false).length;

  /** 勾/取消一个科室：把这个科室里可读的资料整体加入或移出范围。 */
  function toggleSection(id: string) {
    const ids = documents.filter((doc) => doc.section_id === id && doc.readable !== false).map((doc) => doc.doc_id);
    const on = picked.includes(id);
    setPicked(on ? picked.filter((x) => x !== id) : [...picked, id]);
    const next = on
      ? (selected ?? []).filter((docId) => !ids.includes(docId))
      : [...new Set([...(selected ?? []), ...ids])].slice(0, MAX_SCOPE);
    change(next.length ? next : null);
  }
  const visible = documents.filter((d) =>
    `${d.title} ${d.origin}`.toLowerCase().includes(filter.toLowerCase()),
  );
  const owners = new Map<string, number>();
  for (const document of documents) owners.set(document.doc_id, (owners.get(document.doc_id) ?? 0) + 1);
  const groups = new Map<string, { name: string; items: DocumentInfo[] }>();
  for (const document of visible) {
    const key = document.corpus_id ?? document.corpus_name ?? "default";
    const group = groups.get(key) ?? { name: document.corpus_name ?? "资料库", items: [] };
    group.items.push(document);
    groups.set(key, group);
  }
  return (
    <div className="text-body">
      <div className="mb-[8px] flex items-center justify-between gap-2">
        <span className="text-[var(--steel)]">
          {selected ? `已选 ${selected.length} 份（最多 ${MAX_SCOPE} 份）` : "全部资料"}
        </span>
        <span className="flex items-center gap-2">
          {/* 按科室收窄（2026-12-04）：510 份里逐份勾不可用，先按科室圈定再细挑。 */}
          <button type="button" aria-expanded={sectionOpen}
            className="text-[var(--link)] hover:underline disabled:opacity-40"
            disabled={disabled || !sections.length}
            onClick={() => setSectionOpen((v) => !v)}>
            按科室 {sectionOpen ? "▴" : "▾"}
          </button>
          <button
            type="button"
            className="text-[var(--link)] hover:underline disabled:opacity-40"
            disabled={disabled || !selected}
            onClick={() => change(null)}
          >
            使用全部资料
          </button>
        </span>
      </div>
      {sectionOpen && sections.length ? <div className="mb-[8px] rounded-lg border border-[var(--hairline)] bg-[var(--surface-soft)] px-2 py-1.5">
        <ul className="grid grid-cols-1 gap-x-3 gap-y-0.5 sm:grid-cols-2">
          {sections.map((row) => <li key={row.id} className="flex items-baseline gap-1.5 text-caption">
            <input type="checkbox" className="accent-[var(--primary)]" disabled={disabled || !row.readable}
              checked={picked.includes(row.id)}
              onChange={() => toggleSection(row.id)} />
            <span className={row.readable ? "" : "text-[var(--danger-fg)]"}>{row.name}</span>
            <span className="ml-auto tabular-nums text-[var(--stone)]">{row.readable} / {row.total}</span>
          </li>)}
        </ul>
        <p className="mt-1 text-caption leading-[1.5] text-[var(--stone)]">
          可读为 0 的科室勾了也不增加范围，需要先在资料库申请查阅。
          {lockedCount ? <> 还有 {lockedCount} 份不可读资料，<a className="text-[var(--link)] hover:underline" href="/library">去申请</a>。</> : null}
        </p>
      </div> : null}
      <input
        aria-label="筛选资料"
        className="font-app mb-[8px] w-full rounded-lg border border-[var(--hairline)] bg-[var(--canvas)] px-[10px] py-[7px] text-body outline-none focus:border-[var(--primary)]"
        placeholder="按标题或来源筛选"
        value={filter}
        onChange={(e) => setFilter(e.target.value)}
      />
      <div className="max-h-[200px] overflow-auto">
        {[...groups].map(([corpusId, group]) => (
          <section key={corpusId} className="mb-[8px]">
            <h4 className="sticky top-0 bg-[var(--canvas)] py-[3px] text-caption font-medium text-[var(--steel)]">{group.name}</h4>
            {group.items.map((d) => {
              const ambiguous = (owners.get(d.doc_id) ?? 0) > 1;
              return (
                <label key={`${d.corpus_id ?? ""}:${d.doc_id}`} className="my-[6px] flex gap-[8px]">
                  <input
                    type="checkbox"
                    className="mt-[3px]"
                    disabled={disabled || ambiguous || (!selected?.includes(d.doc_id) && (selected?.length ?? 0) >= MAX_SCOPE)}
                    checked={selected?.includes(d.doc_id) ?? false}
                    onChange={(e) => {
                      const ids = e.target.checked
                        ? [...(selected ?? []), d.doc_id]
                        : selected!.filter((id) => id !== d.doc_id);
                      change(ids);
                    }}
                  />
                  <span className="min-w-0">
                    <span className="block text-[var(--charcoal)]">{d.title}</span>
                    <span className="block break-all text-caption text-[var(--stone)]">
                      {ambiguous ? "文档归属不唯一，不能限定选择" : d.origin}
                      {!ambiguous ? <><br />版本 {d.version}<br />{d.captured_at}</> : null}
                    </span>
                  </span>
                </label>
              );
            })}
          </section>
        ))}
        {!visible.length ? <p className="text-caption text-[var(--stone)]">没有匹配的资料。</p> : null}
      </div>
    </div>
  );
}
