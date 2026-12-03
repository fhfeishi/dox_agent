import { useEffect, useState, type ReactNode } from "react";
import { fetchProfileCard, type ProfileCard } from "../access";
import { Pill } from "./ui";

function Stat({ value, label, tone }: { value: number; label: string; tone?: "warn" }) {
  return <div className="rounded-lg border border-[var(--hairline)] px-2.5 py-2">
    <b className={"block text-emphasis font-semibold " + (tone === "warn" && value ? "text-[var(--red)]" : "")}>{value}</b>
    <span className="text-caption text-[var(--steel)]">{label}</span>
  </div>;
}

/**
 * 右上角用户卡片：不是菜单，是「我是谁、我能读什么、我申请到哪一步」。
 * 数据来自 /api/access/card，一次请求拿全，展开时才取。
 */
export function UserCard({ onOpenRequests, onOpenAdmin, footer }: {
  onOpenRequests: () => void;
  onOpenAdmin?: () => void;
  /** 卡片底部的附加入口（开发期的「登入另一个用户」）；按角色渲染，生产形态为空。 */
  footer?: (card: ProfileCard) => ReactNode;
}) {
  const [card, setCard] = useState<ProfileCard | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    fetchProfileCard().then(setCard).catch((cause) => setError((cause as Error).message));
  }, []);

  if (error) return <p role="alert" className="px-3 py-2 text-caption text-[var(--red)]">{error}</p>;
  if (!card) return <p className="px-3 py-2 text-caption text-[var(--steel)]">正在读取账户…</p>;

  const scope = [card.department, card.section].filter(Boolean).join(" · ");
  return <div className="space-y-2">
    <div className="px-3 pt-1">
      <p className="truncate text-body font-semibold">{card.username}</p>
      <p className="text-caption text-[var(--steel)]">{card.type_label || card.admin_label}</p>
      {scope ? <p className="mt-0.5 text-caption text-[var(--stone)]">{scope}</p> : null}
    </div>

    <div className="grid grid-cols-3 gap-1.5 px-3">
      <Stat value={card.stats.documents} label="可读" />
      <Stat value={card.stats.pending} label="待批" />
      <Stat value={card.stats.expiring} label="临期" tone="warn" />
    </div>

    {!card.recent.length && card.stats.revoked ? <p className="px-3 text-caption text-[var(--steel)]">
      有一批授权已被管理员收回，可在这里查看记录。</p> : null}
    {card.recent.length ? <div className="px-3">
      <p className="mb-1 text-caption text-[var(--steel)]">我的阅读授权</p>
      <ul className="space-y-1">
        {card.recent.slice(0, 3).map((row) => <li key={row.id} className="flex items-center gap-1.5 text-caption">
          <span className="min-w-0 flex-1 truncate" title={row.doc_title}>{row.doc_title}</span>
          <span className={row.days_left <= 7 ? "shrink-0 text-[var(--red)]" : "shrink-0 text-[var(--steel)]"}>
            {row.days_left} 天
          </span>
        </li>)}
      </ul>
    </div> : null}

    <div className="flex flex-wrap items-center gap-1.5 px-3">
      <Pill tone={card.stats.granted ? "mint" : "gray"}>已开通 {card.stats.granted} 批</Pill>
      {card.stats.rejected ? <Pill tone="rose">驳回 {card.stats.rejected}</Pill> : null}
      {card.stats.expired ? <Pill tone="gray">过期 {card.stats.expired}</Pill> : null}
      {card.stats.revoked ? <Pill tone="rose">收回 {card.stats.revoked}</Pill> : null}
      {card.stats.expiring ? <Pill tone="yellow">{card.stats.expiring} 份 7 天内到期</Pill> : null}
    </div>

    <div className="border-t border-[var(--hairline)] pt-1">
      <button type="button" role="menuitem" onClick={onOpenRequests}
        className="block w-full rounded-md px-3 py-1.5 text-left text-body hover:bg-[var(--surface)]">
        我的申请与授权
      </button>
      {onOpenAdmin ? <button type="button" role="menuitem" onClick={onOpenAdmin}
        className="block w-full rounded-md px-3 py-1.5 text-left text-body hover:bg-[var(--surface)]">
        管理台
      </button> : null}
      {footer?.(card)}
    </div>
  </div>;
}
