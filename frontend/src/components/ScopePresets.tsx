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

// 用词跟用户的说法对齐（2026-12-07）：资料库 / 科室资料 / 申请可查阅。
const PRESET_LABEL: Record<ScopePreset, string> = {
  department: "资料库",
  section: "科室资料",
  granted: "申请可查阅",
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
    { id: "department", count: readable.length, hint: "本部门可读的全部资料（跨科室的只到摘要）" },
    { id: "section", count: sectionDocs.length, hint: "只在本科室里检索", disabled: !mySection },
    { id: "granted", count: grantedDocs.length, hint: "只用已经批下来的授权" },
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

  // shrink-0 是关键（2026-12-07）：面板是 overflow:hidden 的 flex 列，块没有 shrink-0 时会被
  // 资料库列表挤成零高度——按钮看着在画面上（溢出可见），但它的盒子已经没了，点不到。
  return <div className="mt-[12px] shrink-0 rounded-lg border border-[var(--hairline)] bg-[var(--surface-soft)] px-[11px] py-[9px]">
    <p className="text-caption font-medium text-[var(--ink)]">
      资料范围
      <span className="ml-1 font-normal text-[var(--stone)]">
        {active === "custom" ? `自定义（${selected?.length ?? 0} 份）` : PRESET_LABEL[active]}
      </span>
    </p>
    {/* 三个等宽分段按钮：点击目标够大，选中态用主色填充，一眼看出现在是哪一档。 */}
    <div role="group" aria-label="资料范围" className="mt-[6px] grid grid-cols-3 gap-[4px]">
      {presets.map((preset) => {
        const on = active === preset.id;
        const unavailable = disabled || preset.disabled || !preset.count;
        return <button key={preset.id} type="button" disabled={unavailable}
          aria-pressed={on} title={preset.disabled ? "你的账户没有科室归属" : preset.count ? preset.hint : "这一档没有资料"}
          onClick={() => apply(preset.id)}
          className={`font-app flex min-h-[44px] flex-col items-center justify-center rounded-md border px-[6px] py-[5px] text-caption transition-colors disabled:cursor-not-allowed disabled:opacity-45 ${on
            ? "border-[var(--primary)] bg-[var(--primary)] text-white"
            : "border-[var(--hairline-strong)] bg-[var(--canvas)] text-[var(--slate)] hover:border-[var(--primary)] hover:text-[var(--primary)]"}`}>
          <span className="font-medium">{PRESET_LABEL[preset.id]}</span>
          <span className={`tabular-nums ${on ? "text-white/80" : "text-[var(--stone)]"}`}>{preset.count} 份</span>
        </button>;
      })}
    </div>
    {/* 部门领导与三员没有科室：领导读全部门、三员读全所，本来就不该按科室圈。 */}
    {mySection ? null : <p className="mt-[5px] text-caption leading-[1.5] text-[var(--stone)]">
      你的账户是部门级（没有科室归属），「科室资料」不适用；用「资料库」即可。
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
