/** Phase-1 permission client: the profile, access requests, and the three admin consoles. */

export type AccessProfile = {
  username: string; class: "business" | "admin"; post: string | null; post_label: string;
  admin_role: "sys" | "aut" | "saf" | null; admin_label: string;
  department_id: string | null; department: string; section_id: string | null; section: string;
  interface: "member" | "handler" | "publicity" | "leader" | "admin"; type_label: string;
};

export type AccessDoc = { doc_id: string; department: string; section: string; classified: boolean };

export type AccessRequest = {
  id: string; kind: string; doc_ids: string[]; days: number; reason?: string; requester: string;
  state: "pending" | "granted" | "rejected"; created_at: number; decided_by: string | null;
  decided_at: number | null; expire_at: number | null; note: string;
  revoked?: boolean;
  requester_department?: string; requester_section?: string; requester_post?: string;
  docs?: AccessDoc[];
};

async function json<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, { headers: { "Content-Type": "application/json" }, ...init });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error((body as { detail?: string }).detail ?? "请求失败");
  return body as T;
}

export const fetchProfile = () => json<AccessProfile>("/api/access/me");

export const requestAccess = (docIds: string[], days = 15, reason = "需要查阅该资料", renewOf?: string) =>
  json<AccessRequest>("/api/access/requests", {
    method: "POST", body: JSON.stringify({ doc_ids: docIds, days, reason, renew_of: renewOf }),
  });

export const fetchRequests = (scope: "mine" | "pending" | "all" = "mine") =>
  json<{ requests: AccessRequest[] }>(`/api/access/requests?scope=${scope}`);

export const decideRequest = (id: string, approve: boolean, note = "") =>
  json<AccessRequest>(`/api/access/requests/${id}/decide`, {
    method: "POST", body: JSON.stringify({ approve, note }),
  });



export type AuditEvent = {
  seq: number; ts: number; actor: string; action: string; object_type: string;
  object_id: string; decision: string; detail: Record<string, unknown>; hash: string;
};

export const fetchAudit = (limit = 100) => json<{ events: AuditEvent[] }>(`/api/access/audit?limit=${limit}`);

export const fetchAccounts = () => json<{ accounts: { username: string; role: string; created: number }[] }>("/api/auth/accounts");

export const createAccount = (body: { username: string; password?: string; role: string }) =>
  json<{ ok: boolean }>("/api/auth/accounts", { method: "POST", body: JSON.stringify(body) });


export type AccountRow = {
  username: string; role: string; class: "business" | "admin";
  post: string | null; post_label: string;
  admin_role: "sys" | "aut" | "saf" | null; admin_label: string;
  department_id: string | null; department: string;
  section_id: string | null; section: string; disabled: boolean; type_label: string;
};

export type NewAccount = {
  username: string; password?: string; account_class: "business" | "admin";
  post?: string | null; admin_role?: string | null;
  department_id?: string | null; section_id?: string | null; note?: string;
};

export const fetchAccountRows = () => json<{ accounts: AccountRow[] }>("/api/access/accounts");

export const createAccountFull = (body: NewAccount) =>
  json<{ username: string }>("/api/access/accounts", { method: "POST", body: JSON.stringify(body) });

export const patchAccount = (username: string, body: {
  // section_id 传 null = 明确「不分配科室」（部门领导、或原科室被停用的成员）。
  password?: string; post?: string; department_id?: string; section_id?: string | null; disabled?: boolean;
}) => json<{ username: string }>(`/api/access/accounts/${encodeURIComponent(username)}`, {
  method: "PATCH", body: JSON.stringify(body),
});

export type DocLabel = { department_id: string; section_id: string; classified: boolean };

export const fetchLabels = async (docIds: string[]) => {
  // 接口单次最多 500 个 id；整库分组时按 400 一批取回再合并。
  const labels: Record<string, DocLabel | null> = {};
  for (let start = 0; start < docIds.length; start += 400) {
    const query = docIds.slice(start, start + 400).map(encodeURIComponent).join(",");
    const body = await json<{ labels: Record<string, DocLabel | null> }>(`/api/access/labels?doc_ids=${query}`);
    Object.assign(labels, body.labels);
  }
  return labels;
};

