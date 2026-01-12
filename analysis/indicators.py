"""
Solana Trading Bot - Technical Analysis Indicators

Technical analysis indicators using pandas-ta for trading signals.
Includes RSI, MACD, EMA crossovers, and volume analysis.
"""

from typing import Optional, Dict, List, Tuple
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

import pandas as pd
import pandas_ta as ta
import numpy as np

from utils.logger import logger


class TrendDirection(str, Enum):
    """Market trend direction."""
    BULLISH = "bullish"
    BEARISH = "bearish"
    NEUTRAL = "neutral"


class SignalStrength(str, Enum):
    """Signal strength levels."""
    STRONG = "strong"
    MODERATE = "moderate"
    WEAK = "weak"
    NONE = "none"


@dataclass
class IndicatorResult:
    """Result from a single indicator calculation."""
    
    name: str
    value: float
    signal: TrendDirection
    strength: SignalStrength
    details: Dict[str, float]


@dataclass
class TechnicalAnalysis:
    """Complete technical analysis result."""
    
    # Individual indicators
    rsi: Optional[IndicatorResult]
    macd: Optional[IndicatorResult]
    ema_cross: Optional[IndicatorResult]
    volume: Optional[IndicatorResult]
    
    # Overall assessment
    trend: TrendDirection
    strength: SignalStrength
    score: float  # 0-100
    
    # Trading signals
    should_buy: bool
    should_sell: bool
    confidence: float  # 0-1
    
    @property
    def has_buy_signal(self) -> bool:
        """Check if there's a strong buy signal."""
        return self.should_buy and self.confidence >= 0.6


