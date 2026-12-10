"""报告页脚：写清这份报告实际用了什么模型（设计 §7.8）。"""

from datetime import datetime

from ..agent import providers


def model_footer(settings, recorded: dict | None = None) -> str:
    """这份报告实际用的模型与思考设置，一行。"""
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    if not (recorded and recorded.get("model")):
        return f"生成于 {stamp}（早期报告未记录模型）"
    chosen = (recorded.get("provider", ""), recorded["model"])
    thinking = recorded.get("thinking")
    found = providers.resolve(*chosen)
    label = found[1].label if found else chosen[1]
    state = "思考开启" if thinking else "思考关闭" if thinking is False else "无思考开关"
    return f"本次使用 {label}（{state}）· 生成于 {stamp}"