export const saveLabel = (body: { doc_id: string; department_id: string; section_id: string; classified: boolean }) =>
  json<DocLabel>("/api/access/labels", { method: "POST", body: JSON.stringify(body) });

export const deleteAccount = (username: string) =>
  json<{ username: string }>(`/api/access/accounts/${encodeURIComponent(username)}`, { method: "DELETE" });

export type InterfaceKind = "member" | "handler" | "publicity" | "leader" | "admin";

export async function downloadAuditPdf(): Promise<Blob> {
  const response = await fetch("/api/access/audit.pdf");
  if (!response.ok) throw new Error("导出失败");
  return response.blob();
}

export type DocBrief = {
  doc_id: string; title: string; pi: string; project_no: string;
  year_from: number | null; year_to: number | null;
  tech_field: string[]; abstract: string; method: string;
};

export const fetchBrief = (docId: string) =>
  json<DocBrief>(`/api/documents/${encodeURIComponent(docId)}/brief`);

export type DocMeta = {
  doc_id: string; title: string; project_no: string; pi: string;
  year_from: number | null; year_to: number | null;
  tech_field: string[]; abstract: string; method: string;
};

export const fetchMetas = async (docIds: string[]) => {
  if (!docIds.length) return {} as Record<string, DocMeta | null>;
  const body = await json<{ metas: Record<string, DocMeta | null> }>(
    `/api/documents/meta/batch?doc_ids=${docIds.slice(0, 100).map(encodeURIComponent).join(",")}`);
  return body.metas;
};

export const patchMeta = (docId: string, fields: {
  title?: string; project_no?: string; pi?: string;
  year_from?: number | null; year_to?: number | null; tech_field?: string[]; abstract?: string;
}) => json<DocMeta>(`/api/documents/${encodeURIComponent(docId)}/meta`, { method: "PATCH", body: JSON.stringify(fields) });

export type OrgSection = { id: string; name: string; type: "tech" | "publicity"; active: boolean; documents: number };
export type OrgDepartment = { id: string; name: string; corpus_name: string; sections: OrgSection[] };

export const fetchOrg = () => json<{ departments: OrgDepartment[] }>("/api/access/org");

export const addDepartment = (name: string, corpusName: string) =>
  json<{ id: string }>("/api/access/departments", { method: "POST", body: JSON.stringify({ name, corpus_name: corpusName }) });

export const renameDepartment = (id: string, name: string) =>
  json<{ id: string }>(`/api/access/departments/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify({ name }) });

export const addSection = (departmentId: string, name: string, type: "tech" | "publicity" = "tech") =>
  json<{ id: string }>("/api/access/sections", { method: "POST", body: JSON.stringify({ department_id: departmentId, name, type }) });

export const sectionDocumentsUrl = (departmentId: string, sectionId: string) =>
  `/api/access/sections/${encodeURIComponent(sectionId)}/documents.pdf?department_id=${encodeURIComponent(departmentId)}`;

export const patchSection = (id: string, body: { name?: string; active?: boolean; department_id?: string }) =>
  json<{ id: string; unassigned: number }>(`/api/access/sections/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(body) });

/** 三类水印各自配置（设计 §7.7，2026-12-04）：个人层 + 查阅层 + 保密层。 */
export type GrantWatermark = { enabled: boolean; date_format: string; separator: string };
export type ClassifiedWatermark = { text: string; color: number[]; scale: number; alpha: number; angle_offset: number };
export type WatermarkConfig = { page: boolean; template: string; style: WatermarkStyle;
  grant: GrantWatermark; classified: ClassifiedWatermark };

export const fetchWatermark = () => json<WatermarkConfig>("/api/access/watermark");

export const saveWatermark = (body: WatermarkConfig) =>
  json<WatermarkConfig>("/api/access/watermark", { method: "POST", body: JSON.stringify(body) });

/** 水印样式：字体、字号、角度、深浅、疏密。取值区间由后端收口。 */
export type WatermarkStyle = {
  font: "hei" | "song";
  size: number;
  angle: number;
  shade: "deep" | "ink" | "gray" | "light";
  gap: number;
};

export const WATERMARK_FONTS: { id: WatermarkStyle["font"]; label: string; hint: string }[] = [
  { id: "hei", label: "黑体", hint: "笔画均匀，最常用" },
  { id: "song", label: "宋体", hint: "有衬线，正式文件" },
];

