import { useEffect, useState } from "react";
import { DEPARTMENTS } from "../accessOrg";
import { MoveUserDialog } from "./MoveUserDialog";
import { GrantLedger } from "./GrantLedger";
import { ModelSettingsPanel } from "./ModelSettings";
import { RetireSectionDialog } from "./RetireSectionDialog";
import { createPortal } from "react-dom";
import {
  DEFAULT_WATERMARK_STYLE, WATERMARK_FONTS, WATERMARK_SHADES, addDepartment, addSection,
  createAccountFull, decideRequest, deleteAccount, downloadAuditPdf, fetchAccountRows, fetchAudit,
  fetchBrief, fetchOrg, fetchRequests, fetchWatermark, patchAccount, patchSection, renameDepartment,
  saveWatermark, watermarkPreviewUrl, type AccessProfile, type AccessRequest, type AccountRow,
  type AuditEvent, type DocBrief, type OrgDepartment, type SectionSpec, type WatermarkConfig,
} from "../access";
import { Button, Pill } from "./ui";

const TABS = { sys: "系统管理", aut: "授权管理", saf: "安全审计" } as const;

const TEMPLATES = [
  { id: "chief", label: "大领导", post: "chief", publicity: false },
  { id: "leader", label: "部门领导", post: "leader", publicity: false },
  { id: "publicity", label: "科室成员-宣传管理", post: "member", publicity: true },
  { id: "member", label: "科室成员-技术向", post: "member", publicity: false },
  { id: "handler", label: "科室成员-资料管理", post: "handler", publicity: false },
] as const;

const time = (value: number) => new Date(value * 1000).toLocaleString("zh-CN", { hour12: false });
const input = "rounded-md border border-[var(--hairline-strong)] bg-[var(--canvas)] px-2 py-1 text-caption";

