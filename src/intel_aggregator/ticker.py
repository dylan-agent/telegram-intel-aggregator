"""Ticker extraction from message text."""

from __future__ import annotations

import re

# Matches $TICKER or standalone all-caps 2-5 letter words commonly used as tickers
_CASHTAG_RE = re.compile(r"\$([A-Z]{1,10})\b")
_BARE_TICKER_RE = re.compile(r"\b([A-Z]{2,5})\b")

# Common English words to exclude from bare ticker matching
_STOP_WORDS: set[str] = {
    "THE", "AND", "FOR", "ARE", "BUT", "NOT", "YOU", "ALL",
    "CAN", "HER", "WAS", "ONE", "OUR", "OUT", "HAS", "HIS",
    "HOW", "ITS", "MAY", "NEW", "NOW", "OLD", "SEE", "WAY",
    "WHO", "DID", "GET", "HAS", "HIM", "LET", "SAY", "SHE",
    "TOO", "USE", "WITH", "FROM", "HAVE", "BEEN", "WILL",
    "JUST", "SOME", "THAN", "THEM", "VERY", "WHEN", "WHAT",
    "THIS", "THAT", "ALSO", "INTO", "OVER", "SUCH", "TAKE",
    "ONLY", "COME", "MADE", "FIND", "HERE", "BACK", "MANY",
    "THEN", "LONG", "MUCH", "MORE", "MOST", "MAKE", "LIKE",
    "TIME", "BEEN", "WOULD", "COULD", "OTHER", "AFTER",
    "THEIR", "WHICH", "ABOUT", "THESE", "THOSE", "BEING",
    "STILL", "EVERY", "WHERE", "THERE", "WHILE", "SHOULD",
    "USD", "EUR", "GBP", "JPY", "NFT", "CEO", "CFO", "IPO",
    "API", "URL", "RSS", "ETF", "FAQ", "PSA", "TLDR", "IMO",
    "BREAKING", "UPDATE", "ALERT", "NEWS",
}


def extract_tickers(text: str) -> list[str]:
    """Extract unique tickers from text. Cashtags ($BTC) are always included;
    bare all-caps words are included only if not in the stop list."""
    tickers: dict[str, None] = {}  # ordered set

    for match in _CASHTAG_RE.finditer(text):
        tickers[match.group(1)] = None

    for match in _BARE_TICKER_RE.finditer(text):
        word = match.group(1)
        if word not in _STOP_WORDS and len(word) >= 2:
            tickers[word] = None

    return list(tickers)
