"""报告页脚：写清这份报告实际用了什么模型（设计 §7.8）。

同一份报告，两个用户配不同模型结果会不同——这是可接受的，前提是报告自己说清用了什么，
否则无法复现也无法对比。所以写进正文末尾，不依赖界面。
"""

from datetime import datetime

from ..agent import providers


def model_footer(settings, recorded: dict | None = None) -> str:
    """这份报告实际用的模型与思考设置，一行。

    用报告生成时记下的身份（``recorded``）——同一份报告可能是存量分析、情报分析或周期总结
    产出的，导出时再按当前设置去猜，会把「情报分析用 deepseek 生成」写成 analysis 槽里的 qwen。

    老报告没有这条记录：只写生成时间，不写模型名。编一个可能错的模型名，比不写更糟——
    读者会拿它当依据去复现。
    """
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    if not (recorded and recorded.get("model")):
        return f"生成于 {stamp}（早期报告未记录模型）"
    chosen = (recorded.get("provider", ""), recorded["model"])
    thinking = recorded.get("thinking")
    found = providers.resolve(*chosen)
    label = found[1].label if found else chosen[1]
    state = "思考开启" if thinking else "思考关闭" if thinking is False else "无思考开关"
    return f"本次使用 {label}（{state}）· 生成于 {stamp}"
