"""
Solana Trading Bot - Main Entry Point

Usage:
    python main.py                    # Run in default paper mode
    python main.py --mode live        # Run in live trading mode
    python main.py --mode paper       # Run in paper trading mode
"""

import asyncio
import argparse
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from dotenv import load_dotenv

# Load environment variables
load_dotenv()


def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Solana Trading Bot - Automated token trading"
    )
    
    parser.add_argument(
        "--mode",
        type=str,
        choices=["live", "paper"],
        default="paper",
        help="Trading mode: 'live' for real trades, 'paper' for simulation"
    )
    
    parser.add_argument(
        "--capital",
        type=float,
        default=None,
        help="Override initial capital in SOL"
    )
    
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable debug logging"
    )
    
    return parser.parse_args()


async def main():
    """Main entry point."""
    args = parse_args()
    
    # Import after loading env
    from config import settings
    from bot import bot
    from utils.logger import setup_logging, logger
    
    # Override settings from CLI
    if args.mode:
        settings.bot.trading_mode = args.mode
    
    if args.debug:
        settings.bot.log_level = "DEBUG"
    
    # Setup logging
    setup_logging(
        log_level=settings.bot.log_level,
        enable_console=True,
        enable_file=True
    )
    
    # Print banner
    print_banner(args.mode)
    
    # Validate configuration
    if not validate_config(settings):
        logger.error("Configuration validation failed. Check .env file.")
        sys.exit(1)
    
    try:
        # Start the bot
        await bot.start()
    except KeyboardInterrupt:
        logger.info("Received shutdown signal")
    except Exception as e:
        logger.error(f"Bot crashed: {e}")
        raise
    finally:
        await bot.stop()


def print_banner(mode: str):
    """Print startup banner."""
    banner = """
╔══════════════════════════════════════════════════════════════╗
║                                                              ║
║   ███████╗ ██████╗ ██╗      █████╗ ███╗   ██╗ █████╗         ║
║   ██╔════╝██╔═══██╗██║     ██╔══██╗████╗  ██║██╔══██╗        ║
║   ███████╗██║   ██║██║     ███████║██╔██╗ ██║███████║        ║
║   ╚════██║██║   ██║██║     ██╔══██║██║╚██╗██║██╔══██║        ║
║   ███████║╚██████╔╝███████╗██║  ██║██║ ╚████║██║  ██║        ║
║   ╚══════╝ ╚═════╝ ╚══════╝╚═╝  ╚═╝╚═╝  ╚═══╝╚═╝  ╚═╝        ║
║                                                              ║
║              🚀 TRADING BOT - {mode:^6} MODE 🚀                ║
║                                                              ║
╚══════════════════════════════════════════════════════════════╝
    """.format(mode=mode.upper())
    
    print(banner)


def validate_config(settings) -> bool:
    """Validate required configuration."""
    errors = []
    
    # Check Solana config
    if not settings.solana.private_key or settings.solana.private_key == "your_private_key_here":
        errors.append("SOLANA_PRIVATE_KEY not set")
    
    # Check Twitter config
    if not settings.twitter.bearer_token or settings.twitter.bearer_token == "your_twitter_bearer_token":
        errors.append("TWITTER_BEARER_TOKEN not set")
    
    # Check Birdeye config
    if not settings.birdeye.api_key or settings.birdeye.api_key == "your_birdeye_api_key":
        errors.append("BIRDEYE_API_KEY not set")
    
    if errors:
        print("\n⚠️  Configuration Errors:")
        for error in errors:
            print(f"   • {error}")
        print("\n   Please copy .env.example to .env and fill in your credentials.\n")
        return False
    
    return True


if __name__ == "__main__":
    # Run the bot
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nShutdown complete.")
