"""导出接口清单校验（设计 §6.1）。

「把文件从系统送到用户电脑」的入口必须全部登记。新增导出而漏登记时这条测试报错——
否则某天多出一个不带水印的下载口，没人会发现。
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOC = ROOT / ".logsdev" / "权限系统-design" / "design" / "一期设计.md"

# 只认真正把文件字节送给用户的端点。上传（POST /files）、返回 JSON 的预览
# （/markdown 给前端渲染用）不算导出——它们不产出能存到磁盘的文件。
# 先抓所有 GET/POST 路径，再在 Python 里筛：正则里用 $ 判断「/file 结尾」在跨行文本里不可靠。
ROUTE_PATTERN = re.compile(r'@router\.(?:get|post)\("([^"]+)"')


def _is_export(path: str) -> bool:
    """真正把文件字节送给用户的路径。上传与 JSON 预览不算。"""
    return (path.endswith("/file") or "/export" in path or path.endswith(".pdf"))


def _declared_endpoints() -> set[str]:
    """代码里真实的导出路径，已拼上 APIRouter 的前缀。

    文档写完整路径（``/api/review/documents/{id}/file``），代码里常只写后缀
    （``/documents/{id}/file``），前缀声明在 ``APIRouter(prefix=...)`` 上。
    """
    found = set()
    for path in (ROOT / "src").rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        body = path.read_text(encoding="utf-8")
        prefix = re.search(r'APIRouter\(\s*prefix\s*=\s*"([^"]*)"', body)
        head = prefix.group(1) if prefix else ""
        for match in ROUTE_PATTERN.finditer(body):
            route = match.group(1)
            if _is_export(route):
                found.add(head + route if head and not route.startswith(head) else route)
    return found


def test_no_export_returns_a_stored_original_without_a_watermark():
    """导出必须带水印（设计 §6）。

    2026-12-04 实测发现：审查模块的 /api/review/documents/{id}/file、
    /guidelines/{id}/file、/evidence/{id}/file 三个下载口直接 FileResponse 原件，
    不加水印，也不转 PDF。这条测试把它们钉住，修好之前一直红。
    """
    offenders = []
    for path in (ROOT / "src").rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        body = path.read_text(encoding="utf-8")
        for match in ROUTE_PATTERN.finditer(body):
            route = match.group(1)
            if not _is_export(route):
                continue
            # 取这个装饰器之后到下一个装饰器之间的函数体。
            tail = body[match.end():]
            nxt = tail.find("@router.")
            func = tail[:nxt if nxt >= 0 else len(tail)]
            if "FileResponse" in func and "ExportJob" not in func:
                offenders.append(f"{path.relative_to(ROOT)} → {route}")
    assert not offenders, "这些导出直接下发原件、没有水印：" + "; ".join(offenders)


def test_every_export_endpoint_is_registered_in_the_design():
    """每个导出端点都要在 §6.1 的表里出现，反过来表里的也要真实存在。"""
    declared = _declared_endpoints()
    assert declared, "没有找到任何导出端点，正则可能失效了"
    text = DOC.read_text(encoding="utf-8")
    # 只看 §6.1 那张表：文档别处也会用 `GET /api/...` 的写法描述非导出接口。
    start = text.index("### 6.1 导出接口清单")
    end = text.index("## 7.", start) if "## 7." in text[start:] else len(text)
    table = text[start:end]
    # 文档写成 `GET /api/...`，带方法；这里只取路径部分来比对。
    documented = {item.split(" ", 1)[1] if " " in item else item
                  for item in re.findall(r"`((?:GET|POST) /[^`]+)`", table)}

    missing = {item for item in declared if item not in documented}
    assert not missing, f"这些导出端点没有登记进设计 §6.1：{sorted(missing)}"

    stale = {item for item in documented if item not in declared}
    assert not stale, f"设计 §6.1 里这些端点已不存在：{sorted(stale)}"
