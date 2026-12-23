import os
from dataclasses import dataclass

@dataclass(frozen=True)
class Settings:
    app_name: str = os.getenv("APP_NAME", "Shadow")
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-6.3-astra")
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./shadow.db")
    web_password: str = os.getenv("WEB_PASSWORD", "")
    session_secret: str = os.getenv("SESSION_SECRET", "")
    telegram_bot_token: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    telegram_allowed_user_ids: str = os.getenv("TELEGRAM_ALLOWED_USER_IDS", "")
    secure_cookies: bool = os.getenv("SECURE_COOKIES", "true").lower() == "true"

    @property
    def allowed_telegram_ids(self):
        return {int(x.strip()) for x in self.telegram_allowed_user_ids.split(",") if x.strip()}

settings = Settings()
