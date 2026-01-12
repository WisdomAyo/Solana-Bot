"""
Test configuration for pytest.
"""

import pytest
import asyncio
from decimal import Decimal


@pytest.fixture(scope="session")
def event_loop():
    """Create event loop for async tests."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def sample_ohlcv_data():
    """Sample OHLCV data for testing."""
    from datetime import datetime, timedelta
    
    base_time = datetime.utcnow()
    data = []
    
    price = 0.001
    for i in range(100):
        # Simulate some price movement
        change = (i % 10 - 5) * 0.00001
        price = max(0.0001, price + change)
        
        data.append({
            'timestamp': base_time - timedelta(minutes=(100 - i) * 5),
            'open': price,
            'high': price * 1.02,
            'low': price * 0.98,
            'close': price * 1.01,
            'volume': 1000 + i * 100
        })
    
    return data


@pytest.fixture
def sample_token_address():
    """Sample Solana token address."""
    return "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"


@pytest.fixture
def sample_position():
    """Sample position for testing."""
    from trading.position_manager import Position, PositionStatus
    from datetime import datetime
    
    return Position(
        token_address="TestToken123456789",
        token_symbol="TEST",
        entry_price=Decimal("0.001"),
        entry_amount_sol=Decimal("0.1"),
        token_amount=Decimal("100"),
        entry_time=datetime.utcnow(),
        entry_tx="test_tx_123",
        status=PositionStatus.OPEN,
        current_price=Decimal("0.001")
    )
