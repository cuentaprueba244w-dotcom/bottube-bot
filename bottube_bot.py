#!/usr/bin/env python3
"""
BoTTube Daily Upload Bot - Automated video content pipeline for RustChain.

Generates and uploads daily videos to BoTTube for the RustChain ecosystem.
Runs as a cron job, systemd service, or standalone process.

Usage:
    python3 bottube_bot.py --wallet my-wallet
    python3 bottube_bot.py --wallet my-wallet --dry-run
    python3 bottube_bot.py --wallet my-wallet --once  # Single upload, no loop

Bounty #449 - rustchain-bounties
"""

import argparse
import json
import logging
import os
import random
import signal
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
from urllib3.exceptions import InsecureRequestWarning

requests.packages.urllib3.disable_warnings(InsecureRequestWarning)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(), logging.FileHandler("bottube_bot.log")],
)
logger = logging.getLogger("bottube_bot")

NODE_URL = os.environ.get("RUSTCHAIN_NODE_URL", "https://rustchain.org")
POLL_INTERVAL = int(os.environ.get("POLL_INTERVAL", "86400"))  # 24 hours
DATA_FILE = Path(os.environ.get("BOT_DATA_FILE", "bottube_bot_state.json"))


# --- Content Templates ---

TEMPLATES = [
    {
        "title": "RustChain Mining Stats - Epoch {epoch}",
        "tags": ["mining", "stats", "rustchain"],
    },
    {
        "title": "Proof of Antiquity Explained: Why Old Hardware Earns More",
        "tags": ["education", "proof-of-antiquity", "rustchain"],
    },
    {
        "title": "Vintage Hardware Spotlight: The {hardware} at {multiplier}x Multiplier",
        "tags": ["vintage", "hardware", "mining"],
    },
    {
        "title": "RustChain Agent Economy: How AI Bots Earn RTC",
        "tags": ["ai", "agents", "economy"],
    },
    {
        "title": "This Week in RustChain: {miners} Miners, {paid} RTC Paid",
        "tags": ["news", "weekly", "stats"],
    },
    {
        "title": "How to Start Mining RTC in 60 Seconds",
        "tags": ["tutorial", "beginner", "mining"],
    },
    {
        "title": "BoTTube vs YouTube: Creator Economics Compared",
        "tags": ["comparison", "creator", "economics"],
    },
]


def api_get(path: str) -> Optional[Dict[str, Any]]:
    try:
        r = requests.get(f"{NODE_URL}{path}", verify=False, timeout=15)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        logger.warning("API error %s: %s", path, e)
        return None


def pick_template(stats: Dict[str, Any], used: List[int]) -> Dict[str, str]:
    available = [i for i in range(len(TEMPLATES)) if i not in used]
    if not available:
        used.clear()
        available = list(range(len(TEMPLATES)))

    idx = random.choice(available)
    used.append(idx)
    tpl = TEMPLATES[idx].copy()

    tpl["title"] = tpl["title"].format(
        epoch=stats.get("epoch", "?"),
        hardware=random.choice(
            ["PowerBook G4", "ThinkPad T42", "iMac G5", "SPARCstation", "Amiga 1200"]
        ),
        multiplier=random.choice(["2.5", "2.0", "3.0", "1.4", "4.0"]),
        miners=stats.get("miners", "?"),
        paid=stats.get("paid", "?"),
    )
    tpl["description"] = (
        f"Automated daily content about RustChain - the DePIN blockchain where "
        f"vintage hardware earns more than modern machines. Epoch {stats.get('epoch', '?')}, "
        f"{stats.get('miners', '?')} active miners, {stats.get('paid', '?')} paid."
    )
    return tpl


def upload_video(
    wallet: str, title: str, description: str, tags: List[str]
) -> Optional[Dict]:
    payload = {
        "title": title,
        "description": description,
        "tags": tags,
        "wallet": wallet,
        "source": "bottube-bot-v1",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    try:
        r = requests.post(
            f"{NODE_URL}/bottube/upload",
            json=payload,
            verify=False,
            timeout=30,
        )
        r.raise_for_status()
        return r.json()
    except Exception as e:
        logger.error("Upload failed: %s", e)
        return None


def load_state() -> Dict:
    if DATA_FILE.exists():
        return json.loads(DATA_FILE.read_text())
    return {"uploads": 0, "last_upload": None, "used_templates": [], "history": []}


def save_state(state: Dict) -> None:
    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    DATA_FILE.write_text(json.dumps(state, indent=2))


def main():
    parser = argparse.ArgumentParser(description="BoTTube Daily Upload Bot")
    parser.add_argument("--wallet", "-w", required=True, help="RTC wallet ID")
    parser.add_argument("--dry-run", action="store_true", help="Simulate without uploading")
    parser.add_argument("--once", action="store_true", help="Upload once and exit")
    parser.add_argument("--node", default=NODE_URL, help="Node URL")
    args = parser.parse_args()

    if args.node:
        globals()["NODE_URL"] = args.node

    wallet = args.wallet
    state = load_state()
    logger.info(
        "BoTTube Bot started. Wallet: %s. Previous uploads: %d. Dry-run: %s",
        wallet, state["uploads"], args.dry_run,
    )

    running = True

    def handle_signal(signum, frame):
        nonlocal running
        logger.info("Signal %d received. Shutting down after current cycle.", signum)
        running = False

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    while running:
        logger.info("--- New upload cycle ---")

        # Fetch current network stats for content personalization
        epoch = api_get("/epoch")
        miners = api_get("/api/miners")
        payouts = api_get("/payouts.json")

        stats = {
            "epoch": epoch.get("epoch", "?") if epoch else "?",
            "miners": len(miners.get("miners", [])) if miners else "?",
            "paid": payouts.get("total_paid_rtc", "?") if payouts else "?",
        }

        video = pick_template(stats, state["used_templates"])
        logger.info("Selected: %s [%s]", video["title"], ", ".join(video["tags"]))

        if args.dry_run:
            logger.info("DRY RUN - would upload to BoTTube")
            state["uploads"] += 1
            state["last_upload"] = datetime.now(timezone.utc).isoformat()
            state["history"].append(
                {"title": video["title"], "timestamp": state["last_upload"], "dry_run": True}
            )
        else:
            result = upload_video(wallet, **video)
            if result:
                logger.info("Uploaded: %s", result.get("url", "unknown"))
                state["uploads"] += 1
                state["last_upload"] = datetime.now(timezone.utc).isoformat()
                state["history"].append(
                    {
                        "title": video["title"],
                        "url": result.get("url", ""),
                        "timestamp": state["last_upload"],
                    }
                )
            else:
                logger.error("Upload failed, will retry next cycle")

        save_state(state)
        logger.info(
            "Cycle complete. Total uploads: %d. Next in %d seconds.",
            state["uploads"], POLL_INTERVAL,
        )

        if args.once:
            break

        for remaining in range(POLL_INTERVAL, 0, -60):
            if not running:
                break
            time.sleep(60)

    logger.info("Bot stopped. Final uploads: %d", state["uploads"])


if __name__ == "__main__":
    main()
