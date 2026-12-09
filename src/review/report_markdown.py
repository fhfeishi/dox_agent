"""审查报告正文：Markdown 直出，再交给统一导出管线渲染 PDF 并加水印。

2026-12-09 之前这条路径先构造 DOCX、再 docx→markdown→PDF 两次转换，排版有损：
时间戳原样带出 `2026-12-08T02:22:50.347413+00:00`，句子被拦腰折断。改为直接产出
Markdown，一次渲染，格式由 PDF 渲染器统一控制。
"""

from datetime import datetime

from .presentation import LEVELS, present_report

STATUS = {"pass": "通过", "pending": "待核实", "na": "不适用"}
LEVEL_TAG = {"high": "高", "medium": "中", "low": "低"}


def _when(value: str) -> str:
    """ISO 时间 → 2026-12-08 10:22（本地时区），解析不了就原样返回。"""
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone().strftime("%Y-%m-%d %H:%M")
    except (ValueError, AttributeError):
        return value or ""


def _mark(item: dict) -> str:
    if item.get("level"):
        return f"修改建议 · {LEVELS[item['level']]}"
    return STATUS.get(item.get("status", ""), item.get("status", ""))


def _item(item: dict, index: int, *, suggestion_label: str) -> list[str]:
    lines = [f"#### {index}. {item['title']}", "", f"**{_mark(item)}**", ""]
    if item.get("detail"):
        lines += [item["detail"], ""]
    if item.get("suggestion"):
        lines += [f"**{suggestion_label}** {item['suggestion']}", ""]
    if item.get("source"):
        lines += [f"判断依据：{item['source']}", ""]
    if item.get("coverage") == "partial":
        lines += ["读取覆盖：部分内容（如图片文字）未读取，完整结果未能核对。", ""]
    if item.get("mapping") and item["mapping"] != "confirmed":
        lines += ["章节范围：自动识别或未定位，尚未人工确认。", ""]
    for calc in item.get("calculations", []):
        verdict = "一致" if calc["ok"] else "不一致"
        lines += [f"复算：{calc['expression']} → {calc['computed_yuan']:g} 元，{verdict}", ""]
    return lines


def _location(run: dict, page) -> str:
    found = (run.get("source_locations") or {}).get(str(page))
    if not found:
        return f"原文位置：{page}"
    unit = "页" if found["kind"] == "pdf" else "文本块"
    return f"原文位置：{found['filename']} · 第 {found['source_page']} {unit}"


