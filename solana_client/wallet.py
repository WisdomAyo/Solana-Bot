"""
Solana Trading Bot - Wallet Management

Secure wallet management with keypair handling, balance checking,
and transaction signing for Solana blockchain operations.
"""

import base58
from typing import Optional, Tuple
from decimal import Decimal

from solders.keypair import Keypair
from solders.pubkey import Pubkey
from solders.signature import Signature
from solders.transaction import VersionedTransaction
from solana.rpc.async_api import AsyncClient
from solana.rpc.commitment import Confirmed, Finalized
from solana.rpc.types import TxOpts

from utils.logger import logger


# SOL decimals (1 SOL = 10^9 lamports)
LAMPORTS_PER_SOL = 1_000_000_000

# SPL Token decimals vary, common is 6 or 9
DEFAULT_TOKEN_DECIMALS = 6


class WalletManager:
    """
    Manages Solana wallet operations including balance checking,
    transaction signing, and keypair management.
    
    Security Notes:
    - Private keys are stored in memory only during runtime
    - Keys are loaded from environment variables
    - Never log or expose private key data
    """
    
    def __init__(
        self,
        private_key: str,
        rpc_url: str,
        backup_rpc_url: Optional[str] = None
    ):
        """
        Initialize wallet manager.
        
        Args:
            private_key: Base58 encoded private key
            rpc_url: Primary Solana RPC endpoint
            backup_rpc_url: Fallback RPC endpoint
        """
        self._keypair = self._load_keypair(private_key)
        self._rpc_url = rpc_url
        self._backup_rpc_url = backup_rpc_url
        self._client: Optional[AsyncClient] = None
        
        logger.info(f"Wallet initialized: {self.public_key}")
    
    @staticmethod
    def _load_keypair(private_key: str) -> Keypair:
        """
        Load keypair from base58 encoded private key.
        
        Supports both:
        - 64-byte full keypair (includes both private and public key)
        - 32-byte private key only
        """
        try:
            decoded = base58.b58decode(private_key)
            
            if len(decoded) == 64:
                # Full keypair format
                return Keypair.from_bytes(decoded)
            elif len(decoded) == 32:
                # Private key only format
                return Keypair.from_seed(decoded)
            else:
                raise ValueError(
                    f"Invalid private key length: {len(decoded)}. "
                    "Expected 32 or 64 bytes."
                )
        except Exception as e:
            logger.error(f"Failed to load keypair: {e}")
            raise ValueError("Invalid private key format") from e
    
    @property
    def public_key(self) -> Pubkey:
        """Get the wallet's public key."""
        return self._keypair.pubkey()
    
    @property
    def public_key_str(self) -> str:
        """Get the wallet's public key as string."""
        return str(self._keypair.pubkey())
    
    async def get_client(self) -> AsyncClient:
        """Get or create async RPC client with connection pooling."""
        if self._client is None:
            self._client = AsyncClient(self._rpc_url)
        return self._client
    
    async def close(self) -> None:
        """Close the RPC client connection."""
        if self._client:
            await self._client.close()
            self._client = None
    
    async def get_sol_balance(self) -> Decimal:
        """
        Get SOL balance for the wallet.
        
        Returns:
            Balance in SOL (not lamports)
        """
        try:
            client = await self.get_client()
            response = await client.get_balance(
                self.public_key,
                commitment=Confirmed
            )
            
            lamports = response.value
            sol_balance = Decimal(lamports) / Decimal(LAMPORTS_PER_SOL)
            
            logger.debug(f"SOL balance: {sol_balance}")
            return sol_balance
            
        except Exception as e:
            logger.error(f"Failed to get SOL balance: {e}")
            raise
    
    async def get_token_balance(
        self,
        token_mint: str,
        decimals: int = DEFAULT_TOKEN_DECIMALS
    ) -> Tuple[Decimal, int]:
        """
        Get SPL token balance for the wallet.
        
        Args:
            token_mint: Token mint address
            decimals: Token decimals (fetched automatically if possible)
            
        Returns:
            Tuple of (balance, raw_amount)
        """
        try:
            client = await self.get_client()
            mint_pubkey = Pubkey.from_string(token_mint)
            
            # Get associated token account
            response = await client.get_token_accounts_by_owner(
                self.public_key,
                {"mint": mint_pubkey},
                commitment=Confirmed
            )
            
            if not response.value:
                return Decimal(0), 0
            
            # Get token account info
            token_account = response.value[0]
            account_info = await client.get_token_account_balance(
                token_account.pubkey,
                commitment=Confirmed
            )
            
            raw_amount = int(account_info.value.amount)
            ui_amount = Decimal(str(account_info.value.ui_amount or 0))
            
            logger.debug(f"Token {token_mint[:8]}... balance: {ui_amount}")
            return ui_amount, raw_amount
            
        except Exception as e:
            logger.error(f"Failed to get token balance for {token_mint}: {e}")
            return Decimal(0), 0
    
    async def sign_transaction(
        self,
        transaction: VersionedTransaction
    ) -> VersionedTransaction:
        """
        Sign a versioned transaction.
        
        Args:
            transaction: Unsigned versioned transaction
            
        Returns:
            Signed transaction
        """
        try:
            # Sign the transaction
            transaction.sign([self._keypair])
            return transaction
        except Exception as e:
            logger.error(f"Failed to sign transaction: {e}")
            raise
    
    async def send_transaction(
        self,
        transaction: VersionedTransaction,
        skip_preflight: bool = False,
        max_retries: int = 3
    ) -> Signature:
        """
        Send a signed transaction to the network.
        
        Args:
            transaction: Signed versioned transaction
            skip_preflight: Skip preflight simulation
            max_retries: Maximum retry attempts
            
        Returns:
            Transaction signature
        """
        client = await self.get_client()
        
        opts = TxOpts(
            skip_preflight=skip_preflight,
            preflight_commitment=Confirmed,
            max_retries=max_retries
        )
        
        try:
            response = await client.send_transaction(
                transaction,
                opts=opts
            )
            
            signature = response.value
            logger.info(f"Transaction sent: {signature}")
            return signature
            
        except Exception as e:
            logger.error(f"Failed to send transaction: {e}")
            raise
    
    async def confirm_transaction(
        self,
        signature: Signature,
        timeout_seconds: int = 30
    ) -> bool:
        """
        Wait for transaction confirmation.
        
        Args:
            signature: Transaction signature to confirm
            timeout_seconds: Maximum wait time
            
        Returns:
            True if confirmed, False if timeout or failed
        """
        client = await self.get_client()
        
        try:
            response = await client.confirm_transaction(
                signature,
                commitment=Finalized,
                sleep_seconds=0.5
            )
            
            if response.value and len(response.value) > 0:
                result = response.value[0]
                if result.err is None:
                    logger.info(f"Transaction confirmed: {signature}")
                    return True
                else:
                    logger.error(f"Transaction failed: {result.err}")
                    return False
            
            return False
            
        except Exception as e:
            logger.error(f"Failed to confirm transaction: {e}")
            return False
    
    async def get_recent_blockhash(self) -> str:
        """Get recent blockhash for transaction creation."""
        client = await self.get_client()
        response = await client.get_latest_blockhash(commitment=Finalized)
        return str(response.value.blockhash)
    
    def __repr__(self) -> str:
        return f"WalletManager(pubkey={self.public_key_str[:8]}...)"
