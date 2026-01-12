"""
Solana Trading Bot - Trade Executor

Executes buy and sell trades on Solana via Jupiter DEX
with slippage protection and confirmation handling.
"""

from typing import Optional
from dataclasses import dataclass
from decimal import Decimal
from datetime import datetime

from solana_client.wallet import WalletManager, LAMPORTS_PER_SOL
from solana_client.jupiter import JupiterClient, SwapResult, SOL_MINT
from utils.logger import logger, trade_logger


@dataclass
class TradeResult:
    """Result of a trade execution."""
    
    success: bool
    trade_type: str  # 'buy' or 'sell'
    token_address: str
    
    # Amounts
    input_amount: Decimal
    output_amount: Decimal
    
    # Prices
    entry_price: Optional[Decimal]
    
    # Transaction
    tx_signature: Optional[str]
    
    # Timing
    timestamp: datetime
    
    # Errors
    error: Optional[str] = None
    
    @property
    def is_buy(self) -> bool:
        return self.trade_type == "buy"
    
    @property
    def is_sell(self) -> bool:
        return self.trade_type == "sell"


class TradeExecutor:
    """
    Executes trades with safety checks and logging.
    
    Features:
    - Buy execution with slippage protection
    - Sell execution with minimum output
    - Transaction confirmation
    - Paper trading mode
    """
    
    def __init__(
        self,
        wallet: WalletManager,
        jupiter: JupiterClient,
        paper_mode: bool = True,
        max_slippage_pct: float = 5.0,
        max_price_impact_pct: float = 10.0
    ):
        """
        Initialize trade executor.
        
        Args:
            wallet: WalletManager instance
            jupiter: JupiterClient instance
            paper_mode: If True, simulate trades
            max_slippage_pct: Maximum slippage tolerance
            max_price_impact_pct: Maximum price impact
        """
        self._wallet = wallet
        self._jupiter = jupiter
        self._paper_mode = paper_mode
        self._max_slippage = max_slippage_pct
        self._max_price_impact = max_price_impact_pct
    
    async def buy_token(
        self,
        token_address: str,
        amount_sol: float,
        token_price_usd: Optional[float] = None
    ) -> TradeResult:
        """
        Execute a buy order for a token.
        
        Args:
            token_address: Token mint to buy
            amount_sol: Amount of SOL to spend
            token_price_usd: Current token price for logging
            
        Returns:
            TradeResult with execution details
        """
        logger.info(
            f"Executing BUY: {amount_sol} SOL -> {token_address[:8]}..."
        )
        
        try:
            # Check wallet balance
            balance = await self._wallet.get_sol_balance()
            
            if balance < Decimal(str(amount_sol)):
                return self._create_error_result(
                    trade_type="buy",
                    token_address=token_address,
                    error=f"Insufficient balance: {balance} SOL < {amount_sol} SOL"
                )
            
            # Convert SOL to lamports
            amount_lamports = int(Decimal(str(amount_sol)) * LAMPORTS_PER_SOL)
            slippage_bps = int(self._max_slippage * 100)
            
            if self._paper_mode:
                # Paper trading - simulate execution
                result = await self._simulate_buy(
                    token_address=token_address,
                    amount_lamports=amount_lamports,
                    slippage_bps=slippage_bps
                )
            else:
                # Live trading
                result = await self._jupiter.execute_swap(
                    wallet_manager=self._wallet,
                    input_mint=SOL_MINT,
                    output_mint=token_address,
                    amount_lamports=amount_lamports,
                    slippage_bps=slippage_bps,
                    max_price_impact=self._max_price_impact
                )
            
            if result.success:
                # Calculate entry price
                entry_price = None
                if result.output_amount > 0:
                    entry_price = Decimal(str(amount_sol)) / result.output_amount
                
                trade_result = TradeResult(
                    success=True,
                    trade_type="buy",
                    token_address=token_address,
                    input_amount=Decimal(str(amount_sol)),
                    output_amount=result.output_amount,
                    entry_price=entry_price,
                    tx_signature=result.signature,
                    timestamp=datetime.utcnow()
                )
                
                # Log trade
                trade_logger.buy_executed(
                    token_address=token_address,
                    amount_sol=amount_sol,
                    token_amount=float(result.output_amount),
                    price=token_price_usd or 0,
                    tx_signature=result.signature or "PAPER"
                )
                
                return trade_result
            else:
                return self._create_error_result(
                    trade_type="buy",
                    token_address=token_address,
                    error=result.error or "Swap failed"
                )
                
        except Exception as e:
            logger.error(f"Buy execution failed: {e}")
            return self._create_error_result(
                trade_type="buy",
                token_address=token_address,
                error=str(e)
            )
    
    async def sell_token(
        self,
        token_address: str,
        amount: Optional[Decimal] = None,
        sell_percentage: float = 100.0,
        entry_price: Optional[Decimal] = None
    ) -> TradeResult:
        """
        Execute a sell order for a token.
        
        Args:
            token_address: Token mint to sell
            amount: Specific amount to sell (optional)
            sell_percentage: Percentage of holdings to sell
            entry_price: Entry price for P/L calculation
            
        Returns:
            TradeResult with execution details
        """
        logger.info(
            f"Executing SELL: {sell_percentage}% of {token_address[:8]}..."
        )
        
        try:
            # Get token balance
            balance, raw_amount = await self._wallet.get_token_balance(token_address)
            
            if balance <= 0:
                return self._create_error_result(
                    trade_type="sell",
                    token_address=token_address,
                    error="No token balance to sell"
                )
            
            # Calculate amount to sell
            if amount is None:
                sell_amount = balance * (Decimal(str(sell_percentage)) / 100)
                sell_raw = int(raw_amount * sell_percentage / 100)
            else:
                sell_amount = amount
                sell_raw = int(raw_amount * float(amount / balance))
            
            slippage_bps = int(self._max_slippage * 100)
            
            if self._paper_mode:
                # Paper trading
                result = await self._simulate_sell(
                    token_address=token_address,
                    amount_raw=sell_raw,
                    slippage_bps=slippage_bps
                )
            else:
                # Live trading
                result = await self._jupiter.execute_swap(
                    wallet_manager=self._wallet,
                    input_mint=token_address,
                    output_mint=SOL_MINT,
                    amount_lamports=sell_raw,
                    slippage_bps=slippage_bps,
                    max_price_impact=self._max_price_impact
                )
            
            if result.success:
                # Calculate profit
                profit_percent = 0.0
                if entry_price and sell_amount > 0:
                    exit_price = result.output_amount / sell_amount
                    profit_percent = float(
                        ((exit_price - entry_price) / entry_price) * 100
                    )
                
                trade_result = TradeResult(
                    success=True,
                    trade_type="sell",
                    token_address=token_address,
                    input_amount=sell_amount,
                    output_amount=result.output_amount,
                    entry_price=entry_price,
                    tx_signature=result.signature,
                    timestamp=datetime.utcnow()
                )
                
                # Log trade
                trade_logger.sell_executed(
                    token_address=token_address,
                    token_amount=float(sell_amount),
                    received_sol=float(result.output_amount),
                    price=0,  # Would need price API
                    profit_percent=profit_percent,
                    reason="manual",
                    tx_signature=result.signature or "PAPER"
                )
                
                return trade_result
            else:
                return self._create_error_result(
                    trade_type="sell",
                    token_address=token_address,
                    error=result.error or "Swap failed"
                )
                
        except Exception as e:
            logger.error(f"Sell execution failed: {e}")
            return self._create_error_result(
                trade_type="sell",
                token_address=token_address,
                error=str(e)
            )
    
    async def _simulate_buy(
        self,
        token_address: str,
        amount_lamports: int,
        slippage_bps: int
    ) -> SwapResult:
        """Simulate a buy in paper trading mode."""
        try:
            quote = await self._jupiter.get_quote(
                input_mint=SOL_MINT,
                output_mint=token_address,
                amount=amount_lamports,
                slippage_bps=slippage_bps
            )
            
            # Apply simulated slippage
            output = quote.out_amount * 0.99  # 1% simulated slippage
            
            return SwapResult(
                success=True,
                signature=f"PAPER_{datetime.utcnow().timestamp()}",
                input_amount=quote.in_amount_decimal,
                output_amount=Decimal(str(output)) / LAMPORTS_PER_SOL,
                price_impact_pct=quote.price_impact_pct
            )
        except Exception as e:
            return SwapResult(
                success=False,
                signature=None,
                input_amount=Decimal(0),
                output_amount=Decimal(0),
                price_impact_pct=0,
                error=str(e)
            )
    
    async def _simulate_sell(
        self,
        token_address: str,
        amount_raw: int,
        slippage_bps: int
    ) -> SwapResult:
        """Simulate a sell in paper trading mode."""
        try:
            quote = await self._jupiter.get_quote(
                input_mint=token_address,
                output_mint=SOL_MINT,
                amount=amount_raw,
                slippage_bps=slippage_bps
            )
            
            output = quote.out_amount * 0.99
            
            return SwapResult(
                success=True,
                signature=f"PAPER_{datetime.utcnow().timestamp()}",
                input_amount=quote.in_amount_decimal,
                output_amount=Decimal(str(output)) / LAMPORTS_PER_SOL,
                price_impact_pct=quote.price_impact_pct
            )
        except Exception as e:
            return SwapResult(
                success=False,
                signature=None,
                input_amount=Decimal(0),
                output_amount=Decimal(0),
                price_impact_pct=0,
                error=str(e)
            )
    
    def _create_error_result(
        self,
        trade_type: str,
        token_address: str,
        error: str
    ) -> TradeResult:
        """Create an error trade result."""
        logger.error(f"{trade_type.upper()} error for {token_address}: {error}")
        
        return TradeResult(
            success=False,
            trade_type=trade_type,
            token_address=token_address,
            input_amount=Decimal(0),
            output_amount=Decimal(0),
            entry_price=None,
            tx_signature=None,
            timestamp=datetime.utcnow(),
            error=error
        )
    
    @property
    def is_paper_mode(self) -> bool:
        """Check if running in paper trading mode."""
        return self._paper_mode