/** 色块只是“深 → 浅”的示意，用现成的墨色 token，不另立一套灰阶。 */
export const WATERMARK_SHADES: { id: WatermarkStyle["shade"]; label: string; swatch: string }[] = [
  { id: "deep", label: "很黑", swatch: "var(--ink-deep)" },
  { id: "ink", label: "黑色", swatch: "var(--ink)" },
  { id: "gray", label: "灰色", swatch: "var(--steel)" },
  { id: "light", label: "浅灰", swatch: "var(--muted)" },
];

export const DEFAULT_WATERMARK_STYLE: WatermarkStyle =
  { font: "hei", size: 12, angle: 30, shade: "gray", gap: 1 };

/** 样张 PDF 按“正在编辑”的设置加水印后的第一页：改一个字、拖一下滑块都能立刻看到。 */
/**
 * 预览图的地址。`sample` 决定用谁的身份：默认当前管理员本人，勾「示例科室成员」时换成
 * 一个部门/科室齐全的示例身份——三员自己是「全所-账户」，看不出部门科室的效果。
 */
export const watermarkPreviewUrl = (template: string, classified: boolean, style: WatermarkStyle,
                                    options: { sample?: boolean; grant?: boolean;
                                               classifiedText?: string; classifiedScale?: number } = {}) => {
  const query = new URLSearchParams({
    template, classified: classified ? "true" : "false",
    font: style.font, size: String(style.size), angle: String(style.angle),
    shade: style.shade, gap: String(style.gap), sample: options.sample ? "1" : "0",
    // 查阅层预览：服务端给一个 30 天后的到期日，才看得出「身份 · 起止」长什么样。
    grant: options.grant ? "1" : "0",
    t: String(Date.now()),
  });
  if (options.classifiedText) query.set("classified_text", options.classifiedText);
  if (options.classifiedScale) query.set("classified_scale", String(options.classifiedScale));
  return `/api/access/watermark/preview.png?${query}`;
};

/** 授权清单里的一行：谁、哪份资料、谁批的、还剩几天。 */
export type GrantRow = {
  id: string; account: string; doc_id: string; doc_title: string;
  granted_by: string; approved_by: string; from: number; until: number;
  state: "active" | "expired" | "revoked"; reason: string; form_kind: string;
  department: string; section: string; type_label: string;
  doc_department: string; doc_section: string; classified: boolean;
};

export const fetchGrants = (scope: "mine" | "all" = "mine", activeOnly = false) =>
  json<{ grants: GrantRow[] }>(`/api/access/grants?scope=${scope}&active_only=${activeOnly ? "true" : "false"}`);

export const revokeGrant = (id: string, note = "") =>
  json<{ id: string; state: string }>(`/api/access/grants/${encodeURIComponent(id)}/revoke`, {
    method: "POST", body: JSON.stringify({ note }),
  });

/** 右上角用户卡片：身份 + 申请与授权的实况。 */
export type ProfileCard = {
  username: string; type_label: string; interface: string;
  department: string; section: string; post_label: string; admin_label: string;
  /** 三员角色；开发期的「登入另一个用户」只给系统管理员（sys）。 */
  admin_role: "sys" | "aut" | "saf" | null;
  stats: { pending: number; granted: number; rejected: number; expired: number;
           revoked: number; documents: number; expiring: number };
  recent: (GrantRow & { days_left: number })[];
  requests: AccessRequest[];
};

export const fetchProfileCard = () => json<ProfileCard>("/api/access/card");


/** 模型接入：目录只有两个型号，三类任务各用哪个。 */
export type TaskModel = {
  task: string; label: string; provider: string; model: string;
  thinking: boolean | null; thinking_supported: boolean;
};
export type ModelEntry = {
  provider: string; provider_label: string; model: string; label: string;
  context: number | null; max_output: number | null; thinking_supported: boolean;
};
export type ModelSettings = {
  models: ModelEntry[]; tasks: TaskModel[];
  default: { provider: string; model: string };
};

export const fetchModelSettings = () => json<ModelSettings>("/api/access/models");

export const saveModelSettings = (tasks: Record<string, { provider: string; model: string; thinking: boolean }>) =>
  json<ModelSettings>("/api/access/models", { method: "POST", body: JSON.stringify({ tasks }) });
