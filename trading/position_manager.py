"""
Solana Trading Bot - Position Manager

Tracks active trading positions with entry prices,
profit/loss calculations, and position lifecycle.
"""

from typing import Optional, Dict, List
from dataclasses import dataclass, field
from decimal import Decimal
from datetime import datetime
from enum import Enum

from utils.logger import logger


class PositionStatus(str, Enum):
    """Position lifecycle status."""
    PENDING = "pending"
    OPEN = "open"
    PARTIAL = "partial"  # Partially closed
    CLOSED = "closed"


@dataclass
class Position:
    """Represents an active trading position."""
    
    token_address: str
    token_symbol: str
    
    # Entry details
    entry_price: Decimal
    entry_amount_sol: Decimal
    token_amount: Decimal
    entry_time: datetime
    entry_tx: Optional[str]
    
    # Current state
    status: PositionStatus = PositionStatus.OPEN
    current_price: Decimal = Decimal(0)
    
    # Exit details (if closed)
    exit_price: Optional[Decimal] = None
    exit_time: Optional[datetime] = None
    exit_tx: Optional[str] = None
    exit_amount_sol: Decimal = Decimal(0)
    
    # Tracking
    highest_price: Decimal = Decimal(0)
    lowest_price: Decimal = Decimal(0)
    
    # Metadata
    metadata: Dict = field(default_factory=dict)
    
    def __post_init__(self):
        if self.highest_price == 0:
            self.highest_price = self.entry_price
        if self.lowest_price == 0:
            self.lowest_price = self.entry_price
    
    @property
    def is_open(self) -> bool:
        return self.status in (PositionStatus.OPEN, PositionStatus.PARTIAL)
    
    @property
    def profit_loss_sol(self) -> Decimal:
        """Calculate P/L in SOL."""
        if self.status == PositionStatus.CLOSED:
            return self.exit_amount_sol - self.entry_amount_sol
        elif self.current_price > 0 and self.entry_price > 0:
            current_value = self.token_amount * (self.current_price / self.entry_price) * self.entry_amount_sol / self.token_amount
            return current_value - self.entry_amount_sol
        return Decimal(0)
    
    @property
    def profit_loss_percent(self) -> float:
        """Calculate P/L percentage."""
        if self.entry_amount_sol > 0:
            return float(self.profit_loss_sol / self.entry_amount_sol * 100)
        return 0.0
    
    @property
    def current_value_sol(self) -> Decimal:
        """Estimate current position value in SOL."""
        if self.entry_price > 0 and self.current_price > 0:
            return (self.current_price / self.entry_price) * self.entry_amount_sol
        return self.entry_amount_sol
    
    @property
    def gain_multiplier(self) -> float:
        """Calculate gain as multiplier (1.0 = break even, 2.0 = 100% gain)."""
        if self.entry_price > 0 and self.current_price > 0:
            return float(self.current_price / self.entry_price)
        return 1.0
    
    def update_price(self, price: Decimal) -> None:
        """Update current price and track highs/lows."""
        self.current_price = price
        if price > self.highest_price:
            self.highest_price = price
        if price < self.lowest_price or self.lowest_price == 0:
            self.lowest_price = price
    
    def close(
        self,
        exit_price: Decimal,
        exit_amount_sol: Decimal,
        exit_tx: Optional[str] = None
    ) -> None:
        """Mark position as closed."""
        self.status = PositionStatus.CLOSED
        self.exit_price = exit_price
        self.exit_amount_sol = exit_amount_sol
        self.exit_time = datetime.utcnow()
        self.exit_tx = exit_tx
        self.current_price = exit_price


