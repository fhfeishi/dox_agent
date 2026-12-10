
from .request import profile as profile_of
from .request import store as store_of
from .watermark import credential, identity


def report_mark(app, request, citations) -> tuple[str, bool, float | None]:
    """(水印文案, 是否含保密, 最早到期时间)。"""
    profile = profile_of(app, request)
    current = store_of(app)
    if not (profile and current):
        return "", False, None
    template = current.watermark()["template"]
    grant = current.watermark()["grant"]
    classified = any((current.label(entry.get("doc_id", "")) or {}).get("classified")
                     for entry in citations)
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
