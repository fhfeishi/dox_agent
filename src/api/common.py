"""Request models and helpers the domain routers share (split out of main.py, card B2)."""

import json
import logging
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..custom_tasks import (
    RESERVED_KEYS,
    TaskParameter,
)
from ..knowledge import is_virtual_rel
from ..web_search import normalize_domain

logger = logging.getLogger(__name__)

FILE_MEDIA_TYPES = {".pdf": "application/pdf", ".md": "text/markdown", ".markdown": "text/markdown", ".txt": "text/plain"}
MAX_PREVIEW_BYTES = 200 * 1024 * 1024


def local_path_in_roots(origin: str, settings) -> tuple[Path, str] | None:
    """D3: resolve a stored origin to ``(file, corpus-relative path)``, only inside a configured root.

    Web and manual origins have no file; anything outside the roots is refused, so a stored
    origin can never be turned into an arbitrary filesystem read.
    """
    if "://" in origin or origin.startswith("manual:"):
        return None
    try:
        path = Path(origin).resolve()
    except OSError:
        return None
    root = Path(settings.corpora_root).resolve()
    for allowed in (root, Path(settings.user_dir).resolve()):
        try:
            return path, path.relative_to(allowed).as_posix()
        except ValueError:
            pass
    parts = [part for part in origin.replace("\\", "/").split("/") if part]
    if root.name not in parts:
        return None
    rel = parts[len(parts) - 1 - parts[::-1].index(root.name) + 1:]
    if not rel or any(part in (".", "..") for part in rel):
        return None
    mapped = root.joinpath(*rel).resolve()
    try:
        return mapped, mapped.relative_to(root).as_posix()
    except ValueError:
        return None


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=12000)


class RunContext(BaseModel):
    """W3-A: versioned, user-visible run parameters carried by the client (not authoritative scope)."""
    model_config = ConfigDict(extra="forbid")
    visible_params: dict[str, object] = Field(default_factory=dict)
    param_sources: dict[str, str] = Field(default_factory=dict)
    resource_policy: Literal["local_only", "local_plus_urls"] = "local_only"
    output_intent: str = Field(default="", max_length=200)


class ReplyTo(BaseModel):
    """P10a (2026-11-06): this turn continues the conversation from one earlier answer.

    ``run_id`` names the answered run; ``index`` is the position the reader sees (第 N 个回答) and is
    only echoed as a label; ``quote`` is an optional fragment the reader selected. The server
    re-derives the answer text from its own replay, so a quote is checked against the record, not
    trusted as client text.
    """

    model_config = ConfigDict(extra="forbid")
    run_id: str = Field(min_length=8, max_length=80)
    index: int | None = Field(default=None, ge=1, le=500)
    quote: str = Field(default="", max_length=2000)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    messages: list[ChatMessage] = Field(min_length=1, max_length=20)
    allowed_doc_ids: list[str] | None = Field(default=None, min_length=1, max_length=20)
    section_ids: list[str] | None = Field(default=None, max_length=12)
    task_id: str = Field(default="task1", min_length=1, max_length=80)
    task_version: int | None = Field(default=None, ge=1)
    task_params: dict[str, object] = Field(default_factory=dict, max_length=20)
    corpus_id: str | None = Field(default=None, min_length=1, max_length=120)
    corpus_ids: list[str] | None = Field(default=None, min_length=1, max_length=6)
    web_snapshot_ids: list[str] = Field(default_factory=list, max_length=6)
    run_id: str = Field(default_factory=lambda: uuid4().hex, min_length=8, max_length=80)
    session_key: str | None = Field(default=None, max_length=120)
    run_context: RunContext | None = None
    reply_to: ReplyTo | None = None
    thinking: bool | None = None

    @field_validator("corpus_ids")
    @classmethod
    def corpus_ids_are_unique(cls, value: list[str] | None):
        if value is not None and len(value) != len(set(value)):
            raise ValueError("corpus_ids 不能包含重复资料库")
        return value

    @field_validator("web_snapshot_ids")
    @classmethod
    def web_snapshot_ids_are_unique(cls, value: list[str]):
        if len(value) != len(set(value)):
            raise ValueError("网页快照不能重复选择")
        return value

    @field_validator("allowed_doc_ids")
    @classmethod
    def allowed_doc_ids_are_unique(cls, value: list[str] | None):
        if value is not None and len(value) != len(set(value)):
            raise ValueError("allowed_doc_ids 不能包含重复文档")
        return value


class ReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    domain: str = Field(min_length=1, max_length=120)
    year_from: int = Field(ge=1900, le=2100)
    year_to: int = Field(ge=1900, le=2100)
    template_id: str = Field(min_length=1, max_length=80)
    template_version: int | None = Field(default=None, ge=0, le=100000)
    fund_type: str = Field(default="", max_length=120)
    focus: str = Field(default="", max_length=2000)
    purpose: str = Field(default="研究进展梳理", max_length=200)
    audience: str = Field(default="专业研究人员", max_length=200)
    length: str = Field(default="标准篇幅", max_length=80)
    illustrated: bool = False
    report_mode: Literal["theme", "review"] = "theme"
    doc_ids: list[str] | None = Field(default=None, min_length=1, max_length=20)
    corpus_id: str | None = Field(default=None, min_length=1, max_length=120)
    session_key: str | None = Field(default=None, max_length=120)
    run_id: str | None = Field(default=None, max_length=80)
    parent_run_id: str | None = Field(default=None, max_length=80)
    task_id: str | None = Field(default=None, max_length=80)
    task_version: int | None = Field(default=None, ge=1, le=100000)
    task_params: dict[str, object] = Field(default_factory=dict, max_length=20)
    scope_fingerprint: str | None = Field(default=None, min_length=64, max_length=64)

    @field_validator("doc_ids")
    @classmethod
    def report_doc_ids_are_unique(cls, value: list[str] | None):
        if value is not None and len(value) != len(set(value)):
            raise ValueError("doc_ids 不能包含重复文档")
        return value


class TopicMerge(BaseModel):
    dimension: Literal["场景", "问题", "技术", "成果"]
    names: list[str] = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=60)


class TopicRef(BaseModel):
    dimension: Literal["场景", "问题", "技术", "成果"]
    name: str = Field(min_length=1, max_length=200)


class WebRequest(BaseModel):
    url: str = Field(min_length=1, max_length=4000)


class WebConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_corpus_id: str | None = Field(default=None, min_length=1, max_length=120)
    save_for_run: bool = False


class WebSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=2, max_length=200)
    domains: list[str] = Field(min_length=1, max_length=3)
    time_filter: Literal["any", "month", "year"] = "any"
    limit: int = Field(default=5, ge=1, le=5)

    @field_validator("query")
    @classmethod
    def nonempty_query(cls, value: str):
        if len(value.strip()) < 2:
            raise ValueError("搜索问题至少需要两个非空字符")
        return value.strip()

    @field_validator("domains")
    @classmethod
    def valid_domains(cls, value: list[str]):
        normalized = [normalize_domain(item) for item in value]
        if len(set(normalized)) != len(normalized):
            raise ValueError("搜索域名不能重复")
        return normalized


class ModelCheck(BaseModel):
    """Which catalogue entry to probe; absent means the configured default."""
    model_config = ConfigDict(extra="forbid")
    provider: str = Field(min_length=1, max_length=40)
    model: str = Field(min_length=1, max_length=80)


class ModelChoice(BaseModel):
    """Which catalogue entry to use. Two strings only — no endpoint, no credential (2026-11-25)."""
    model_config = ConfigDict(extra="forbid")
    provider: str = Field(min_length=1, max_length=40)
    model: str = Field(min_length=1, max_length=80)


