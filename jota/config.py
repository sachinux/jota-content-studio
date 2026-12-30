"""Paths and constants. No secrets are read or logged here."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("JOTA_DATA_DIR", ROOT / "data"))
EXPORT_DIR = Path(os.environ.get("JOTA_EXPORT_DIR", ROOT / "exports"))
DB_PATH = DATA_DIR / "jota.db"

# Context files shipped into every packet verbatim.
CONTEXT_DIR = Path(os.environ.get("JOTA_CONTEXT_DIR", ROOT / "context"))

# Adaptive discovery (release 1.5). Starting values, in percent. Override with JOTA_DISCOVERY_WEIGHTS="40,30,20,10"
# (emerging, personal, adjacent, unexpected). Anything invalid falls back to the defaults.
DEFAULT_DISCOVERY_WEIGHTS = {"emerging": 40, "personal": 30, "adjacent": 20, "unexpected": 10}
DISCOVERY_WEIGHTS = os.environ.get("JOTA_DISCOVERY_WEIGHTS") or DEFAULT_DISCOVERY_WEIGHTS
AUTO_WORKER = os.environ.get("JOTA_AUTO_WORKER", "1") != "0"  # background analysis thread (tests turn it off)
SEARCHES_PER_CLICK = 3  # each YouTube search costs 100 quota units, so one click is about 300

GOALS = {
    "awareness": "Awareness",
    "attention": "Attention",
    "product_promotion": "Product promotion",
    "emotion": "Emotion",
}
# Labels shown to the user (docs/design/GUIDELINES.md). The stable values above are what is stored and validated.
GOAL_LABEL = {
    "awareness": "Remember JOTA",
    "attention": "Stop the scroll",
    "product_promotion": "Want the product",
    "emotion": "Feel something",
}
GOAL_HELP = {
    "awareness": "People associate a recurring cue with JOTA.",
    "attention": "Someone pauses for the reveal.",
    "product_promotion": "One product becomes desirable for a specific occasion.",
    "emotion": "Someone feels a named emotion.",
}
SUGGESTED_FEELING = {
    "awareness": "Recognition",
    "attention": "Curiosity",
    "product_promotion": "Craving",
    "emotion": "",
}
PRODUCTS = [
    "Badam Ragda",
    "Gud",
    "Biscuits and cookies",
    "Buffalo Ghee",
    "Dry Fruit Kheema",
]
MAX_SOURCES = 10
MAX_TRUTHS = 4
MAX_PRIOR_DECISIONS = 5
MAX_IMPORT_BYTES = 1_000_000
DISPLAY_TZ = "Asia/Kolkata"
