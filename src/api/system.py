"""Service health, the model and question composing."""

import asyncio
import os

from fastapi import APIRouter, HTTPException, Request

from .. import model_choice
from ..agent import providers
from ..agent.corpora import default_corpus_info
from ..agent.models import check_model, provider_secret, read_model_status
from ..compose_question import compose as compose_question
from ..compose_question import library_vocabulary, vocabulary_slice
from .common import (
    ComposeRequest,
    ModelCheck,
    ModelChoice,
    logger,
    model_failure_message,
)


def install(app, ctx):
    find_corpus = ctx.find_corpus
    knowledge_for = ctx.knowledge_for
    settings = ctx.settings
    router = APIRouter()

    def status_connection(request: Request) -> dict | None:
        """该账户实际在用的模型连接（2026-12-08）。

        顶栏「分析服务」读的是这张记录。原来不管账户选了什么，都按 .env 里的默认模型读——
        默认模型换成 deepseek-flash 后，选了 qwen 的账户看到红点「检测失败」，而提问一直是通的。
        记录按「地址 + 模型名 + 密钥」哈希分键，所以必须用同一个键读。
        """
        user = getattr(request.state, "user", None)
        choice = (model_choice.current(settings.state_dir, user[0], settings) if user
                  else model_choice.deployment_default(settings))
        found = providers.resolve(*choice) if choice else None
        if found is None:
            return None
        provider, model = found
        key = provider_secret(settings, provider)
        return {"base": provider.base_url, "model": model.name,
                "key": key.get_secret_value() if key else ""}

    @router.get("/api/health")
    async def health(request: Request):
        default_info = await asyncio.to_thread(default_corpus_info, settings)
        active_knowledge = knowledge_for(default_info) if default_info and not default_info.missing else None
        docs_count = await asyncio.to_thread(active_knowledge.count) if active_knowledge else 0
        connection = status_connection(request)
        return {
            "status": "ok",
            "app_id": "dox-agent",
            "model": connection["model"] if connection else settings.model_name,
            "docs_count": docs_count,
            "api_key_configured": bool(connection and connection["key"]) if connection else bool(settings.model_api_key),
            "model_status": await asyncio.to_thread(read_model_status, settings, connection=connection),
            "web_provider": settings.web_provider,
            "preparation": (request.app.state.preparation if default_info is None or active_knowledge is request.app.state.knowledge
                            else default_info.preparation),
            "corpus_id": default_info.id if default_info else "",
            "index_progress": active_knowledge.dense.progress if active_knowledge and active_knowledge.dense else None,
        }

    @router.post("/api/compose-question")
    async def compose_question_text(payload: ComposeRequest):
        if not settings.model_api_key:
            raise HTTPException(503, "模型未配置，无法生成问题；可直接在输入框中填写")
        names, libraries = [], []
        for corpus_id in payload.corpus_ids:
            info = await asyncio.to_thread(find_corpus, corpus_id)
            if info is None:
                raise HTTPException(404, "资料库不存在")
            names.append(info.name)
            libraries.append(info)
        vocabulary = {}
        if libraries and not libraries[0].missing:
            vocabulary = vocabulary_slice(await asyncio.to_thread(library_vocabulary, libraries[0].root),
                                          len(payload.avoid))
        try:
            question = await compose_question(settings, payload.task, payload.elements, payload.intents,
                                              names, payload.note.strip(), payload.period,
                                              vocabulary, payload.avoid)
        except TimeoutError as exc:
            raise HTTPException(504, "生成问题超时，请重试或直接填写") from exc
        except Exception as exc:
            logger.warning("compose question failed: %s: %s", type(exc).__name__, str(exc)[:300])
            reason = model_failure_message(exc, "生成问题超时")
            raise HTTPException(502, f"生成问题失败：{reason}" if reason else f"生成问题失败（{type(exc).__name__}），请重试或直接填写") from exc
        added = [name for names_ in vocabulary.values() for name in names_
                 if name in question and name != payload.scene.strip()]
        return {"question": question, "added": added}

    def model_payload(request: Request) -> dict:
        review = {k: v for k, v in (("REVIEW_MODEL_NAME", os.environ.get("REVIEW_MODEL_NAME") or settings.review_model_name),
                                    ("REVIEW_MODEL_BASE_URL", os.environ.get("REVIEW_MODEL_BASE_URL")
                                     or settings.review_model_base_url)) if v}
        provider_id, model_name = model_choice.current(settings.state_dir, request.state.user[0], settings)
        return {
            "model": settings.model_name, "base_url": settings.model_base_url,
            "api_key_configured": bool(settings.model_api_key),
            "review_override": review,
            "current": {"provider": provider_id, "model": model_name,
                        "context": providers.window(provider_id, model_name)},
            "available": providers.catalogue(),
        }

    @router.get("/api/model")
    async def model_info(request: Request):
        return model_payload(request)

    @router.put("/api/model")
    async def choose_model(payload: ModelChoice, request: Request):
        """Set this account's model. Only a catalogue pair is accepted.

        Deliberately no base_url or api_key field: those come from the catalogue and from .env, so a
        signed-in account can choose *which* model answers but never *where* the request is sent or
        with whose credential.
        """
        try:
            model_choice.write(settings.state_dir, request.state.user[0],
                               payload.provider, payload.model)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        check = await asyncio.to_thread(check_model, settings,
                                        choice=(payload.provider, payload.model))
        return {**model_payload(request), "reachable": bool(check.get("ok")),
                "check_error": check.get("error", "")}

    @router.post("/api/model/check")
    async def check_model_connection(request: Request, payload: ModelCheck | None = None):
        """Probe the configured default, or one catalogue entry when asked.

        The model menu probes the current model when it opens (2026-11-26), so a person sees whether
        the model they are on actually answers instead of finding out mid-answer.
        """
        choice = (payload.provider, payload.model) if payload else model_choice.current(
            settings.state_dir, request.state.user[0], settings)
        return await asyncio.to_thread(check_model, settings, choice=choice)

    app.include_router(router)
