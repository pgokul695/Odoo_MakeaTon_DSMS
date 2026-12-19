from typing import Literal
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")
    app_name: str = "Mock MoRTH"
    app_env: Literal["development", "test", "production"] = "development"
    simulation_enabled: bool = True


settings = Settings(_env_file=".env")
