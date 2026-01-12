"""
Solana Trading Bot - Capital Manager

Manages capital allocation, preservation strategy, and
trading with profits after reaching the 200% threshold.
"""

from typing import Optional, Dict
from dataclasses import dataclass, field
from decimal import Decimal
from datetime import datetime

from utils.logger import logger, trade_logger


@dataclass
class CapitalState:
    """Current state of capital management."""
    
    initial_capital: Decimal
    current_capital: Decimal
    total_profit: Decimal
    preserved_capital: Decimal  # Capital locked after threshold
    available_for_trading: Decimal
    
    # Tracking
    profit_percent: float
    is_capital_preserved: bool
    trades_with_profit_only: bool
    
    @property
    def total_value(self) -> Decimal:
        return self.current_capital + self.preserved_capital


class CapitalManager:
    """
    Manages trading capital with preservation strategy.
    
    Strategy:
    1. Start with initial capital
    2. Trade normally until 200% profit threshold
    3. After 200% profit, preserve original capital
    4. Continue trading with ONLY the profits
    """
    
    def __init__(
        self,
        initial_capital_sol: float,
        preserve_threshold_pct: float = 200.0,
        max_position_pct: float = 10.0
    ):
        """
        Initialize capital manager.
        
        Args:
            initial_capital_sol: Initial trading capital in SOL
            preserve_threshold_pct: Profit % to trigger preservation
            max_position_pct: Max % of available capital per trade
        """
        self._initial = Decimal(str(initial_capital_sol))
        self._current = Decimal(str(initial_capital_sol))
        self._preserved = Decimal(0)
        self._threshold = preserve_threshold_pct
        self._max_position_pct = max_position_pct
        
        self._is_preserved = False
        self._total_realized_profit = Decimal(0)
        
        logger.info(
            f"Capital manager initialized: {initial_capital_sol} SOL, "
            f"preserve at {preserve_threshold_pct}%"
        )
    
    @property
    def initial_capital(self) -> Decimal:
        """Get initial capital amount."""
        return self._initial
    
    @property
    def current_capital(self) -> Decimal:
        """Get current available capital."""
        return self._current
    
    @property
    def preserved_capital(self) -> Decimal:
        """Get preserved (locked) capital."""
        return self._preserved
    
    @property
    def total_capital(self) -> Decimal:
        """Get total capital (current + preserved)."""
        return self._current + self._preserved
    
    @property
    def total_profit(self) -> Decimal:
        """Get total realized profit."""
        return self._total_realized_profit
    
    @property
    def profit_percent(self) -> float:
        """Get total profit percentage."""
        if self._initial > 0:
            return float(self._total_realized_profit / self._initial * 100)
        return 0.0
    
    @property
    def is_capital_preserved(self) -> bool:
        """Check if capital preservation has been triggered."""
        return self._is_preserved
    
    @property
    def available_for_trading(self) -> Decimal:
        """Get capital available for trading."""
        if self._is_preserved:
            # Only trade with profits after preservation
            return max(Decimal(0), self._current - self._initial)
        return self._current
    
    def get_max_position_size(self) -> Decimal:
        """Calculate maximum position size for next trade."""
        available = self.available_for_trading
        max_size = available * (Decimal(str(self._max_position_pct)) / 100)
        
        # Ensure minimum viable trade
        min_trade = Decimal("0.01")  # 0.01 SOL minimum
        
        return max(min_trade, max_size)
    
    def can_trade(self, amount_sol: Optional[Decimal] = None) -> bool:
        """
        Check if trading is allowed.
        
        Args:
            amount_sol: Specific amount to check
            
        Returns:
            True if trading is allowed
        """
        available = self.available_for_trading
        
        if available <= Decimal("0.01"):
            return False
        
        if amount_sol and amount_sol > available:
            return False
        
        return True
    
    def allocate_for_trade(self, amount_sol: Decimal) -> bool:
        """
        Allocate capital for a trade.
        
        Args:
            amount_sol: Amount to allocate
            
        Returns:
            True if allocation successful
        """
        if not self.can_trade(amount_sol):
            logger.warning(
                f"Cannot allocate {amount_sol} SOL, "
                f"available: {self.available_for_trading}"
            )
            return False
        
        self._current -= amount_sol
        logger.debug(f"Allocated {amount_sol} SOL for trade")
        return True
    
    def record_trade_result(
        self,
        invested_sol: Decimal,
        returned_sol: Decimal
    ) -> None:
        """
        Record the result of a completed trade.
        
        Args:
            invested_sol: Amount invested
            returned_sol: Amount returned
        """
        profit = returned_sol - invested_sol
        self._current += returned_sol
        self._total_realized_profit += profit
        
        # Check if preservation threshold reached
        if not self._is_preserved:
            if self.profit_percent >= self._threshold:
                self._trigger_preservation()
        
        logger.info(
            f"Trade result: {invested_sol} -> {returned_sol} SOL "
            f"(P/L: {profit:+.4f} SOL)"
        )
    
    def _trigger_preservation(self) -> None:
        """Trigger capital preservation."""
        self._preserved = self._initial
        self._is_preserved = True
        
        trade_logger.capital_preserved(
            initial_capital=float(self._initial),
            total_profit=float(self._total_realized_profit),
            profit_percent=self.profit_percent
        )
        
        logger.info(
            f"🎯 CAPITAL PRESERVED! "
            f"Initial {self._initial} SOL locked. "
            f"Trading with profits only: {self.available_for_trading} SOL"
        )
    
    def get_state(self) -> CapitalState:
        """Get current capital state."""
        return CapitalState(
            initial_capital=self._initial,
            current_capital=self._current,
            total_profit=self._total_realized_profit,
            preserved_capital=self._preserved,
            available_for_trading=self.available_for_trading,
            profit_percent=self.profit_percent,
            is_capital_preserved=self._is_preserved,
            trades_with_profit_only=self._is_preserved
        )
    
    def add_capital(self, amount_sol: Decimal) -> None:
        """Add capital (e.g., from external deposit)."""
        self._current += amount_sol
        logger.info(f"Added {amount_sol} SOL to capital")
    
    def withdraw(self, amount_sol: Decimal) -> bool:
        """
        Withdraw capital (only from non-preserved).
        
        Args:
            amount_sol: Amount to withdraw
            
        Returns:
            True if withdrawal successful
        """
        available = self.available_for_trading
        
        if amount_sol > available:
            logger.warning(
                f"Cannot withdraw {amount_sol} SOL, "
                f"available: {available}"
            )
            return False
        
        self._current -= amount_sol
        logger.info(f"Withdrew {amount_sol} SOL")
        return True
