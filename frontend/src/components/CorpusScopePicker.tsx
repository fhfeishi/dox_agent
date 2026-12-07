import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { fetchGrants, type GrantRow } from "../access";
import { SECTION_NAME } from "../accessOrg";
import type { CorpusInfo } from "../api";
import type { DocumentInfo } from "../useDocuments";

/**
 * 对话资料库的选择（2026-12-07 重构，取代「按资料勾选 + 三个预设」）。
 *
 * 旧逻辑的问题：只列资料库，勾一下就代表「整个库」——科室成员勾「AI与医疗」看起来像能读全库，
 * 实际只有本科室 90 份。现在按资料库分成两层，把可读边界直接画出来：
 *
 *   资料库 AI与医疗              ← 勾整个库（= 库里我能读的全部）
 *     科室资料 影像与形态  90
 *     科室资料 控制与系统   0     ← 不可读，禁用并写明
 *   申请查阅的资料
 *     某份资料（来自 控制与系统）  ← 已批下来的授权，可多选
 *   申请查阅的保密资料            ← 二期
 *
 * 选出去的东西有两样：`sectionIds`（勾了哪些科室；null = 整个库）与 `docIds`（额外勾的资料）。
 * 服务端按「可读 ∩ 科室」再并上 docIds 收窄检索范围。
 */
