import { useState } from "react";
import { useAccessProfile } from "../useAccessProfile";
import { sectionsOf } from "../accessOrg";
import { fundMetaFromPath } from "../fundMeta";
import { Button } from "./ui";

export type IngestMeta = { section: string; classified: boolean };

/**
 * 入库即录（P2）：上传前确认科室与保密，文件名能解析出的标题/负责人/年份随包带上。
 * 只影响这一批文件；缺的字段留空，之后再补。
 */
export function IngestDialog({ files, onClose, onConfirm }: {
  files: { file: File; path: string }[];
  onClose: () => void;
  onConfirm: (meta: IngestMeta) => void;
}) {
  const profile = useAccessProfile();
  const sections = sectionsOf(profile?.department_id).filter(([id]) => id !== "publicity");
  const [section, setSection] = useState(profile?.section_id ?? sections[0]?.[0] ?? "");
  const [classified, setClassified] = useState(false);

  return <div role="dialog" aria-modal="true" aria-label="资料入库"
    className="fixed inset-0 z-[60] grid place-items-center bg-[rgba(31,49,71,.18)] p-4">
    <div className="w-full max-w-[520px] rounded-2xl border border-[var(--hairline)] bg-[var(--canvas)] p-5">
      <h2 className="text-emphasis font-semibold">资料入库</h2>
      <p className="mt-1 text-caption text-[var(--steel)]">{files.length} 个文件。科室与保密标记会随入库一起写入，不用事后补。</p>

      <ul className="mt-3 max-h-[180px] space-y-1 overflow-y-auto rounded-lg border border-[var(--hairline)] p-2 text-caption">
        {files.slice(0, 8).map(({ file, path }) => {
          const meta = fundMetaFromPath(path || file.name);
          return <li key={path} className="flex flex-wrap items-baseline gap-x-2">
            <span className="min-w-0 flex-1 truncate">{meta?.title || file.name}</span>
            <span className="text-[var(--stone)]">{[meta?.pi, meta && `${meta.yearFrom}–${meta.yearTo}`, meta?.projectNo].filter(Boolean).join(" · ") || "文件名未按约定命名"}</span>
          </li>;
        })}
        {files.length > 8 ? <li className="text-[var(--stone)]">…另有 {files.length - 8} 个</li> : null}
      </ul>

      <label className="mt-4 block text-caption text-[var(--steel)]">所属科室</label>
      <select aria-label="所属科室" className="mt-1 w-full rounded-md border border-[var(--hairline-strong)] px-2 py-1.5 text-body"
        value={section} onChange={(e) => setSection(e.target.value)}>
        {sections.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
      </select>

      <label className="mt-3 flex items-center gap-2 text-body">
        <input type="checkbox" checked={classified} onChange={(e) => setClassified(e.target.checked)} />
        这是保密资料（自动加保密水印，摘要降到登记级）
      </label>

      <div className="mt-5 flex justify-end gap-2">
        <Button size="sm" variant="ghost" onClick={onClose}>取消</Button>
        <Button size="sm" variant="primary" disabled={!section} onClick={() => onConfirm({ section, classified })}>开始入库</Button>
      </div>
    </div>
  </div>;
}
