import { useEffect, useState } from "react";
import { accountLabel, fetchDevRoster, identityUrl, type DevAccount, type DevRoster } from "./api";

export function IdentityMenu({ current, adminRole }: { current?: string; adminRole?: string | null }) {
  const [roster, setRoster] = useState<DevRoster | null>(null);
  const [open, setOpen] = useState(false);
  const [message, setMessage] = useState("");
  useEffect(() => {
    if (adminRole !== "sys") return;
    void fetchDevRoster().then(setRoster);
  }, [adminRole]);
  if (adminRole !== "sys" || !roster?.accounts.length) return null;

  const usable = roster.accounts.filter((account) => !account.disabled);
  const others = usable.filter((account) => account.username !== current);
  const fresh = others.filter((account) => !account.signed_in);
  const online = others.filter((account) => account.signed_in);

  function launch(account: DevAccount, reuse: boolean) {
    const url = identityUrl(account, roster?.origin);
    const name = `dox-${account.slug}`;
    const opened = window.open(url, name);
    if (!opened) {
      setMessage("浏览器拦截了新标签，请允许本页打开弹出窗口后重试。");
      return;
    }
    opened.focus();
    setOpen(false);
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
      <button type="button" onClick={() => { setOpen(false); setMessage(""); }}
        className="text-caption text-[var(--link)] hover:underline">收起</button>
    </div>
    <p className="mb-1.5 text-caption leading-5 text-[var(--steel)]">
      选一个账户，在新标签里登录它。当前身份（{current || "本账户"}）不受影响，两个身份各自独立。
    </p>
    {message ? <p role="alert" className="mb-1.5 rounded border border-[var(--warn-line)] bg-[var(--warn-bg)] px-1.5 py-1 text-caption text-[var(--warn-fg)]">{message}</p> : null}

    {fresh.length ? <ul className="mb-1 max-h-[210px] space-y-0.5 overflow-y-auto">
      {fresh.map((account) => <li key={account.username}>
        <button type="button" onClick={() => launch(account, false)} title={accountLabel(account)}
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

    {/* 已在线的账户：点一下跳到它那个标签，不再问「要不要顶掉」。当前身份单独标注，不混在里面。 */}
    {online.length ? <details className="mt-1" open>
      <summary className="cursor-pointer text-caption text-[var(--stone)]">已在另一个标签打开（{online.length}）</summary>
      <ul className="mt-1 max-h-[120px] space-y-0.5 overflow-y-auto">
        {online.map((account) => <li key={account.username}>
          <button type="button" onClick={() => launch(account, true)} title={accountLabel(account)}
            className="flex w-full items-baseline gap-1.5 rounded px-1.5 py-1 text-left text-caption text-[var(--stone)] hover:bg-[var(--surface)]">
            <span className="shrink-0">{account.username}</span>
            <span className="min-w-0 flex-1 truncate">{accountLabel(account)}</span>
            <span className="shrink-0 text-[var(--link)]">切过去 ›</span>
          </button>
        </li>)}
      </ul>
    </details> : null}
  </div>;
}