class TechnicalIndicators:
    """
    Technical analysis indicator calculations.
    
    Uses pandas-ta for efficient indicator computation
    with configurable parameters.
    """
    
    # Default parameters
    RSI_PERIOD = 14
    RSI_OVERBOUGHT = 70
    RSI_OVERSOLD = 30
    
    MACD_FAST = 12
    MACD_SLOW = 26
    MACD_SIGNAL = 9
    
    EMA_SHORT = 9
    EMA_MEDIUM = 21
    EMA_LONG = 50
    
    VOLUME_SMA_PERIOD = 20
    
    def __init__(
        self,
        rsi_period: int = RSI_PERIOD,
        rsi_overbought: int = RSI_OVERBOUGHT,
        rsi_oversold: int = RSI_OVERSOLD,
        macd_fast: int = MACD_FAST,
        macd_slow: int = MACD_SLOW,
        macd_signal: int = MACD_SIGNAL,
        ema_short: int = EMA_SHORT,
        ema_medium: int = EMA_MEDIUM,
        ema_long: int = EMA_LONG
    ):
        """Initialize with custom parameters."""
        self.rsi_period = rsi_period
        self.rsi_overbought = rsi_overbought
        self.rsi_oversold = rsi_oversold
        self.macd_fast = macd_fast
        self.macd_slow = macd_slow
        self.macd_signal = macd_signal
        self.ema_short = ema_short
        self.ema_medium = ema_medium
        self.ema_long = ema_long
    
    def calculate_rsi(self, df: pd.DataFrame) -> Optional[IndicatorResult]:
        """
        Calculate RSI (Relative Strength Index).
        
        Args:
            df: DataFrame with 'close' column
            
        Returns:
            IndicatorResult with RSI analysis
        """
        try:
            if len(df) < self.rsi_period + 1:
                return None
            
            rsi = ta.rsi(df['close'], length=self.rsi_period)
            
            if rsi is None or rsi.empty:
                return None
            
            current_rsi = float(rsi.iloc[-1])
            prev_rsi = float(rsi.iloc[-2]) if len(rsi) > 1 else current_rsi
            
            # Determine signal
            if current_rsi < self.rsi_oversold:
                signal = TrendDirection.BULLISH
                strength = SignalStrength.STRONG if current_rsi < 25 else SignalStrength.MODERATE
            elif current_rsi > self.rsi_overbought:
                signal = TrendDirection.BEARISH
                strength = SignalStrength.STRONG if current_rsi > 75 else SignalStrength.MODERATE
            elif 40 <= current_rsi <= 60:
                signal = TrendDirection.NEUTRAL
                strength = SignalStrength.NONE
            else:
                # Determine trend from direction
                if current_rsi > prev_rsi:
                    signal = TrendDirection.BULLISH
                else:
                    signal = TrendDirection.BEARISH
                strength = SignalStrength.WEAK
            
            return IndicatorResult(
                name="RSI",
                value=current_rsi,
                signal=signal,
                strength=strength,
                details={
                    "rsi": current_rsi,
                    "previous_rsi": prev_rsi,
                    "overbought": self.rsi_overbought,
                    "oversold": self.rsi_oversold
                }
            )
            
        except Exception as e:
            logger.error(f"RSI calculation failed: {e}")
            return None
    
    def calculate_macd(self, df: pd.DataFrame) -> Optional[IndicatorResult]:
        """
        Calculate MACD (Moving Average Convergence Divergence).
        
        Args:
            df: DataFrame with 'close' column
            
        Returns:
            IndicatorResult with MACD analysis
        """
        try:
            min_periods = self.macd_slow + self.macd_signal
            if len(df) < min_periods:
                return None
            
            macd = ta.macd(
                df['close'],
                fast=self.macd_fast,
                slow=self.macd_slow,
                signal=self.macd_signal
            )
            
            if macd is None or macd.empty:
                return None
            
            # Get MACD components
            macd_line = float(macd.iloc[-1, 0])  # MACD line
            signal_line = float(macd.iloc[-1, 1])  # Signal line
            histogram = float(macd.iloc[-1, 2])  # Histogram
            
            prev_histogram = float(macd.iloc[-2, 2]) if len(macd) > 1 else histogram
            
            # Determine signal
            if macd_line > signal_line and histogram > 0:
                signal = TrendDirection.BULLISH
                # Strength based on histogram momentum
                if histogram > prev_histogram:
                    strength = SignalStrength.STRONG
                else:
                    strength = SignalStrength.MODERATE
            elif macd_line < signal_line and histogram < 0:
                signal = TrendDirection.BEARISH
                if histogram < prev_histogram:
                    strength = SignalStrength.STRONG
                else:
                    strength = SignalStrength.MODERATE
            else:
                signal = TrendDirection.NEUTRAL
                strength = SignalStrength.WEAK
            
            # Detect crossover
            prev_macd = float(macd.iloc[-2, 0]) if len(macd) > 1 else macd_line
            prev_signal = float(macd.iloc[-2, 1]) if len(macd) > 1 else signal_line
            
            bullish_cross = prev_macd < prev_signal and macd_line > signal_line
            bearish_cross = prev_macd > prev_signal and macd_line < signal_line
            
            return IndicatorResult(
                name="MACD",
                value=histogram,
                signal=signal,
                strength=strength,
                details={
                    "macd_line": macd_line,
                    "signal_line": signal_line,
                    "histogram": histogram,
                    "bullish_crossover": bullish_cross,
                    "bearish_crossover": bearish_cross
                }
            )
            
        except Exception as e:
            logger.error(f"MACD calculation failed: {e}")
            return None
    
    def calculate_ema_crossover(self, df: pd.DataFrame) -> Optional[IndicatorResult]:
        """
        Calculate EMA crossover signals.
        
        Args:
            df: DataFrame with 'close' column
            
        Returns:
            IndicatorResult with EMA analysis
        """
        try:
            if len(df) < self.ema_long + 1:
                return None
            
            ema_short = ta.ema(df['close'], length=self.ema_short)
            ema_medium = ta.ema(df['close'], length=self.ema_medium)
            ema_long = ta.ema(df['close'], length=self.ema_long)
            
            if ema_short is None or ema_medium is None or ema_long is None:
                return None
            
            current_short = float(ema_short.iloc[-1])
            current_medium = float(ema_medium.iloc[-1])
            current_long = float(ema_long.iloc[-1])
            current_price = float(df['close'].iloc[-1])
            
            prev_short = float(ema_short.iloc[-2])
            prev_medium = float(ema_medium.iloc[-2])
            
            # Check alignment (bullish: short > medium > long)
            bullish_alignment = current_short > current_medium > current_long
            bearish_alignment = current_short < current_medium < current_long
            
            # Check crossovers
            golden_cross = prev_short < prev_medium and current_short > current_medium
            death_cross = prev_short > prev_medium and current_short < current_medium
            
            # Price relative to EMAs
            price_above_emas = current_price > current_short > current_medium
            
            # Determine signal
            if bullish_alignment and price_above_emas:
                signal = TrendDirection.BULLISH
                strength = SignalStrength.STRONG if golden_cross else SignalStrength.MODERATE
            elif bearish_alignment:
                signal = TrendDirection.BEARISH
                strength = SignalStrength.STRONG if death_cross else SignalStrength.MODERATE
            elif current_price > current_medium:
                signal = TrendDirection.BULLISH
                strength = SignalStrength.WEAK
            else:
                signal = TrendDirection.NEUTRAL
                strength = SignalStrength.NONE
            
            return IndicatorResult(
                name="EMA_Crossover",
                value=current_short - current_medium,
                signal=signal,
                strength=strength,
                details={
                    "ema_short": current_short,
                    "ema_medium": current_medium,
                    "ema_long": current_long,
                    "price": current_price,
                    "golden_cross": golden_cross,
                    "death_cross": death_cross,
                    "bullish_alignment": bullish_alignment
                }
            )
            
        except Exception as e:
            logger.error(f"EMA crossover calculation failed: {e}")
            return None
    
    def calculate_volume_analysis(self, df: pd.DataFrame) -> Optional[IndicatorResult]:
        """
        Analyze volume trends.
        
        Args:
            df: DataFrame with 'volume' column
            
        Returns:
            IndicatorResult with volume analysis
        """
        try:
            if 'volume' not in df.columns or len(df) < self.VOLUME_SMA_PERIOD:
                return None
            
            volume_sma = ta.sma(df['volume'], length=self.VOLUME_SMA_PERIOD)
            
            if volume_sma is None:
                return None
            
            current_volume = float(df['volume'].iloc[-1])
            avg_volume = float(volume_sma.iloc[-1])
            
            volume_ratio = current_volume / avg_volume if avg_volume > 0 else 1.0
            
            # Determine signal based on volume
            if volume_ratio > 2.0:
                signal = TrendDirection.BULLISH  # High volume often precedes moves
                strength = SignalStrength.STRONG
            elif volume_ratio > 1.5:
                signal = TrendDirection.BULLISH
                strength = SignalStrength.MODERATE
            elif volume_ratio < 0.5:
                signal = TrendDirection.BEARISH  # Low volume = weak trend
                strength = SignalStrength.WEAK
            else:
                signal = TrendDirection.NEUTRAL
                strength = SignalStrength.NONE
            
            return IndicatorResult(
                name="Volume",
                value=volume_ratio,
                signal=signal,
                strength=strength,
                details={
                    "current_volume": current_volume,
                    "average_volume": avg_volume,
                    "volume_ratio": volume_ratio
                }
            )
            
        except Exception as e:
            logger.error(f"Volume analysis failed: {e}")
            return None
    
    def analyze(self, df: pd.DataFrame) -> TechnicalAnalysis:
        """
        Perform complete technical analysis.
        
        Args:
            df: DataFrame with OHLCV columns
            
        Returns:
            TechnicalAnalysis with all indicators
        """
        # Calculate all indicators
        rsi = self.calculate_rsi(df)
        macd = self.calculate_macd(df)
        ema_cross = self.calculate_ema_crossover(df)
        volume = self.calculate_volume_analysis(df)
        
        # Score calculation
        score = 50.0  # Neutral baseline
        bullish_count = 0
        bearish_count = 0
        total_weight = 0
        
        indicators = [
            (rsi, 0.25),
            (macd, 0.30),
            (ema_cross, 0.30),
            (volume, 0.15)
        ]
        
        for indicator, weight in indicators:
            if indicator is None:
                continue
            
            total_weight += weight
            
            if indicator.signal == TrendDirection.BULLISH:
                bullish_count += 1
                if indicator.strength == SignalStrength.STRONG:
                    score += 20 * weight
                elif indicator.strength == SignalStrength.MODERATE:
                    score += 10 * weight
                else:
                    score += 5 * weight
            elif indicator.signal == TrendDirection.BEARISH:
                bearish_count += 1
                if indicator.strength == SignalStrength.STRONG:
                    score -= 20 * weight
                elif indicator.strength == SignalStrength.MODERATE:
                    score -= 10 * weight
                else:
                    score -= 5 * weight
        
        # Normalize score
        score = max(0, min(100, score))
        
        # Determine overall trend
        if bullish_count > bearish_count and score > 60:
            trend = TrendDirection.BULLISH
            strength = SignalStrength.STRONG if score > 75 else SignalStrength.MODERATE
        elif bearish_count > bullish_count and score < 40:
            trend = TrendDirection.BEARISH
            strength = SignalStrength.STRONG if score < 25 else SignalStrength.MODERATE
        else:
            trend = TrendDirection.NEUTRAL
            strength = SignalStrength.WEAK
        
        # Trading signals
        should_buy = (
            trend == TrendDirection.BULLISH and
            score >= 60 and
            (rsi is None or float(rsi.value) < self.rsi_overbought)
        )
        
        should_sell = (
            trend == TrendDirection.BEARISH and
            score <= 40
        )
        
        # Confidence
        confidence = abs(score - 50) / 50
        if total_weight < 0.5:
            confidence *= 0.5  # Reduce confidence if missing indicators
        
        return TechnicalAnalysis(
            rsi=rsi,
            macd=macd,
            ema_cross=ema_cross,
            volume=volume,
            trend=trend,
            strength=strength,
            score=score,
            should_buy=should_buy,
            should_sell=should_sell,
            confidence=confidence
        )


def create_dataframe_from_ohlcv(ohlcv_data: List) -> pd.DataFrame:
    """
    Create pandas DataFrame from OHLCV data.
    
    Args:
        ohlcv_data: List of OHLCVData objects or dicts
        
    Returns:
        DataFrame with OHLCV columns
    """
    records = []
    
    for candle in ohlcv_data:
        if hasattr(candle, 'timestamp'):
            records.append({
                'timestamp': candle.timestamp,
                'open': float(candle.open),
                'high': float(candle.high),
                'low': float(candle.low),
                'close': float(candle.close),
                'volume': float(candle.volume)
            })
        elif isinstance(candle, dict):
            records.append({
                'timestamp': candle.get('timestamp'),
                'open': float(candle.get('open', 0)),
                'high': float(candle.get('high', 0)),
                'low': float(candle.get('low', 0)),
                'close': float(candle.get('close', 0)),
                'volume': float(candle.get('volume', 0))
            })
    
    df = pd.DataFrame(records)
    
    if 'timestamp' in df.columns:
        df.set_index('timestamp', inplace=True)
        df.sort_index(inplace=True)
    
    return df
