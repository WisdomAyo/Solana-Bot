"""
Solana Trading Bot - Jupiter DEX Integration

Jupiter V6 API integration for token swaps on Solana.
Handles quote fetching, swap execution, and slippage protection.
"""

import asyncio
from typing import Optional, Dict, Any
from decimal import Decimal
from dataclasses import dataclass
from enum import Enum

import httpx
from solders.pubkey import Pubkey
from solders.transaction import VersionedTransaction

from utils.logger import logger


# Jupiter API endpoints
JUPITER_QUOTE_API = "https://quote-api.jup.ag/v6/quote"
JUPITER_SWAP_API = "https://quote-api.jup.ag/v6/swap"
JUPITER_PRICE_API = "https://price.jup.ag/v6/price"

# Common token mints
SOL_MINT = "So11111111111111111111111111111111111111112"  # Wrapped SOL
USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"  # USDC

# Lamports per SOL
LAMPORTS_PER_SOL = 1_000_000_000


class SwapMode(str, Enum):
    """Jupiter swap modes."""
    EXACT_IN = "ExactIn"
    EXACT_OUT = "ExactOut"


@dataclass
class QuoteResult:
    """Jupiter quote response data."""
    input_mint: str
    output_mint: str
    in_amount: int
    out_amount: int
    other_amount_threshold: int
    swap_mode: SwapMode
    slippage_bps: int
    price_impact_pct: float
    route_plan: list
    raw_quote: Dict[str, Any]
    
    @property
    def in_amount_decimal(self) -> Decimal:
        """Get input amount in token units (assuming 9 decimals for SOL)."""
        return Decimal(self.in_amount) / Decimal(LAMPORTS_PER_SOL)
    
    @property
    def out_amount_decimal(self) -> Decimal:
        """Get output amount in token units."""
        return Decimal(self.out_amount) / Decimal(LAMPORTS_PER_SOL)
    
    @property
    def effective_price(self) -> Decimal:
        """Calculate effective price (output per input)."""
        if self.in_amount == 0:
            return Decimal(0)
        return Decimal(self.out_amount) / Decimal(self.in_amount)


@dataclass
class SwapResult:
    """Jupiter swap execution result."""
    success: bool
    signature: Optional[str]
    input_amount: Decimal
    output_amount: Decimal
    price_impact_pct: float
    error: Optional[str] = None


