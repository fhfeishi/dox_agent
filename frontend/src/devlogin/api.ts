
export type DevAccount = {
  username: string;
  class: "business" | "admin";
  type_label: string;
  admin_role: string;
  department: string;
  section: string;
  disabled: boolean;
  signed_in: boolean;
  slug: string;
};

export type DevRoster = { accounts: DevAccount[]; origin: string };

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

/**
 * 一个身份的地址（2026-12-07）。
 *
 * 每个账户必须落在**不同主机名**上：cookie 按域共享，同主机下开两个标签仍然是同一个
 * 会话，后登录的会把前一个顶掉——这正是「登入另一个用户后整个界面都变成那个用户」。
 * 所以把 slug 放到子域名里（w-abc.localhost:8077）。浏览器把 *.localhost 都解析到本机，
 * 不用改 hosts。
 */
export function identityUrl(account: DevAccount, origin?: string): string {
  const base = new URL(origin || window.location.origin);
  const host = base.hostname;
  const local = host === "localhost" || host === "127.0.0.1" || host.endsWith(".localhost");
  if (!local) return `${base.origin}/login?u=${encodeURIComponent(account.username)}`;
  const port = base.port ? `:${base.port}` : "";
  return `${base.protocol}//${account.slug}.localhost${port}/login?u=${encodeURIComponent(account.username)}`;
}

export function accountLabel(account: DevAccount): string {
  const scope = [account.department, account.section].filter(Boolean).join(" · ");
  const kind = account.type_label || (account.class === "admin" ? "管理员" : "科室成员");
  return [account.username, kind, scope].filter(Boolean).join(" ｜ ");
}
