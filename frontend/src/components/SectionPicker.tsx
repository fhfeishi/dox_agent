import type { LineageSection } from "../projects";

export function SectionPicker({ sections, value, onChange }: { sections: LineageSection[]; value: string; onChange: (id: string) => void }) {
  if (sections.length < 2) return null;
  return <label className="flex items-center gap-2 text-body text-[var(--steel)]">科室
    <select aria-label="选择科室" value={value} onChange={(e) => onChange(e.target.value)}
      className="rounded-lg border border-[var(--hairline-strong)] bg-[var(--canvas)] px-2 py-1 text-body text-[var(--ink)]">
      <option value="">全部科室（汇总）</option>
      {sections.map((section) => <option key={section.section_id} value={section.section_id}>{section.name} · {section.items} 条</option>)}
    </select>
  </label>;
}
