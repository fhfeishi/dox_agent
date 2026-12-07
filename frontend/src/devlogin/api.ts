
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

export function identityUrl(account: DevAccount, origin?: string): string {
  const base = (origin || window.location.origin).replace(/\/$/, "");
  return `${base}/login?u=${encodeURIComponent(account.username)}`;
}

export function accountLabel(account: DevAccount): string {
  const scope = [account.department, account.section].filter(Boolean).join(" · ");
  const kind = account.type_label || (account.class === "admin" ? "管理员" : "科室成员");
  return [account.username, kind, scope].filter(Boolean).join(" ｜ ");
}
