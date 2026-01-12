"""
Solana Trading Bot - Token Address Extractor

Validates and processes Solana token addresses from various sources.
Includes validation, normalization, and metadata lookup.
"""

import re
from typing import Optional, List, Dict, Any
from dataclasses import dataclass

import httpx
from solders.pubkey import Pubkey

from utils.logger import logger


# Solana address validation
SOLANA_ADDRESS_REGEX = re.compile(r'^[1-9A-HJ-NP-Za-km-z]{32,44}$')

# Known program IDs to exclude
SYSTEM_PROGRAMS = {
    "11111111111111111111111111111111",  # System Program
    "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",  # Token Program
    "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb",  # Token 2022
    "ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL",  # ATA Program
    "So11111111111111111111111111111111111111112",  # Wrapped SOL
}


@dataclass
class TokenInfo:
    """Basic token information."""
    
    address: str
    symbol: Optional[str]
    name: Optional[str]
    decimals: int
    supply: Optional[int]
    is_verified: bool
    metadata: Dict[str, Any]
    
    @property
    def is_valid(self) -> bool:
        """Check if token appears valid for trading."""
        return (
            self.address not in SYSTEM_PROGRAMS and
            self.decimals >= 0 and
            self.decimals <= 18
        )


class TokenExtractor:
    """
    Extracts and validates Solana token addresses.
    
    Features:
    - Address format validation
    - On-chain verification
    - Metadata fetching
    - Caching for efficiency
    """
    
    def __init__(self, rpc_url: str, cache_size: int = 500):
        """
        Initialize token extractor.
        
        Args:
            rpc_url: Solana RPC endpoint
            cache_size: Maximum cache entries
        """
        self._rpc_url = rpc_url
        self._cache: Dict[str, TokenInfo] = {}
        self._cache_size = cache_size
    
    @staticmethod
    def is_valid_address(address: str) -> bool:
        """
        Check if string is a valid Solana address format.
        
        Args:
            address: Potential Solana address
            
        Returns:
            True if valid format
        """
        if not SOLANA_ADDRESS_REGEX.match(address):
            return False
        
        # Try to create Pubkey object
        try:
            Pubkey.from_string(address)
            return True
        except Exception:
            return False
    
    @staticmethod
    def normalize_address(address: str) -> Optional[str]:
        """
        Normalize and validate a Solana address.
        
        Args:
            address: Raw address string
            
        Returns:
            Normalized address or None if invalid
        """
        address = address.strip()
        
        if not TokenExtractor.is_valid_address(address):
            return None
        
        # Normalize through Pubkey
        try:
            pubkey = Pubkey.from_string(address)
            return str(pubkey)
        except Exception:
            return None
    
    def extract_addresses(self, text: str) -> List[str]:
        """
        Extract all valid Solana addresses from text.
        
        Args:
            text: Text content to search
            
        Returns:
            List of valid, unique addresses
        """
        # Find all potential addresses
        potential = re.findall(r'[1-9A-HJ-NP-Za-km-z]{32,44}', text)
        
        # Validate and normalize
        valid_addresses = []
        seen = set()
        
        for addr in potential:
            normalized = self.normalize_address(addr)
            if normalized and normalized not in seen:
                # Skip known system programs
                if normalized not in SYSTEM_PROGRAMS:
                    valid_addresses.append(normalized)
                    seen.add(normalized)
        
        return valid_addresses
    
    async def get_token_info(
        self,
        address: str,
        use_cache: bool = True
    ) -> Optional[TokenInfo]:
        """
        Get token information from on-chain data.
        
        Args:
            address: Token mint address
            use_cache: Use cached data if available
            
        Returns:
            TokenInfo or None if not found
        """
        # Check cache
        if use_cache and address in self._cache:
            return self._cache[address]
        
        try:
            async with httpx.AsyncClient() as client:
                # Get token account info via RPC
                response = await client.post(
                    self._rpc_url,
                    json={
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "getAccountInfo",
                        "params": [
                            address,
                            {"encoding": "jsonParsed"}
                        ]
                    }
                )
                
                data = response.json()
                
                if "error" in data or not data.get("result", {}).get("value"):
                    logger.debug(f"Token not found: {address}")
                    return None
                
                account = data["result"]["value"]
                parsed = account.get("data", {}).get("parsed", {})
                info = parsed.get("info", {})
                
                token_info = TokenInfo(
                    address=address,
                    symbol=None,  # Requires metadata lookup
                    name=None,
                    decimals=info.get("decimals", 9),
                    supply=int(info.get("supply", 0)),
                    is_verified=False,
                    metadata=info
                )
                
                # Cache result
                self._add_to_cache(address, token_info)
                
                return token_info
                
        except Exception as e:
            logger.error(f"Failed to get token info for {address}: {e}")
            return None
    
    async def verify_token_exists(self, address: str) -> bool:
        """
        Verify that a token mint exists on-chain.
        
        Args:
            address: Token mint address
            
        Returns:
            True if token exists
        """
        info = await self.get_token_info(address)
        return info is not None and info.is_valid
    
    async def get_multiple_token_info(
        self,
        addresses: List[str]
    ) -> Dict[str, Optional[TokenInfo]]:
        """
        Get token info for multiple addresses.
        
        Args:
            addresses: List of token addresses
            
        Returns:
            Dict mapping address to TokenInfo
        """
        results = {}
        
        for address in addresses:
            results[address] = await self.get_token_info(address)
        
        return results
    
    def _add_to_cache(self, address: str, info: TokenInfo) -> None:
        """Add token info to cache with size limit."""
        if len(self._cache) >= self._cache_size:
            # Remove oldest entry (first key)
            oldest = next(iter(self._cache))
            del self._cache[oldest]
        
        self._cache[address] = info
    
    def clear_cache(self) -> None:
        """Clear the token cache."""
        self._cache.clear()


def extract_token_from_text(text: str) -> List[str]:
    """
    Quick utility to extract token addresses from text.
    
    Args:
        text: Text to search
        
    Returns:
        List of valid Solana addresses
    """
    extractor = TokenExtractor("")  # RPC not needed for extraction
    return extractor.extract_addresses(text)
