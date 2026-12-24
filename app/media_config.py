"""Private attachments are optional. Never infer cloud credentials from the host."""

import os
import re
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class S3Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="S3_", hide_input_in_errors=True, str_strip_whitespace=True)

    endpoint_url: str
    bucket: str = Field(pattern=r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
    region: str = Field(min_length=1)
    access_key_id: SecretStr = Field(min_length=1)
    secret_access_key: SecretStr = Field(min_length=1)
    prefix: str = "clinic/media"
    addressing_style: Literal["path", "virtual", "auto"] = "path"
    url_ttl: int = Field(default=900, ge=60, le=3600)

    @field_validator("endpoint_url")
    @classmethod
    def validate_endpoint(cls, value):
        url = urlsplit(value)
        if (
            url.scheme != "https"
            or not url.hostname
            or url.username is not None
            or url.query
            or url.fragment
            or url.port == 0
            or url.path not in ("", "/")
        ):
            raise ValueError("Expected HTTPS S3 endpoint without credentials or bucket")
        return value.rstrip("/")

    @field_validator("prefix")
    @classmethod
    def validate_prefix(cls, value):
        value = value.strip("/")
        if not re.fullmatch(r"[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*", value):
            raise ValueError("Use a dedicated non-empty prefix")
        return value


def media_settings() -> S3Settings | None:
    match os.getenv("MEDIA_BACKEND", "local"):
        case "local":
            return None
        case "s3":
            return S3Settings()
        case _:
            raise ValueError("Invalid MEDIA_BACKEND")
