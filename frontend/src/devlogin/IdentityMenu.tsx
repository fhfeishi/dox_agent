import { useEffect, useState } from "react";
import { accountLabel, fetchDevAccounts, identityUrl, type DevAccount } from "./api";

/**
 * DEV ONLY — the account menu entry that opens another identity in a new tab.
 *
 * Each identity is a subdomain (`w-<hash>.localhost:PORT`), so it keeps its own cookie jar and the
 * first identity stays signed in. Renders nothing when the development switch is off.
 */
export function IdentityMenu({ onDone }: { onDone: () => void }) {
  const [accounts, setAccounts] = useState<DevAccount[] | null>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => { void fetchDevAccounts().then(setAccounts); }, []);
  if (!accounts?.length) return null;

  if (!open) {
    return <button type="button" role="menuitem" className="block w-full rounded-md px-3 py-1.5 text-left text-body hover:bg-[var(--surface)]"
      onClick={() => setOpen(true)}>开发身份（另开标签）</button>;
  }
  return <div className="mt-1 rounded-md border border-[var(--hairline)] p-1">
    <p className="px-2 py-1 text-caption text-[var(--steel)]">选择账户，在新标签中以该身份登录；当前身份不受影响。</p>
    <ul className="max-h-64 overflow-auto">
      {accounts.map((account) => <li key={account.username}>
        <button type="button" role="menuitem" disabled={account.disabled}
          className="block w-full truncate rounded px-2 py-1 text-left text-caption hover:bg-[var(--surface)] disabled:opacity-40"
          title={accountLabel(account)}
          onClick={() => { window.open(identityUrl(account), "_blank", "noopener"); onDone(); }}>
          {accountLabel(account)}{account.disabled ? "（已停用）" : ""}
        </button>
      </li>)}
    </ul>
    <button type="button" className="mt-1 w-full rounded px-2 py-1 text-left text-caption text-[var(--link)]"
      onClick={() => setOpen(false)}>返回</button>
  </div>;
}
