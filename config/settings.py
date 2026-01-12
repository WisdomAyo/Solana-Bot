"""
Solana Trading Bot - Configuration Module

Centralized configuration management with Pydantic validation.
All settings are loaded from environment variables with sensible defaults.
"""

from typing import Optional
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from pathlib import Path


class SolanaSettings(BaseSettings):
    """Solana blockchain configuration."""
    
    private_key: str = Field(
        ...,
        description="Base58 encoded Solana private key"
    )
    rpc_url: str = Field(
        default="https://api.mainnet-beta.solana.com",
        description="Primary Solana RPC endpoint"
    )
    rpc_backup_url: Optional[str] = Field(
        default=None,
        description="Backup RPC endpoint for failover"
    )
    
    model_config = SettingsConfigDict(
        env_prefix="SOLANA_",
        extra="ignore"
    )


class TwitterSettings(BaseSettings):
    """Twitter API configuration."""
    
    bearer_token: str = Field(..., description="Twitter API v2 Bearer Token")
    api_key: Optional[str] = Field(default=None)
    api_secret: Optional[str] = Field(default=None)
    access_token: Optional[str] = Field(default=None)
    access_secret: Optional[str] = Field(default=None)
    
    model_config = SettingsConfigDict(
        env_prefix="TWITTER_",
        extra="ignore"
    )


class BirdeyeSettings(BaseSettings):
    """Birdeye API configuration."""
    
    api_key: str = Field(..., description="Birdeye API key")
    base_url: str = Field(
        default="https://public-api.birdeye.so",
        description="Birdeye API base URL"
    )
    
    model_config = SettingsConfigDict(
        env_prefix="BIRDEYE_",
        extra="ignore"
    )


class RugCheckSettings(BaseSettings):
    """RugCheck API configuration."""
    
    api_key: Optional[str] = Field(default=None)
    base_url: str = Field(
        default="https://api.rugcheck.xyz/v1",
        description="RugCheck API base URL"
    )
    
    model_config = SettingsConfigDict(
        env_prefix="RUGCHECK_",
        extra="ignore"
    )


class TradingSettings(BaseSettings):
    """Trading parameters configuration."""
    
    initial_capital_sol: float = Field(
        default=1.0,
        ge=0.01,
        description="Initial trading capital in SOL"
    )
    max_trade_amount_sol: float = Field(
        default=0.1,
        ge=0.001,
        description="Maximum amount per trade in SOL"
    )
    stop_loss_percent: float = Field(
        default=15.0,
        ge=1.0,
        le=50.0,
        description="Stop loss percentage"
    )
    take_profit_multiplier: float = Field(
        default=2.0,
        ge=1.1,
        description="Take profit target multiplier (2.0 = 100% gain)"
    )
    max_slippage_percent: float = Field(
        default=5.0,
        ge=0.1,
        le=50.0,
        description="Maximum slippage tolerance"
    )
    priority_fee_microlamports: int = Field(
        default=50000,
        ge=0,
        description="Priority fee in microlamports"
    )
    
    model_config = SettingsConfigDict(
        env_prefix="",
        extra="ignore"
    )


class RiskSettings(BaseSettings):
    """Risk management configuration."""
    
    max_daily_loss_sol: float = Field(
        default=0.5,
        ge=0.01,
        description="Maximum daily loss before shutdown"
    )
    max_consecutive_losses: int = Field(
        default=3,
        ge=1,
        description="Max consecutive losses before pause"
    )
    capital_preserve_threshold: float = Field(
        default=200.0,
        ge=100.0,
        description="Profit threshold to preserve capital (%)"
    )
    
    model_config = SettingsConfigDict(
        env_prefix="",
        extra="ignore"
    )


class SecurityThresholds(BaseSettings):
    """Token security thresholds."""
    
    min_rugcheck_score: int = Field(
        default=60,
        ge=0,
        le=100,
        description="Minimum RugCheck score (0-100)"
    )
    min_liquidity_usd: float = Field(
        default=10000.0,
        ge=0,
        description="Minimum liquidity in USD"
    )
    max_top_holder_percent: float = Field(
        default=20.0,
        ge=0,
        le=100,
        description="Maximum top holder percentage"
    )
    
    model_config = SettingsConfigDict(
        env_prefix="",
        extra="ignore"
    )


class TelegramSettings(BaseSettings):
    """Telegram notification settings."""
    
    bot_token: Optional[str] = Field(default=None)
    chat_id: Optional[str] = Field(default=None)
    
    @property
    def is_configured(self) -> bool:
        return bool(self.bot_token and self.chat_id)
    
    model_config = SettingsConfigDict(
        env_prefix="TELEGRAM_",
        extra="ignore"
    )


class BotSettings(BaseSettings):
    """General bot settings."""
    
    trading_mode: str = Field(
        default="paper",
        description="Trading mode: 'live' or 'paper'"
    )
    log_level: str = Field(
        default="INFO",
        description="Logging level"
    )
    database_path: str = Field(
        default="./data/trading_bot.db",
        description="SQLite database path"
    )
    
    @field_validator("trading_mode")
    @classmethod
    def validate_mode(cls, v: str) -> str:
        v = v.lower()
        if v not in ("live", "paper"):
            raise ValueError("trading_mode must be 'live' or 'paper'")
        return v
    
    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, v: str) -> str:
        v = v.upper()
        valid_levels = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
        if v not in valid_levels:
            raise ValueError(f"log_level must be one of {valid_levels}")
        return v
    
    model_config = SettingsConfigDict(
        env_prefix="",
        extra="ignore"
    )


class Settings:
    """
    Main settings container that aggregates all configuration sections.
    
    Usage:
        from config.settings import settings
        
        # Access Solana RPC
        rpc_url = settings.solana.rpc_url
        
        # Check trading mode
        if settings.bot.trading_mode == "live":
            ...
    """
    
    _instance: Optional["Settings"] = None
    
    def __new__(cls) -> "Settings":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance
    
    def __init__(self):
        if self._initialized:
            return
        
        # Load all settings sections
        self.solana = SolanaSettings()
        self.twitter = TwitterSettings()
        self.birdeye = BirdeyeSettings()
        self.rugcheck = RugCheckSettings()
        self.trading = TradingSettings()
        self.risk = RiskSettings()
        self.security = SecurityThresholds()
        self.telegram = TelegramSettings()
        self.bot = BotSettings()
        
        # Ensure database directory exists
        db_path = Path(self.bot.database_path)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        
        self._initialized = True
    
    @property
    def is_live_mode(self) -> bool:
        """Check if bot is running in live trading mode."""
        return self.bot.trading_mode == "live"
    
    @property
    def is_paper_mode(self) -> bool:
        """Check if bot is running in paper trading mode."""
        return self.bot.trading_mode == "paper"


# Singleton instance
settings = Settings()
