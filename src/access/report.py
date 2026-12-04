"""Watermark identity for exported reports: who exported it, whether it carries 保密, and
whether any cited document came in through a grant (design §7.7).

三类水印按「是否含」升级，不按内容比例：报告里只要有一份资料是靠申请查阅拿到的，
整份就升级为时间水印（身份 + 授权起止），并在首页注明来源科室。
"""

from .request import profile as profile_of
from .request import store as store_of
from .watermark import credential, identity


def report_mark(app, request, citations) -> tuple[str, bool, float | None]:
    """(水印文案, 是否含保密, 最早到期时间)。

    有第三项就说明含申请查阅的资料，导出时据此升级为时间水印；``None`` 表示全是自己科室的。
    """
    profile = profile_of(app, request)
    current = store_of(app)
    if not (profile and current):
        return "", False, None
    template = current.watermark()["template"]
    grant = current.watermark()["grant"]
    classified = any((current.label(entry.get("doc_id", "")) or {}).get("classified")
                     for entry in citations)
    # 引用里凡是靠授权才读得到的，取最早到期的那份：水印写的是「这批材料最晚能用到哪天」。
    untils = [grant["until"] for entry in citations
              if (grant := current.active_grant(profile.username, entry.get("doc_id", "")))]
    until = min(untils) if untils else None
    mark = credential(profile, until, template, grant) if until else identity(profile, template)
    return mark, classified, until


def sources(citations) -> list[str]:
    """含申请查阅资料时，报告首页要写清来源科室（去重、保序）。"""
    names: list[str] = []
    for entry in citations:
        name = str(entry.get("section_name") or "")
        if name and name not in names:
            names.append(name)
    return names


def banner(mark: str, classified: bool) -> str:
    return f"> 水印：{mark}{'（保密）' if classified else ''}\n\n" if mark else ""