class PositionManager:
    """
    Manages all trading positions.
    
    Features:
    - Position tracking
    - P/L calculations
    - Position history
    - Statistics
    """
    
    def __init__(self, max_positions: int = 10):
        """
        Initialize position manager.
        
        Args:
            max_positions: Maximum concurrent positions
        """
        self._positions: Dict[str, Position] = {}
        self._closed_positions: List[Position] = []
        self._max_positions = max_positions
    
    def open_position(
        self,
        token_address: str,
        token_symbol: str,
        entry_price: Decimal,
        entry_amount_sol: Decimal,
        token_amount: Decimal,
        entry_tx: Optional[str] = None,
        metadata: Optional[Dict] = None
    ) -> Position:
        """
        Open a new position.
        
        Args:
            token_address: Token mint address
            token_symbol: Token symbol
            entry_price: Price at entry
            entry_amount_sol: SOL spent
            token_amount: Tokens received
            entry_tx: Transaction signature
            metadata: Additional metadata
            
        Returns:
            New Position object
        """
        position = Position(
            token_address=token_address,
            token_symbol=token_symbol,
            entry_price=entry_price,
            entry_amount_sol=entry_amount_sol,
            token_amount=token_amount,
            entry_time=datetime.utcnow(),
            entry_tx=entry_tx,
            metadata=metadata or {}
        )
        
        self._positions[token_address] = position
        
        logger.info(
            f"Opened position: {token_symbol} | "
            f"{entry_amount_sol} SOL @ {entry_price}"
        )
        
        return position
    
    def close_position(
        self,
        token_address: str,
        exit_price: Decimal,
        exit_amount_sol: Decimal,
        exit_tx: Optional[str] = None
    ) -> Optional[Position]:
        """
        Close an existing position.
        
        Args:
            token_address: Token mint address
            exit_price: Price at exit
            exit_amount_sol: SOL received
            exit_tx: Transaction signature
            
        Returns:
            Closed Position or None if not found
        """
        position = self._positions.get(token_address)
        
        if position is None:
            logger.warning(f"Position not found: {token_address}")
            return None
        
        position.close(
            exit_price=exit_price,
            exit_amount_sol=exit_amount_sol,
            exit_tx=exit_tx
        )
        
        # Move to closed list
        del self._positions[token_address]
        self._closed_positions.append(position)
        
        logger.info(
            f"Closed position: {position.token_symbol} | "
            f"P/L: {position.profit_loss_percent:+.2f}%"
        )
        
        return position
    
    def get_position(self, token_address: str) -> Optional[Position]:
        """Get position by token address."""
        return self._positions.get(token_address)
    
    def has_position(self, token_address: str) -> bool:
        """Check if position exists for token."""
        return token_address in self._positions
    
    def update_position_price(
        self,
        token_address: str,
        current_price: Decimal
    ) -> Optional[Position]:
        """Update current price for a position."""
        position = self._positions.get(token_address)
        if position:
            position.update_price(current_price)
        return position
    
    @property
    def open_positions(self) -> List[Position]:
        """Get all open positions."""
        return list(self._positions.values())
    
    @property
    def position_count(self) -> int:
        """Get number of open positions."""
        return len(self._positions)
    
    @property
    def can_open_position(self) -> bool:
        """Check if can open new position."""
        return self.position_count < self._max_positions
    
    @property
    def total_invested(self) -> Decimal:
        """Total SOL invested in open positions."""
        return sum(
            p.entry_amount_sol for p in self._positions.values()
        )
    
    @property
    def total_current_value(self) -> Decimal:
        """Total current value of open positions."""
        return sum(
            p.current_value_sol for p in self._positions.values()
        )
    
    @property
    def total_unrealized_pnl(self) -> Decimal:
        """Total unrealized P/L in SOL."""
        return self.total_current_value - self.total_invested
    
    @property
    def total_realized_pnl(self) -> Decimal:
        """Total realized P/L in SOL."""
        return sum(
            p.profit_loss_sol for p in self._closed_positions
        )
    
    def get_positions_above_target(
        self,
        profit_multiplier: float = 2.0
    ) -> List[Position]:
        """Get positions at or above profit target."""
        return [
            p for p in self._positions.values()
            if p.gain_multiplier >= profit_multiplier
        ]
    
    def get_positions_below_stop(
        self,
        stop_loss_percent: float = 15.0
    ) -> List[Position]:
        """Get positions at or below stop loss."""
        threshold = -stop_loss_percent
        return [
            p for p in self._positions.values()
            if p.profit_loss_percent <= threshold
        ]
    
    def get_statistics(self) -> Dict:
        """Get position statistics."""
        total_trades = len(self._closed_positions)
        winning_trades = len([
            p for p in self._closed_positions
            if p.profit_loss_sol > 0
        ])
        
        return {
            "open_positions": self.position_count,
            "total_trades": total_trades,
            "winning_trades": winning_trades,
            "win_rate": winning_trades / total_trades if total_trades > 0 else 0,
            "total_invested": float(self.total_invested),
            "current_value": float(self.total_current_value),
            "unrealized_pnl": float(self.total_unrealized_pnl),
            "realized_pnl": float(self.total_realized_pnl)
        }