class ComposeRequest(BaseModel):
    task: Literal["精准问答", "对比分析", "技术研判", "专项报告生成"]
    elements: list[str] = Field(default_factory=list, max_length=8)
    intents: list[str] = Field(default_factory=list, max_length=8)
    corpus_ids: list[str] = Field(min_length=1, max_length=6)
    note: str = Field(default="", max_length=300)
    avoid: list[str] = Field(default_factory=list, max_length=5)
    period: str = Field(default="", max_length=32)

    @field_validator("period")
    @classmethod
    def _year_span(cls, value: str):
        """Empty, or two years with start ≤ end; normalised to the em dash the UI writes."""
        text = value.strip()
        if not text:
            return ""
        match = re.fullmatch(r"((?:19|20)\d{2})[—–~～至到-]((?:19|20)\d{2})", text)
        if match is None or int(match.group(1)) > int(match.group(2)):
            raise ValueError("时间范围须为「起始年—结束年」，且起始年不晚于结束年")
        return f"{match.group(1)}—{match.group(2)}"

    @field_validator("elements", "intents")
    @classmethod
    def _short(cls, values: list[str]) -> list[str]:
        if any(not v.strip() or len(v) > 60 for v in values):
            raise ValueError("关键词须为 1–60 字")
        return [v.strip() for v in values]

    @field_validator("avoid")
    @classmethod
    def _earlier(cls, values: list[str]) -> list[str]:
        return [v.strip()[:400] for v in values if v.strip()]


class ArtifactCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["answer_snapshot", "report"] = "answer_snapshot"
    run_id: str = Field(min_length=8, max_length=80)
    title: str = Field(default="", max_length=200)
    markdown: str = Field(min_length=1, max_length=500000)
    session_key: str | None = Field(default=None, max_length=120)
    corpus_ids: list[str] | None = Field(default=None, max_length=6)


class ArtifactVersionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    markdown: str = Field(min_length=1, max_length=500000)
    status: Literal["draft", "completed"] = "draft"


class FigureReplaceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    figure_id: str = Field(pattern=r"^[a-f0-9]{20}$")


class TaskCopy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_task_id: str


class AssetCreate(BaseModel):
    kind: Literal["prompt", "skill"]
    source_id: str | None = None


class AssetDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int
    name: str | None = Field(default=None, max_length=120)
    purpose: str | None = Field(default=None, max_length=500)
    body: str | None = Field(default=None, max_length=12000)
    variables: list[str] | None = Field(default=None, max_length=30)
    example: str | None = Field(default=None, max_length=1000)
    rules: str | None = Field(default=None, max_length=4000)
    inputs: list[str] | None = Field(default=None, max_length=30)
    prompt_id: str | None = None
    prompt_version: int | None = Field(default=None, ge=0)
    tools: list[str] | None = Field(default=None, max_length=10)
    resource_policy: Literal["local_only", "allow_selected_web"] | None = None
    output_contract: str | None = Field(default=None, max_length=4000)
    test_inputs: dict[str, str] | None = None


class AssetRevision(BaseModel):
    revision: int


class AssetTest(BaseModel):
    inputs: dict[str, str] = Field(default_factory=dict)


class TaskDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    background: str | None = Field(default=None, max_length=4000)
    goal: str | None = Field(default=None, max_length=4000)
    requirements: str | None = Field(default=None, max_length=4000)
    category: str | None = Field(default=None, max_length=120)
    boundaries: str | None = Field(default=None, max_length=4000)
    clarification_conditions: str | None = Field(default=None, max_length=4000)
    output_instructions: str | None = Field(default=None, max_length=4000)
    outline: str | None = Field(default=None, max_length=8000)
    parameter_defaults: dict[str, str] | None = None
    parameters: list[TaskParameter] | None = Field(default=None, max_length=20)
    report_template_id: str | None = Field(default=None, max_length=80)
    report_template_version: int | None = Field(default=None, ge=0, le=100000)
    skill_id: str | None = Field(default=None, max_length=80)
    skill_version: int | None = Field(default=None, ge=1)

    @field_validator("parameter_defaults")
    @classmethod
    def valid_defaults(cls, value):
        if value is not None and (len(value) > 12 or any(
            not key.isidentifier() or len(key) > 40 or len(text) > 500 or key in RESERVED_KEYS
            for key, text in value.items()
        )):
            raise ValueError("参数默认值数量、名称或长度不合法")
        return value


