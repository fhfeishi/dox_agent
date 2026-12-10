import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { fetchIssues, fetchLibraryOverview, type LibraryOverview } from "../api";
import { useAuth } from "../auth";
import { useApp } from "../store";


type Tile = { label: string; value: string; hint?: string; to?: string };

const SHELL = "min-w-0 rounded-xl border border-[var(--line-cool)] bg-white px-4 py-3";

function Card({ tile }: { tile: Tile }) {
  const body = <>
    <p className="text-caption text-[var(--stone)]">{tile.label}</p>
    <p className="mt-1 text-stat font-semibold tabular-nums text-[var(--ink)]">{tile.value}</p>
    {tile.hint ? <p className="mt-0.5 text-caption text-[var(--steel)]">{tile.hint}</p> : null}
  </>;
  return tile.to
    ? <Link to={tile.to} className={`${SHELL} block transition-colors hover:border-[var(--line-cool-strong)]`}>{body}</Link>
    : <div className={SHELL}>{body}</div>;
}

function Row({ tiles }: { tiles: Tile[] }) {
  return <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
    {tiles.map((tile) => <li key={tile.label} className="min-w-0"><Card tile={tile} /></li>)}
  </ul>;
}

function Shell({ title, note, children }: { title: string; note?: string; children: React.ReactNode }) {
  return <section aria-label={title} className="mb-5">
    <div className="mb-2 flex items-baseline gap-2">
      <h2 className="text-body font-semibold text-[var(--ink)]">{title}</h2>
      {note ? <p className="text-caption text-[var(--stone)]">{note}</p> : null}
    </div>
    {children}
  </section>;
}

const sum = (rows: LibraryOverview[], pick: (row: LibraryOverview) => number) =>
  rows.reduce((total, row) => total + (pick(row) || 0), 0);
const wan = (yuan: number) => `${(yuan / 10000).toFixed(1)} 万元`;

export function LeaderDashboard() {
  const overview = useQuery({ queryKey: ["dashboard", "libraries"], queryFn: ({ signal }) => fetchLibraryOverview(signal), staleTime: 120_000 });
  const rows = overview.data ?? [];
  const ready = Boolean(overview.data);
  const fields = new Set(rows.flatMap((row) => (row.fields ?? []).map(([name]) => name)));
  return <Shell title="本部门总览" note="按资料库合计，跨库项目未去重">
    <Row tiles={[
      { label: "资料", value: ready ? `${sum(rows, (r) => r.files)} 份` : "暂无", hint: "在架两个资料库", to: "/library" },
      { label: "项目", value: ready ? `${sum(rows, (r) => r.projects)} 个` : "暂无", hint: "按批准号去重" },
      { label: "经费记录", value: ready ? wan(sum(rows, (r) => Number(r.funding?.total_yuan || 0))) : "暂无",
        hint: ready ? `${sum(rows, (r) => r.funding?.projects || 0)} 个项目有金额` : "正在读取" },
      { label: "技术领域", value: ready ? `${fields.size} 个` : "暂无", hint: "领域分析可下钻", to: "/overview/domains" },
    ]} />
  </Shell>;
}

export function HandlerDashboard() {
  const overview = useQuery({ queryKey: ["dashboard", "libraries"], queryFn: ({ signal }) => fetchLibraryOverview(signal), staleTime: 120_000 });
  const issues = useQuery({ queryKey: ["dashboard", "issues"], queryFn: ({ signal }) => fetchIssues("open", signal), staleTime: 60_000 });
  const rows = overview.data ?? [];
  const ready = Boolean(overview.data);
  return <Shell title="资料维护" note="本科室范围内">
    <Row tiles={[
      { label: "待处理资料问题", value: issues.data ? `${issues.data.issues.length} 个` : "暂无", hint: "成员上报的标注 / 解析 / 内容问题" },
      { label: "身份待确认", value: ready ? `${sum(rows, (r) => r.pending_identity || 0)} 个` : "暂无", hint: "项目名/批准号待核对" },
      { label: "谱系未归入", value: ready ? `${sum(rows, (r) => r.lineage?.unplaced || 0)} 条` : "暂无", hint: "技术条目未进体系" },
      { label: "四维待更新", value: ready ? `${sum(rows, (r) => r.index?.stale_docs || 0)} 份` : "暂无", hint: "整理结果已过期" },
      { label: "资料入库", value: "去维护", hint: "上传、打标、调科室", to: "/library" },
    ]} />
  </Shell>;
}

