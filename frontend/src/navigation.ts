import type { IconName } from "./components/Icons";
import { TERMS } from "./copy.ts";
import type { NavKey } from "./layout";

export type Role = "admin" | "leader" | "user";
export type Capability =
  | "browse_library" | "run_analysis" | "run_review" | "run_intelligence"
  | "view_overview_domains" | "view_overview_build" | "ingest_corpus"
  | "report_document_issue" | "manage_access" | "view_audit" | "manage_system"
  | "audit_experts" | "run_proposal";
export type NavPage = { to: string; label: string; requires?: Capability };
export type NavEntry = {
  key: NavKey;
  label: string;
  to?: string;
  pages?: NavPage[];
  hint?: string;
  roles: Role[];
  requires?: Capability;
  workbench?: boolean;
  divider?: boolean;
  card?: { title: string; text: string; to: string; icon: IconName; accent: string };
};

const ALL: Role[] = ["admin", "leader", "user"];

export const TASK_PAGES: NavPage[] = [
  { to: "/chat", label: TERMS.chat.name },
  { to: "/chat?task=task2", label: "对比分析" },
  { to: "/chat?task=task3", label: "技术研判" },
  { to: "/chat?task=task4", label: "专项报告" },
  { to: "/tasks", label: TERMS.taskTemplates.name },
];
export const REVIEW_PAGES: NavPage[] = [
  { to: "/review/formal", label: "形式审查" },
  { to: "/review/professional", label: "专业审查" },
  { to: "/review/templates", label: "审查模版" },
  { to: "/review/evidence", label: "技术证据库" },
];

export const NAV: NavEntry[] = [
  { key: "home", label: TERMS.home.name, to: "/home", hint: "开始工作、我的工作、最近报告", roles: ALL },
  { key: "overview", label: TERMS.overview.name, roles: ALL,
    pages: [{ to: "/overview/build", label: TERMS.build.name },
            { to: "/overview/domains", label: TERMS.domains.name, requires: "view_overview_domains" }] },
  { key: "library", label: TERMS.library.name, to: "/library", roles: ALL,
    card: { title: TERMS.libraryBrowse.name, text: "按领域浏览项目资料与原文", to: "/library", icon: "library", accent: "var(--area-library)" } },
  { key: "proposal", label: TERMS.proposal.name, to: "/proposal", roles: ALL, requires: "run_proposal",
    card: { title: "立项报告", text: "对照资料库与材料撰写立项论证", to: "/proposal", icon: "review", accent: "var(--area-review)" } },
  { key: "tasks", label: TERMS.tasks.name, pages: TASK_PAGES,
    hint: "对话工作台与四个任务：精准问答、对比分析、技术研判、专项报告；另有任务模版", roles: ALL, workbench: true, divider: true,
    card: { title: TERMS.tasks.name, text: "对比项目、研判趋势、形成报告", to: "/tasks", icon: "tasks", accent: "var(--area-analysis)" } },
  { key: "review", label: TERMS.review.name, pages: REVIEW_PAGES, roles: ALL, workbench: true,
    card: { title: TERMS.review.name, text: "按模版核对申请书、开展技术评议", to: "/review/formal", icon: "review", accent: "var(--area-review)" } },
  { key: "intelligence", label: TERMS.intelligence.name, to: "/intelligence", hint: "上传外部材料进行分析", roles: ALL, workbench: true,
    card: { title: TERMS.intelligence.name, text: "结合外部材料分析背景与可行性", to: "/intelligence", icon: "forecast", accent: "var(--area-intelligence)" } },
  { key: "results", label: TERMS.results.name, to: "/results", hint: "我的报告、周期总结与回收站", roles: ALL, divider: true },
  { key: "experts", label: TERMS.expertsAudit.name, to: "/experts", hint: "后台在每次任务后自动积累的偏好与做法；仅管理员可见", roles: ["admin"], requires: "audit_experts", divider: true },
];

export type BarItem = { kind: "entry"; entry: NavEntry };

function allowed(entry: NavEntry, role: Role, caps: readonly Capability[]): boolean {
  if (entry.requires) return caps.includes(entry.requires);
  return entry.roles.includes(role);
}

export function barFor(role: Role, caps: readonly Capability[] = []): BarItem[] {
  return NAV.filter((entry) => allowed(entry, role, caps)).map((entry) => ({ kind: "entry", entry }));
}

export function foldedFor(role: Role, caps: readonly Capability[] = []) {
  return NAV.filter((entry) => allowed(entry, role, caps))
    .map((entry) => entry.pages
      ? { label: entry.label, children: entry.pages.filter((page) => !page.requires || caps.includes(page.requires)) }
      : { to: entry.to!, label: entry.label });
}

export function workCards(role: Role, caps: readonly Capability[] = []) {
  return NAV.filter((entry) => entry.card && allowed(entry, role, caps)).map((entry) => ({ key: entry.key, ...entry.card! }));
}

export function isCurrent(to: string, pathname: string, search: string) {
  const target = new URL(to, "http://local");
  const path = pathname.replace(/\/$/, "");
  const same = path === target.pathname || (target.pathname === "/overview/build" && path === "/overview");
  return same && target.search === search;
}