class TaskPublish(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)


class TemplateCopy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_template_id: str


class TemplateDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=80)
    purpose: str | None = Field(default=None, max_length=500)
    content: str | None = Field(default=None, min_length=1, max_length=20000)
    variables: list[str] | None = Field(default=None, max_length=10)


class TemplatePublish(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)


class CorpusCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)


class CorpusRename(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)


class CorpusDescription(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str = Field(default="", max_length=1000)


class CorpusReassociate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    directory: str = Field(min_length=1, max_length=80)


class FileRename(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rel_path: str = Field(min_length=1, max_length=1000)
    new_name: str = Field(min_length=1, max_length=255)


class TargetExtractRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doc_ids: list[str] = Field(min_length=1, max_length=20)
    force: bool = False
    method: Literal["model", "rule"] = "model"

    @field_validator("doc_ids")
    @classmethod
    def target_doc_ids_are_unique(cls, value: list[str]):
        if len(value) != len(set(value)):
            raise ValueError("doc_ids 不能包含重复文档")
        return value


def workspace_path(settings, knowledge) -> Path:
    """K0: keep sessions/notes in the app-level ``state_dir``, independent of the active corpus.

    One-time migration copies a legacy ``<corpus>/datadb/workspace.sqlite3`` if the app-level
    file does not exist yet, so history survives the move.
    """
    target = settings.state_dir / "workspace.sqlite3"
    legacy = knowledge.path.parent / "workspace.sqlite3"
    if not target.exists() and legacy.exists():
        try:
            if legacy.resolve() != target.resolve():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(legacy, target)
        except OSError:
            pass
    return target


FUNDING_LABELS = {"awarded": "批准资助金额", "direct": "直接费用", "total": "总经费",
                  "project_total": "项目总金额"}


def model_failure_message(exc: BaseException, timeout_hint: str) -> str:
    """A readable reason for a failed model call; the provider's own text stays in the log."""
    name = type(exc).__name__
    if "Timeout" in name:
        return timeout_hint
    if "Connection" in name:
        return "无法连接模型服务（DNS 或网络不可达）。模型调用始终直连、不经代理，请检查本机网络与 MODEL_BASE_URL"
    if name in ("AuthenticationError", "PermissionDeniedError", "RateLimitError"):
        return "模型服务拒绝了请求（密钥或额度），请联系管理员"
    return ""


def duplicate_sources(manifest: dict[str, dict]) -> dict[str, str]:
    """Files whose content equals an earlier one, mapped to that file (query 2026-1016 1814: a copy
    under another name is pointed out, and the user keeps or deletes it)."""
    first: dict[str, str] = {}
    copies: dict[str, str] = {}
    for rel, entry in sorted(manifest.items(), key=lambda item: (item[1].get("updated_at") or "", item[0])):
        digest = entry.get("sha256") or ""
        if not digest or is_virtual_rel(rel):
            continue
        if digest in first:
            copies[rel] = first[digest]
        else:
            first[digest] = rel
    return copies


def sse(event: str, data: object) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def prune_web_entries(entries: dict, now: datetime, *, limit: int = 20) -> dict:
    """Bound short-lived URL previews and search result sets for the single-user app."""
    fresh = {key: value for key, value in entries.items() if value["expires_at"] > now}
    if len(fresh) <= limit:
        return fresh
    newest = sorted(fresh.items(), key=lambda item: item[1]["expires_at"], reverse=True)
    return dict(newest[:limit])