function RequestBriefs({ docIds }: { docIds: string[] }) {
  const [briefs, setBriefs] = useState<DocBrief[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const load = async () => {
    setBusy(true); setError("");
    try {
      setBriefs(await Promise.all(docIds.map((id) => fetchBrief(id).catch(() => null)))
        .then((items) => items.filter((item): item is DocBrief => item !== null)));
    } catch (cause) { setError((cause as Error).message); } finally { setBusy(false); }
  };
  if (!briefs) return <button type="button" disabled={busy} onClick={() => void load()}
    className="text-caption text-[var(--link)] hover:underline">{busy ? "正在读取…" : `查看 ${docIds.length} 份资料的说明`}</button>;
  return <ul className="space-y-2">
    {briefs.map((brief) => <li key={brief.doc_id} className="rounded-lg border border-[var(--hairline)] bg-[var(--surface-soft)] px-3 py-2">
      <p className="text-body font-medium text-[var(--ink)]">{brief.title}</p>
      <p className="text-caption text-[var(--steel)]">
        {[brief.pi, brief.year_from && `${brief.year_from}–${brief.year_to ?? ""}`, brief.tech_field.join(" / ")]
          .filter(Boolean).join(" · ") || "未解析出负责人与年份"}
      </p>
      {brief.abstract ? <p className="mt-1 text-caption text-[var(--text-2)]">{brief.abstract}</p> : null}
    </li>)}
    {error ? <li className="text-caption text-[var(--red)]">{error}</li> : null}
  </ul>;
}

export function AccessAdmin({ profile, onClose }: { profile: AccessProfile; onClose: () => void }) {
  const role = profile.admin_role;
  const tab = role ? TABS[role] : "系统管理";
  const [requests, setRequests] = useState<AccessRequest[]>([]);
  const [accounts, setAccounts] = useState<AccountRow[]>([]);
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [draft, setDraft] = useState({ username: "", password: "123456", template: "member", department: "robot", section: "perceive" });
  const [section, setSection] = useState<"users" | "admins" | "org" | "mark" | "models">("users");
  const [mark, setMark] = useState<WatermarkConfig>({
    page: true, template: "{部门}-{科室}-{账户}", style: { ...DEFAULT_WATERMARK_STYLE },
    grant: { enabled: true, date_format: "%Y.%m.%d", separator: " · " },
    classified: { text: "保密", color: [190, 60, 50], scale: 2.4, alpha: 0.1, angle_offset: 15 } });
  const [previewSecret, setPreviewSecret] = useState(false);
  const [previewSample, setPreviewSample] = useState(false);
  const [previewGrant, setPreviewGrant] = useState(false);
  const [previewKey, setPreviewKey] = useState(0);
  const [org, setOrg] = useState<OrgDepartment[]>([]);
  const [moving, setMoving] = useState<AccountRow | null>(null);
  const [retiring, setRetiring] = useState<{ departmentId: string; sectionId: string; name: string; documents: number } | null>(null);
  const [filter, setFilter] = useState("");

  const run = async (action: () => Promise<void>) => {
    setError(""); setNotice("");
    try { await action(); } catch (cause) { setError((cause as Error).message); }
  };

  const reload = async () => {
    if (role === "aut") setRequests((await fetchRequests("pending")).requests);
    if (role === "saf") setEvents((await fetchAudit(200)).events);
    if (role === "sys") {
      setAccounts((await fetchAccountRows()).accounts);
      setOrg((await fetchOrg()).departments);
      setMark(await fetchWatermark());
    }
  };

  useEffect(() => { void run(reload); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [role]);

  useEffect(() => {
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); };
    document.addEventListener("keydown", escape);
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.removeEventListener("keydown", escape); document.body.style.overflow = previous; };
  }, [onClose]);

  const create = () => void run(async () => {
    const template = TEMPLATES.find((item) => item.id === draft.template) ?? TEMPLATES[2];
    await createAccountFull({
      username: draft.username.trim(),
      password: draft.password,
      account_class: "business",
      post: template.post,
      department_id: template.post === "chief" ? null : draft.department,
      section_id: template.post === "chief" ? null
        : template.post === "leader" ? null : template.publicity ? "publicity" : draft.section,
    });
    setDraft({ ...draft, username: "" });
    setNotice(`已创建 ${draft.username}`);
    await reload();
  });

  const toggle = (row: AccountRow) => void run(async () => {
    await patchAccount(row.username, { disabled: !row.disabled });
    setNotice(row.disabled ? `已启用 ${row.username}` : `已停用 ${row.username}，会话立即失效`);
    await reload();
  });

  const reset = (row: AccountRow) => {
    const password = window.prompt(`为 ${row.username} 设置新口令（至少 4 位）`, "123456");
    if (!password) return;
    void run(async () => {
      await patchAccount(row.username, { password });
      setNotice(`已重置 ${row.username} 的口令`);
    });
  };

  const decide = (id: string, approve: boolean) => void run(async () => {
    await decideRequest(id, approve, approve ? "同意" : "范围不符");
    setNotice(approve ? "已开通，申请人收到通知" : "已驳回");
    await reload();
  });

  const remove = (row: AccountRow) => {
    if (!window.confirm(`删除账户「${row.username}」？该账户的会话会立即失效，历史记录保留。`)) return;
    void run(async () => {
      await deleteAccount(row.username);
      setNotice(`已删除 ${row.username}`);
      await reload();
    });
  };

  const exportAudit = () => void run(async () => {
    const url = URL.createObjectURL(await downloadAuditPdf());
    const link = document.createElement("a");
    link.href = url; link.download = `audit-${new Date().toISOString().slice(0, 10)}.pdf`; link.click();
    URL.revokeObjectURL(url);
  });

  const shownEvents = filter ? events.filter((event) => event.action.includes(filter) || event.actor.includes(filter)) : events;
  const docGroups = (item: AccessRequest) => {
    const counts = new Map<string, number>();
    for (const doc of item.docs ?? []) {
      const key = `${doc.department} / ${doc.section}`;
      counts.set(key, (counts.get(key) ?? 0) + 1);
    }
    if (!counts.size) return <span className="text-[var(--steel)]">{item.doc_ids.length} 份（未标注归属）</span>;
    return <ul className="flex flex-wrap gap-x-3 gap-y-1">
      {[...counts].map(([key, count]) => <li key={key}>{key}<span className="ml-1 text-caption text-[var(--steel)]">{count} 份</span></li>)}
    </ul>;
  };
  const sections = DEPARTMENTS.find((item) => item.id === draft.department)?.sections ?? [];
  const template = TEMPLATES.find((item) => item.id === draft.template) ?? TEMPLATES[2];
  const admins = accounts.filter((row) => row.class === "admin");
  const users = accounts.filter((row) => row.class !== "admin");
  const unassigned = accounts.filter((row) => row.class !== "admin"
    && row.post !== "leader" && row.post !== "chief" && !row.section_id);

  return createPortal(<div role="dialog" aria-modal="true" aria-label={tab}
    className="fixed inset-0 z-[60] flex flex-col bg-[var(--canvas)]">
    <header className="flex min-h-[56px] shrink-0 flex-wrap items-center gap-x-3 gap-y-2 border-b border-[var(--hairline)] px-3 py-2 sm:px-5">
      <Button size="sm" variant="outline" onClick={onClose} aria-label="返回上一级">
        ← 返回
      </Button>
      <h1 className="text-emphasis font-semibold">{tab}</h1>
      <span className="hidden text-caption text-[var(--steel)] sm:inline">{profile.username} · {profile.admin_label}</span>
      <span className="min-w-2 flex-1" />
      {role === "saf" ? <Button size="sm" variant="outline" onClick={exportAudit}>导出 PDF</Button> : null}
      <Button size="sm" variant="ghost" onClick={onClose} aria-label="关闭管理台">关闭 ✕</Button>
    </header>
    {error || notice ? <div className="mx-auto w-full max-w-[1100px] px-5 pt-2">
      {error ? <p role="alert" className="rounded-lg bg-[var(--primary-soft-2)] px-3 py-2 text-body text-[var(--red)]">{error}</p> : null}
      {notice ? <p role="status" className="rounded-lg bg-[var(--primary-soft)] px-3 py-2 text-body text-[var(--ok-fg)]">{notice}</p> : null}
    </div> : null}
    <main className="min-h-0 flex-1 overflow-auto px-5 py-4">
      {role === "sys" ? <section className="mx-auto max-w-[1100px] space-y-4">
        <div className="flex items-center gap-2">
          {([["users", "用户管理"], ["admins", "管理员账户"], ["org", "组织管理"],
             ["mark", "水印设置"], ["models", "模型接入"]] as const).map(([id, label]) =>
            <Button key={id} size="sm" variant={section === id ? "primary" : "outline"} onClick={() => setSection(id)}>{label}</Button>)}
        </div>

        {section === "users" ? <>
          <div className="rounded-xl border border-[var(--hairline)] p-4">
            <h2 className="mb-2 text-body font-semibold">新建用户</h2>
            <div className="flex flex-wrap items-center gap-2">
              <select aria-label="模板" className={input} value={draft.template}
                onChange={(e) => setDraft({ ...draft, template: e.target.value })}>
                {TEMPLATES.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
              </select>
              <input aria-label="账户名" className={input} placeholder="账户名（可用中文）" value={draft.username}
                onChange={(e) => setDraft({ ...draft, username: e.target.value })} />
              <input aria-label="初始密码" className={input} value={draft.password}
                onChange={(e) => setDraft({ ...draft, password: e.target.value })} />
              {template.post === "chief"
                ? <span className="rounded-md border border-[var(--hairline)] px-2 py-1 text-caption text-[var(--steel)]">所级，不划部门与科室</span>
                : <select aria-label="部门" className={input} value={draft.department}
                    onChange={(e) => setDraft({ ...draft, department: e.target.value, section: DEPARTMENTS.find((d) => d.id === e.target.value)!.sections[0][0] })}>
                    {DEPARTMENTS.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
                  </select>}
              {/* 部门领导是部门级，不划科室（设计 §9.0，2026-12-04）；宣传管理固定宣传科；
                  其余岗位要选具体科室。大领导没有科室这一栏。 */}
              {template.post === "chief"
                ? null
                : template.post === "leader"
                ? <span className="rounded-md border border-[var(--hairline)] px-2 py-1 text-caption text-[var(--steel)]">部门级，不划科室</span>
                : template.publicity
                ? <span className="rounded-md border border-[var(--hairline)] px-2 py-1 text-caption text-[var(--steel)]">科室固定为宣传管理科</span>
                : <select aria-label="科室" className={input} value={draft.section}
                    onChange={(e) => setDraft({ ...draft, section: e.target.value })}>
                    {sections.filter(([id]) => id !== "publicity").map(([id, name]) => <option key={id} value={id}>{name}</option>)}
                  </select>}
              <Button size="sm" variant="primary" disabled={!draft.username.trim()} onClick={create}>创建</Button>
            </div>
            <p className="mt-2 text-caption text-[var(--steel)]">
              建号不审批，但会留下 account_create 事件。账户名可以是中文。
            </p>
          </div>
          <table className="w-full text-body">
            <thead><tr className="text-left text-caption text-[var(--steel)]">
              <th className="py-2">账户</th><th>岗位</th><th>部门</th><th>科室</th><th>状态</th><th /></tr></thead>
            <tbody>{users.map((row) => <tr key={row.username} className="border-t border-[var(--hairline-soft)]">
              <td className="py-2">{row.username}</td>
              <td>{row.type_label || row.post_label || "—"}</td>
              <td>{row.department || "—"}</td>
              {/* 部门领导不挂科室，这一格写「—」：他确实不属于任何科室。 */}
              <td>{row.section || "—"}</td>
              <td>{row.disabled ? <Pill tone="rose">已停用</Pill> : <Pill tone="mint">正常</Pill>}</td>
              <td className="space-x-2 whitespace-nowrap text-right">
                <button className="text-caption text-[var(--link)] hover:underline" onClick={() => reset(row)}>重置密码</button>
                <button className="text-caption text-[var(--link)] hover:underline" onClick={() => toggle(row)}>
                  {row.disabled ? "启用" : "停用"}
                </button>
                <button className="text-caption text-[var(--danger-fg)] hover:underline" onClick={() => remove(row)}>删除</button>
              </td></tr>)}
            {!users.length ? <tr><td colSpan={6} className="py-3 text-caption text-[var(--steel)]">还没有业务账户。</td></tr> : null}
            </tbody>
          </table>
          {unassigned.length ? <div className="rounded-xl border border-[var(--warn-line)] bg-[var(--warn-bg)] p-4">
            <h2 className="mb-1 text-body font-semibold text-[var(--warn-fg)]">未分配科室成员（{unassigned.length}）</h2>
            <p className="mb-2 text-caption text-[var(--text-2)]">
              这些业务账户没有科室归属，通常是原科室已停用。账户与历史保留，用「调岗」安排到新的科室后即从此处消失。
              部门领导与大领导不在此列——前者是部门级、后者是所级，本来就没有科室。
            </p>
            <ul className="divide-y divide-[var(--hairline-soft)]">
              {unassigned.map((row) => <li key={row.username} className="flex items-center gap-2 py-1.5 text-body">
                <span>{row.username}</span>
                <span className="text-caption text-[var(--steel)]">{row.department || "无部门"} · {row.type_label}</span>
                <span className="flex-1" />
                <button className="text-caption text-[var(--link)] hover:underline" onClick={() => setMoving(row)}>调岗</button>
              </li>)}
            </ul>
          </div> : null}
        </> : null}

        {section === "mark" ? <div className="mx-auto max-w-[1080px] space-y-4">
          <div className="grid gap-4 lg:grid-cols-[minmax(0,420px)_minmax(0,1fr)]">
            <div className="space-y-4">
              <div className="rounded-xl border border-[var(--hairline)] p-4">
                <h2 className="text-body font-semibold">个人水印</h2>
                <p className="mt-1 text-caption text-[var(--steel)]">
                  每一份导出物都有这一层，无条件加。直接写中文即可；想带上谁、哪个科室，就用下面四个词占位。
                </p>
                <input aria-label="水印模板" className={input + " mt-2 w-full"} value={mark.template}
                  onChange={(e) => setMark({ ...mark, template: e.target.value })} />
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {["{部门}", "{科室}", "{账户}", "{日期}"].map((token) =>
                    <button key={token} type="button"
                      className="rounded-md border border-[var(--hairline-strong)] px-2 py-0.5 text-caption text-[var(--primary)] hover:bg-[var(--primary-soft)]"
                      onClick={() => setMark({ ...mark, template: mark.template + token })}>{token}</button>)}
                  <button type="button" className="rounded-md px-2 py-0.5 text-caption text-[var(--steel)] hover:underline"
                    onClick={() => setMark({ ...mark, template: "内部资料 · 禁止外传" })}>改成固定文字</button>
                </div>
                <p className="mt-2 text-caption text-[var(--stone)]">
                  {/* 2026-12-04：这里原来把 {profile.username} 当成字面文本显示，界面上真的出现
                      「{profile.username}」六个字符。现在按当前管理员的身份把模板展开一遍。 */}
                  例：<code>{"{部门}-{科室}-{账户}"}</code> →{" "}
                  <code>{mark.template
                    .replaceAll("{部门}", profile.department || "未分配部门")
                    .replaceAll("{科室}", profile.section || "部门级")
                    .replaceAll("{账户}", profile.username)
                    .replaceAll("{日期}", new Date().toLocaleDateString("zh-CN"))}</code>
                </p>
              </div>

              <div className="rounded-xl border border-[var(--hairline)] p-4">
                <h2 className="text-body font-semibold">查阅水印</h2>
                <p className="mt-1 text-caption text-[var(--steel)]">
                  内容含「申请查阅」的资料时，整份升级为带授权起止的水印。按「是否含」升级，不按比例。
                </p>
                <label className="mt-2 flex items-center gap-2 text-caption">
                  <input type="checkbox" className="accent-[var(--primary)]" checked={mark.grant.enabled}
                    onChange={(e) => setMark({ ...mark, grant: { ...mark.grant, enabled: e.target.checked } })} />
                  在身份后面附上授权起止
                </label>
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <label className="text-caption text-[var(--steel)]">日期格式</label>
                  <select aria-label="查阅水印日期格式" className={input} value={mark.grant.date_format}
                    disabled={!mark.grant.enabled}
                    onChange={(e) => setMark({ ...mark, grant: { ...mark.grant, date_format: e.target.value } })}>
                    <option value="%Y.%m.%d">2026.12.03</option>
                    <option value="%Y-%m-%d">2026-12-03</option>
                    <option value="%Y%m%d">20261203</option>
                  </select>
                  <label className="text-caption text-[var(--steel)]">分隔符</label>
                  <input aria-label="查阅水印分隔符" className={input + " w-16"} value={mark.grant.separator}
                    disabled={!mark.grant.enabled}
                    onChange={(e) => setMark({ ...mark, grant: { ...mark.grant, separator: e.target.value } })} />
                </div>
              </div>

              <div className="rounded-xl border border-[var(--hairline)] p-4">
                <h2 className="text-body font-semibold">保密水印</h2>
                <p className="mt-1 text-caption text-[var(--steel)]">
                  内容含保密资料时加这一层，与身份层同字体、同角度，颜色更醒目、字号更大。
                </p>
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <label className="text-caption text-[var(--steel)]">文案</label>
                  <input aria-label="保密水印文案" className={input + " w-24"} value={mark.classified.text}
                    onChange={(e) => setMark({ ...mark, classified: { ...mark.classified, text: e.target.value } })} />
                  <label className="text-caption text-[var(--steel)]">字号倍数</label>
                  <input aria-label="保密水印字号倍数" type="number" step="0.1" min="1" max="6"
                    className={input + " w-16"} value={mark.classified.scale}
                    onChange={(e) => setMark({ ...mark, classified: { ...mark.classified, scale: Number(e.target.value) } })} />
                  <label className="text-caption text-[var(--steel)]">颜色</label>
                  <input aria-label="保密水印颜色" type="color"
                    className="h-7 w-10 rounded border border-[var(--hairline)]"
                    value={`#${mark.classified.color.map((part) => part.toString(16).padStart(2, "0")).join("")}`}
                    onChange={(e) => {
                      const hex = e.target.value;
                      setMark({ ...mark, classified: { ...mark.classified,
                        color: [parseInt(hex.slice(1, 3), 16), parseInt(hex.slice(3, 5), 16), parseInt(hex.slice(5, 7), 16)] } });
                    }} />
                </div>
              </div>

              <div className="rounded-xl border border-[var(--hairline)] p-4">
                <h2 className="text-body font-semibold">看起来什么样</h2>

                <div className="mt-3 space-y-3">
                  <div>
                    <div className="flex items-baseline gap-2">
                      <span className="text-caption text-[var(--ink)]">字体</span>
                      <span className="text-caption text-[var(--stone)]">宋体更正式，黑体更清楚</span>
                    </div>
                    <div className="mt-1.5 grid grid-cols-2 gap-1.5">
                      {WATERMARK_FONTS.map((item) =>
                        <button key={item.id} type="button" aria-pressed={mark.style.font === item.id}
                          onClick={() => setMark({ ...mark, style: { ...mark.style, font: item.id } })}
                          className={"rounded-lg border px-2 py-1.5 text-left text-caption transition-colors " +
                            (mark.style.font === item.id
                              ? "border-[var(--primary)] bg-[var(--primary-soft)] text-[var(--primary)]"
                              : "border-[var(--hairline)] text-[var(--text-2)] hover:bg-[var(--surface)]")}>
                          <b className="block text-body" style={{ fontFamily: item.id === "song" ? "serif" : "sans-serif" }}>
                            {item.label}</b>
                          <span className="text-[var(--stone)]">{item.hint}</span>
                        </button>)}
                    </div>
                  </div>

                  <div>
                    <div className="flex items-baseline gap-2">
                      <span className="text-caption text-[var(--ink)]">字号</span>
                      <b className="text-caption text-[var(--primary)]">{mark.style.size} pt</b>
                      <span className="flex-1" />
                      <span className="text-caption text-[var(--stone)]">小 → 大</span>
                    </div>
                    <input type="range" aria-label="字号" min={6} max={48} step={1}
                      value={mark.style.size}
                      onChange={(e) => setMark({ ...mark, style: { ...mark.style, size: Number(e.target.value) } })}
                      className="mt-1 w-full accent-[var(--primary)]" />
                    <div className="mt-1 flex gap-1">
                      {[8, 12, 18, 28].map((preset) =>
                        <button key={preset} type="button"
                          onClick={() => setMark({ ...mark, style: { ...mark.style, size: preset } })}
                          className="rounded-md border border-[var(--hairline)] px-1.5 py-0.5 text-caption text-[var(--steel)] hover:bg-[var(--surface)]">
                          {preset} pt</button>)}
                    </div>
                  </div>

                  <div>
                    <div className="flex items-baseline gap-2">
                      <span className="text-caption text-[var(--ink)]">角度</span>
                      <b className="text-caption text-[var(--primary)]">{mark.style.angle}°</b>
                      <span className="flex-1" />
                      <span className="text-caption text-[var(--stone)]">水平 → 竖排</span>
                    </div>
                    <input type="range" aria-label="角度" min={0} max={90} step={5}
                      value={mark.style.angle}
                      onChange={(e) => setMark({ ...mark, style: { ...mark.style, angle: Number(e.target.value) } })}
                      className="mt-1 w-full accent-[var(--primary)]" />
                    <div className="mt-1 flex gap-1">
                      {[0, 30, 45, 90].map((preset) =>
                        <button key={preset} type="button"
                          onClick={() => setMark({ ...mark, style: { ...mark.style, angle: preset } })}
                          className="rounded-md border border-[var(--hairline)] px-1.5 py-0.5 text-caption text-[var(--steel)] hover:bg-[var(--surface)]">
                          {preset}°</button>)}
                    </div>
                  </div>

                  <div>
                    <div className="flex items-baseline gap-2">
                      <span className="text-caption text-[var(--ink)]">深浅</span>
                      <span className="text-caption text-[var(--stone)]">越深越难抹掉，也越影响阅读</span>
                    </div>
                    <div className="mt-1.5 grid grid-cols-4 gap-1.5">
                      {WATERMARK_SHADES.map((item) =>
                        <button key={item.id} type="button" aria-pressed={mark.style.shade === item.id}
                          onClick={() => setMark({ ...mark, style: { ...mark.style, shade: item.id } })}
                          className={"flex items-center gap-1.5 rounded-lg border px-2 py-1.5 text-caption transition-colors " +
                            (mark.style.shade === item.id
                              ? "border-[var(--primary)] bg-[var(--primary-soft)] text-[var(--primary)]"
                              : "border-[var(--hairline)] text-[var(--text-2)] hover:bg-[var(--surface)]")}>
                          <span className="size-3 shrink-0 rounded-full border border-[var(--hairline)]"
                            style={{ background: item.swatch }} />
                          {item.label}
                        </button>)}
                    </div>
                  </div>

                  <div>
                    <div className="flex items-baseline gap-2">
                      <span className="text-caption text-[var(--ink)]">疏密</span>
                      <b className="text-caption text-[var(--primary)]">{mark.style.gap.toFixed(1)}×</b>
                      <span className="flex-1" />
                      <span className="text-caption text-[var(--stone)]">密 → 疏</span>
                    </div>
                    <input type="range" aria-label="疏密" min={0.6} max={3} step={0.1}
                      value={mark.style.gap}
                      onChange={(e) => setMark({ ...mark, style: { ...mark.style, gap: Number(e.target.value) } })}
                      className="mt-1 w-full accent-[var(--primary)]" />
                  </div>
                </div>

                <button type="button"
                  className="mt-3 text-caption text-[var(--steel)] hover:underline"
                  onClick={() => setMark({ ...mark, style: { ...DEFAULT_WATERMARK_STYLE } })}>
                  恢复默认（黑体 12pt · 30° · 灰色 · 1.0×）
                </button>
              </div>

              <div className="rounded-xl border border-[var(--hairline)] p-4">
                <h2 className="text-body font-semibold">哪些地方带水印</h2>
                <ul className="mt-2 space-y-1.5 text-caption">
                  {[["下载原文", "PDF 直接叠加；Markdown / TXT / Word 转成带水印 PDF"],
                    ["报告导出", "PDF，含来源附录"],
                    ["审计导出", "PDF 表格"],
                    ["页图预览", "在线阅读时的每页图片"]].map(([name, hint]) =>
                    <li key={name} className="flex gap-2">
                      <span className="w-[68px] shrink-0 text-[var(--ink)]">{name}</span>
                      <span className="text-[var(--steel)]">{hint}</span>
                    </li>)}
                </ul>
                <label className="mt-3 flex items-center gap-2 text-caption">
                  <input type="checkbox" checked={mark.page}
                    onChange={(e) => setMark({ ...mark, page: e.target.checked })} />
                  在线阅读也加（关闭只影响预览，下载仍带水印）
                </label>
                <label className="mt-2 flex items-center gap-2 text-caption">
                  <input type="checkbox" checked={previewSecret}
                    onChange={(e) => setPreviewSecret(e.target.checked)} />
                  预览保密资料的「保密」大字效果
                </label>
                {/* 2026-12-07：三层各有自己的开关，想看哪层就勾哪层。 */}
                <label className="mt-1 flex items-center gap-1.5 text-caption text-[var(--steel)]">
                  <input type="checkbox" checked={previewGrant}
                    onChange={(e) => setPreviewGrant(e.target.checked)} />
                  预览查阅水印（带 30 天示例授权期）
                </label>
                {/* 2026-12-04：预览默认用当前管理员本人，看到的就是「自己那份」水印；
                    三员是「全所-账户」，想看部门科室的效果就勾这个换成示例成员。 */}
                <label className="mt-1 flex items-center gap-1.5 text-caption text-[var(--steel)]">
                  <input type="checkbox" checked={previewSample}
                    onChange={(e) => setPreviewSample(e.target.checked)} />
                  换成示例科室成员（看部门-科室的效果）
                </label>
              </div>

              <div className="flex items-center justify-end gap-2">
                <Button size="sm" variant="ghost" onClick={() => void run(async () => {
                  setMark(await fetchWatermark());
                  setNotice("已放弃未保存的改动");
                })}>放弃改动</Button>
                <Button size="sm" variant="primary" onClick={() => void run(async () => {
                  setMark(await saveWatermark(mark)); setNotice("水印设置已保存，全系统生效");
                })}>保存设置</Button>
              </div>
            </div>

            <div className="lg:sticky lg:top-0 lg:self-start">
              <div className="rounded-xl border border-[var(--hairline)] p-4">
                <div className="flex items-center gap-2">
                  <h2 className="text-body font-semibold">效果预览</h2>
                  <span className="text-caption text-[var(--steel)]">A4 样张 · 真实 PDF 加水印后渲染</span>
                  <span className="flex-1" />
                  <button type="button" className="text-caption text-[var(--link)] hover:underline"
                    onClick={() => setPreviewKey((value) => value + 1)}>刷新</button>
                </div>
                <img key={previewKey} alt="水印效果预览"
                  src={watermarkPreviewUrl(mark.template, previewSecret, mark.style,
                    { sample: previewSample, grant: previewGrant,
                      classifiedText: mark.classified.text, classifiedScale: mark.classified.scale })}
                  className="mt-3 w-full rounded-lg border border-[var(--hairline)]" />
                <p className="mt-2 text-caption text-[var(--stone)]">
                  这是服务端拿一张 A4 样张真的加了一遍水印再渲染的图，不是示意图；保存后下载、报告、审计都按这套设置。
                </p>
              </div>
            </div>
          </div>
        </div> : null}

        {section === "models" ? <div className="mx-auto max-w-[820px]">
          <ModelSettingsPanel onNotice={setNotice} />
        </div> : null}

        {section === "org" ? <div className="space-y-4">
          <div className="rounded-xl border border-[var(--hairline)] p-4">
            <h2 className="mb-2 text-body font-semibold">新增部门</h2>
            <p className="mb-2 text-caption text-[var(--steel)]">
              部门与资料库 1:1；资料库必须是磁盘上已存在的目录。科室名一次填齐——写进标签后改名只改显示、
              不改历史；留空则建 4 个技术科室和 1 个宣传管理科。最后一个按宣传管理科处理。
            </p>
            <div className="flex flex-wrap gap-2">
              <input aria-label="部门名称" placeholder="部门名称" className={input} id="new-dept-name" />
              <input aria-label="资料库名称" placeholder="资料库名称" className={input} id="new-dept-corpus" />
              <input aria-label="科室名称" placeholder="科室名称（用、分隔，可留空）" className={input + " min-w-[240px]"} id="new-dept-sections" />
              <Button size="sm" variant="primary" onClick={() => {
                const name = (document.getElementById("new-dept-name") as HTMLInputElement).value.trim();
                const corpus = (document.getElementById("new-dept-corpus") as HTMLInputElement).value.trim();
                const raw = (document.getElementById("new-dept-sections") as HTMLInputElement).value;
                if (!name || !corpus) return;
                const names = raw.split(/[、,，]/).map((item) => item.trim()).filter(Boolean);
                const sections: SectionSpec[] = names.map((item, index) => ({
                  name: item, type: index === names.length - 1 ? "publicity" : "tech" }));
                void run(async () => {
                  await addDepartment(name, corpus, sections);
                  setNotice(`已新增部门 ${name}：新科室需要重新上传并标记资料，已有资料仍按原标签判定`);
                  await reload();
                });
              }}>新增</Button>
            </div>
          </div>
          {org.map((department) => <div key={department.id} className="rounded-xl border border-[var(--hairline)] p-4">
            <div className="flex flex-wrap items-center gap-2">
              <b>{department.name}</b>
              <span className="text-caption text-[var(--steel)]">{department.corpus_name || "未绑定资料库"}</span>
              <span className="flex-1" />
              <button className="text-caption text-[var(--link)] hover:underline" onClick={() => {
                const name = window.prompt("新的部门名称", department.name);
                if (name) void run(async () => { await renameDepartment(department.id, name); await reload(); });
              }}>改名</button>
            </div>
            <ul className="mt-2 divide-y divide-[var(--hairline-soft)]">
              {department.sections.map((item) => <li key={item.id} className="flex items-center gap-2 py-1.5 text-body">
                <span className={item.active ? "" : "text-[var(--stone)] line-through"}>{item.name}</span>
                <span className="text-caption text-[var(--steel)]">{item.type === "publicity" ? "宣传" : "技术"}</span>
                <span className="flex-1" />
                <button className="text-caption text-[var(--link)] hover:underline" onClick={() => {
                  const name = window.prompt("新的科室名称", item.name);
                  if (name) void run(async () => { await patchSection(item.id, { name }); await reload(); });
                }}>改名</button>
                <button className="text-caption text-[var(--link)] hover:underline" onClick={() => {
                  if (item.active) {
                    setRetiring({ departmentId: department.id, sectionId: item.id,
                                  name: item.name, documents: item.documents });
                    return;
                  }
                  void run(async () => {
                    await patchSection(item.id, { active: true, department_id: department.id });
                    setNotice(`已启用 ${item.name}`);
                    await reload();
                  });
                }}>{item.active ? "停用" : "启用"}</button>
              </li>)}
            </ul>
            <button className="mt-2 text-caption text-[var(--link)] hover:underline" onClick={() => {
              const name = window.prompt("新科室名称");
              if (name) void run(async () => { await addSection(department.id, name); await reload(); });
            }}>+ 新增科室</button>
          </div>)}
        </div> : null}

        {section === "admins" ? <div className="space-y-3">
          <p className="text-caption text-[var(--steel)]">
            系统管理员、授权管理员、安全审计员是部署时创建的初始账户，不可删除、不可停用，也不能在界面新建。
          </p>
          <table className="w-full text-body">
            <thead><tr className="text-left text-caption text-[var(--steel)]">
              <th className="py-2">账户</th><th>角色</th><th>状态</th></tr></thead>
            <tbody>{admins.map((row) => <tr key={row.username} className="border-t border-[var(--hairline-soft)]">
              <td className="py-2">{row.username}</td><td>{row.admin_label}</td>
              <td>{row.disabled ? <Pill tone="rose">已停用</Pill> : <Pill tone="mint">正常</Pill>}</td></tr>)}</tbody>
          </table>
        </div> : null}
      </section> : null}

      {role === "aut" ? <section className="mx-auto max-w-[900px] space-y-3">
        <div className="flex items-center gap-2">
          <h2 className="text-body font-semibold">待审批</h2>
          <span className="text-caption text-[var(--steel)]">{requests.length} 条</span>
        </div>
        {requests.length === 0 ? <p className="text-body text-[var(--steel)]">没有待审批的申请。</p> : null}
        {requests.map((item) => <article key={item.id} className="rounded-xl border border-[var(--hairline)] p-4">
          <div className="flex flex-wrap items-center gap-2">
            <b className="text-emphasis">{item.requester}</b>
            <span className="text-caption text-[var(--steel)]">
              {[item.requester_department, item.requester_section, item.requester_post].filter(Boolean).join(" · ")}
            </span>
            <Pill tone={item.kind === "secret" ? "rose" : "lav"}>{item.kind === "secret" ? "保密资料" : "普通资料"}</Pill>
            <span className="flex-1" />
            <span className="text-caption text-[var(--steel)]">申请 {item.days} 天 · {time(item.created_at)}</span>
          </div>
          <dl className="mt-3 grid grid-cols-[5em_minmax(0,1fr)] gap-x-3 gap-y-1 text-body">
            <dt className="text-caption text-[var(--steel)]">资料归属</dt>
            <dd>{docGroups(item)}</dd>
            <dt className="text-caption text-[var(--steel)]">资料说明</dt>
            <dd><RequestBriefs docIds={item.doc_ids} /></dd>
            <dt className="text-caption text-[var(--steel)]">事由</dt>
            <dd className="text-[var(--text-2)]">{item.reason || item.note || "（未填写事由）"}</dd>
          </dl>
          <div className="mt-3 flex justify-end gap-2">
            <Button size="sm" variant="outline" onClick={() => decide(item.id, false)}>驳回</Button>
            <Button size="sm" variant="primary" onClick={() => decide(item.id, true)}>通过</Button>
          </div>
        </article>)}
      </section> : null}

      {role === "aut" ? <section className="mx-auto mt-6 max-w-[1000px] space-y-3">
        <div className="flex items-center gap-2">
          <h2 className="text-body font-semibold">资料查阅授权清单</h2>
          <span className="text-caption text-[var(--steel)]">谁在读哪份资料、还剩几天；可提前收回，收回即时生效</span>
        </div>
        <GrantLedger onNotice={setNotice} />
      </section> : null}

      {role === "saf" ? <section className="mx-auto max-w-[1100px]">
        <div className="mb-2 flex items-center gap-2">
          <input aria-label="筛选" className={input} placeholder="按动作或账户筛选" value={filter}
            onChange={(e) => setFilter(e.target.value)} />
          <span className="text-caption text-[var(--steel)]">{shownEvents.length} 条</span>
        </div>
        <table className="w-full text-caption">
          <thead><tr className="text-left text-[var(--steel)]">
            <th className="py-2">时间</th><th>操作人</th><th>动作</th><th>对象</th><th>结果</th></tr></thead>
          <tbody>{shownEvents.map((event) => <tr key={event.seq} className="border-t border-[var(--hairline-soft)]">
            <td className="py-1.5 whitespace-nowrap">{time(event.ts)}</td>
            <td>{event.actor}</td><td>{event.action}</td>
            <td className="max-w-[280px] truncate">{event.object_type}:{event.object_id}</td>
            <td>{event.decision}</td></tr>)}</tbody>
        </table>
      </section> : null}
    </main>
    {retiring ? <RetireSectionDialog {...retiring} busy={false}
      onCancel={() => setRetiring(null)}
      onConfirm={() => void run(async () => {
        const result = await patchSection(retiring.sectionId, { active: false, department_id: retiring.departmentId });
        setNotice(`已停用 ${retiring.name}，${result.unassigned} 名成员转入未分配科室`);
        setRetiring(null);
        await reload();
      })} /> : null}
    {moving ? <MoveUserDialog row={moving} onClose={() => setMoving(null)} onDone={() => { setNotice(`已调整 ${moving.username}`); void reload(); }} /> : null}
  </div>, document.body);
}
