
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .. import expert_memory, expert_review
from ..auth import ADMIN_ONLY


class Entries(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[str] = Field(max_length=200)


def install(app, ctx):
    router = APIRouter(dependencies=ADMIN_ONLY)
    settings = ctx.settings

    def owner(request: Request) -> str:
        return request.state.user[0]

    def payload_for(request: Request) -> dict:
        stored = expert_memory.load(settings.state_dir, owner(request))
        return {
            "profile": {"items": stored["profile"], "limit": expert_memory.PROFILE_LIMIT},
            "practice": {"items": stored["practice"], "limit": expert_memory.PRACTICE_LIMIT},
            "last_review": expert_review.status(settings.state_dir, owner(request)),
        }

    @router.get("/api/expert/memory")
    async def read_memory(request: Request):
        """Both texts, with their budgets, so the page can show how full each one is."""
        return payload_for(request)

    @router.put("/api/expert/memory/{target}")
    async def write_memory(target: str, body: Entries, request: Request):
        """Rewrite one text: the person deleting or reordering what was remembered."""
        try:
            expert_memory.replace(settings.state_dir, owner(request), target, body.items)
        except expert_memory.ExpertMemoryError as exc:
            raise HTTPException(422, str(exc)) from exc
        return payload_for(request)

    @router.delete("/api/expert/memory/{target}")
    async def clear_memory(target: str, request: Request):
        try:
            expert_memory.clear(settings.state_dir, owner(request), target)
        except expert_memory.ExpertMemoryError as exc:
            raise HTTPException(422, str(exc)) from exc
        return payload_for(request)

    app.include_router(router)
