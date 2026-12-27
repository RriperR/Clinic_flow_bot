from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

_BASE_DIR = Path(__file__).resolve().parent.parent
_ENV_FILE = _BASE_DIR / ".env"

# Приоритет источников (pydantic-settings): переменные окружения процесса >
# значения из .env > дефолты полей. Так shell-переменные перекрывают .env.
_BASE_CONFIG = SettingsConfigDict(env_file=_ENV_FILE, env_file_encoding="utf-8", extra="ignore")


class BotSettings(BaseSettings):
    model_config = _BASE_CONFIG

    mode: Literal["login", "transition", "full"] = Field("full", validation_alias="BOT_MODE")
    origin: str = Field("", validation_alias="PASSKEY_ORIGIN")

    def application_url(self) -> str:
        url = urlsplit(self.origin)
        if (
            url.scheme != "https"
            or not url.hostname
            or url.username is not None
            or url.port == 0
            or url.path not in ("", "/")
            or url.query
            or url.fragment
            or "\\" in self.origin
            or any(c.isspace() for c in self.origin)
        ):
            raise ValueError("Set PASSKEY_ORIGIN to the HTTPS address of Clinic Flow")
        return self.origin.rstrip("/") + "/"

    username: str = Field("", validation_alias="BOT_USERNAME")
    token: str = Field("", validation_alias="BOT_TOKEN")
    report_chat_id: str | None = Field(None, validation_alias="REPORT_CHAT_ID")
    # Список читаем как сырую строку и парсим в property: иначе pydantic-settings
    # пытается распарсить значение env как JSON.
    admin_chat_ids_raw: str = Field("", validation_alias="ADMIN_CHAT_IDS")

    @property
    def admin_chat_ids(self) -> list[str]:
        return [item.strip() for item in self.admin_chat_ids_raw.replace(";", ",").split(",") if item.strip()]


class DbSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=_ENV_FILE, env_file_encoding="utf-8", env_prefix="DB_", extra="ignore")

    host: str = "localhost"
    port: int = 5432
    name: str = ""
    user: str = ""
    password: str = ""

    @property
    def url(self) -> str:
        return URL.create(
            "postgresql+asyncpg",
            username=self.user,
            password=self.password,
            host=self.host,
            port=self.port,
            database=self.name,
        ).render_as_string(hide_password=False)


class SheetsSettings(BaseSettings):
    model_config = _BASE_CONFIG

    positions_export: bool = Field(False, validation_alias="EXPORT_SCHEDULE_POSITIONS")
    require_aliases: bool = Field(False, validation_alias="REQUIRE_SCHEDULE_ALIASES")
    workers_export_sheet: str = Field("Сотрудники (экспорт)", validation_alias="WORKERS_EXPORT_SHEET")
    pairs_sheet: str = Field("Пары сотрудников", validation_alias="PAIRS_SHEET_NAME")
    surveys_sheet: str = Field("Опросы", validation_alias="SURVEYS_SHEET_NAME")
    shifts_source_sheet: str = Field("Расписание смен", validation_alias="SHIFTS_SOURCE_SHEET_NAME")
    shift_report_sheet: str = Field("Отчёт по сменам", validation_alias="SHIFT_REPORT_SHEET_NAME")
    main_table: str = Field("", validation_alias=AliasChoices("GOOGLE_BOT_SPREADSHEET_ID", "TABLE"))
    schedule_table: str = Field("", validation_alias="GOOGLE_SCHEDULE_SPREADSHEET_ID")
    schedule_sheet: str = Field("Таблицы", validation_alias="GOOGLE_SCHEDULE_WORKSHEET")
    knowledge_table: str = Field("", validation_alias="KNOWLEDGE_TABLE")
    credentials_path: Path = Field(
        _BASE_DIR / "q-bot-key2.json", validation_alias=AliasChoices("GOOGLE_CREDENTIALS_PATH", "CREDENTIALS_PATH")
    )

    @field_validator("main_table", "knowledge_table", "schedule_table", "schedule_sheet")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()


class LlmSettings(BaseSettings):
    # Провайдер-агностично: base_url выбирает провайдера (любой OpenAI-совместимый
    # эндпоинт), model — модель по умолчанию.
    model_config = SettingsConfigDict(env_file=_ENV_FILE, env_file_encoding="utf-8", env_prefix="LLM_", extra="ignore")

    api_key: str = ""
    base_url: str = ""
    model: str = ""
    max_tokens: int = 1024
    timeout: float = 30

    @field_validator("base_url")
    @classmethod
    def _strip_slash(cls, value: str) -> str:
        return value.rstrip("/")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    bot: BotSettings = Field(default_factory=BotSettings)
    db: DbSettings = Field(default_factory=DbSettings)
    sheets: SheetsSettings = Field(default_factory=SheetsSettings)
    llm: LlmSettings = Field(default_factory=LlmSettings)
    log_dir: Path = _BASE_DIR / "logs"


def load_settings() -> Settings:
    return Settings()