export function CorpusScopePicker({
  corpora, selectedIds, onToggleCorpus, onUseOnly, onDetails, disabled = false,
  documents, sectionIds, onSections, docIds, onDocs,
}: {
  corpora: CorpusInfo[];
  selectedIds: string[];
  onToggleCorpus: (id: string, selected: boolean) => void;
  onUseOnly: (id: string) => void;
  onDetails: (id: string) => void;
  disabled?: boolean;
  /** 所选资料库里的全部资料，用来数每个科室可读多少、总共多少。 */
  documents: DocumentInfo[];
  sectionIds: string[] | null;
  onSections: (ids: string[] | null) => void;
  docIds: string[] | null;
  onDocs: (ids: string[] | null) => void;
}) {
  const [query, setQuery] = useState("");
  const grants = useQuery({ queryKey: ["grants", "mine"], queryFn: () => fetchGrants("mine", true), staleTime: 60_000 });
  const visible = corpora.filter((c) => `${c.name} ${c.domain} ${c.kind}`.toLowerCase().includes(query.trim().toLowerCase()));

  // 每个科室：可读多少 / 共多少。不可读的科室勾了也不增加范围，所以要显示出来并禁用。
  const sections = new Map<string, { name: string; readable: number; total: number }>();
  for (const doc of documents) {
    const id = doc.section_id;
    if (!id) continue;
    const row = sections.get(id) ?? { name: SECTION_NAME[id] ?? id, readable: 0, total: 0 };
    row.total += 1;
    if (doc.readable !== false) row.readable += 1;
    sections.set(id, row);
  }
  const ordered = [...sections.entries()].sort((a, b) => b[1].readable - a[1].readable || b[1].total - a[1].total);

  // 已申请可查阅的资料：按科室分组，方便认出「这份是哪个科室的」。
  const granted = (grants.data?.grants ?? []).filter((row: GrantRow) => documents.some((d) => d.doc_id === row.doc_id));
  const grantedBySection = new Map<string, GrantRow[]>();
  for (const row of granted) {
    const key = documents.find((d) => d.doc_id === row.doc_id)?.section_id ?? row.doc_section ?? "other";
    grantedBySection.set(key, [...(grantedBySection.get(key) ?? []), row]);
  }

  // 当前科室范围内实际能读多少份：勾了科室就只数那些科室。
  const inScope = sectionIds === null
    ? documents.filter((doc) => doc.readable !== false).length
    : documents.filter((doc) => doc.readable !== false && doc.section_id && sectionIds.includes(doc.section_id)).length;
  const picked = new Set(sectionIds ?? []);
  const pickedDocs = new Set(docIds ?? []);
  const toggleSection = (id: string) => {
    const next = picked.has(id) ? [...picked].filter((x) => x !== id) : [...picked, id];
    // 一个都不勾 = 整个库（null），而不是「什么都不搜」。
    onSections(next.length ? next : null);
  };
  const toggleDoc = (id: string) => {
    const next = pickedDocs.has(id) ? [...pickedDocs].filter((x) => x !== id) : [...pickedDocs, id];
    onDocs(next.length ? next : null);
  };

  return <div className="corpus-picker">
    <div className="corpus-picker-top">
      <div className="flex items-center gap-[8px]">
        <input aria-label="搜索资料库范围" value={query} onChange={(e) => setQuery(e.target.value)}
          placeholder="搜索库名或领域" className="min-w-0 flex-1 rounded-lg border border-[var(--hairline-strong)] px-[12px] py-[9px]" />
        {query ? <button type="button" onClick={() => setQuery("")} className="text-[var(--link)]">清空</button> : null}
      </div>
      <div aria-label="已选资料库" className="mt-[10px] flex flex-wrap gap-[6px]">
        {selectedIds.map((id) => <span key={id} className="inline-flex max-w-full items-center gap-[6px] rounded-md bg-[var(--primary-soft)] px-[9px] py-[5px] text-body text-[var(--primary-pressed)]">
          <span className="min-w-0 break-words">{(corpora.find((c) => c.id === id)?.name ?? `不可用（${id}）`).replace(/^自然科学基金-/, "")}</span>
          <button type="button" aria-label={`移除 ${corpora.find((c) => c.id === id)?.name ?? id}`}
            disabled={disabled || selectedIds.length <= 1} onClick={() => onToggleCorpus(id, false)}
            className="size-[24px] shrink-0 rounded hover:bg-[var(--canvas)] disabled:opacity-30">×</button>
        </span>)}
      </div>
      <p className="mt-[8px] text-body text-[var(--steel)]">
        勾选资料库 · 最多 6 个 · 仅影响后续提问
        {sectionIds === null ? "；当前按整个库里可读的资料检索" : `；当前只在 ${sectionIds.length} 个科室里检索`}
      </p>
      {/* 勾了科室、但那些科室里一份都读不到：在发问之前就说清楚，别等到发送才报错。 */}
      {inScope === 0 && !(docIds?.length) ? <p role="alert" className="mt-[6px] text-caption text-[var(--danger-fg)]">
        所选科室里没有你可以查阅的资料。换一个科室，或到资料库申请查阅。
      </p> : null}
    </div>

    <ul aria-label="资料库" className="corpus-picker-list">
      {visible.map((c) => {
        const selected = selectedIds.includes(c.id);
        const blocked = disabled || Boolean(c.missing) || (selected ? selectedIds.length <= 1 : selectedIds.length >= 6);
        return <li key={c.id} className={`corpus-picker-row ${selected ? "is-selected" : ""}`} style={{ display: "block" }}>
          <div className="flex min-w-0 flex-1 items-center gap-[12px] py-[10px]">
            <input type="checkbox" aria-label={`当前对话使用 ${c.name}`} checked={selected} disabled={blocked}
              onChange={(e) => onToggleCorpus(c.id, e.target.checked)} />
            <span className="min-w-0 flex-1">
              <span className="block break-words font-medium" title={c.name}>{c.name.replace(/^自然科学基金-/, "")}</span>
              <span className="text-caption text-[var(--steel)]">
                {c.missing ? "目录缺失" : c.preparation === "ready" ? "可检索" : "暂无已入库资料"} · {c.docs_count} 份资料
              </span>
            </span>
            <button type="button" onClick={() => onDetails(c.id)} className="corpus-detail-link">详情 ↗</button>
            <button type="button" disabled={disabled || c.missing || (selected && selectedIds.length === 1)}
              onClick={() => onUseOnly(c.id)} className="corpus-use-only">仅使用此库</button>
          </div>

          {/* 选中这个库才展开科室：没选中的库列科室只是噪声。 */}
          {selected && ordered.length ? <ul aria-label={`${c.name} 的科室`} className="mb-[10px] ml-[30px] space-y-[2px]">
            {ordered.map(([id, row]) => {
              const usable = row.readable > 0;
              return <li key={id} className="flex items-center gap-[8px] py-[2px] text-caption">
                <input type="checkbox" className="accent-[var(--primary)]"
                  aria-label={`科室资料 ${row.name}`}
                  disabled={disabled || !usable}
                  checked={picked.has(id)}
                  onChange={() => toggleSection(id)} />
                <span className={usable ? "text-[var(--charcoal)]" : "text-[var(--stone)]"}>
                  科室资料 {row.name}
                </span>
                <span className={`tabular-nums ${usable ? "text-[var(--steel)]" : "text-[var(--danger-fg)]"}`}>
                  {row.readable} / {row.total}
                </span>
                {usable ? null : <span className="text-[var(--danger-fg)]">不可读，需申请</span>}
              </li>;
            })}
          </ul> : null}
        </li>;
      })}
      {!visible.length && <li>没有匹配的资料库 <button type="button" onClick={() => setQuery("")}>清空搜索</button></li>}
    </ul>

    {/* 已申请可查阅的资料：与上面的科室范围取并集，所以单独列一组。 */}
    {grantedBySection.size ? <div className="border-t border-[var(--hairline-soft)] px-[16px] py-[10px]">
      <p className="text-caption font-medium text-[var(--ink)]">
        申请查阅的资料
        <span className="ml-1 font-normal text-[var(--stone)]">已批下来的授权，勾了就一并检索</span>
      </p>
      {[...grantedBySection].map(([sectionId, rows]) => <div key={sectionId} className="mt-[6px]">
        <p className="text-caption text-[var(--steel)]">{SECTION_NAME[sectionId] ?? sectionId}（{rows.length}）</p>
        <ul className="ml-[10px]">
          {rows.map((row) => <li key={row.id} className="flex items-start gap-[8px] py-[2px] text-caption">
            <input type="checkbox" className="mt-[3px] accent-[var(--primary)]" disabled={disabled}
              aria-label={`申请查阅的资料 ${row.doc_title}`}
              checked={pickedDocs.has(row.doc_id)} onChange={() => toggleDoc(row.doc_id)} />
            <span className="min-w-0 break-words text-[var(--charcoal)]">{row.doc_title || row.doc_id}</span>
          </li>)}
        </ul>
      </div>)}
    </div> : null}

    {/* 二期才做保密资料的申请；先留位置说明它还没有，免得让人以为漏了。 */}
    <div className="border-t border-[var(--hairline-soft)] px-[16px] py-[8px]">
      <p className="text-caption text-[var(--stone)]">申请查阅的保密资料：二期开放（一期还没有「保密」这一层筛选）。</p>
    </div>
  </div>;
}
