"""
Solana Trading Bot - Main Orchestrator

The central coordinator that ties all components together:
- Twitter discovery
- Security analysis
- Technical analysis
- Trade execution
- Risk management
"""

import asyncio
from typing import Optional
from decimal import Decimal
from datetime import datetime

from config.settings import settings
from utils.logger import logger, trade_logger, setup_logging

from solana_client.wallet import WalletManager
from solana_client.jupiter import JupiterClient

from discovery.twitter_stream import TwitterDiscovery, TokenMention
from discovery.token_extractor import TokenExtractor

from security.rugcheck_client import RugCheckClient
from security.birdeye_client import BirdeyeClient
from security.analyzer import SecurityAnalyzer, SecurityVerdict

from analysis.indicators import TechnicalIndicators, create_dataframe_from_ohlcv
from analysis.signals import SignalGenerator, SignalType

from trading.executor import TradeExecutor
from trading.position_manager import PositionManager

from risk.stop_loss import StopLossManager, StopLossConfig
from risk.capital_manager import CapitalManager
from risk.circuit_breaker import CircuitBreaker


class TradingBot:
    """
    Main trading bot orchestrator.
    
    Coordinates all components for automated trading:
    1. Discover tokens from Twitter
    2. Validate security
    3. Analyze technicals
    4. Execute trades
    5. Manage risk
    """
    
    def __init__(self):
        """Initialize the trading bot."""
        self._running = False
        self._initialized = False
        
        # Core components (initialized in setup)
        self._wallet: Optional[WalletManager] = None
        self._jupiter: Optional[JupiterClient] = None
        self._twitter: Optional[TwitterDiscovery] = None
        self._security: Optional[SecurityAnalyzer] = None
        self._birdeye: Optional[BirdeyeClient] = None
        
        # Analysis
        self._indicators = TechnicalIndicators()
        self._signals = SignalGenerator()
        
        # Trading
        self._executor: Optional[TradeExecutor] = None
        self._positions = PositionManager(max_positions=5)
        
        # Risk management
        self._capital: Optional[CapitalManager] = None
        self._stop_loss: Optional[StopLossManager] = None
        self._circuit_breaker: Optional[CircuitBreaker] = None
    
    async def setup(self) -> None:
        """Initialize all components."""
        logger.info("Initializing trading bot...")
        
        # Setup logging
        setup_logging(
            log_level=settings.bot.log_level,
            enable_console=True,
            enable_file=True
        )
        
        # Initialize wallet
        self._wallet = WalletManager(
            private_key=settings.solana.private_key,
            rpc_url=settings.solana.rpc_url,
            backup_rpc_url=settings.solana.rpc_backup_url
        )
        
        # Initialize Jupiter
        self._jupiter = JupiterClient(
            default_slippage_bps=int(settings.trading.max_slippage_percent * 100),
            priority_fee_lamports=settings.trading.priority_fee_microlamports
        )
        
        # Initialize security clients
        rugcheck = RugCheckClient(api_key=settings.rugcheck.api_key)
        self._birdeye = BirdeyeClient(api_key=settings.birdeye.api_key)
        
        self._security = SecurityAnalyzer(
            rugcheck_client=rugcheck,
            birdeye_client=self._birdeye,
            min_rugcheck_score=settings.security.min_rugcheck_score,
            min_liquidity_usd=settings.security.min_liquidity_usd,
            max_top_holder_pct=settings.security.max_top_holder_percent
        )
        
        # Initialize Twitter discovery
        self._twitter = TwitterDiscovery(
            bearer_token=settings.twitter.bearer_token
        )
        
        # Initialize executor
        self._executor = TradeExecutor(
            wallet=self._wallet,
            jupiter=self._jupiter,
            paper_mode=settings.is_paper_mode,
            max_slippage_pct=settings.trading.max_slippage_percent,
            max_price_impact_pct=10.0
        )
        
        # Initialize risk management
        self._capital = CapitalManager(
            initial_capital_sol=settings.trading.initial_capital_sol,
            preserve_threshold_pct=settings.risk.capital_preserve_threshold,
            max_position_pct=10.0
        )
        
        self._stop_loss = StopLossManager(
            position_manager=self._positions,
            config=StopLossConfig(
                fixed_percent=settings.trading.stop_loss_percent,
                trailing_enabled=True,
                trailing_percent=10.0,
                trailing_activation=settings.trading.take_profit_multiplier
            ),
            exit_callback=self._handle_stop_loss_exit
        )
        
        self._circuit_breaker = CircuitBreaker(
            max_daily_loss_sol=settings.risk.max_daily_loss_sol,
            max_consecutive_losses=settings.risk.max_consecutive_losses,
            cooldown_minutes=60
        )
        
        self._initialized = True
        
        mode = "PAPER" if settings.is_paper_mode else "LIVE"
        logger.info(f"Trading bot initialized in {mode} mode")
        logger.info(f"Wallet: {self._wallet.public_key_str}")
    
    async def start(self) -> None:
        """Start the trading bot."""
        if not self._initialized:
            await self.setup()
        
        self._running = True
        logger.info("Starting trading bot...")
        
        # Start Twitter discovery
        await self._twitter.start()
        
        # Main loop tasks
        tasks = [
            asyncio.create_task(self._discovery_loop()),
            asyncio.create_task(self._position_monitor_loop()),
            asyncio.create_task(self._risk_check_loop())
        ]
        
        try:
            await asyncio.gather(*tasks)
        except asyncio.CancelledError:
            logger.info("Bot tasks cancelled")
        finally:
            await self.stop()
    
    async def stop(self) -> None:
        """Stop the trading bot gracefully."""
        self._running = False
        
        logger.info("Stopping trading bot...")
        
        # Stop Twitter stream
        if self._twitter:
            await self._twitter.stop()
        
        # Close connections
        if self._wallet:
            await self._wallet.close()
        if self._jupiter:
            await self._jupiter.close()
        if self._security:
            await self._security.close()
        
        logger.info("Trading bot stopped")
    
    async def _discovery_loop(self) -> None:
        """Main loop for token discovery and trading."""
        logger.info("Discovery loop started")
        
        while self._running:
            try:
                # Get next discovered token
                mention = await self._twitter.get_next_token(timeout=5.0)
                
                if mention and mention.primary_token:
                    await self._process_token(mention)
                    
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Discovery loop error: {e}")
                await asyncio.sleep(5)
    
    async def _process_token(self, mention: TokenMention) -> None:
        """Process a discovered token."""
        token_address = mention.primary_token
        
        logger.info(f"Processing token: {token_address[:16]}...")
        
        # Check if already have position
        if self._positions.has_position(token_address):
            logger.debug(f"Already have position in {token_address[:8]}")
            return
        
        # Check circuit breaker
        if not self._circuit_breaker.can_trade:
            logger.warning("Circuit breaker active, skipping trade")
            return
        
        # Check capital
        if not self._capital.can_trade():
            logger.warning("Insufficient capital for trading")
            return
        
        # Security analysis
        security = await self._security.analyze_token(token_address)
        
        if not security.should_trade:
            logger.info(
                f"Token {token_address[:8]} failed security: "
                f"{security.verdict.value}"
            )
            return
        
        # Get OHLCV data for technical analysis
        ohlcv = await self._birdeye.get_ohlcv(token_address, interval="5m", limit=100)
        
        if len(ohlcv) < 20:
            logger.info(f"Insufficient price data for {token_address[:8]}")
            return
        
        # Technical analysis
        signal = self._signals.generate_signal(
            token_address=token_address,
            ohlcv_data=ohlcv
        )
        
        if not signal.is_actionable:
            logger.info(
                f"No actionable signal for {token_address[:8]}: "
                f"{signal.signal_type.value}"
            )
            return
        
        # Execute trade
        await self._execute_buy(
            token_address=token_address,
            token_symbol=security.token_overview.symbol if security.token_overview else "UNKNOWN",
            price=signal.current_price
        )
    
    async def _execute_buy(
        self,
        token_address: str,
        token_symbol: str,
        price: float
    ) -> None:
        """Execute a buy order."""
        # Calculate position size
        position_size = self._capital.get_max_position_size()
        
        if not self._capital.allocate_for_trade(position_size):
            return
        
        # Execute trade
        result = await self._executor.buy_token(
            token_address=token_address,
            amount_sol=float(position_size),
            token_price_usd=price
        )
        
        if result.success:
            # Open position
            self._positions.open_position(
                token_address=token_address,
                token_symbol=token_symbol,
                entry_price=Decimal(str(price)),
                entry_amount_sol=position_size,
                token_amount=result.output_amount,
                entry_tx=result.tx_signature
            )
            
            # Track for re-entry
            self._signals.set_entry_price(token_address, price)
            
            logger.info(
                f"Bought {token_symbol}: {position_size} SOL @ ${price}"
            )
        else:
            # Return capital if trade failed
            self._capital.add_capital(position_size)
            logger.error(f"Buy failed: {result.error}")
    
    async def _position_monitor_loop(self) -> None:
        """Monitor positions and trigger exits."""
        logger.info("Position monitor loop started")
        
        while self._running:
            try:
                for position in self._positions.open_positions:
                    # Update current price
                    price = await self._birdeye.get_token_price(
                        position.token_address
                    )
                    
                    if price:
                        self._positions.update_position_price(
                            position.token_address,
                            price
                        )
                        
                        # Check take profit
                        target = settings.trading.take_profit_multiplier
                        if position.gain_multiplier >= target:
                            await self._execute_take_profit(position)
                
                await asyncio.sleep(10)  # Check every 10 seconds
                
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Position monitor error: {e}")
                await asyncio.sleep(10)
    
    async def _execute_take_profit(self, position) -> None:
        """Execute take profit for a position."""
        trade_logger.take_profit_triggered(
            token_address=position.token_address,
            entry_price=float(position.entry_price),
            current_price=float(position.current_price),
            profit_percent=position.profit_loss_percent
        )
        
        result = await self._executor.sell_token(
            token_address=position.token_address,
            sell_percentage=100.0,
            entry_price=position.entry_price
        )
        
        if result.success:
            # Close position
            self._positions.close_position(
                token_address=position.token_address,
                exit_price=position.current_price,
                exit_amount_sol=result.output_amount,
                exit_tx=result.tx_signature
            )
            
            # Record trade result
            self._capital.record_trade_result(
                invested_sol=position.entry_amount_sol,
                returned_sol=result.output_amount
            )
            
            # Check circuit breaker
            profit = result.output_amount - position.entry_amount_sol
            self._circuit_breaker.record_trade_result(profit)
            
            # Clear tracking
            self._signals.clear_entry_price(position.token_address)
            self._stop_loss.clear_trailing_stop(position.token_address)
    
    async def _handle_stop_loss_exit(self, position, trigger_type: str) -> None:
        """Handle stop loss exit callback."""
        result = await self._executor.sell_token(
            token_address=position.token_address,
            sell_percentage=100.0,
            entry_price=position.entry_price
        )
        
        if result.success:
            self._positions.close_position(
                token_address=position.token_address,
                exit_price=position.current_price,
                exit_amount_sol=result.output_amount,
                exit_tx=result.tx_signature
            )
            
            profit = result.output_amount - position.entry_amount_sol
            self._capital.record_trade_result(
                invested_sol=position.entry_amount_sol,
                returned_sol=result.output_amount
            )
            
            self._circuit_breaker.record_trade_result(profit)
    
    async def _risk_check_loop(self) -> None:
        """Periodic risk management checks."""
        logger.info("Risk check loop started")
        
        while self._running:
            try:
                # Check stop losses
                await self._stop_loss.check_all_positions()
                
                await asyncio.sleep(5)  # Check every 5 seconds
                
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Risk check error: {e}")
                await asyncio.sleep(5)
    
    def get_status(self) -> dict:
        """Get current bot status."""
        return {
            "running": self._running,
            "mode": "paper" if settings.is_paper_mode else "live",
            "wallet": self._wallet.public_key_str if self._wallet else None,
            "positions": self._positions.get_statistics(),
            "capital": self._capital.get_state().__dict__ if self._capital else None,
            "circuit_breaker": self._circuit_breaker.get_state().__dict__ if self._circuit_breaker else None
        }


# Create global bot instance
bot = TradingBot()