def export_markdown(run: dict) -> str:
    run = present_report(run)
    professional = run["request"].get("kind") == "professional"
    reader = run.get("reader_report") or {}
    levels = reader["levels"]
    document = run.get("document") or {}
    heading = (document.get("metadata") or {}).get("title") or document.get("filename") or "申请书"
    lines: list[str] = [
        f"# {'专业审查报告' if professional else '形式审查报告'}",
        "",
        f"## {heading}",
        "",
        f"本次预审修改建议：高 {levels['high']} 项、中 {levels['medium']} 项、低 {levels['low']} 项；"
        f"{len(reader['pending'])} 项待核实。以下为内部预审结果，尚未覆盖的资格与政策要求仍需人工审核。",
        "",
        "| 项 | 内容 |",
        "| --- | --- |",
        f"| 审查模版 | {run['rule']['name']} · v{run['rule']['version']} |",
        f"| 生成时间 | {_when(run['created_at'])} |",
    ]
    if professional:
        mode = (f"历史评价 · 评价时点 {run['request']['cutoff_date']}"
                if run["request"]["mode"] == "historical" else "更新建议")
        lines.append(f"| 评价方式 | {mode} |")
    lines += ["", "## 审核范围", "", run["rule"]["scope_note"] or "依据所选模版开展审查，结果表示是否符合本模版要求。", ""]

    revised = [c for c in run["rule"]["checks"] if c.get("enabled", True) and c.get("revised")]
    if revised:
        lines += ["### 模版人工修订", ""]
        for check in revised:
            original = (check["original"] or {}).get("requirement", "")
            lines += [f"- **{check['title']}**：原文要求“{original}”；本模版人工修订为“{check['requirement']}”，"
                      f"按修订后要求执行。"]
        lines.append("")
    lines += ["PDF 使用文件物理页码；DOCX 使用文本块编号。报告固定保存当次规则、文档信息与证据快照。", ""]

    lines += ["## 审核结论与修改清单", "", reader.get("summary", "请查看下方逐项结果。"), ""]
    for heading, key in [("一、规范方面需要处理的问题", "issues"),
                         ("二、研究方案的具体修改建议", "technical"),
                         ("三、待补充材料与待核实事项", "pending")]:
        lines += [f"### {heading}", ""]
        items = reader.get(key, [])
        if not items:
            lines += ["本次未列出此类事项，不代表未核验的内容已经通过。", ""]
        for index, item in enumerate(items, 1):
            lines += _item(item, index, suggestion_label="建议：")
    if reader.get("missing_documents"):
        lines += ["### 尚未提供的依据文件", ""]
        lines += [f"{i}. {name}" for i, name in enumerate(reader["missing_documents"], 1)]
        lines.append("")

    if not professional:
        lines += ["## 规范性审核", ""]
    for finding in run["findings"]:
        lines += [f"### {finding['title']}", "", f"**{_mark(finding)}**", ""]
        lines += [finding["detail"], ""]
        if finding.get("page"):
            lines += [_location(run, finding["page"]), ""]
        lines += [f"判断依据：{finding['source']}", ""]
        if finding.get("coverage") == "partial":
            lines += ["读取覆盖：部分内容（如图片文字）未读取，完整结果未能核对。", ""]
        if finding.get("mapping") and finding["mapping"] != "confirmed":
            lines += ["章节范围：自动识别或未定位，尚未人工确认。", ""]
        if finding.get("suggestion"):
            lines += [f"**修改建议：** {finding['suggestion']}", ""]
        for calc in finding.get("calculations", []):
            verdict = "一致" if calc["ok"] else "不一致"
            lines += [f"复算：{calc['expression']} → {calc['computed_yuan']:g} 元，{verdict}", ""]

    if not professional:
        tech = run["technical"]
        lines += ["## 技术分析与修改建议", ""]
        for row in tech.get("coverage", []):
            if row["state"] == "missing":
                lines += [f"- 未完成评价：{row['title']}（本次模版启用，模型未给出有效意见）"]
        if tech.get("coverage"):
            lines.append("")
        if tech.get("summary"):
            lines += [tech["summary"], ""]
        if tech.get("error"):
            lines += [f"模型评议未完成：{tech['error']}", ""]
        for card in tech["cards"]:
            lines += [f"### {card['title']}", "", f"**{_mark(card)}**", "", card["assessment"], ""]
            if card.get("quote"):
                lines += [f"> {card['quote']}", ""]
            if card.get("page"):
                lines += [_location(run, card["page"]), ""]
            if card.get("suggestion"):
                lines += [f"**建议：** {card['suggestion']}", ""]
            lines += [f"评议方式：{card['basis']}", ""]
            if card.get("evidence_ids"):
                lines += [f"关联证据：{', '.join(card['evidence_ids'])}", ""]

        lines += ["## 参考证据", ""]
        for evidence in tech["evidence"]:
            lines += [f"### {evidence['title']}", "",
                      f"{evidence['id']} · {evidence.get('published') or '发表时间未明确'} · "
                      f"{evidence.get('origin') or evidence.get('kind', '参考资料')}", "",
                      evidence["summary"], ""]
            if evidence.get("url"):
                lines += [evidence["url"], ""]
        if not tech["evidence"]:
            lines += ["本次未匹配到截止日期前的相关证据，不能据此确认原创性。", ""]

    audit = run.get("audit")
    if audit:
        unit = "页" if document.get("kind") == "pdf" else "文本块"
        lines += ["## 附录：审核范围与执行情况", "",
                  f"服务：{audit['provider']}；模型：{audit['model']}；调用次数：{len(audit['calls'])}；"
                  f"已读取非空{unit}数：{len(audit['coverage_pages'])}", ""]
        if audit.get("verification"):
            v = audit["verification"]
            lines += [f"最终复核：{v['completed']}/{v['total']} 项完成；{v['pending']} 项未完成最终复核。"
                      f"复核完成不等于结论通过。", ""]
        lines += ["逐项待核实状态与证据见正文；原始模型输出和调用记录保存在本次审核的 JSON 文件中。", ""]
    return "\n".join(lines)
