"""Configuration shared by local parsing, API models and the agent."""

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

DOX_AGENT_ROOT = Path(__file__).resolve().parents[2]
# 方案 A（每个直接子目录 = 一个自包含资料库）：
# .knowledge/<corpus>/ 内含 source/（原始文件）、datadb/（sqlite）、vectordb/（向量库）。
CORPORA_ROOT_DEFAULT = DOX_AGENT_ROOT / ".knowledge"
# 一期在架的两个资料库（用户 2026-12-02 确认锁死）。其余库目录保留，但系统不读取。
PILOT_CORPORA = ("自然科学基金-AI与机器人自动化", "自然科学基金-AI与医疗")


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
    # DeepSeek retired deepseek-chat / deepseek-reasoner on 2026-07-24; V4 names are the current ones.
    # 2026-12-03: the id is ``deepseek-flash``. ``deepseek-v4-flash`` still resolves but the model
    # behind it was retired on 2026-09-10 and now routes to DeepSeek-V4.1-Flash, so the old name is
    # a legacy alias rather than a model. Taken from GET /models, not from memory.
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
    # 2026-11-25: a second provider. Only the key lives here; the endpoint and the model names come
    # from the static catalogue in agent/providers.py, so a request can never redirect them.
    dashscope_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("DASHSCOPE_API_KEY")
    )
    # Model calls always connect directly and never use the system proxy (HTTP(S)_PROXY); there is
    # no switch (user, 2026-10-20). An old MODEL_USE_PROXY line in .env is ignored.
    # §10: all local persistence lives under CORPORA_ROOT (default .knowledge); no data/ dir.
    # 语料根：其下每个直接子目录是一个自包含资料库（source/datadb/vectordb）。
    corpora_root: Path = CORPORA_ROOT_DEFAULT
    # 应用级状态目录（会话/报告/覆盖）；缺省从 corpora_root 派生为 <corpora_root>/.state。
    state_dir: Path | None = None
    user_dir: Path | None = None
    embedding_path: str = ""
    embedding_device: str = "cpu"
    embedding_query_prompt: str = ""
    # B6: the corpus is configurable, so nothing may hard-code one corpus' names or queries.
    warmup_query: str = ""
    # H1: corpus registry. CORPORA is a JSON list overriding id/name/kind/domain
    # per corpus-root-relative path.
    corpora: list[dict] = Field(default_factory=list)
    # 一期只在架两个资料库（2026-12-02，用户确认锁死）：目录名列表，默认就是这两个。
    # 扫描层面就排除，所以概览、领域分析、检索、注册表都看不到被排除的库。
    # 显式传 CORPORA_ENABLED=[] 才关闭过滤（测试夹具与单库部署用）。
    corpora_enabled: list[str] = Field(
        default_factory=lambda: list(PILOT_CORPORA),
        validation_alias=AliasChoices("CORPORA_ENABLED"))
    web_provider: str = "crawl4ai"
    web_sessions_file: Path | None = None
    firecrawl_api_key: SecretStr | None = None
    firecrawl_base_url: str = "https://api.firecrawl.dev"
    # K13: mineru CLI (external). Template must contain {pdf} and {out}; run once per PDF.
    # `zip` emits markdown.md + middle_json.json (+images) in one parse.
    # Local MinerU (资料库数据接口 E1, 2026-10-28): on CPU the basic tier parses 2.5–5.5 s a page and
    # finished every sample within 14 minutes, while standard timed out at 20 minutes on all three; one
    # document gets at most 20 minutes (user, Q4). Use --tier standard on a machine with a GPU.
    mineru_cmd: str = 'mineru-kit parse "{pdf}" -o "{out}/result.zip" --tier basic --ocr-mode auto --format zip'
    mineru_home: Path | None = None
    # PDF 解析鲁棒性 (2026-11-03): when the first tier fails (crash, empty output, page mismatch) or
    # leaves under 80% of pages with text, parse once more at this tier and keep the better result.
    # Timeouts are not retried at a slower tier; flash is never a fallback (whether it sends files
    # off the machine is unverified). Off by default: on the 11 GB WSL dev box a standard-tier run
    # alongside the test suite took the whole VM down (2026-11-03). Set MINERU_FALLBACK_TIER=standard
    # only on a machine with the memory (or GPU) for the local VLM.
    mineru_fallback_tier: str = ""
    mineru_timeout: float = Field(default=1200, ge=30, le=7200)
    # A2-b (2026-11-04): parse quality *grades* as a configurable hint, never a pass/fail verdict.
    # The thresholds are NOT verified standards (B3): the default is empty, which means no grade is
    # shown at all. Shape: ``{"grade": {"min_coverage": 0.8, "max_unreadable_chars": 0,
    # "max_sparse_pages": 3}}`` — every key optional, a grade applies only when all its keys hold;
    # the first grade whose keys all hold wins, so order the dict from the strictest to the loosest.
    # An invalid entry is ignored (``quality_grade`` returns None) rather than refusing to start.
    # ``NoDecode`` keeps pydantic-settings from JSON-decoding the env value itself, so an unusable
    # value reaches the validator below (which turns it into "no grading") instead of raising.
    parse_quality_grades: Annotated[dict, NoDecode] = Field(
        default_factory=dict, validation_alias=AliasChoices("PARSE_QUALITY_GRADES"))
    # Removed 8 settings nothing read any more (F4/Q3, 2026-10-19): max_research_steps, max_rounds,
    # evidence_routing, max_searches, max_reads, model_context_tokens, answer_reserve_tokens,
    # research_timeout. Old .env values are ignored (extra="ignore"). See .logsdev/cleanup-log.md;
    # restore with: git show 4ce4616:src/agent/config.py
    retrieve_retry: int = Field(default=1, ge=0, le=1)  # L6: at most one bounded re-retrieve
    max_model_calls: int = Field(default=12, ge=3, le=40)
    # D-L3/D-L8: conservative token budget (no tiktoken); uncalibrated.
    retrieve_context_tokens: int = Field(default=24000, ge=1024, le=200000)
    retrieve_report_tokens: int = Field(default=12000, ge=512, le=200000)
    history_tokens: int = Field(default=12000, ge=0, le=200000)
    answer_timeout: float = Field(default=180, ge=10, le=600)
    run_timeout: float = Field(default=180, ge=10, le=600)
    langsmith_tracing: bool = False
    # 开发阶段专用补丁（上线前整段删除，见 .logsdev/开发阶段的补丁/）。
    # 默认开启：开发测试机上一台机器要同时登多个账户，登录页下拉省去反复输用户名。
    # 需要回到"生产形态"时设 DOX_DEV_LOGIN=0，登录页就退回原来的文本框。
    dev_login: bool = Field(default=True, validation_alias=AliasChoices("DOX_DEV_LOGIN"))
    langsmith_api_key: SecretStr | None = None
    langsmith_project: str = "dox-agent"
    # Review model overrides (F6/Q4): read from the project .env like everything else. An exported
    # REVIEW_* variable still wins (review/model_client.py checks os.environ first). Empty means
    # "reuse MODEL_*". Numbers stay lenient as before: invalid -> default, out of range -> clamped
    # in model_client.config().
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
