import { useEffect, useState } from "react";
import { accountLabel, fetchDevRoster, identityUrl, type DevAccount } from "./api";

/**
 * DEV ONLY — 「登入另一个用户」：在用户卡片里列出账户，选一个就在新标签里登入它。
 *
 * 每个身份是独立子域名（w-<hash>.localhost:PORT），各自一个 Cookie 罐，所以当前这个身份
 * 不会被踢下线。已经在线的账户默认不可选：同一账户再开一个标签会互相顶掉，等于白开；
 * 确实要用同一账户时按「仍要打开」放行。
 *
 * 开关关闭时接口返回 404，这里渲染 null，用户卡片上就不会出现这一块。
 */
export function IdentityMenu({ current, adminRole }: { current?: string; adminRole?: string | null }) {
  const [roster, setRoster] = useState<DevAccount[] | null>(null);
  const [open, setOpen] = useState(false);
  const [force, setForce] = useState<string | null>(null);
  useEffect(() => {
    // 只给系统管理员：切换身份是开发调试动作，不该出现在普通成员的卡片里。
    if (adminRole !== "sys") return;
    void fetchDevRoster().then((value) => setRoster(value?.accounts ?? null));
  }, [adminRole]);
  if (adminRole !== "sys" || !roster?.length) return null;

  const usable = roster.filter((account) => !account.disabled);
  const fresh = usable.filter((account) => !account.signed_in && account.username !== current);

  function launch(account: DevAccount) {
    window.open(identityUrl(account), "_blank", "noopener");
    setOpen(false);
    setForce(null);
  }

  if (!open) {
    return <button type="button" role="menuitem" onClick={() => setOpen(true)}
      className="flex w-full items-center gap-2 rounded-md px-3 py-1.5 text-left text-body hover:bg-[var(--surface)]">
      <span className="min-w-0 flex-1">登入另一个用户</span>
      <span className="shrink-0 text-caption text-[var(--stone)]">开发</span>
    </button>;
  }

  return <div className="px-3 py-2">
    <div className="mb-1.5 flex items-baseline gap-2">
      <p className="flex-1 text-caption font-semibold text-[var(--ink)]">登入另一个用户</p>
      <button type="button" onClick={() => { setOpen(false); setForce(null); }}
        className="text-caption text-[var(--link)] hover:underline">收起</button>
    </div>
    <p className="mb-1.5 text-caption leading-5 text-[var(--steel)]">
      选一个账户，在新标签里登录它。当前身份（{current || "本账户"}）不受影响，两个身份各自独立。
    </p>

    {fresh.length ? <ul className="mb-1 max-h-[210px] space-y-0.5 overflow-y-auto">
      {fresh.map((account) => <li key={account.username}>
        <button type="button" onClick={() => launch(account)} title={accountLabel(account)}
          className="flex w-full items-baseline gap-1.5 rounded px-1.5 py-1 text-left text-caption hover:bg-[var(--primary-soft)]">
          <span className="shrink-0 font-medium text-[var(--ink)]">{account.username}</span>
          <span className="min-w-0 flex-1 truncate text-[var(--steel)]">
            {[account.type_label, [account.department, account.section].filter(Boolean).join(" · ")]
              .filter(Boolean).join(" ｜ ")}
          </span>
          <span className="shrink-0 text-[var(--link)]">打开 ›</span>
        </button>
      </li>)}
    </ul> : <p className="mb-1 rounded border border-[var(--ok-line)] bg-[var(--ok-bg)] px-1.5 py-1 text-caption text-[var(--ok-fg)]">
      除当前身份外，其他账户都已在别的标签登录了。
    </p>}

    {/* 已在线的账户收在下面：默认不鼓励重复登录，但保留手动放行。 */}
    {usable.some((account) => account.signed_in || account.username === current) ? <details className="mt-1">
      <summary className="cursor-pointer text-caption text-[var(--stone)]">已在线的账户</summary>
      <ul className="mt-1 max-h-[120px] space-y-0.5 overflow-y-auto">
        {usable.filter((account) => account.signed_in || account.username === current).map((account) => <li key={account.username}>
          {force === account.username
            ? <button type="button" onClick={() => launch(account)}
                className="w-full rounded px-1.5 py-1 text-left text-caption text-[var(--danger-fg)] hover:bg-[var(--danger-bg)]">
                仍要打开 {account.username}？会顶掉它现在那个标签
              </button>
            : <button type="button" onClick={() => setForce(account.username)}
                className="flex w-full items-baseline gap-1.5 rounded px-1.5 py-1 text-left text-caption text-[var(--stone)] hover:bg-[var(--surface)]">
                <span className="shrink-0">{account.username}</span>
                <span className="min-w-0 flex-1 truncate">{account.username === current ? "当前身份" : "已登录"}</span>
                <span className="shrink-0">…</span>
              </button>}
        </li>)}
      </ul>
    </details> : null}
  </div>;
}
