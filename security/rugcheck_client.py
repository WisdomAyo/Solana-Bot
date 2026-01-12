"""
Solana Trading Bot - RugCheck API Client

Integration with RugCheck.xyz for Solana token rug-pull detection.
Analyzes on-chain risk signals, liquidity, and trading rules.
"""

from typing import Optional, Dict, Any, List
from dataclasses import dataclass
from enum import Enum

import httpx

from utils.logger import logger


# RugCheck API endpoints
RUGCHECK_API_BASE = "https://api.rugcheck.xyz/v1"


class RiskLevel(str, Enum):
    """Token risk levels from RugCheck."""
    GOOD = "Good"
    WARN = "Warn"
    DANGER = "Danger"
    UNKNOWN = "Unknown"


@dataclass
class RugCheckResult:
    """RugCheck analysis result."""
    
    token_address: str
    score: float  # 0-100, higher = safer
    risk_level: RiskLevel
    risks: List[Dict[str, Any]]
    top_holders: List[Dict[str, Any]]
    markets: List[Dict[str, Any]]
    token_meta: Dict[str, Any]
    
    # Key risk indicators
    is_mintable: bool
    is_freezable: bool
    has_lp_burned: bool
    lp_lock_pct: float
    top_holder_pct: float
    
    @property
    def is_safe(self) -> bool:
        """Check if token passes basic safety checks."""
        return (
            self.score >= 50 and
            self.risk_level != RiskLevel.DANGER and
            not self.is_freezable and
            self.top_holder_pct < 30
        )
    
    @property
    def critical_risks(self) -> List[str]:
        """Get list of critical risk names."""
        return [
            risk.get("name", "Unknown")
            for risk in self.risks
            if risk.get("level") == "danger"
        ]


class RugCheckClient:
    """
    RugCheck.xyz API client for token safety analysis.
    
    Features:
    - Token risk scoring
    - Holder distribution analysis
    - LP lock verification
    - Mint/freeze authority checks
    """
    
    def __init__(
        self,
        api_key: Optional[str] = None,
        timeout_seconds: int = 30
    ):
        """
        Initialize RugCheck client.
        
        Args:
            api_key: Optional API key for higher rate limits
            timeout_seconds: Request timeout
        """
        self._api_key = api_key
        self._timeout = timeout_seconds
        self._http_client: Optional[httpx.AsyncClient] = None
    
    async def _get_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._http_client is None:
            headers = {"Accept": "application/json"}
            if self._api_key:
                headers["X-API-Key"] = self._api_key
            
            self._http_client = httpx.AsyncClient(
                timeout=self._timeout,
                headers=headers
            )
        return self._http_client
    
    async def close(self) -> None:
        """Close HTTP client."""
        if self._http_client:
            await self._http_client.aclose()
            self._http_client = None
    
    async def check_token(self, token_address: str) -> Optional[RugCheckResult]:
        """
        Get comprehensive token safety analysis.
        
        Args:
            token_address: Solana token mint address
            
        Returns:
            RugCheckResult or None if API fails
        """
        try:
            client = await self._get_client()
            
            response = await client.get(
                f"{RUGCHECK_API_BASE}/tokens/{token_address}/report"
            )
            
            if response.status_code == 404:
                logger.warning(f"Token not found on RugCheck: {token_address}")
                return None
            
            response.raise_for_status()
            data = response.json()
            
            # Extract key fields
            risks = data.get("risks", [])
            top_holders = data.get("topHolders", [])
            markets = data.get("markets", [])
            token_meta = data.get("tokenMeta", {})
            
            # Calculate top holder percentage
            top_holder_pct = 0.0
            if top_holders:
                top_holder_pct = sum(
                    h.get("pct", 0) for h in top_holders[:5]
                )
            
            # Determine risk level from score
            score = data.get("score", 0)
            if score >= 70:
                risk_level = RiskLevel.GOOD
            elif score >= 40:
                risk_level = RiskLevel.WARN
            elif score > 0:
                risk_level = RiskLevel.DANGER
            else:
                risk_level = RiskLevel.UNKNOWN
            
            # Extract specific risks
            is_mintable = any(
                r.get("name", "").lower() in ["mutable", "mint authority"]
                for r in risks
            )
            is_freezable = any(
                "freeze" in r.get("name", "").lower()
                for r in risks
            )
            
            # Check LP status
            lp_info = data.get("lpLockers", {})
            has_lp_burned = lp_info.get("burned", False)
            lp_lock_pct = float(lp_info.get("lockedPct", 0))
            
            result = RugCheckResult(
                token_address=token_address,
                score=score,
                risk_level=risk_level,
                risks=risks,
                top_holders=top_holders,
                markets=markets,
                token_meta=token_meta,
                is_mintable=is_mintable,
                is_freezable=is_freezable,
                has_lp_burned=has_lp_burned,
                lp_lock_pct=lp_lock_pct,
                top_holder_pct=top_holder_pct
            )
            
            logger.debug(
                f"RugCheck {token_address[:8]}...: "
                f"Score={score}, Level={risk_level.value}"
            )
            
            return result
            
        except httpx.HTTPStatusError as e:
            logger.error(f"RugCheck API error: {e.response.text}")
            return None
        except Exception as e:
            logger.error(f"RugCheck check failed: {e}")
            return None
    
    async def get_token_report_url(self, token_address: str) -> str:
        """Get the RugCheck report URL for a token."""
        return f"https://rugcheck.xyz/tokens/{token_address}"
    
    async def is_token_safe(
        self,
        token_address: str,
        min_score: int = 50,
        max_top_holder_pct: float = 30.0
    ) -> tuple[bool, Optional[RugCheckResult]]:
        """
        Quick check if a token meets safety criteria.
        
        Args:
            token_address: Token mint address
            min_score: Minimum required score
            max_top_holder_pct: Maximum allowed top holder percentage
            
        Returns:
            Tuple of (is_safe, RugCheckResult)
        """
        result = await self.check_token(token_address)
        
        if result is None:
            return False, None
        
        is_safe = (
            result.score >= min_score and
            result.risk_level != RiskLevel.DANGER and
            not result.is_freezable and
            result.top_holder_pct <= max_top_holder_pct
        )
        
        return is_safe, result
