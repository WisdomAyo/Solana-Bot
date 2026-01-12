"""
Solana Trading Bot - Twitter Stream Listener

Twitter API v2 filtered stream for real-time crypto token discovery.
Listens for Solana token mentions and new launch announcements.
"""

import asyncio
import re
from typing import Optional, Callable, List, Set
from dataclasses import dataclass
from datetime import datetime

import tweepy
from tweepy.asynchronous import AsyncStreamingClient

from utils.logger import logger, trade_logger


@dataclass
class TokenMention:
    """Represents a discovered token mention from Twitter."""
    
    tweet_id: str
    author_id: str
    author_username: Optional[str]
    text: str
    token_addresses: List[str]
    created_at: datetime
    event_type: str  # 'launch', 'announcement', 'mention'
    metrics: dict
    url: str
    
    @property
    def primary_token(self) -> Optional[str]:
        """Get the first/primary token address mentioned."""
        return self.token_addresses[0] if self.token_addresses else None


class TokenTwitterStream(AsyncStreamingClient):
    """
    Async Twitter filtered stream for token discovery.
    
    Listens for:
    - New Solana token launches
    - Token contract address mentions
    - Crypto event announcements
    """
    
    # Solana address pattern (base58, 32-44 characters)
    SOLANA_ADDRESS_PATTERN = re.compile(
        r'\b[1-9A-HJ-NP-Za-km-z]{32,44}\b'
    )
    
    # Keywords indicating a token launch
    LAUNCH_KEYWORDS = [
        'launch', 'launching', 'launched', 'just launched',
        'new token', 'stealth launch', 'fair launch',
        'presale', 'airdrop', 'pump', 'moon',
        'ca:', 'contract:', 'mint:', 'token:'
    ]
    
    # Keywords indicating important events
    EVENT_KEYWORDS = [
        'listing', 'partnership', 'announcement',
        'burn', 'buyback', 'upgrade', 'migration'
    ]
    
    def __init__(
        self,
        bearer_token: str,
        callback: Optional[Callable[[TokenMention], None]] = None,
        filter_accounts: Optional[List[str]] = None,
        min_followers: int = 100
    ):
        """
        Initialize Twitter stream.
        
        Args:
            bearer_token: Twitter API v2 Bearer Token
            callback: Async callback function for discovered tokens
            filter_accounts: List of account IDs to specifically follow
            min_followers: Minimum follower count for tweet authors
        """
        super().__init__(bearer_token, wait_on_rate_limit=True)
        
        self._callback = callback
        self._filter_accounts = set(filter_accounts or [])
        self._min_followers = min_followers
        self._seen_addresses: Set[str] = set()
        self._running = False
        
        logger.info("Twitter stream initialized")
    
    async def on_connect(self):
        """Called when stream connects."""
        self._running = True
        logger.info("Twitter stream connected")
    
    async def on_disconnect(self):
        """Called when stream disconnects."""
        self._running = False
        logger.warning("Twitter stream disconnected")
    
    async def on_errors(self, errors):
        """Handle stream errors."""
        logger.error(f"Twitter stream errors: {errors}")
    
    async def on_tweet(self, tweet):
        """
        Process incoming tweet from stream.
        
        Args:
            tweet: Twitter tweet object
        """
        try:
            # Extract text
            text = tweet.text if hasattr(tweet, 'text') else str(tweet)
            
            # Find Solana addresses
            addresses = self._extract_solana_addresses(text)
            
            if not addresses:
                return
            
            # Filter already seen addresses (deduplicate)
            new_addresses = [
                addr for addr in addresses 
                if addr not in self._seen_addresses
            ]
            
            if not new_addresses:
                return
            
            # Add to seen set (keep last 1000)
            for addr in new_addresses:
                self._seen_addresses.add(addr)
            if len(self._seen_addresses) > 1000:
                # Remove oldest entries
                self._seen_addresses = set(list(self._seen_addresses)[-500:])
            
            # Classify event type
            event_type = self._classify_event(text)
            
            # Create token mention
            mention = TokenMention(
                tweet_id=str(tweet.id) if hasattr(tweet, 'id') else "",
                author_id=str(tweet.author_id) if hasattr(tweet, 'author_id') else "",
                author_username=None,  # Requires expansion
                text=text,
                token_addresses=new_addresses,
                created_at=datetime.utcnow(),
                event_type=event_type,
                metrics={},
                url=f"https://twitter.com/i/status/{tweet.id}" if hasattr(tweet, 'id') else ""
            )
            
            # Log discovery
            for addr in new_addresses:
                trade_logger.trade_discovered(
                    token_address=addr,
                    source=f"twitter_{event_type}"
                )
            
            # Call callback if provided
            if self._callback:
                await self._callback(mention)
                
        except Exception as e:
            logger.error(f"Error processing tweet: {e}")
    
    def _extract_solana_addresses(self, text: str) -> List[str]:
        """
        Extract potential Solana token addresses from text.
        
        Args:
            text: Tweet text content
            
        Returns:
            List of valid-looking Solana addresses
        """
        matches = self.SOLANA_ADDRESS_PATTERN.findall(text)
        
        # Filter out common false positives
        valid_addresses = []
        for match in matches:
            # Skip if too short or contains invalid patterns
            if len(match) < 32:
                continue
            # Skip common non-address patterns
            if match.startswith(('http', 'www', 'pic.')):
                continue
            valid_addresses.append(match)
        
        return valid_addresses
    
    def _classify_event(self, text: str) -> str:
        """
        Classify the type of token event from tweet text.
        
        Args:
            text: Tweet text content
            
        Returns:
            Event type: 'launch', 'announcement', or 'mention'
        """
        text_lower = text.lower()
        
        # Check for launch keywords
        for keyword in self.LAUNCH_KEYWORDS:
            if keyword in text_lower:
                return 'launch'
        
        # Check for event keywords
        for keyword in self.EVENT_KEYWORDS:
            if keyword in text_lower:
                return 'announcement'
        
        return 'mention'
    
    async def setup_rules(self, clear_existing: bool = True) -> None:
        """
        Set up stream filtering rules.
        
        Args:
            clear_existing: Whether to clear existing rules first
        """
        # Get existing rules
        existing = await self.get_rules()
        
        if clear_existing and existing.data:
            # Delete existing rules
            rule_ids = [rule.id for rule in existing.data]
            await self.delete_rules(rule_ids)
            logger.info(f"Cleared {len(rule_ids)} existing rules")
        
        # Add new rules for Solana token discovery
        rules = [
            # Solana token launches
            tweepy.StreamRule(
                "(solana OR $SOL) (launch OR launched OR launching) -is:retweet",
                tag="solana_launches"
            ),
            # Contract address mentions
            tweepy.StreamRule(
                "(solana OR $SOL) (CA OR contract OR mint) -is:retweet",
                tag="contract_mentions"
            ),
            # Pump.fun mentions (popular Solana launchpad)
            tweepy.StreamRule(
                "pump.fun -is:retweet",
                tag="pumpfun"
            ),
            # Raydium/Jupiter mentions with new tokens
            tweepy.StreamRule(
                "(raydium OR jupiter) (new OR launch) token -is:retweet",
                tag="dex_launches"
            ),
        ]
        
        await self.add_rules(rules)
        logger.info(f"Added {len(rules)} stream rules")
    
    async def start_stream(
        self,
        threaded: bool = False,
        reconnect_on_network_error: bool = True
    ) -> None:
        """
        Start the filtered stream.
        
        Args:
            threaded: Run in separate thread
            reconnect_on_network_error: Auto-reconnect on network errors
        """
        logger.info("Starting Twitter stream...")
        
        await self.filter(
            tweet_fields=["author_id", "created_at", "public_metrics", "entities"],
            user_fields=["username", "public_metrics"],
            expansions=["author_id"],
            threaded=threaded
        )
    
    def stop_stream(self) -> None:
        """Stop the stream."""
        self._running = False
        self.disconnect()
        logger.info("Twitter stream stopped")
    
    @property
    def is_running(self) -> bool:
        """Check if stream is currently running."""
        return self._running


