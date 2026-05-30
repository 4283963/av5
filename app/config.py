from __future__ import annotations

from enum import Enum
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(str, Enum):
    DEVELOPMENT = "development"
    TESTING = "testing"
    STAGING = "staging"
    PRODUCTION = "production"


class DatabaseConfig(BaseSettings):
    host: str = Field(default="localhost", alias="DB_HOST")
    port: int = Field(default=3306, alias="DB_PORT")
    user: str = Field(default="root", alias="DB_USER")
    password: str = Field(default="", alias="DB_PASSWORD")
    name: str = Field(default="payment_gateway", alias="DB_NAME")
    pool_size: int = Field(default=20, alias="DB_POOL_SIZE")
    max_overflow: int = Field(default=10, alias="DB_MAX_OVERFLOW")

    model_config = SettingsConfigDict(extra="ignore")

    @property
    def url(self) -> str:
        return f"mysql+pymysql://{self.user}:{self.password}@{self.host}:{self.port}/{self.name}?charset=utf8mb4"


class AlipayConfig(BaseSettings):
    app_id: str = Field(default="", alias="ALIPAY_APP_ID")
    private_key_path: str = Field(default="", alias="ALIPAY_PRIVATE_KEY")
    public_key_path: str = Field(default="", alias="ALIPAY_PUBLIC_KEY")
    gateway: str = Field(default="https://openapi.alipaydev.com/gateway.do", alias="ALIPAY_GATEWAY")
    notify_url: str = Field(default="", alias="ALIPAY_NOTIFY_URL")
    return_url: str = Field(default="", alias="ALIPAY_RETURN_URL")

    model_config = SettingsConfigDict(extra="ignore")

    @property
    def private_key(self) -> str:
        if self.private_key_path and Path(self.private_key_path).exists():
            return Path(self.private_key_path).read_text(encoding="utf-8")
        return ""

    @property
    def public_key(self) -> str:
        if self.public_key_path and Path(self.public_key_path).exists():
            return Path(self.public_key_path).read_text(encoding="utf-8")
        return ""


class WeChatConfig(BaseSettings):
    app_id: str = Field(default="", alias="WECHAT_APP_ID")
    mch_id: str = Field(default="", alias="WECHAT_MCH_ID")
    api_key: str = Field(default="", alias="WECHAT_API_KEY")
    cert_path: str = Field(default="", alias="WECHAT_API_CERT")
    key_path: str = Field(default="", alias="WECHAT_API_KEY_PATH")
    gateway: str = Field(default="https://api.mch.weixin.qq.com", alias="WECHAT_GATEWAY")
    notify_url: str = Field(default="", alias="WECHAT_NOTIFY_URL")

    model_config = SettingsConfigDict(extra="ignore")


class JWTConfig(BaseSettings):
    secret_key: str = Field(default="change-me-in-production", alias="JWT_SECRET_KEY")
    algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    expire_minutes: int = Field(default=30, alias="JWT_EXPIRE_MINUTES")

    model_config = SettingsConfigDict(extra="ignore")


class AppConfig(BaseSettings):
    env: Environment = Field(default=Environment.DEVELOPMENT, alias="APP_ENV")
    host: str = Field(default="0.0.0.0", alias="APP_HOST")
    port: int = Field(default=8000, alias="APP_PORT")
    log_level: str = Field(default="info", alias="LOG_LEVEL")
    payment_timeout_minutes: int = Field(default=30, alias="PAYMENT_TIMEOUT_MINUTES")
    max_retry_times: int = Field(default=3, alias="MAX_RETRY_TIMES")

    model_config = SettingsConfigDict(extra="ignore")


class Settings(BaseSettings):
    app: AppConfig = Field(default_factory=AppConfig)
    db: DatabaseConfig = Field(default_factory=DatabaseConfig)
    jwt: JWTConfig = Field(default_factory=JWTConfig)
    alipay: AlipayConfig = Field(default_factory=AlipayConfig)
    wechat: WeChatConfig = Field(default_factory=WeChatConfig)

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def is_development(self) -> bool:
        return self.app.env == Environment.DEVELOPMENT

    @property
    def is_testing(self) -> bool:
        return self.app.env == Environment.TESTING

    @property
    def is_production(self) -> bool:
        return self.app.env == Environment.PRODUCTION


settings = Settings()


def get_settings() -> Settings:
    return settings


def override_settings(new_settings: Settings) -> None:
    global settings
    settings = new_settings
