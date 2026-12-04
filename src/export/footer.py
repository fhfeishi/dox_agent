"""报告页脚：写清这份报告实际用了什么模型（设计 §7.8）。

同一份报告，两个用户配不同模型结果会不同——这是可接受的，前提是报告自己说清用了什么，
否则无法复现也无法对比。所以写进正文末尾，不依赖界面。
"""

from datetime import datetime

from .. import task_models
from ..agent import providers
from ..auth import CURRENT_USER


def model_footer(settings) -> str:
    """本次导出所用模型与思考设置，一行。"""
    chosen = task_models.choice(settings.state_dir, "analysis", CURRENT_USER.get())
    thinking = task_models.thinking(settings.state_dir, "analysis", CURRENT_USER.get())
    found = providers.resolve(*chosen)
    label = found[1].label if found else chosen[1]
    state = "思考开启" if thinking else "思考关闭" if thinking is False else "无思考开关"
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    return f"本次使用 {label}（{state}）· 生成于 {stamp}"
