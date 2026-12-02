import { useEffect, useState } from "react";
import { fetchLabels, saveLabel } from "../access";
import { useAccessProfile } from "../useAccessProfile";
import { Button } from "./ui";

/**
 * 资料整理员的上传即打标（设计 §5）：科室 + 是否保密，两项都必填。
 * 科室默认取处理员自己的科室，改了要留痕；保密默认否但对勾选框必须做一次选择。
 */
export function LabelDialog({ docId, title, onClose, onSaved }: {
  docId: string; title: string; onClose: () => void; onSaved: () => void;
}) {
  const profile = useAccessProfile();
  const [section, setSection] = useState("");
  const [classified, setClassified] = useState(false);
  const [touched, setTouched] = useState(false);
  const [current, setCurrent] = useState<{ section_id: string; classified: boolean } | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!profile) return;
    setSection(profile.section_id ?? "");
    void fetchLabels([docId]).then((labels) => {
      const label = labels[docId];
      if (label) { setSection(label.section_id); setClassified(label.classified); setCurrent(label); }
    }, () => undefined);
  }, [docId, profile]);

  useEffect(() => { setTouched(false); }, [section, classified]);

  const save = async () => {
    if (!profile?.department_id || !section) return;
    setBusy(true); setError("");
    try {
      await saveLabel({ doc_id: docId, department_id: profile.department_id, section_id: section, classified });
      onSaved();
      onClose();
    } catch (cause) {
      setError((cause as Error).message);
    } finally { setBusy(false); }
  };

  const sections = profile?.department_id === "medical"
    ? [["imaging", "影像与形态"], ["signal", "信号与组学"], ["clinical", "临床决策"], ["data", "数据与平台"], ["publicity", "宣传管理科"]]
    : [["perceive", "感知与视觉"], ["learn", "学习与决策"], ["control", "控制与系统"], ["mechanism", "机构与人机"], ["publicity", "宣传管理科"]];

  return <div role="dialog" aria-modal="true" aria-label="标注资料"
    className="fixed inset-0 z-50 grid place-items-center bg-[rgba(31,49,71,.18)] p-4">
    <div className="w-full max-w-[440px] rounded-2xl border border-[var(--hairline)] bg-[var(--canvas)] p-5">
      <h2 className="text-emphasis font-semibold">标注资料</h2>
      <p className="mt-1 truncate text-caption text-[var(--steel)]" title={title}>{title}</p>
      <label className="mt-4 block text-caption text-[var(--steel)]">所属科室</label>
      <select aria-label="所属科室" className="mt-1 w-full rounded-md border border-[var(--hairline-strong)] px-2 py-1.5 text-body"
        value={section} onChange={(e) => setSection(e.target.value)}>
        <option value="">请选择</option>
        {sections.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
      </select>
      <label className="mt-4 flex items-center gap-2 text-body">
        <input type="checkbox" checked={classified} onChange={(e) => { setClassified(e.target.checked); setTouched(true); }} />
        这是保密资料（会加保密水印，摘要降到登记级）
      </label>
      {!touched && !current ? <p className="mt-2 text-caption text-[var(--stone)]">保密默认“否”，请确认一次再保存。</p> : null}
      {error ? <p role="alert" className="mt-2 text-body text-[var(--red)]">{error}</p> : null}
      <div className="mt-5 flex justify-end gap-2">
        <Button size="sm" variant="ghost" onClick={onClose}>取消</Button>
        <Button size="sm" variant="primary" disabled={busy || !section || (!touched && !current)} onClick={() => void save()}>保存标注</Button>
      </div>
    </div>
  </div>;
}
