"""
Solana Trading Bot - Logging Utility

Structured logging with rotation and trade-specific logging using Loguru.
All logs are written to both console and files with proper formatting.
"""

import sys
from pathlib import Path
from datetime import datetime
from typing import Optional
from loguru import logger

# Remove default handler
logger.remove()


def setup_logging(
    log_level: str = "INFO",
    log_dir: str = "./logs",
    enable_console: bool = True,
    enable_file: bool = True,
    rotation: str = "10 MB",
    retention: str = "7 days"
) -> None:
    """
    Configure logging for the trading bot.
    
    Args:
        log_level: Minimum log level (DEBUG, INFO, WARNING, ERROR)
        log_dir: Directory for log files
        enable_console: Enable console output
        enable_file: Enable file logging
        rotation: Log rotation size or time
        retention: How long to keep log files
    """
    # Create log directory
    log_path = Path(log_dir)
    log_path.mkdir(parents=True, exist_ok=True)
    
    # Console handler with colors
    if enable_console:
        logger.add(
            sys.stderr,
            level=log_level,
            format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
                   "<level>{level: <8}</level> | "
                   "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
                   "<level>{message}</level>",
            colorize=True
        )
    
    # Main log file
    if enable_file:
        logger.add(
            log_path / "bot_{time:YYYY-MM-DD}.log",
            level=log_level,
            format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | "
                   "{name}:{function}:{line} | {message}",
            rotation=rotation,
            retention=retention,
            compression="zip"
        )
        
        # Separate trade log
        logger.add(
            log_path / "trades_{time:YYYY-MM-DD}.log",
            level="INFO",
            format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {message}",
            filter=lambda record: record["extra"].get("trade_log", False),
            rotation="1 day",
            retention="30 days"
        )
        
        # Error log
        logger.add(
            log_path / "errors.log",
            level="ERROR",
            format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level} | "
                   "{name}:{function}:{line} | {message}\n{exception}",
            rotation="5 MB",
            retention="14 days",
            backtrace=True,
            diagnose=True
        )


class TradeLogger:
    """
    Specialized logger for trade operations.
    
    Logs are written to both main log and separate trade log file
    for easy auditing and analysis.
    """
    
    def __init__(self):
        self._logger = logger.bind(trade_log=True)
    
    def trade_discovered(
        self,
        token_address: str,
        token_symbol: Optional[str] = None,
        source: str = "twitter"
    ) -> None:
        """Log when a new token is discovered."""
        self._logger.info(
            f"DISCOVERED | Token: {token_address} | "
            f"Symbol: {token_symbol or 'Unknown'} | Source: {source}"
        )
    
    def security_check(
        self,
        token_address: str,
        passed: bool,
        score: float,
        details: str = ""
    ) -> None:
        """Log security check results."""
        status = "PASSED" if passed else "FAILED"
        self._logger.info(
            f"SECURITY {status} | Token: {token_address} | "
            f"Score: {score:.1f} | {details}"
        )
    
    def buy_executed(
        self,
        token_address: str,
        amount_sol: float,
        token_amount: float,
        price: float,
        tx_signature: str
    ) -> None:
        """Log successful buy execution."""
        self._logger.info(
            f"BUY | Token: {token_address} | "
            f"Spent: {amount_sol:.4f} SOL | "
            f"Received: {token_amount:.4f} | "
            f"Price: ${price:.8f} | TX: {tx_signature}"
        )
    
    def sell_executed(
        self,
        token_address: str,
        token_amount: float,
        received_sol: float,
        price: float,
        profit_percent: float,
        reason: str,
        tx_signature: str
    ) -> None:
        """Log successful sell execution."""
        profit_str = f"+{profit_percent:.2f}%" if profit_percent >= 0 else f"{profit_percent:.2f}%"
        self._logger.info(
            f"SELL | Token: {token_address} | "
            f"Sold: {token_amount:.4f} | "
            f"Received: {received_sol:.4f} SOL | "
            f"Price: ${price:.8f} | "
            f"P/L: {profit_str} | "
            f"Reason: {reason} | TX: {tx_signature}"
        )
    
    def stop_loss_triggered(
        self,
        token_address: str,
        entry_price: float,
        current_price: float,
        loss_percent: float
    ) -> None:
        """Log stop loss trigger."""
        self._logger.warning(
            f"STOP LOSS | Token: {token_address} | "
            f"Entry: ${entry_price:.8f} | "
            f"Current: ${current_price:.8f} | "
            f"Loss: {loss_percent:.2f}%"
        )
    
    def take_profit_triggered(
        self,
        token_address: str,
        entry_price: float,
        current_price: float,
        profit_percent: float
    ) -> None:
        """Log take profit trigger."""
        self._logger.success(
            f"TAKE PROFIT | Token: {token_address} | "
            f"Entry: ${entry_price:.8f} | "
            f"Current: ${current_price:.8f} | "
            f"Profit: +{profit_percent:.2f}%"
        )
    
    def capital_preserved(
        self,
        initial_capital: float,
        total_profit: float,
        profit_percent: float
    ) -> None:
        """Log capital preservation milestone."""
        self._logger.success(
            f"CAPITAL PRESERVED | Initial: {initial_capital:.4f} SOL | "
            f"Profit: {total_profit:.4f} SOL | "
            f"Return: +{profit_percent:.2f}%"
        )
    
    def error(self, message: str, **kwargs) -> None:
        """Log trade-related error."""
        self._logger.error(f"ERROR | {message}", **kwargs)


# Global trade logger instance
trade_logger = TradeLogger()

# Re-export main logger
__all__ = ["logger", "trade_logger", "setup_logging"]
