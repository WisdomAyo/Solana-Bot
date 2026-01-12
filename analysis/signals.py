"""
Solana Trading Bot - Trading Signal Generator

Generates actionable trading signals from technical analysis
with re-entry detection and signal timing.
"""

from typing import Optional, List
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

import pandas as pd

from analysis.indicators import (
    TechnicalIndicators,
    TechnicalAnalysis,
    TrendDirection,
    SignalStrength,
    create_dataframe_from_ohlcv
)
from utils.logger import logger


class SignalType(str, Enum):
    """Trading signal types."""
    BUY = "buy"
    SELL = "sell"
    HOLD = "hold"
    REENTRY_BUY = "reentry_buy"


@dataclass
class TradingSignal:
    """A trading signal with metadata."""
    
    signal_type: SignalType
    strength: SignalStrength
    confidence: float  # 0-1
    
    token_address: str
    current_price: float
    
    # Technical analysis details
    ta_score: float
    trend: TrendDirection
    
    # Reasoning
    reasons: List[str]
    
    timestamp: datetime
    
    @property
    def is_actionable(self) -> bool:
        """Check if signal is strong enough to act on."""
        return (
            self.signal_type in (SignalType.BUY, SignalType.REENTRY_BUY) and
            self.confidence >= 0.6 and
            self.strength in (SignalStrength.STRONG, SignalStrength.MODERATE)
        )


class SignalGenerator:
    """
    Generates trading signals from price data and technical analysis.
    
    Features:
    - Buy/sell signal generation
    - Re-entry detection after pullbacks
    - Multi-timeframe analysis
    - Confluence detection
    """
    
    def __init__(
        self,
        indicators: Optional[TechnicalIndicators] = None,
        min_confidence: float = 0.6,
        reentry_pullback_pct: float = 10.0
    ):
        """
        Initialize signal generator.
        
        Args:
            indicators: TechnicalIndicators instance
            min_confidence: Minimum confidence for signals
            reentry_pullback_pct: Pullback percentage for re-entry
        """
        self._indicators = indicators or TechnicalIndicators()
        self._min_confidence = min_confidence
        self._reentry_pullback_pct = reentry_pullback_pct
        
        # Track previous signals per token
        self._previous_signals: dict = {}
        self._entry_prices: dict = {}
    
    def generate_signal(
        self,
        token_address: str,
        ohlcv_data: List,
        current_price: Optional[float] = None
    ) -> TradingSignal:
        """
        Generate trading signal from OHLCV data.
        
        Args:
            token_address: Token mint address
            ohlcv_data: List of OHLCV candles
            current_price: Override current price
            
        Returns:
            TradingSignal with recommendation
        """
        df = create_dataframe_from_ohlcv(ohlcv_data)
        
        if df.empty or len(df) < 20:
            return self._create_hold_signal(
                token_address=token_address,
                price=current_price or 0,
                reasons=["Insufficient data for analysis"]
            )
        
        # Get current price
        price = current_price or float(df['close'].iloc[-1])
        
        # Run technical analysis
        analysis = self._indicators.analyze(df)
        
        # Collect reasons
        reasons = self._collect_reasons(analysis)
        
        # Determine signal type
        signal_type = self._determine_signal_type(
            token_address=token_address,
            analysis=analysis,
            current_price=price
        )
        
        # Create signal
        signal = TradingSignal(
            signal_type=signal_type,
            strength=analysis.strength,
            confidence=analysis.confidence,
            token_address=token_address,
            current_price=price,
            ta_score=analysis.score,
            trend=analysis.trend,
            reasons=reasons,
            timestamp=datetime.utcnow()
        )
        
        # Track signal
        self._previous_signals[token_address] = signal
        
        return signal
    
    def _determine_signal_type(
        self,
        token_address: str,
        analysis: TechnicalAnalysis,
        current_price: float
    ) -> SignalType:
        """Determine the appropriate signal type."""
        
        # Check for re-entry opportunity
        if token_address in self._entry_prices:
            entry_price = self._entry_prices[token_address]
            pullback_pct = ((entry_price - current_price) / entry_price) * 100
            
            if pullback_pct >= self._reentry_pullback_pct:
                if analysis.should_buy:
                    return SignalType.REENTRY_BUY
        
        # Standard signals
        if analysis.should_buy:
            return SignalType.BUY
        elif analysis.should_sell:
            return SignalType.SELL
        else:
            return SignalType.HOLD
    
    def _collect_reasons(self, analysis: TechnicalAnalysis) -> List[str]:
        """Collect reasons from analysis."""
        reasons = []
        
        if analysis.rsi:
            rsi_val = analysis.rsi.value
            if rsi_val < 30:
                reasons.append(f"RSI oversold ({rsi_val:.1f})")
            elif rsi_val > 70:
                reasons.append(f"RSI overbought ({rsi_val:.1f})")
            else:
                reasons.append(f"RSI neutral ({rsi_val:.1f})")
        
        if analysis.macd:
            details = analysis.macd.details
            if details.get("bullish_crossover"):
                reasons.append("MACD bullish crossover")
            elif details.get("bearish_crossover"):
                reasons.append("MACD bearish crossover")
            
            hist = details.get("histogram", 0)
            if hist > 0:
                reasons.append(f"MACD histogram positive ({hist:.4f})")
            else:
                reasons.append(f"MACD histogram negative ({hist:.4f})")
        
        if analysis.ema_cross:
            details = analysis.ema_cross.details
            if details.get("golden_cross"):
                reasons.append("Golden cross (EMA)")
            elif details.get("death_cross"):
                reasons.append("Death cross (EMA)")
            
            if details.get("bullish_alignment"):
                reasons.append("Bullish EMA alignment")
        
        if analysis.volume:
            ratio = analysis.volume.details.get("volume_ratio", 1.0)
            if ratio > 1.5:
                reasons.append(f"High volume ({ratio:.1f}x average)")
            elif ratio < 0.5:
                reasons.append(f"Low volume ({ratio:.1f}x average)")
        
        return reasons
    
    def _create_hold_signal(
        self,
        token_address: str,
        price: float,
        reasons: List[str]
    ) -> TradingSignal:
        """Create a HOLD signal."""
        return TradingSignal(
            signal_type=SignalType.HOLD,
            strength=SignalStrength.NONE,
            confidence=0.0,
            token_address=token_address,
            current_price=price,
            ta_score=50.0,
            trend=TrendDirection.NEUTRAL,
            reasons=reasons,
            timestamp=datetime.utcnow()
        )
    
    def set_entry_price(self, token_address: str, price: float) -> None:
        """
        Record entry price for re-entry detection.
        
        Args:
            token_address: Token address
            price: Entry price
        """
        self._entry_prices[token_address] = price
    
    def clear_entry_price(self, token_address: str) -> None:
        """Clear entry price for a token."""
        self._entry_prices.pop(token_address, None)
    
    def get_previous_signal(
        self,
        token_address: str
    ) -> Optional[TradingSignal]:
        """Get the previous signal for a token."""
        return self._previous_signals.get(token_address)
    
    def has_signal_changed(
        self,
        current: TradingSignal,
        token_address: str
    ) -> bool:
        """Check if signal has changed from previous."""
        previous = self._previous_signals.get(token_address)
        if previous is None:
            return True
        return previous.signal_type != current.signal_type