class JupiterClient:
    """
    Jupiter DEX API client for token swaps on Solana.
    
    Features:
    - Quote fetching with slippage calculation
    - Swap transaction building
    - Price impact warnings
    - Retry logic for reliability
    """
    
    def __init__(
        self,
        default_slippage_bps: int = 500,  # 5% default
        priority_fee_lamports: int = 50000,
        timeout_seconds: int = 30
    ):
        """
        Initialize Jupiter client.
        
        Args:
            default_slippage_bps: Default slippage in basis points (100 = 1%)
            priority_fee_lamports: Priority fee for transactions
            timeout_seconds: HTTP request timeout
        """
        self._default_slippage_bps = default_slippage_bps
        self._priority_fee = priority_fee_lamports
        self._timeout = timeout_seconds
        self._http_client: Optional[httpx.AsyncClient] = None
    
    async def _get_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._http_client is None:
            self._http_client = httpx.AsyncClient(
                timeout=self._timeout,
                headers={"Accept": "application/json"}
            )
        return self._http_client
    
    async def close(self) -> None:
        """Close HTTP client."""
        if self._http_client:
            await self._http_client.aclose()
            self._http_client = None
    
    async def get_quote(
        self,
        input_mint: str,
        output_mint: str,
        amount: int,
        slippage_bps: Optional[int] = None,
        swap_mode: SwapMode = SwapMode.EXACT_IN,
        only_direct_routes: bool = False
    ) -> QuoteResult:
        """
        Get swap quote from Jupiter.
        
        Args:
            input_mint: Input token mint address
            output_mint: Output token mint address
            amount: Amount in smallest units (lamports for SOL)
            slippage_bps: Slippage tolerance in basis points
            swap_mode: ExactIn or ExactOut
            only_direct_routes: Only use direct swap routes
            
        Returns:
            QuoteResult with swap details
        """
        slippage = slippage_bps or self._default_slippage_bps
        
        params = {
            "inputMint": input_mint,
            "outputMint": output_mint,
            "amount": str(amount),
            "slippageBps": slippage,
            "swapMode": swap_mode.value,
            "onlyDirectRoutes": str(only_direct_routes).lower()
        }
        
        try:
            client = await self._get_client()
            response = await client.get(JUPITER_QUOTE_API, params=params)
            response.raise_for_status()
            
            data = response.json()
            
            quote = QuoteResult(
                input_mint=data["inputMint"],
                output_mint=data["outputMint"],
                in_amount=int(data["inAmount"]),
                out_amount=int(data["outAmount"]),
                other_amount_threshold=int(data["otherAmountThreshold"]),
                swap_mode=swap_mode,
                slippage_bps=slippage,
                price_impact_pct=float(data.get("priceImpactPct", 0)),
                route_plan=data.get("routePlan", []),
                raw_quote=data
            )
            
            logger.debug(
                f"Quote: {quote.in_amount_decimal} -> {quote.out_amount_decimal} | "
                f"Impact: {quote.price_impact_pct:.2f}%"
            )
            
            return quote
            
        except httpx.HTTPStatusError as e:
            logger.error(f"Jupiter quote API error: {e.response.text}")
            raise
        except Exception as e:
            logger.error(f"Failed to get quote: {e}")
            raise
    
    async def get_swap_transaction(
        self,
        quote: QuoteResult,
        user_public_key: str,
        wrap_unwrap_sol: bool = True,
        use_shared_accounts: bool = True,
        fee_account: Optional[str] = None
    ) -> bytes:
        """
        Get swap transaction from Jupiter.
        
        Args:
            quote: Quote result from get_quote
            user_public_key: User's wallet public key
            wrap_unwrap_sol: Auto wrap/unwrap SOL
            use_shared_accounts: Use shared intermediate accounts
            fee_account: Optional fee collection account
            
        Returns:
            Serialized transaction bytes
        """
        payload = {
            "quoteResponse": quote.raw_quote,
            "userPublicKey": user_public_key,
            "wrapAndUnwrapSol": wrap_unwrap_sol,
            "useSharedAccounts": use_shared_accounts,
            "prioritizationFeeLamports": self._priority_fee,
            "dynamicComputeUnitLimit": True
        }
        
        if fee_account:
            payload["feeAccount"] = fee_account
        
        try:
            client = await self._get_client()
            response = await client.post(
                JUPITER_SWAP_API,
                json=payload
            )
            response.raise_for_status()
            
            data = response.json()
            swap_transaction = data["swapTransaction"]
            
            # Decode base64 transaction
            import base64
            tx_bytes = base64.b64decode(swap_transaction)
            
            logger.debug(f"Swap transaction built: {len(tx_bytes)} bytes")
            return tx_bytes
            
        except httpx.HTTPStatusError as e:
            logger.error(f"Jupiter swap API error: {e.response.text}")
            raise
        except Exception as e:
            logger.error(f"Failed to get swap transaction: {e}")
            raise
    
    async def get_token_price(
        self,
        token_mint: str,
        vs_token: str = USDC_MINT
    ) -> Optional[Decimal]:
        """
        Get token price from Jupiter Price API.
        
        Args:
            token_mint: Token mint address
            vs_token: Quote token (default USDC)
            
        Returns:
            Price in quote token units, or None if unavailable
        """
        params = {
            "ids": token_mint,
            "vsToken": vs_token
        }
        
        try:
            client = await self._get_client()
            response = await client.get(JUPITER_PRICE_API, params=params)
            response.raise_for_status()
            
            data = response.json()
            
            if token_mint in data.get("data", {}):
                price = data["data"][token_mint].get("price")
                if price:
                    return Decimal(str(price))
            
            return None
            
        except Exception as e:
            logger.warning(f"Failed to get token price: {e}")
            return None
    
    async def execute_swap(
        self,
        wallet_manager,  # WalletManager instance
        input_mint: str,
        output_mint: str,
        amount_lamports: int,
        slippage_bps: Optional[int] = None,
        max_price_impact: float = 10.0
    ) -> SwapResult:
        """
        Execute a complete token swap.
        
        Args:
            wallet_manager: WalletManager instance for signing
            input_mint: Input token mint
            output_mint: Output token mint
            amount_lamports: Amount in lamports
            slippage_bps: Slippage tolerance
            max_price_impact: Maximum allowed price impact (%)
            
        Returns:
            SwapResult with transaction outcome
        """
        try:
            # 1. Get quote
            quote = await self.get_quote(
                input_mint=input_mint,
                output_mint=output_mint,
                amount=amount_lamports,
                slippage_bps=slippage_bps
            )
            
            # 2. Check price impact
            if quote.price_impact_pct > max_price_impact:
                return SwapResult(
                    success=False,
                    signature=None,
                    input_amount=quote.in_amount_decimal,
                    output_amount=quote.out_amount_decimal,
                    price_impact_pct=quote.price_impact_pct,
                    error=f"Price impact too high: {quote.price_impact_pct:.2f}%"
                )
            
            # 3. Get swap transaction
            tx_bytes = await self.get_swap_transaction(
                quote=quote,
                user_public_key=wallet_manager.public_key_str
            )
            
            # 4. Deserialize and sign transaction
            transaction = VersionedTransaction.from_bytes(tx_bytes)
            signed_tx = await wallet_manager.sign_transaction(transaction)
            
            # 5. Send transaction
            signature = await wallet_manager.send_transaction(signed_tx)
            
            # 6. Confirm transaction
            confirmed = await wallet_manager.confirm_transaction(signature)
            
            if confirmed:
                return SwapResult(
                    success=True,
                    signature=str(signature),
                    input_amount=quote.in_amount_decimal,
                    output_amount=quote.out_amount_decimal,
                    price_impact_pct=quote.price_impact_pct
                )
            else:
                return SwapResult(
                    success=False,
                    signature=str(signature),
                    input_amount=quote.in_amount_decimal,
                    output_amount=quote.out_amount_decimal,
                    price_impact_pct=quote.price_impact_pct,
                    error="Transaction failed to confirm"
                )
                
        except Exception as e:
            logger.error(f"Swap execution failed: {e}")
            return SwapResult(
                success=False,
                signature=None,
                input_amount=Decimal(0),
                output_amount=Decimal(0),
                price_impact_pct=0,
                error=str(e)
            )
    
    def sol_to_lamports(self, sol_amount: float) -> int:
        """Convert SOL to lamports."""
        return int(Decimal(str(sol_amount)) * LAMPORTS_PER_SOL)
    
    def lamports_to_sol(self, lamports: int) -> Decimal:
        """Convert lamports to SOL."""
        return Decimal(lamports) / Decimal(LAMPORTS_PER_SOL)
