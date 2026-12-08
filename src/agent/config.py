"""Configuration shared by local parsing, API models and the agent."""

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

DOX_AGENT_ROOT = Path(__file__).resolve().parents[2]
CORPORA_ROOT_DEFAULT = DOX_AGENT_ROOT / ".knowledge"
PILOT_CORPORA = (
    "自然科学基金-AI与机器人自动化",
    "自然科学基金-AI与医疗",
    "自然科学基金-AI与农业",
    "自然科学基金-AI与大数据",
    "自然科学基金-AI与材料",
    "自然科学基金-AI与金融经济",
)


def env_files() -> tuple[Path, ...]:
    """The .env files Settings reads; later files win, and exported variables beat all of them.

    Changed in F6/Q4 (2026-10-19): the parent directory's .env (DOX_AGENT_ROOT.parent / ".env") used
    to be read automatically. It is now read only when DOX_ENV_FILE names it (or any other file),
    with the same lower priority than the project .env. Old line:
    env_file=(DOX_AGENT_ROOT.parent / ".env", DOX_AGENT_ROOT / ".env"). See .logsdev/cleanup-log.md.
    """
    extra = os.environ.get("DOX_ENV_FILE")
    return (Path(extra), DOX_AGENT_ROOT / ".env") if extra else (DOX_AGENT_ROOT / ".env",)


class Settings(BaseSettings):
    model_name: str = Field(
        default="deepseek-flash", validation_alias=AliasChoices("MODEL_NAME", "DEEPSEEK_MODEL")
    )
    model_base_url: str = Field(
        default="https://api.deepseek.com",
        validation_alias=AliasChoices("MODEL_BASE_URL", "DEEPSEEK_BASE_URL"),
    )
    model_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("MODEL_API_KEY", "DEEPSEEK_API_KEY")
    )
    dashscope_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("DASHSCOPE_API_KEY")
    )
    corpora_root: Path = CORPORA_ROOT_DEFAULT
    state_dir: Path | None = None
    user_dir: Path | None = None
    embedding_path: str = ""
    embedding_device: str = "cpu"
    embedding_query_prompt: str = ""
    warmup_query: str = ""
    corpora: list[dict] = Field(default_factory=list)
    corpora_enabled: list[str] = Field(
        default_factory=lambda: list(PILOT_CORPORA),
        validation_alias=AliasChoices("CORPORA_ENABLED"))
    web_provider: str = "crawl4ai"
    web_sessions_file: Path | None = None
    firecrawl_api_key: SecretStr | None = None
    firecrawl_base_url: str = "https://api.firecrawl.dev"
    mineru_cmd: str = 'mineru-kit parse "{pdf}" -o "{out}/result.zip" --tier basic --ocr-mode auto --format zip'
    mineru_home: Path | None = None
    mineru_fallback_tier: str = ""
    mineru_timeout: float = Field(default=1200, ge=30, le=7200)
    parse_quality_grades: Annotated[dict, NoDecode] = Field(
        default_factory=dict, validation_alias=AliasChoices("PARSE_QUALITY_GRADES"))
    retrieve_retry: int = Field(default=1, ge=0, le=1)
    max_model_calls: int = Field(default=12, ge=3, le=40)
    retrieve_context_tokens: int = Field(default=24000, ge=1024, le=200000)
    retrieve_report_tokens: int = Field(default=12000, ge=512, le=200000)
    history_tokens: int = Field(default=12000, ge=0, le=200000)
    answer_timeout: float = Field(default=180, ge=10, le=600)
    run_timeout: float = Field(default=180, ge=10, le=600)
    # 情报分析要比一次问答慢得多：它要先检索库内证据，再写一份完整报告。
    # 实测单次 147 秒（2026-12-07），用问答的 180 秒上限只要有别的任务在跑就超时，
    # 接口于是返回 502「模型调用失败」——那不是模型的问题，是预算给少了。
    intelligence_timeout: float = Field(default=600, ge=60, le=1800)
    langsmith_tracing: bool = False
    dev_login: bool = Field(default=True, validation_alias=AliasChoices("DOX_DEV_LOGIN"))
    langsmith_api_key: SecretStr | None = None
    langsmith_project: str = "dox-agent"
    review_model_api_key: SecretStr | None = None
    review_model_base_url: str = ""
    review_model_name: str = ""
    review_model_timeout: int | None = None
    review_run_timeout: int | None = None
    review_max_calls: int | None = None
    review_chunk_chars: int | None = None
    review_max_document_chars: int | None = None
    review_max_output_tokens: int | None = None
    model_config = SettingsConfigDict(
        env_file=env_files(),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    @field_validator("parse_quality_grades", mode="before")
    @classmethod
    def _parse_grades(cls, value):
        """A JSON object from the environment; anything else is empty, i.e. no grading (A2-b)."""
        if value is None or value == "":
            return {}
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                return {}
        return value if isinstance(value, dict) else {}

    @field_validator("review_model_timeout", "review_run_timeout", "review_max_calls", "review_chunk_chars",
                     "review_max_document_chars", "review_max_output_tokens", mode="before")
    @classmethod
    def _lenient_review_number(cls, value):
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    @model_validator(mode="after")
    def _derive_state_dir(self):
        if self.state_dir is None:
            object.__setattr__(self, "state_dir", Path(self.corpora_root) / ".state")
        if self.user_dir is None:
            default_state = Path(self.corpora_root) / ".state"
            self.user_dir = (Path(self.corpora_root).parent / ".local" / "usr"
                             if Path(self.state_dir) == default_state else Path(self.state_dir) / "usr")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
