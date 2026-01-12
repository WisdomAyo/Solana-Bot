"""
Solana Trading Bot - Birdeye API Client

Integration with Birdeye API for token security metrics,
price data, and market information on Solana.
"""

from typing import Optional, Dict, Any, List
from dataclasses import dataclass
from decimal import Decimal
from datetime import datetime

import httpx

from utils.logger import logger


# Birdeye API endpoints
BIRDEYE_API_BASE = "https://public-api.birdeye.so"


@dataclass
class TokenSecurity:
    """Token security information from Birdeye."""
    
    address: str
    is_honeypot: bool
    is_freezable: bool
    is_mintable: bool
    owner_renounced: bool
    creator_address: Optional[str]
    creation_time: Optional[datetime]
    
    @property
    def is_safe(self) -> bool:
        """Basic safety check."""
        return (
            not self.is_honeypot and
            not self.is_freezable and
            self.owner_renounced
        )


@dataclass
class TokenOverview:
    """Token market overview from Birdeye."""
    
    address: str
    symbol: str
    name: str
    decimals: int
    price_usd: Decimal
    price_change_24h: float
    volume_24h: Decimal
    market_cap: Decimal
    liquidity: Decimal
    holder_count: int
    
    @property
    def has_sufficient_liquidity(self) -> bool:
        """Check if token has minimum liquidity."""
        return self.liquidity >= Decimal("10000")  # $10k minimum


@dataclass
class OHLCVData:
    """OHLCV candlestick data."""
    
    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal


class BirdeyeClient:
    """
    Birdeye API client for Solana token data.
    
    Features:
    - Token security checks
    - Price and market data
    - OHLCV historical data
    - Liquidity analysis
    """
    
    def __init__(
        self,
        api_key: str,
        timeout_seconds: int = 30
    ):
        """
        Initialize Birdeye client.
        
        Args:
            api_key: Birdeye API key
            timeout_seconds: Request timeout
        """
        self._api_key = api_key
        self._timeout = timeout_seconds
        self._http_client: Optional[httpx.AsyncClient] = None
    
    async def _get_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._http_client is None:
            self._http_client = httpx.AsyncClient(
                timeout=self._timeout,
                headers={
                    "Accept": "application/json",
                    "X-API-KEY": self._api_key,
                    "x-chain": "solana"
                }
            )
        return self._http_client
    
    async def close(self) -> None:
        """Close HTTP client."""
        if self._http_client:
            await self._http_client.aclose()
            self._http_client = None
    
    async def get_token_security(
        self,
        token_address: str
    ) -> Optional[TokenSecurity]:
        """
        Get token security analysis.
        
        Args:
            token_address: Token mint address
            
        Returns:
            TokenSecurity or None if not found
        """
        try:
            client = await self._get_client()
            
            response = await client.get(
                f"{BIRDEYE_API_BASE}/defi/token_security",
                params={"address": token_address}
            )
            
            response.raise_for_status()
            data = response.json()
            
            if not data.get("success") or not data.get("data"):
                return None
            
            security = data["data"]
            
            # Parse creation time
            creation_time = None
            if security.get("creationTime"):
                try:
                    creation_time = datetime.fromtimestamp(
                        security["creationTime"] / 1000
                    )
                except Exception:
                    pass
            
            return TokenSecurity(
                address=token_address,
                is_honeypot=security.get("isHoneypot", False),
                is_freezable=security.get("freezeable", False),
                is_mintable=security.get("mintable", True),
                owner_renounced=security.get("ownershipRenounced", False),
                creator_address=security.get("creatorAddress"),
                creation_time=creation_time
            )
            
        except Exception as e:
            logger.error(f"Birdeye security check failed: {e}")
            return None
    
    async def get_token_overview(
        self,
        token_address: str
    ) -> Optional[TokenOverview]:
        """
        Get token market overview.
        
        Args:
            token_address: Token mint address
            
        Returns:
            TokenOverview or None if not found
        """
        try:
            client = await self._get_client()
            
            response = await client.get(
                f"{BIRDEYE_API_BASE}/defi/token_overview",
                params={"address": token_address}
            )
            
            response.raise_for_status()
            data = response.json()
            
            if not data.get("success") or not data.get("data"):
                return None
            
            token = data["data"]
            
            return TokenOverview(
                address=token_address,
                symbol=token.get("symbol", "UNKNOWN"),
                name=token.get("name", "Unknown Token"),
                decimals=token.get("decimals", 9),
                price_usd=Decimal(str(token.get("price", 0))),
                price_change_24h=float(token.get("priceChange24hPercent", 0)),
                volume_24h=Decimal(str(token.get("v24hUSD", 0))),
                market_cap=Decimal(str(token.get("mc", 0))),
                liquidity=Decimal(str(token.get("liquidity", 0))),
                holder_count=int(token.get("holder", 0))
            )
            
        except Exception as e:
            logger.error(f"Birdeye token overview failed: {e}")
            return None
    
    async def get_token_price(self, token_address: str) -> Optional[Decimal]:
        """
        Get current token price in USD.
        
        Args:
            token_address: Token mint address
            
        Returns:
            Price in USD or None
        """
        try:
            client = await self._get_client()
            
            response = await client.get(
                f"{BIRDEYE_API_BASE}/defi/price",
                params={"address": token_address}
            )
            
            response.raise_for_status()
            data = response.json()
            
            if data.get("success") and data.get("data"):
                return Decimal(str(data["data"].get("value", 0)))
            
            return None
            
        except Exception as e:
            logger.error(f"Birdeye price fetch failed: {e}")
            return None
    
    async def get_ohlcv(
        self,
        token_address: str,
        interval: str = "15m",
        limit: int = 100
    ) -> List[OHLCVData]:
        """
        Get OHLCV candlestick data.
        
        Args:
            token_address: Token mint address
            interval: Candle interval (1m, 5m, 15m, 1H, 4H, 1D)
            limit: Number of candles to fetch
            
        Returns:
            List of OHLCVData
        """
        try:
            client = await self._get_client()
            
            response = await client.get(
                f"{BIRDEYE_API_BASE}/defi/ohlcv",
                params={
                    "address": token_address,
                    "type": interval,
                    "limit": limit
                }
            )
            
            response.raise_for_status()
            data = response.json()
            
            if not data.get("success") or not data.get("data"):
                return []
            
            candles = []
            for item in data["data"].get("items", []):
                candles.append(OHLCVData(
                    timestamp=datetime.fromtimestamp(item["unixTime"]),
                    open=Decimal(str(item["o"])),
                    high=Decimal(str(item["h"])),
                    low=Decimal(str(item["l"])),
                    close=Decimal(str(item["c"])),
                    volume=Decimal(str(item["v"]))
                ))
            
            return candles
            
        except Exception as e:
            logger.error(f"Birdeye OHLCV fetch failed: {e}")
            return []
    
    async def get_token_trades(
        self,
        token_address: str,
        limit: int = 50
    ) -> List[Dict[str, Any]]:
        """
        Get recent token trades.
        
        Args:
            token_address: Token mint address
            limit: Number of trades to fetch
            
        Returns:
            List of trade dictionaries
        """
        try:
            client = await self._get_client()
            
            response = await client.get(
                f"{BIRDEYE_API_BASE}/defi/txs/token",
                params={
                    "address": token_address,
                    "limit": limit
                }
            )
            
            response.raise_for_status()
            data = response.json()
            
            if data.get("success") and data.get("data"):
                return data["data"].get("items", [])
            
            return []
            
        except Exception as e:
            logger.error(f"Birdeye trades fetch failed: {e}")
            return []
