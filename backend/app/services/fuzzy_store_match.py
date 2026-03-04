"""Fuzzy store name matching utility.

Matches user-typed store names against configured store_mappings
using a three-tier strategy: exact → contains → similarity ratio.
"""

from difflib import SequenceMatcher
import logging

logger = logging.getLogger(__name__)

# Minimum similarity ratio for fuzzy match (0.0 - 1.0)
MIN_SIMILARITY = 0.6


def fuzzy_match_store(
    input_name: str,
    store_mappings: dict[str, str],
) -> tuple[str | None, str | None, float]:
    """Match user input against store_mappings keys.

    Args:
        input_name: The store name from user input (e.g. "风华九号饭堂")
        store_mappings: Dict of {alias: customer_id} from GroupBinding

    Returns:
        (customer_id, matched_alias, confidence):
        - customer_id: The resolved GM customer ID, or None if no match
        - matched_alias: The key in store_mappings that matched, or None
        - confidence: 1.0 for exact, 0.9 for contains, 0.0~1.0 for fuzzy
    """
    if not input_name or not store_mappings:
        return None, None, 0.0

    query = input_name.strip().lower()
    if not query:
        return None, None, 0.0

    # Build normalized lookup: {lower_key: (original_key, customer_id)}
    normalized: dict[str, tuple[str, str]] = {}
    for key, cid in store_mappings.items():
        k = str(key).strip().lower()
        v = str(cid).strip()
        if k and v:
            normalized[k] = (key, v)

    # ── Tier 1: Exact match ──────────────────────────────────────────
    if query in normalized:
        orig_key, cid = normalized[query]
        return cid, orig_key, 1.0

    # ── Tier 2: Contains match ───────────────────────────────────────
    # Check if input contains a key (e.g. "风华9号饭堂粉面" contains "风华9号饭堂")
    # or a key contains input (e.g. "风华9号饭堂" contains "风华9号")
    best_contains: tuple[str, str, float] | None = None
    for k, (orig_key, cid) in normalized.items():
        if k in query or query in k:
            # Prefer longer overlap
            overlap = min(len(k), len(query)) / max(len(k), len(query))
            score = 0.85 + 0.1 * overlap  # Range: 0.85 ~ 0.95
            if best_contains is None or score > best_contains[2]:
                best_contains = (cid, orig_key, score)

    if best_contains:
        logger.info(
            "Fuzzy store match (contains): '%s' → '%s' (%.0f%%)",
            input_name, best_contains[1], best_contains[2] * 100,
        )
        return best_contains

    # ── Tier 3: Similarity ratio (SequenceMatcher) ───────────────────
    best_ratio = 0.0
    best_match: tuple[str, str] | None = None

    for k, (orig_key, cid) in normalized.items():
        ratio = SequenceMatcher(None, query, k).ratio()
        if ratio > best_ratio:
            best_ratio = ratio
            best_match = (cid, orig_key)

    if best_match and best_ratio >= MIN_SIMILARITY:
        logger.info(
            "Fuzzy store match (similarity): '%s' → '%s' (%.0f%%)",
            input_name, best_match[1], best_ratio * 100,
        )
        return best_match[0], best_match[1], best_ratio

    logger.debug(
        "No fuzzy match for '%s' (best ratio: %.0f%%)",
        input_name, best_ratio * 100,
    )
    return None, None, best_ratio
