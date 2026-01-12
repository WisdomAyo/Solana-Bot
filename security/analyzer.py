"""
Solana Trading Bot - Security Analyzer

Composite security analysis combining RugCheck and Birdeye data
to determine if a token is safe to trade.
"""

from typing import Optional, List
from dataclasses import dataclass
from enum import Enum

from security.rugcheck_client import RugCheckClient, RugCheckResult, RiskLevel
from security.birdeye_client import BirdeyeClient, TokenSecurity, TokenOverview
from utils.logger import logger, trade_logger


class SecurityVerdict(str, Enum):
    """Final security verdict for a token."""
    SAFE = "safe"
    CAUTION = "caution"
    UNSAFE = "unsafe"
    UNKNOWN = "unknown"


@dataclass
class SecurityAnalysis:
    """Complete security analysis result."""
    
    token_address: str
    verdict: SecurityVerdict
    overall_score: float  # 0-100
    
    # Component results
    rugcheck: Optional[RugCheckResult]
    birdeye_security: Optional[TokenSecurity]
    token_overview: Optional[TokenOverview]
    
    # Key metrics
    liquidity_usd: float
    holder_count: int
    top_holder_pct: float
    
    # Risk flags
    is_honeypot: bool
    is_freezable: bool
    is_mintable: bool
    has_sufficient_liquidity: bool
    
    # Details
    risk_reasons: List[str]
    
    @property
    def should_trade(self) -> bool:
        """Determine if token should be traded."""
        return (
            self.verdict == SecurityVerdict.SAFE and
            self.has_sufficient_liquidity and
            not self.is_honeypot and
            not self.is_freezable
        )


class SecurityAnalyzer:
    """
    Comprehensive token security analyzer.
    
    Combines data from multiple sources to make
    informed trading decisions.
    """
    
    def __init__(
        self,
        rugcheck_client: RugCheckClient,
        birdeye_client: BirdeyeClient,
        min_rugcheck_score: int = 50,
        min_liquidity_usd: float = 10000,
        max_top_holder_pct: float = 25.0
    ):
        """
        Initialize security analyzer.
        
        Args:
            rugcheck_client: RugCheck API client
            birdeye_client: Birdeye API client
            min_rugcheck_score: Minimum RugCheck score
            min_liquidity_usd: Minimum liquidity in USD
            max_top_holder_pct: Maximum top holder percentage
        """
        self._rugcheck = rugcheck_client
        self._birdeye = birdeye_client
        self._min_score = min_rugcheck_score
        self._min_liquidity = min_liquidity_usd
        self._max_holder_pct = max_top_holder_pct
    
    async def analyze_token(
        self,
        token_address: str
    ) -> SecurityAnalysis:
        """
        Perform comprehensive security analysis.
        
        Args:
            token_address: Token mint address
            
        Returns:
            SecurityAnalysis with full results
        """
        risk_reasons = []
        
        # Fetch data from both sources
        rugcheck_result = await self._rugcheck.check_token(token_address)
        birdeye_security = await self._birdeye.get_token_security(token_address)
        token_overview = await self._birdeye.get_token_overview(token_address)
        
        # Initialize metrics
        liquidity_usd = 0.0
        holder_count = 0
        top_holder_pct = 100.0  # Worst case
        is_honeypot = False
        is_freezable = False
        is_mintable = True
        overall_score = 0.0
        
        # Process RugCheck results
        if rugcheck_result:
            overall_score = rugcheck_result.score
            top_holder_pct = rugcheck_result.top_holder_pct
            is_freezable = rugcheck_result.is_freezable
            is_mintable = rugcheck_result.is_mintable
            
            if rugcheck_result.risk_level == RiskLevel.DANGER:
                risk_reasons.append("RugCheck: High risk level")
            
            if rugcheck_result.score < self._min_score:
                risk_reasons.append(
                    f"RugCheck: Score {rugcheck_result.score} below minimum {self._min_score}"
                )
            
            for risk in rugcheck_result.critical_risks:
                risk_reasons.append(f"RugCheck: {risk}")
        else:
            risk_reasons.append("RugCheck: Unable to verify token")
        
        # Process Birdeye security
        if birdeye_security:
            is_honeypot = birdeye_security.is_honeypot
            is_freezable = is_freezable or birdeye_security.is_freezable
            
            if is_honeypot:
                risk_reasons.append("Birdeye: Token is a honeypot")
            
            if birdeye_security.is_freezable and not is_freezable:
                is_freezable = True
                risk_reasons.append("Birdeye: Token has freeze authority")
        
        # Process token overview
        if token_overview:
            liquidity_usd = float(token_overview.liquidity)
            holder_count = token_overview.holder_count
            
            if liquidity_usd < self._min_liquidity:
                risk_reasons.append(
                    f"Liquidity ${liquidity_usd:.0f} below minimum ${self._min_liquidity:.0f}"
                )
        else:
            risk_reasons.append("Unable to fetch token market data")
        
        # Check top holder concentration
        if top_holder_pct > self._max_holder_pct:
            risk_reasons.append(
                f"Top holders own {top_holder_pct:.1f}% (max: {self._max_holder_pct}%)"
            )
        
        # Determine verdict
        has_sufficient_liquidity = liquidity_usd >= self._min_liquidity
        
        if is_honeypot or is_freezable:
            verdict = SecurityVerdict.UNSAFE
        elif len(risk_reasons) == 0 and overall_score >= 70:
            verdict = SecurityVerdict.SAFE
        elif len(risk_reasons) <= 2 and overall_score >= self._min_score:
            verdict = SecurityVerdict.CAUTION
        elif rugcheck_result is None and birdeye_security is None:
            verdict = SecurityVerdict.UNKNOWN
        else:
            verdict = SecurityVerdict.UNSAFE
        
        analysis = SecurityAnalysis(
            token_address=token_address,
            verdict=verdict,
            overall_score=overall_score,
            rugcheck=rugcheck_result,
            birdeye_security=birdeye_security,
            token_overview=token_overview,
            liquidity_usd=liquidity_usd,
            holder_count=holder_count,
            top_holder_pct=top_holder_pct,
            is_honeypot=is_honeypot,
            is_freezable=is_freezable,
            is_mintable=is_mintable,
            has_sufficient_liquidity=has_sufficient_liquidity,
            risk_reasons=risk_reasons
        )
        
        # Log result
        trade_logger.security_check(
            token_address=token_address,
            passed=analysis.should_trade,
            score=overall_score,
            details=f"Verdict: {verdict.value}, Reasons: {len(risk_reasons)}"
        )
        
        return analysis
    
    async def quick_check(self, token_address: str) -> bool:
        """
        Quick safety check for a token.
        
        Args:
            token_address: Token mint address
            
        Returns:
            True if token appears safe to trade
        """
        analysis = await self.analyze_token(token_address)
        return analysis.should_trade
    
    async def close(self) -> None:
        """Close all API clients."""
        await self._rugcheck.close()
        await self._birdeye.close()
