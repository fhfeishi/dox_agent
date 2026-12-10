
import asyncio

from pydantic import BaseModel, ConfigDict, Field


class TurnOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    allowed_doc_ids: list[str] | None = Field(default=None, min_length=1, max_length=20)
    readable_doc_ids: list[str] | None = None


async def resolve_policy(options: TurnOptions, knowledge, preparation: str = "ready",
                         has_web_sources: bool = False) -> dict:
    policy = options.model_dump()
    policy["scope_doc_ids"] = (policy["allowed_doc_ids"]
                               if policy["allowed_doc_ids"] is not None else policy["readable_doc_ids"])
    if policy["allowed_doc_ids"] is not None:
        docs = await asyncio.to_thread(knowledge.all)
        ids = {doc["doc_id"] for doc in docs}
        if not set(policy["allowed_doc_ids"]) <= ids:
            return {**policy, "route": "clarify", "stop_reason": "scope_missing",
                    "notice": "所选文档已不可用，请重新选择资料。"}
    if preparation != "ready" and has_web_sources:
        return {**policy, "route": "research", "stop_reason": "corpus_" + preparation, "notice": ""}
    if preparation != "ready":
        return {**policy, "route": "research", "stop_reason": "corpus_" + preparation,
                "notice": "资料库正在准备，暂时不能查证；仍可进行一般交流。" if preparation == "running"
                else "该资料库尚未导入文档，暂时不能查证；仍可进行一般交流。" if preparation in {"empty", "uninitialized"}
                else "资料库加载失败，暂时不能查证；仍可进行一般交流。"}
    return {**policy, "route": "research", "stop_reason": "professional", "notice": ""}


def answer_policy(policy: dict) -> str:
    return "事实结论仅依据本轮有效已读资料；是否允许推导由本轮任务契约决定，允许时必须标明前提。缺失部分明确保留，不使用一般知识补齐。"
