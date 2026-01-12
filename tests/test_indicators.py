"""
Tests for technical analysis indicators.
"""

import pytest
from decimal import Decimal

from analysis.indicators import (
    TechnicalIndicators,
    TrendDirection,
    SignalStrength,
    create_dataframe_from_ohlcv
)


class TestTechnicalIndicators:
    """Tests for TechnicalIndicators class."""
    
    def test_create_dataframe_from_ohlcv(self, sample_ohlcv_data):
        """Test DataFrame creation from OHLCV data."""
        df = create_dataframe_from_ohlcv(sample_ohlcv_data)
        
        assert len(df) == 100
        assert 'open' in df.columns
        assert 'high' in df.columns
        assert 'low' in df.columns
        assert 'close' in df.columns
        assert 'volume' in df.columns
    
    def test_calculate_rsi(self, sample_ohlcv_data):
        """Test RSI calculation."""
        df = create_dataframe_from_ohlcv(sample_ohlcv_data)
        indicators = TechnicalIndicators()
        
        result = indicators.calculate_rsi(df)
        
        assert result is not None
        assert result.name == "RSI"
        assert 0 <= result.value <= 100
        assert result.signal in [TrendDirection.BULLISH, TrendDirection.BEARISH, TrendDirection.NEUTRAL]
    
    def test_calculate_macd(self, sample_ohlcv_data):
        """Test MACD calculation."""
        df = create_dataframe_from_ohlcv(sample_ohlcv_data)
        indicators = TechnicalIndicators()
        
        result = indicators.calculate_macd(df)
        
        assert result is not None
        assert result.name == "MACD"
        assert "macd_line" in result.details
        assert "signal_line" in result.details
        assert "histogram" in result.details
    
    def test_calculate_ema_crossover(self, sample_ohlcv_data):
        """Test EMA crossover calculation."""
        df = create_dataframe_from_ohlcv(sample_ohlcv_data)
        indicators = TechnicalIndicators()
        
        result = indicators.calculate_ema_crossover(df)
        
        assert result is not None
        assert result.name == "EMA_Crossover"
        assert "ema_short" in result.details
        assert "ema_medium" in result.details
        assert "ema_long" in result.details
    
    def test_analyze_full(self, sample_ohlcv_data):
        """Test full technical analysis."""
        df = create_dataframe_from_ohlcv(sample_ohlcv_data)
        indicators = TechnicalIndicators()
        
        analysis = indicators.analyze(df)
        
        assert analysis is not None
        assert 0 <= analysis.score <= 100
        assert analysis.trend in [TrendDirection.BULLISH, TrendDirection.BEARISH, TrendDirection.NEUTRAL]
        assert 0 <= analysis.confidence <= 1


class TestSignalGenerator:
    """Tests for SignalGenerator class."""
    
    def test_generate_signal(self, sample_ohlcv_data, sample_token_address):
        """Test signal generation."""
        from analysis.signals import SignalGenerator, SignalType
        
        generator = SignalGenerator()
        signal = generator.generate_signal(
            token_address=sample_token_address,
            ohlcv_data=sample_ohlcv_data
        )
        
        assert signal is not None
        assert signal.signal_type in [SignalType.BUY, SignalType.SELL, SignalType.HOLD, SignalType.REENTRY_BUY]
        assert signal.token_address == sample_token_address
    
    def test_entry_price_tracking(self, sample_token_address):
        """Test entry price tracking for re-entry."""
        from analysis.signals import SignalGenerator
        
        generator = SignalGenerator()
        generator.set_entry_price(sample_token_address, 0.001)
        
        assert sample_token_address in generator._entry_prices
        
        generator.clear_entry_price(sample_token_address)
        assert sample_token_address not in generator._entry_prices
