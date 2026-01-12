"""
Tests for risk management components.
"""

import pytest
from decimal import Decimal
from datetime import datetime

from risk.capital_manager import CapitalManager
from risk.circuit_breaker import CircuitBreaker
from risk.stop_loss import StopLossManager, StopLossConfig
from trading.position_manager import PositionManager, Position


class TestCapitalManager:
    """Tests for CapitalManager."""
    
    def test_initialization(self):
        """Test capital manager initialization."""
        manager = CapitalManager(
            initial_capital_sol=1.0,
            preserve_threshold_pct=200.0
        )
        
        assert manager.initial_capital == Decimal("1.0")
        assert manager.current_capital == Decimal("1.0")
        assert manager.is_capital_preserved is False
    
    def test_allocate_for_trade(self):
        """Test capital allocation."""
        manager = CapitalManager(initial_capital_sol=1.0)
        
        success = manager.allocate_for_trade(Decimal("0.1"))
        
        assert success is True
        assert manager.current_capital == Decimal("0.9")
    
    def test_allocate_insufficient_capital(self):
        """Test allocation with insufficient capital."""
        manager = CapitalManager(initial_capital_sol=0.1)
        
        success = manager.allocate_for_trade(Decimal("1.0"))
        
        assert success is False
    
    def test_capital_preservation(self):
        """Test capital preservation trigger."""
        manager = CapitalManager(
            initial_capital_sol=1.0,
            preserve_threshold_pct=100.0  # 100% for easier testing
        )
        
        # Simulate 100% profit
        manager.record_trade_result(
            invested_sol=Decimal("0.5"),
            returned_sol=Decimal("1.5")  # 1.0 profit on 0.5 investment
        )
        
        # After 200% total profit, capital should be preserved
        # But 100% threshold means original should be locked
        assert manager.profit_percent >= 100.0
    
    def test_max_position_size(self):
        """Test maximum position size calculation."""
        manager = CapitalManager(
            initial_capital_sol=1.0,
            max_position_pct=10.0
        )
        
        max_size = manager.get_max_position_size()
        
        assert max_size <= Decimal("0.1")  # 10% of 1.0


class TestCircuitBreaker:
    """Tests for CircuitBreaker."""
    
    def test_initialization(self):
        """Test circuit breaker initialization."""
        breaker = CircuitBreaker(
            max_daily_loss_sol=0.5,
            max_consecutive_losses=3
        )
        
        assert breaker.is_tripped is False
        assert breaker.can_trade is True
    
    def test_trip_on_daily_loss(self):
        """Test trip on daily loss limit."""
        breaker = CircuitBreaker(
            max_daily_loss_sol=0.2,
            max_consecutive_losses=5
        )
        
        # Record losses exceeding limit
        breaker.record_trade_result(Decimal("-0.1"))
        breaker.record_trade_result(Decimal("-0.15"))
        
        assert breaker.is_tripped is True
        assert breaker.can_trade is False
    
    def test_trip_on_consecutive_losses(self):
        """Test trip on consecutive losses."""
        breaker = CircuitBreaker(
            max_daily_loss_sol=10.0,  # High limit
            max_consecutive_losses=2
        )
        
        breaker.record_trade_result(Decimal("-0.01"))
        breaker.record_trade_result(Decimal("-0.01"))
        
        assert breaker.is_tripped is True
    
    def test_reset_consecutive_on_win(self):
        """Test consecutive counter reset on win."""
        breaker = CircuitBreaker(
            max_daily_loss_sol=10.0,
            max_consecutive_losses=3
        )
        
        breaker.record_trade_result(Decimal("-0.01"))
        breaker.record_trade_result(Decimal("-0.01"))
        breaker.record_trade_result(Decimal("0.02"))  # Win
        
        assert breaker._consecutive_losses == 0
        assert breaker.is_tripped is False
    
    def test_manual_trip_and_reset(self):
        """Test manual trip and reset."""
        breaker = CircuitBreaker()
        
        breaker.trip_manually("Test trip")
        assert breaker.is_tripped is True
        
        breaker.reset()
        assert breaker.is_tripped is False


class TestStopLossManager:
    """Tests for StopLossManager."""
    
    def test_fixed_stop_loss(self, sample_position):
        """Test fixed stop loss trigger."""
        positions = PositionManager()
        config = StopLossConfig(fixed_percent=10.0)
        manager = StopLossManager(positions, config=config)
        
        # Set price 15% below entry
        sample_position.current_price = sample_position.entry_price * Decimal("0.85")
        positions._positions[sample_position.token_address] = sample_position
        
        check = manager.check_position(sample_position)
        
        assert check is not None
        assert check.triggered is True
        assert check.trigger_type == "fixed"
    
    def test_trailing_stop_activation(self, sample_position):
        """Test trailing stop activation."""
        positions = PositionManager()
        config = StopLossConfig(
            trailing_enabled=True,
            trailing_activation=1.5,  # Activate at 1.5x
            trailing_percent=10.0
        )
        manager = StopLossManager(positions, config=config)
        
        # Set price at 2x (triggers trailing)
        sample_position.highest_price = sample_position.entry_price * Decimal("2.0")
        sample_position.current_price = sample_position.highest_price * Decimal("0.85")  # 15% drop
        positions._positions[sample_position.token_address] = sample_position
        
        check = manager.check_position(sample_position)
        
        # Should trigger because price dropped 15% from high (> 10% trailing)
        assert check is not None
        assert check.triggered is True
