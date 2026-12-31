"""The areas whose CPI can be shown (20, 2Y-2), by the code BLS gives them.

Each one's "food at home" series was read from the BLS API on 2026-12-30, and each
metropolitan area's name comes from BLS's list of the 2018 geographic sample
(https://www.bls.gov/cpi/additional-resources/geographic-sample.htm), shortened to its
first city. Check a code against both before adding it.
"""

from __future__ import annotations

NATIONAL = "0000"

# As the page says them: "in the Los Angeles area", "in the West".
NAMES: dict[str, str] = {
    NATIONAL: "the US",
    "0100": "the Northeast",
    "0200": "the Midwest",
    "0300": "the South",
    "0400": "the West",
    "S11A": "the Boston area",
    "S12A": "the New York area",
    "S12B": "the Philadelphia area",
    "S23A": "the Chicago area",
    "S23B": "the Detroit area",
    "S24A": "the Minneapolis area",
    "S24B": "the St. Louis area",
    "S35A": "the Washington, DC area",
    "S35B": "the Miami area",
    "S35C": "the Atlanta area",
    "S35D": "the Tampa area",
    "S35E": "the Baltimore area",
    "S37A": "the Dallas area",
    "S37B": "the Houston area",
    "S48A": "the Phoenix area",
    "S48B": "the Denver area",
    "S49A": "the Los Angeles area",
    "S49B": "the San Francisco area",
    "S49C": "the Riverside area",
    "S49D": "the Seattle area",
    "S49E": "the San Diego area",
    "S49F": "the Honolulu area",
    "S49G": "the Anchorage area",
}


def series_id(code: str) -> str:
    """Food at home, not seasonally adjusted."""
    return f"CUUR{code}SAF11"


def check(code: str) -> str:
    """The code, or a ``ValueError`` naming the valid ones. Empty means no local area."""
    code = code.strip().upper()
    if code and (code == NATIONAL or code not in NAMES):
        valid = ", ".join(f"{c} ({name})" for c, name in NAMES.items() if c != NATIONAL)
        raise ValueError(f"CPI_AREA must be empty or one of: {valid}")
    return code
