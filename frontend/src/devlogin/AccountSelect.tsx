import { useEffect, useRef, useState } from "react";
import { accountLabel, fetchDevAccounts, type DevAccount } from "./api";

/**
 * DEV ONLY — the login page's account field as a dropdown.
 *
 * Falls back to the original text input when the development switch is off (the request returns
 * 404), so the production login page is unchanged. The `?u=` parameter of an identity tab wins over
 * the remembered username, which is what makes "open in a new tab" preselect the right account.
 */
export function AccountSelect({ initial, onChange }: { initial: string; onChange: (username: string) => void }) {
  const [accounts, setAccounts] = useState<DevAccount[] | null | undefined>(undefined);
  // Read once: re-running on every keystroke would refetch the roster for each character.
  const first = useRef(initial);
  const change = useRef(onChange);
  change.current = onChange;
  useEffect(() => {
    let live = true;
    void fetchDevAccounts().then((value) => {
      if (!live) return;
      setAccounts(value);
      if (!value?.length) return;
      const wanted = new URLSearchParams(window.location.search).get("u") || first.current;
      const match = value.find((account) => account.username === wanted && !account.disabled);
      // `?u=` in an identity tab wins over the remembered name, so the field must be written back.
      if (match && match.username !== first.current) change.current(match.username);
      else if (!match) change.current(value.find((account) => !account.disabled)?.username ?? value[0].username);
    });
    return () => { live = false; };
  }, []);

  if (accounts === undefined) {
    return <input name="username" aria-label="账户" className="mt-2 w-full rounded-lg border p-3" value={initial}
      disabled placeholder="正在读取账户…" />;
  }
  if (accounts === null) {
    return <input name="username" className="mt-2 w-full rounded-lg border p-3" value={initial}
      required autoComplete="username" onChange={(event) => onChange(event.target.value)} />;
  }
  const current = accounts.some((account) => account.username === initial)
    ? initial
    : accounts.find((account) => !account.disabled)?.username ?? accounts[0]?.username ?? "";
  return <select name="username" className="mt-2 w-full rounded-lg border bg-[var(--canvas)] p-3" value={current}
    onChange={(event) => onChange(event.target.value)}>
    {accounts.map((account) => <option key={account.username} value={account.username} disabled={account.disabled}>
      {accountLabel(account)}{account.disabled ? "（已停用）" : ""}
    </option>)}
  </select>;
}
