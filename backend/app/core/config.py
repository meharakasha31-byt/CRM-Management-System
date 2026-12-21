from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: SecretStr = Field(validation_alias="DATABASE_URL")
    auth_secret_key: SecretStr | None = Field(default=None, validation_alias="AUTH_SECRET_KEY")
    mfa_encryption_key: SecretStr | None = Field(default=None, validation_alias="MFA_ENCRYPTION_KEY")
    app_name: str = "DeepVision CRM API"
    access_token_minutes: int = Field(default=15, ge=5, le=60, validation_alias="ACCESS_TOKEN_MINUTES")
    refresh_token_days: int = Field(default=14, ge=1, le=60, validation_alias="REFRESH_TOKEN_DAYS")
    cookie_secure: bool = Field(default=False, validation_alias="COOKIE_SECURE")
    mfa_required_roles: str = Field(default="admin,ceo", validation_alias="MFA_REQUIRED_ROLES")
    cors_origins: str = Field(
        default="http://127.0.0.1:5173,http://localhost:5173",
        validation_alias="CORS_ORIGINS",
    )

    @property
    def mfa_required_role_keys(self) -> set[str]:
        return {role.strip().lower() for role in self.mfa_required_roles.split(",") if role.strip()}

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


settings = Settings()