export function AdminDashboard({ role }: { role: "sys" | "aut" | "saf" }) {
  const overview = useQuery({ queryKey: ["dashboard", "libraries"], queryFn: ({ signal }) => fetchLibraryOverview(signal), staleTime: 120_000 });
  const rows = overview.data ?? [];
  const ready = Boolean(overview.data);
  const files = ready ? `${sum(rows, (r) => r.files)} 份` : "暂无";
  const tiles: Record<typeof role, Tile[]> = {
    sys: [
      { label: "在架资料", value: files, hint: "两个资料库合计", to: "/overview/build" },
      { label: "身份待确认", value: ready ? `${sum(rows, (r) => r.pending_identity || 0)} 个` : "暂无", hint: "项目名/批准号待核对" },
      { label: "账户与组织", value: "去管理", hint: "建号、调岗、停用", to: "/admin" },
      { label: "水印与模型", value: "去配置", hint: "三类水印、接入清单", to: "/admin" },
    ],
    aut: [
      { label: "授权管理", value: "去审批", hint: "批准、驳回、续期", to: "/admin" },
      { label: "在架资料", value: files, hint: "两个资料库合计" },
      { label: "经费记录", value: ready ? wan(sum(rows, (r) => Number(r.funding?.total_yuan || 0))) : "暂无",
        hint: ready ? `${sum(rows, (r) => r.funding?.projects || 0)} 个项目` : "正在读取" },
      { label: "身份待确认", value: ready ? `${sum(rows, (r) => r.pending_identity || 0)} 个` : "暂无", hint: "项目名/批准号待核对" },
    ],
    saf: [
      { label: "审计日志", value: "去查看", hint: "事件、下载、导出", to: "/admin" },
      { label: "在架资料", value: files, hint: "两个资料库合计" },
      { label: "谱系未归入", value: ready ? `${sum(rows, (r) => r.lineage?.unplaced || 0)} 条` : "暂无", hint: "技术条目未进体系" },
      { label: "专家审计", value: "去核对", hint: "后台积累的偏好与做法", to: "/experts" },
    ],
  };
  return <Shell title="管理工作台" note="只读汇总，操作在各自管理台">
    <Row tiles={tiles[role]} />
  </Shell>;
}

export function MemberDashboard() {
  const { corpora } = useApp();
  const overview = useQuery({ queryKey: ["dashboard", "libraries"], queryFn: ({ signal }) => fetchLibraryOverview(signal), staleTime: 120_000 });
  const rows = overview.data ?? [];
  const ready = Boolean(overview.data);
  const total = sum(rows, (r) => r.files);
  const fields = new Set(rows.flatMap((row) => (row.fields ?? []).map(([name]) => name)));
  return <Shell title="我的范围" note="按可读判定现算">
    <Row tiles={[
      { label: "可见资料", value: ready ? `${total} 份` : "暂无", hint: "跨科室的只显示名称与摘要", to: "/library" },
      { label: "在架资料库", value: corpora?.length ? `${corpora.length} 个` : "暂无", hint: "本部门可见", to: "/library" },
      { label: "技术领域", value: ready ? `${fields.size} 个` : "暂无", hint: "领域分析可下钻", to: "/overview/domains" },
      { label: "我的报告", value: "去看", hint: "已生成的报告与周期总结", to: "/results" },
    ]} />
  </Shell>;
}

export function Dashboard() {
  const { capabilities, interface: kind } = useAuth();
  if (capabilities.includes("manage_system")) return <AdminDashboard role="sys" />;
  if (capabilities.includes("manage_access")) return <AdminDashboard role="aut" />;
  if (capabilities.includes("view_audit")) return <AdminDashboard role="saf" />;
  if (capabilities.includes("ingest_corpus")) return <HandlerDashboard />;
  if (kind === "leader" || kind === "chief" || kind === "agency") return <LeaderDashboard />;
  return <MemberDashboard />;
}
