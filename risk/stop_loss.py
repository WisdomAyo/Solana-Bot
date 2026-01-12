"""
Solana Trading Bot - Stop Loss Manager

Implements stop-loss logic with configurable thresholds,
trailing stops, and automatic exit triggers.
"""

from typing import Optional, Dict, Callable, Awaitable
from dataclasses import dataclass
from decimal import Decimal
from datetime import datetime

from trading.position_manager import Position, PositionManager
from utils.logger import logger, trade_logger


@dataclass
class StopLossConfig:
    """Stop loss configuration."""
    
    fixed_percent: float = 15.0  # Fixed stop loss percentage
    trailing_enabled: bool = True
    trailing_percent: float = 10.0  # Trailing stop percentage after TP
    trailing_activation: float = 2.0  # Multiplier to activate trailing


@dataclass
class StopLossCheck:
    """Result of a stop loss check."""
    
    triggered: bool
    position: Position
    trigger_type: str  # 'fixed' or 'trailing'
    trigger_price: Decimal
    current_loss_percent: float


class StopLossManager:
    """
    Manages stop-loss triggers for all positions.
    
    Features:
    - Fixed percentage stop-loss
    - Trailing stop after profit target
    - Automatic exit execution
    """
    
    def __init__(
        self,
        position_manager: PositionManager,
        config: Optional[StopLossConfig] = None,
        exit_callback: Optional[Callable[[Position, str], Awaitable[None]]] = None
    ):
        """
        Initialize stop loss manager.
        
        Args:
            position_manager: PositionManager instance
            config: Stop loss configuration
            exit_callback: Async function to execute exits
        """
        self._positions = position_manager
        self._config = config or StopLossConfig()
        self._exit_callback = exit_callback
        
        # Track trailing stops per position
        self._trailing_stops: Dict[str, Decimal] = {}
    
    def check_position(self, position: Position) -> Optional[StopLossCheck]:
        """
        Check if stop loss should trigger for a position.
        
        Args:
            position: Position to check
            
        Returns:
            StopLossCheck if triggered, None otherwise
        """
        if not position.is_open:
            return None
        
        if position.current_price <= 0 or position.entry_price <= 0:
            return None
        
        current_loss_pct = position.profit_loss_percent
        
        # Check fixed stop loss
        if current_loss_pct <= -self._config.fixed_percent:
            return StopLossCheck(
                triggered=True,
                position=position,
                trigger_type="fixed",
                trigger_price=position.current_price,
                current_loss_percent=current_loss_pct
            )
        
        # Check trailing stop
        if self._config.trailing_enabled:
            trailing_check = self._check_trailing_stop(position)
            if trailing_check:
                return trailing_check
        
        return None
    
    def _check_trailing_stop(self, position: Position) -> Optional[StopLossCheck]:
        """Check trailing stop for a position."""
        token_addr = position.token_address
        
        # Check if trailing should be activated
        if position.gain_multiplier >= self._config.trailing_activation:
            # Update trailing stop to highest price minus trail percent
            trail_price = position.highest_price * (
                1 - Decimal(str(self._config.trailing_percent)) / 100
            )
            
            # Only move stop up, never down
            current_stop = self._trailing_stops.get(token_addr, Decimal(0))
            if trail_price > current_stop:
                self._trailing_stops[token_addr] = trail_price
                logger.debug(
                    f"Trailing stop updated for {token_addr[:8]}: {trail_price}"
                )
            
            # Check if current price hit trailing stop
            stop_price = self._trailing_stops.get(token_addr)
            if stop_price and position.current_price <= stop_price:
                return StopLossCheck(
                    triggered=True,
                    position=position,
                    trigger_type="trailing",
                    trigger_price=stop_price,
                    current_loss_percent=position.profit_loss_percent
                )
        
        return None
    
    async def check_all_positions(self) -> list[StopLossCheck]:
        """
        Check all open positions for stop loss triggers.
        
        Returns:
            List of triggered stop loss checks
        """
        triggered = []
        
        for position in self._positions.open_positions:
            check = self.check_position(position)
            if check and check.triggered:
                triggered.append(check)
                
                # Log trigger
                trade_logger.stop_loss_triggered(
                    token_address=position.token_address,
                    entry_price=float(position.entry_price),
                    current_price=float(position.current_price),
                    loss_percent=check.current_loss_percent
                )
                
                # Execute exit if callback provided
                if self._exit_callback:
                    await self._exit_callback(position, check.trigger_type)
        
        return triggered
    
    def clear_trailing_stop(self, token_address: str) -> None:
        """Clear trailing stop for a token."""
        self._trailing_stops.pop(token_address, None)
    
    def get_stop_price(self, position: Position) -> Decimal:
        """Get current stop price for a position."""
        fixed_stop = position.entry_price * (
            1 - Decimal(str(self._config.fixed_percent)) / 100
        )
        
        trailing_stop = self._trailing_stops.get(
            position.token_address,
            Decimal(0)
        )
        
        # Return higher of the two (tighter stop)
        return max(fixed_stop, trailing_stop)
