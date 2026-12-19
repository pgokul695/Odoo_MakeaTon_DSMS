from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from pydantic import PositiveInt, SecretStr
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_name: str = "FirstGear"
    app_env: Literal["development", "test", "staging", "production"] = "development"
    allow_public_school_registration: bool = True
    database_url: str
    jwt_secret_key: SecretStr
    access_token_expire_minutes: PositiveInt = 60
    frontend_url: str = "http://localhost:3000"
    trusted_origins_csv: str = ""
    trusted_hosts_csv: str = ""
    storage_dir: str = ""
    email_provider: Literal["development", "test", "resend"] = "development"
    resend_api_key: SecretStr = SecretStr("")
    email_from: str = ""
    email_reply_to: str = ""
    invitation_token_expire_hours: PositiveInt = 48
    email_verification_expire_hours: PositiveInt = 24
    password_reset_expire_minutes: PositiveInt = 30
    morth_api_base_url: str = "http://localhost:8001"
    default_timezone: str = "Asia/Kolkata"
    osrm_base_url: str = ""
    routing_matrix_ttl_hours: PositiveInt = 168
    routing_fallback_circuity: float = 1.35
    routing_car_speed_kmh: float = 28.0
    routing_scooter_speed_kmh: float = 24.0
    payment_provider: Literal["razorpay", "test"] = "razorpay"
    razorpay_mode: Literal["test", "live"] = "test"
    razorpay_key_id: str = ""
    razorpay_key_secret: SecretStr = SecretStr("")
    razorpay_webhook_secret: SecretStr = SecretStr("")

    def model_post_init(self, context):
        ZoneInfo(self.default_timezone)
        if not self.database_url.startswith("postgresql+psycopg://"):
            raise ValueError("PostgreSQL with psycopg is required")
        if self.email_provider == "test" and self.app_env != "test":
            raise ValueError("Test provider requires test environment")
        key = self.jwt_secret_key.get_secret_value()
        url = urlsplit(self.frontend_url)
        if len(key) < 32 or len(set(key)) < 12 or key.startswith("replace"):
            raise ValueError("Generate JWT_SECRET_KEY with openssl rand -hex 32")
        if (
            not url.hostname
            or url.username
            or self.frontend_url != f"{url.scheme}://{url.netloc}"
            or url.scheme not in ("http", "https")
        ):
            raise ValueError("Expected frontend origin")
        if self.app_env in ("production", "staging") and (
            url.scheme != "https"
            or self.email_provider != "resend"
            or ":password@" in self.database_url
        ):
            raise ValueError("Configure HTTPS, database credentials and Resend")
        if self.email_provider == "resend" and not (
            self.resend_api_key.get_secret_value() and self.email_from
        ):
            raise ValueError("Missing Resend configuration")

    @property
    def trusted_origins(self) -> list[str]:
        origins: list[str] = [self.frontend_url]
        parsed = urlsplit(self.frontend_url)
        if self.app_env in ("development", "test") and parsed.hostname in (
            "localhost",
            "127.0.0.1",
        ):
            alt_host = "127.0.0.1" if parsed.hostname == "localhost" else "localhost"
            port_part = f":{parsed.port}" if parsed.port else ""
            alt = f"{parsed.scheme}://{alt_host}{port_part}"
            if alt not in origins:
                origins.append(alt)
        for raw in self.trusted_origins_csv.split(","):
            item = raw.strip().rstrip("/")
            if not item:
                continue
            u = urlsplit(item)
            if u.scheme in ("http", "https") and u.netloc and item not in origins:
                origins.append(item)
        return origins

    @property
    def trusted_hosts(self) -> list[str]:
        hosts: list[str] = ["127.0.0.1", "localhost"]
        parsed = urlsplit(self.frontend_url)
        if parsed.hostname and parsed.hostname not in hosts:
            hosts.append(parsed.hostname)
        for raw in self.trusted_hosts_csv.split(","):
            h = raw.strip().lower()
            if h and h not in hosts:
                hosts.append(h)
        return hosts


settings = Settings(_env_file=".env")
