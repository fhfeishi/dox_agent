import { sectionDocumentsUrl } from "../access";
import { Button } from "./ui";

/** 停用科室前的确认：先告诉人还剩多少资料，再给一份带“已停用科室”水印的清单。 */
export function RetireSectionDialog({ departmentId, sectionId, name, documents, busy,
                                      onCancel, onConfirm }: {
  departmentId: string; sectionId: string; name: string; documents: number; busy: boolean;
  onCancel: () => void; onConfirm: () => void;
}) {
  return <div role="dialog" aria-modal="true" aria-label="停用科室"
    className="fixed inset-0 z-[70] grid place-items-center bg-[rgba(31,49,71,.18)] p-4">
    <div className="w-full max-w-[480px] rounded-2xl border border-[var(--hairline)] bg-[var(--canvas)] p-5">
      <h2 className="text-emphasis font-semibold">停用「{name}」？</h2>
      <p className="mt-2 text-body text-[var(--text-2)]">
        该科室有 <b>{documents}</b> 份资料。停用后：
      </p>
      <ul className="mt-2 list-disc space-y-1 pl-5 text-body text-[var(--text-2)]">
        <li>科室成员转入「未分配科室」，等你在用户管理里重新安排；</li>
        <li>资料仍保留，归属不变，之后可以再启用这个科室；</li>
        <li>清单可以先导出，水印会写明「已停用科室」，和日常导出的文件区分开。</li>
      </ul>
      <div className="mt-4 flex flex-wrap justify-end gap-2">
        <Button size="sm" variant="ghost" onClick={onCancel}>取消</Button>
        <a className="inline-flex h-8 items-center rounded-md border border-[var(--hairline-strong)] px-3 text-caption text-[var(--primary)] hover:bg-[var(--primary-soft)]"
          href={sectionDocumentsUrl(departmentId, sectionId)} target="_blank" rel="noreferrer">
          导出资料清单（PDF）
        </a>
        <Button size="sm" variant="primary" disabled={busy} onClick={onConfirm}>确认停用</Button>
      </div>
    </div>
  </div>;
}
