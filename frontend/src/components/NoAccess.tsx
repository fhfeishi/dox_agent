import { Link } from "react-router";
import { Icon } from "./Icons";

/** 跨部门访问：整页只留一句话和一条回去的路，不显示任何条目、计数或搜索框。 */
export function NoAccess({ library }: { library?: string }) {
  return <main className="grid min-h-0 flex-1 place-items-center px-6 py-16">
    <div className="w-full max-w-[420px] rounded-2xl border border-[var(--hairline)] bg-[var(--canvas)] px-8 py-10 text-center">
      <span aria-hidden="true" className="mx-auto grid size-11 place-items-center rounded-full bg-[var(--surface-cool)] text-[var(--stone)]">
        <Icon name="panel" size={18} />
      </span>
      <h1 className="mt-4 text-emphasis font-semibold text-[var(--ink)]">您无权访问</h1>
      <p className="mt-2 text-body text-[var(--steel)]">
        这个资料库属于其他部门{library ? `（${library}）` : ""}。一期只开放本部门的资料；跨部门查阅暂不提供。
      </p>
      <Link to="/library" className="mt-5 inline-flex h-9 items-center rounded-lg bg-[var(--primary)] px-4 text-body text-white hover:bg-[var(--primary-pressed)]">
        回到我的资料库
      </Link>
    </div>
  </main>;
}