class TwitterDiscovery:
    """
    High-level Twitter token discovery manager.
    
    Manages the stream lifecycle and token queue.
    """
    
    def __init__(self, bearer_token: str):
        """
        Initialize discovery manager.
        
        Args:
            bearer_token: Twitter API v2 Bearer Token
        """
        self._bearer_token = bearer_token
        self._stream: Optional[TokenTwitterStream] = None
        self._token_queue: asyncio.Queue[TokenMention] = asyncio.Queue()
    
    async def _on_token_discovered(self, mention: TokenMention) -> None:
        """Callback for discovered tokens."""
        await self._token_queue.put(mention)
    
    async def start(self) -> None:
        """Start token discovery."""
        self._stream = TokenTwitterStream(
            bearer_token=self._bearer_token,
            callback=self._on_token_discovered
        )
        
        await self._stream.setup_rules()
        
        # Start stream in background task
        asyncio.create_task(self._stream.start_stream())
    
    async def stop(self) -> None:
        """Stop token discovery."""
        if self._stream:
            self._stream.stop_stream()
            self._stream = None
    
    async def get_next_token(self, timeout: float = None) -> Optional[TokenMention]:
        """
        Get next discovered token from queue.
        
        Args:
            timeout: Maximum wait time in seconds
            
        Returns:
            TokenMention or None if timeout
        """
        try:
            return await asyncio.wait_for(
                self._token_queue.get(),
                timeout=timeout
            )
        except asyncio.TimeoutError:
            return None
    
    @property
    def queue_size(self) -> int:
        """Get number of tokens in queue."""
        return self._token_queue.qsize()
