import type { IconName } from "./components/Icons";
import { TERMS } from "./copy.ts";
import type { NavKey } from "./layout";

/**
 * Every way into the work areas, in one table (upgrade plan U2, design/界面.md §2): the top bar, the
 * folded 工作导航 menu on narrow screens and the work cards on 首页 are all made from it, so an entry is
 * named, ordered and shown to the same roles everywhere. Order follows query 2026-1019 2021.
 */
export type Role = "admin" | "leader" | "user";
/**
 * 能力清单（设计 §7.2.2）：入口声明「需要什么能力」，账户有什么就显示什么。
 * 后端 `capabilities(profile)` 是唯一判据；`roles` 只留给工作卡等仍在按角色区分的地方。
 */
export type Capability =
  | "browse_library" | "run_analysis" | "run_review" | "run_intelligence"
  | "view_overview_domains" | "view_overview_build" | "ingest_corpus"
  | "report_document_issue" | "manage_access" | "view_audit" | "manage_system"
  | "audit_experts";
export type NavPage = { to: string; label: string; requires?: Capability };
export type NavEntry = {
  key: NavKey;
  label: string;
  /** A plain entry opens this page; an entry with `pages` opens a menu of them instead. */
  to?: string;
  pages?: NavPage[];
  hint?: string;
  roles: Role[];
  /** 需要的入口能力；给了它就优先于 `roles`（2026-12-04）。 */
  requires?: Capability;
  /** A leader's bar stays short (query 2026-1014 1703): these sit together in one 工作台 menu. */
  workbench?: boolean;
  /** A thin rule before this entry: the bar reads as 首页 · 概览 · 资料库 ‖ 工作区 ‖ 报告中心 (query 2026-1127 1532). */
  divider?: boolean;
  /** The work card on 首页, for the four work areas. */
  card?: { title: string; text: string; to: string; icon: IconName; accent: string };
};

const ALL: Role[] = ["admin", "leader", "user"];

// 存量分析 holds 对话工作台 and every task in it (query 2026-1127 1532: 对话工作台 is no longer an entry of
// its own); a task opens 对话工作台 on that task with its walkthrough (query 2026-1020 1719).
// 对话工作台点进去默认就是精准问答，不再单列（设计 §7.2.3，2026-12-04 合并）。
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
  // 概览对所有用户开放（设计 §7.2，2026-12-04）：两个子项按能力显示——
  // 领域分析人人有，资料库建设只给三员。领导原来单列的「领域分析」也并回这里。
  { key: "overview", label: TERMS.overview.name, roles: ALL,
    pages: [{ to: "/overview/build", label: TERMS.build.name, requires: "view_overview_build" },
            { to: "/overview/domains", label: TERMS.domains.name, requires: "view_overview_domains" }] },
  { key: "library", label: TERMS.library.name, to: "/library", roles: ALL,
    card: { title: TERMS.libraryBrowse.name, text: "按领域浏览项目资料与原文", to: "/library", icon: "library", accent: "var(--area-library)" } },
  { key: "tasks", label: TERMS.tasks.name, pages: TASK_PAGES,
    hint: "对话工作台与四个任务：精准问答、对比分析、技术研判、专项报告；另有任务模版", roles: ALL, workbench: true, divider: true,
    card: { title: TERMS.tasks.name, text: "对比项目、研判趋势、形成报告", to: "/tasks", icon: "tasks", accent: "var(--area-analysis)" } },
  { key: "review", label: TERMS.review.name, pages: REVIEW_PAGES, roles: ALL, workbench: true,
    card: { title: TERMS.review.name, text: "按模版核对申请书、开展技术评议", to: "/review/formal", icon: "review", accent: "var(--area-review)" } },
  { key: "intelligence", label: TERMS.intelligence.name, to: "/intelligence", hint: "上传外部材料进行分析", roles: ALL, workbench: true,
    card: { title: TERMS.intelligence.name, text: "结合外部材料分析背景与可行性", to: "/intelligence", icon: "forecast", accent: "var(--area-intelligence)" } },
  // 报告中心 (named 成果 until query 2026-1019 2021) is a page of its own after the work areas.
  { key: "results", label: TERMS.results.name, to: "/results", hint: "我的报告、周期总结与回收站", roles: ALL, divider: true },
  // 专家 (2026-11-13): one expert per account, learned in the background after each task. The
  // page exists to audit and correct it, which is why ordinary accounts do not see it.
  { key: "experts", label: TERMS.expertsAudit.name, to: "/experts", hint: "后台在每次任务后自动积累的偏好与做法；仅管理员可见", roles: ["admin"], requires: "audit_experts", divider: true },
];

/** A bar item: an entry, or for a leader the one 工作台 menu that holds the work areas. */
export type BarItem = { kind: "entry"; entry: NavEntry } | { kind: "workbench"; label: string; entries: NavEntry[] };

/** 一个入口是否该显示：有 `requires` 就看能力，否则回落到角色。 */
function allowed(entry: NavEntry, role: Role, caps: readonly Capability[]): boolean {
  if (entry.requires) return caps.includes(entry.requires);
  return entry.roles.includes(role);
}

export function barFor(role: Role, caps: readonly Capability[] = []): BarItem[] {
  const visible = NAV.filter((entry) => allowed(entry, role, caps));
  if (role !== "leader") return visible.map((entry) => ({ kind: "entry", entry }));
  const items: BarItem[] = [];
  const bench = visible.filter((entry) => entry.workbench);
  for (const entry of visible) {
    if (!entry.workbench) items.push({ kind: "entry", entry });
    else if (entry === bench[0]) items.push({ kind: "workbench", label: TERMS.workbench.name, entries: bench });
  }
  return items;
}

/** The folded 工作导航 menu: every entry a role has, menus as sections that open in place. */
export function foldedFor(role: Role, caps: readonly Capability[] = []) {
  return NAV.filter((entry) => allowed(entry, role, caps))
    .map((entry) => entry.pages
      ? { label: entry.label, children: entry.pages.filter((page) => !page.requires || caps.includes(page.requires)) }
      : { to: entry.to!, label: entry.label });
}

/** The work cards on 首页, in bar order. */
export function workCards(role: Role, caps: readonly Capability[] = []) {
  return NAV.filter((entry) => entry.card && allowed(entry, role, caps)).map((entry) => ({ key: entry.key, ...entry.card! }));
}

/** Whether a menu page is the one shown: the query must match too, so on /chat?task=task2 only 对比分析
 * is marked, not 任务模版 as well. */
export function isCurrent(to: string, pathname: string, search: string) {
  const target = new URL(to, "http://local");
  const path = pathname.replace(/\/$/, "");
  // /overview opens 资料库建设.
  const same = path === target.pathname || (target.pathname === "/overview/build" && path === "/overview");
  return same && target.search === search;
}
