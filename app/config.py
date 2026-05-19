"""Configuration loaded from environment variables."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Alpaca
    alpaca_api_key: str
    alpaca_secret_key: str
    alpaca_paper: bool = True

    # Telegram
    telegram_bot_token: str
    telegram_chat_id: str

    # Alert thresholds
    unusual_move_pct: float = 3.0
    stop_loss_pct: float = -5.0
    take_profit_pct: float = 10.0
    max_position_pct: float = 20.0

    # Schedule
    midday_report_hour_utc: int = 17
    midday_report_minute_utc: int = 30

    # Strategy / Risk scoring
    risk_alert_threshold: int = 60
    risk_score_cache_minutes: int = 15
    risk_backtest_days: int = 504

    # Scanner
    scanner_volume_multiplier: float = 2.5
    scanner_min_price: float = 2.0
    scanner_max_price: float = 500.0


settings = Settings()
