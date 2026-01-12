"""
Solana Trading Bot - Circuit Breaker

Emergency shutdown mechanism based on loss limits,
consecutive losses, and system health checks.
"""

from typing import Optional, Callable, Awaitable
from dataclasses import dataclass
from decimal import Decimal
from datetime import datetime, timedelta

from utils.logger import logger


@dataclass
class CircuitBreakerState:
    """Current state of the circuit breaker."""
    
    is_tripped: bool
    trip_reason: Optional[str]
    trip_time: Optional[datetime]
    
    daily_loss: Decimal
    consecutive_losses: int
    
    can_trade: bool
    cooldown_remaining: Optional[timedelta]


class CircuitBreaker:
    """
    Emergency shutdown mechanism for the trading bot.
    
    Triggers:
    - Maximum daily loss exceeded
    - Too many consecutive losing trades
    - Manual trip
    
    Features:
    - Auto-reset after cooldown
    - Gradual re-enabling
    """
    
    def __init__(
        self,
        max_daily_loss_sol: float = 0.5,
        max_consecutive_losses: int = 3,
        cooldown_minutes: int = 60,
        on_trip_callback: Optional[Callable[[], Awaitable[None]]] = None
    ):
        """
        Initialize circuit breaker.
        
        Args:
            max_daily_loss_sol: Maximum daily loss in SOL
            max_consecutive_losses: Max consecutive losses
            cooldown_minutes: Minutes before auto-reset
            on_trip_callback: Async callback when tripped
        """
        self._max_daily_loss = Decimal(str(max_daily_loss_sol))
        self._max_consecutive = max_consecutive_losses
        self._cooldown = timedelta(minutes=cooldown_minutes)
        self._on_trip = on_trip_callback
        
        # State tracking
        self._is_tripped = False
        self._trip_reason: Optional[str] = None
        self._trip_time: Optional[datetime] = None
        
        self._daily_loss = Decimal(0)
        self._consecutive_losses = 0
        self._last_reset_date = datetime.utcnow().date()
    
    @property
    def is_tripped(self) -> bool:
        """Check if circuit breaker is currently tripped."""
        return self._is_tripped
    
    @property
    def can_trade(self) -> bool:
        """Check if trading is allowed."""
        if self._is_tripped:
            # Check if cooldown has passed
            if self._trip_time:
                elapsed = datetime.utcnow() - self._trip_time
                if elapsed >= self._cooldown:
                    self._auto_reset()
                    return True
            return False
        return True
    
    def record_trade_result(
        self,
        profit_loss_sol: Decimal
    ) -> bool:
        """
        Record a trade result and check triggers.
        
        Args:
            profit_loss_sol: Profit/loss from trade
            
        Returns:
            True if circuit breaker tripped
        """
        # Reset daily counter if new day
        today = datetime.utcnow().date()
        if today > self._last_reset_date:
            self._daily_loss = Decimal(0)
            self._last_reset_date = today
        
        if profit_loss_sol < 0:
            # Record loss
            self._daily_loss += abs(profit_loss_sol)
            self._consecutive_losses += 1
            
            # Check daily loss limit
            if self._daily_loss >= self._max_daily_loss:
                self._trip(
                    f"Daily loss limit exceeded: {self._daily_loss} SOL"
                )
                return True
            
            # Check consecutive losses
            if self._consecutive_losses >= self._max_consecutive:
                self._trip(
                    f"Consecutive losses: {self._consecutive_losses}"
                )
                return True
        else:
            # Reset consecutive losses on win
            self._consecutive_losses = 0
        
        return False
    
    def _trip(self, reason: str) -> None:
        """Trip the circuit breaker."""
        self._is_tripped = True
        self._trip_reason = reason
        self._trip_time = datetime.utcnow()
        
        logger.warning(f"🚨 CIRCUIT BREAKER TRIPPED: {reason}")
        
        # Execute callback
        if self._on_trip:
            import asyncio
            try:
                asyncio.get_event_loop().create_task(self._on_trip())
            except RuntimeError:
                # No event loop running
                pass
    
    def _auto_reset(self) -> None:
        """Auto-reset after cooldown."""
        logger.info("Circuit breaker auto-reset after cooldown")
        self.reset()
    
    def trip_manually(self, reason: str = "Manual trip") -> None:
        """Manually trip the circuit breaker."""
        self._trip(reason)
    
    def reset(self) -> None:
        """Reset the circuit breaker."""
        self._is_tripped = False
        self._trip_reason = None
        self._trip_time = None
        self._consecutive_losses = 0
        
        logger.info("Circuit breaker reset")
    
    def get_cooldown_remaining(self) -> Optional[timedelta]:
        """Get remaining cooldown time."""
        if not self._is_tripped or not self._trip_time:
            return None
        
        elapsed = datetime.utcnow() - self._trip_time
        remaining = self._cooldown - elapsed
        
        if remaining.total_seconds() <= 0:
            return None
        
        return remaining
    
    def get_state(self) -> CircuitBreakerState:
        """Get current circuit breaker state."""
        return CircuitBreakerState(
            is_tripped=self._is_tripped,
            trip_reason=self._trip_reason,
            trip_time=self._trip_time,
            daily_loss=self._daily_loss,
            consecutive_losses=self._consecutive_losses,
            can_trade=self.can_trade,
            cooldown_remaining=self.get_cooldown_remaining()
        )
