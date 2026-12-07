import { useQuery } from "@tanstack/react-query";
import { fetchGrants, type GrantRow } from "../access";
import { SECTION_NAME } from "../accessOrg";
import type { DocumentInfo } from "../useDocuments";

/**
 * 对话的资料范围预设（2026-12-04 实机反馈后重做）。
 *
 * 原来「按科室选」藏在「资料范围」面板里：要圈科室得先打开范围面板，而「用哪个资料库」
 * 在另一个面板——两件事分在两处，交互别扭。现在三个预设放在「对话资料库」面板里，
 * 和「选哪个库」挨着：库决定去哪找，预设决定找多宽。
 *
 * 三个预设对应三种真实处境：
 * - 部门：我读得到的全部（跨科室的只到摘要，正文仍需申请）
 * - 本科室：只在自己科室里找，最稳
 * - 已申请：只用已经批下来的授权，范围最小、最有把握
 */
export type ScopePreset = "department" | "section" | "granted";

const PRESET_LABEL: Record<ScopePreset, string> = {
  department: "部门全部",
  section: "仅本科室",
  granted: "已申请可查阅",
};

export function ScopePresets({ documents, selected, change, disabled, mySection }: {
  documents: DocumentInfo[];
  selected: string[] | null;
  change: (ids: string[] | null) => void;
  disabled: boolean;
  /** 当前账户的科室 id；没有科室（部门领导、三员）时不显示「仅本科室」。 */
  mySection?: string | null;
}) {
  const grants = useQuery({ queryKey: ["grants", "mine"], queryFn: () => fetchGrants("mine", true), staleTime: 60_000 });
  const grantedIds = new Set((grants.data?.grants ?? []).map((row: GrantRow) => row.doc_id));

  const readable = documents.filter((doc) => doc.readable !== false);
  const sectionDocs = mySection ? readable.filter((doc) => doc.section_id === mySection) : [];
  const grantedDocs = documents.filter((doc) => grantedIds.has(doc.doc_id));

  const presets: { id: ScopePreset; count: number; hint: string; disabled?: boolean }[] = [
    { id: "department", count: readable.length, hint: "本部门可读的全部资料" },
    { id: "section", count: sectionDocs.length, hint: "只在自己科室里检索", disabled: !mySection },
    { id: "granted", count: grantedDocs.length, hint: "只用已批下来的授权" },
  ];

  /** 当前范围对应哪个预设；对不上就是「自定义」（逐份挑过）。 */
  const active: ScopePreset | "custom" = (() => {
    if (selected === null) return "department";
    const picked = [...selected].sort().join(",");
    for (const preset of presets) {
      const ids = (preset.id === "section" ? sectionDocs : preset.id === "granted" ? grantedDocs : readable)
        .map((doc) => doc.doc_id).sort().join(",");
      if (ids && ids === picked) return preset.id;
    }
    return "custom";
  })();

  function apply(preset: ScopePreset) {
    if (preset === "department") return change(null);
    const docs = preset === "section" ? sectionDocs : grantedDocs;
    change(docs.length ? docs.map((doc) => doc.doc_id) : null);
  }

  return <div className="mt-[12px] rounded-lg border border-[var(--hairline)] bg-[var(--surface-soft)] px-[11px] py-[9px]">
    <p className="text-caption font-medium text-[var(--ink)]">
      资料范围
      <span className="ml-1 font-normal text-[var(--stone)]">
        {active === "custom" ? `自定义（${selected?.length ?? 0} 份）` : PRESET_LABEL[active]}
      </span>
    </p>
    <ul className="mt-[6px] flex flex-wrap gap-[6px]">
      {presets.map((preset) => {
        const on = active === preset.id;
        return <li key={preset.id}>
          <button type="button" disabled={disabled || preset.disabled || !preset.count}
            aria-pressed={on} title={preset.hint}
            onClick={() => apply(preset.id)}
            className={`font-app inline-flex h-[26px] items-center gap-[5px] rounded-md border px-[8px] text-caption transition-colors disabled:opacity-40 ${on
              ? "border-[var(--primary)] bg-[var(--primary-soft)] font-medium text-[var(--primary-pressed)]"
              : "border-[var(--hairline-strong)] text-[var(--slate)] hover:bg-[var(--canvas)]"}`}>
            {PRESET_LABEL[preset.id]}
            <span className="tabular-nums text-[var(--stone)]">{preset.count}</span>
          </button>
        </li>;
      })}
    </ul>
    {/* 部门领导与三员没有科室：领导读全部门、三员读全所，本来就不该按科室圈。 */}
    {mySection ? null : <p className="mt-[5px] text-caption leading-[1.5] text-[var(--stone)]">
      你的账户是部门级（没有科室归属），「仅本科室」不适用；用「部门全部」即可。
    </p>}
    {/* 不可读的资料：给出申请入口，别让人在范围里白找。 */}
    {documents.length > readable.length ? <p className="mt-[5px] text-caption leading-[1.5] text-[var(--stone)]">
      还有 {documents.length - readable.length} 份不可读（
      {[...new Set(documents.filter((doc) => doc.readable === false).map((doc) => doc.section_id).filter(Boolean))]
        .map((id) => SECTION_NAME[id as string] ?? id).join("、") || "其他科室"}
      ），<a className="text-[var(--link)] hover:underline" href="/library">去申请查阅</a>。
    </p> : null}
  </div>;
}
