/** DEV ONLY — the account picker's data (see .logsdev/开发阶段的补丁/). */

export type DevAccount = {
  username: string;
  class: "business" | "admin";
  type_label: string;
  admin_role: string;
  department: string;
  section: string;
  disabled: boolean;
  slug: string;
};

/** `null` when the development switch is off, so the login page falls back to a text input. */
export async function fetchDevAccounts(): Promise<DevAccount[] | null> {
  try {
    const response = await fetch("/api/dev/accounts", { cache: "no-store" });
    if (!response.ok) return null;
    const body = await response.json();
    return Array.isArray(body?.accounts) ? (body.accounts as DevAccount[]) : null;
  } catch {
    return null;
  }
}

/** The address that gives this account its own cookie jar: w-<hash>.localhost:PORT. */
export function identityUrl(account: DevAccount): string {
  const { protocol, hostname, port } = window.location;
  const suffix = port ? ":" + port : "";
  // 127.0.0.1 and *.localhost both reach the local service; use the subdomain form so cookies differ.
  if (hostname === "127.0.0.1" || hostname === "localhost" || hostname.endsWith(".localhost")) {
    return `${protocol}//${account.slug}.localhost${suffix}/?u=${encodeURIComponent(account.username)}`;
  }
  return window.location.href;
}

export function accountLabel(account: DevAccount): string {
  const scope = [account.department, account.section].filter(Boolean).join(" · ");
  const kind = account.type_label || (account.class === "admin" ? "管理员" : "科室成员");
  return [account.username, kind, scope].filter(Boolean).join(" ｜ ");
}
