/** DEV ONLY — the account picker's data (see .logsdev/开发阶段的补丁/). */

export type DevAccount = {
  username: string;
  class: "business" | "admin";
  type_label: string;
  admin_role: string;
  department: string;
  section: string;
  disabled: boolean;
  /** 这个账户已经有未过期会话：再开一个标签会把它踢下线。 */
  signed_in: boolean;
  slug: string;
};

export type DevRoster = { accounts: DevAccount[]; origin: string };

/** `null` when the development switch is off, so the login page falls back to a text input. */
export async function fetchDevRoster(): Promise<DevRoster | null> {
  try {
    const response = await fetch("/api/dev/accounts", { cache: "no-store" });
    if (!response.ok) return null;
    const body = await response.json();
    if (!Array.isArray(body?.accounts)) return null;
    return { accounts: body.accounts as DevAccount[], origin: String(body.identity_origin ?? "") };
  } catch {
    return null;
  }
}

export async function fetchDevAccounts(): Promise<DevAccount[] | null> {
  return (await fetchDevRoster())?.accounts ?? null;
}

/** The address that gives this account its own cookie jar: w-<hash>.localhost:PORT. */
export function identityUrl(account: DevAccount): string {
  const { protocol, hostname, port } = window.location;
  const suffix = port ? ":" + port : "";
  // 127.0.0.1 和 *.localhost 都能到本地服务；用子域名形式才能让 Cookie 分开。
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
