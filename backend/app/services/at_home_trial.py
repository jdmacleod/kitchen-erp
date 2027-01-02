"""The accuracy test of the "probably at home" guess (21, 5A; #680).

A round is two files: a sheet of ingredient names that a person marks against the real
kitchen, and the guesses, kept apart so they can't sway the answers. The names stay in
those files. Scoring returns counts only, which is what may be shared. Reads the
database and never writes to it.
"""

from __future__ import annotations

import json
import random
import uuid
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.at_home import STATES, VALUES, Bought, Guess, State, guess
from app.models import Ingredient, Product, Purchase, PurchaseLine
from app.models.geo import HomeBase, VendorLocation
from app.models.keys import slugify
from app.models.recipes import RecipeIngredient
from app.services.best_by import local_date

# Of about 40. *Probably* gets the most, since passing depends on it alone.
SHARES: dict[State, int] = {"probably": 16, "maybe": 8, "unlikely": 8, "unknown": 8}
# Fewer answers than this can't show 8 in 10.
ENOUGH = 10

HEAD = """\
# Is there any of it in the kitchen now? Put y or n in place of each _ and save.
# Leave _ where you can't tell. Lines starting with # are ignored.
"""


class SheetError(Exception):
    """Something a person can put right, said in words."""


@dataclass(frozen=True)
class Kitchen:
    guesses: dict[str, Guess]
    # What the guess can't see (5A): receipts in review, and stores with no kitchen.
    in_review: int
    no_kitchen: int


@dataclass
class Score:
    right: dict[State, int] = field(default_factory=lambda: dict.fromkeys(STATES, 0))
    answered: dict[State, int] = field(default_factory=lambda: dict.fromkeys(STATES, 0))
    skipped: int = 0
    # Names and reasons, for the person adjusting the values; never to be shared.
    missed: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool | None:
        """Whether 8 in 10 *probably* answers were right; None when too few say."""
        asked = self.answered["probably"]
        return None if asked < ENOUGH else self.right["probably"] * 10 >= asked * 8


async def find_kitchen(db: AsyncSession, name: str | None) -> HomeBase:
    kitchens = list(await db.scalars(select(HomeBase).order_by(HomeBase.name)))
    if name is not None:
        kitchens = [k for k in kitchens if k.name.casefold() == name.casefold()]
    if not kitchens:
        raise SheetError("No such kitchen." if name else "No kitchen is set up yet.")
    if len(kitchens) > 1:
        raise SheetError("There are several kitchens: name one with --kitchen.")
    return kitchens[0]


async def guess_all(db: AsyncSession, kitchen_id: uuid.UUID, today: date) -> Kitchen:
    """A guess for every active ingredient that is in a recipe or was ever bought."""
    await db.execute(text("SET TRANSACTION READ ONLY"))
    bought: dict[uuid.UUID, list[Bought]] = defaultdict(list)
    rows = await db.execute(
        select(
            Product.ingredient_id,
            Purchase.purchased_at,
            PurchaseLine.best_by,
            PurchaseLine.stored_in,
            VendorLocation.home_base_id,
        )
        .join(Purchase, Purchase.id == PurchaseLine.purchase_id)
        .join(Product, Product.id == PurchaseLine.product_id)
        .outerjoin(VendorLocation, VendorLocation.id == Purchase.vendor_location_id)
        .where(
            Purchase.status == "committed",
            PurchaseLine.removed_at.is_(None),
            PurchaseLine.line_kind == "item",
            PurchaseLine.line_total >= 0,  # a return brings nothing home
            or_(PurchaseLine.qty.is_(None), PurchaseLine.qty > 0),
        )
    )
    ever: set[uuid.UUID] = set()
    for ingredient_id, at, best_by, stored_in, home_base_id in rows.tuples():
        ever.add(ingredient_id)
        if home_base_id == kitchen_id:
            bought[ingredient_id].append(Bought(local_date(at), best_by, stored_in == "fridge"))
    used = set(
        await db.scalars(
            select(RecipeIngredient.ingredient_id)
            .where(RecipeIngredient.ingredient_id.is_not(None))
            .distinct()
        )
    )
    names = await db.execute(
        select(Ingredient.id, Ingredient.name).where(
            Ingredient.active, Ingredient.id.in_(ever | used)
        )
    )
    in_review = await db.scalar(
        select(func.count()).where(Purchase.status.in_(("draft", "reviewed")))
    )
    no_kitchen = await db.scalar(
        select(func.count())
        .select_from(Purchase)
        .outerjoin(VendorLocation, VendorLocation.id == Purchase.vendor_location_id)
        .where(Purchase.status == "committed", VendorLocation.home_base_id.is_(None))
    )
    return Kitchen(
        {name: guess(bought[i], today) for i, name in names.tuples()},
        in_review or 0,
        no_kitchen or 0,
    )


def pick(guesses: dict[str, Guess], rng: random.Random) -> list[str]:
    """About 40 names over the four states, in no telling order. A state with too few
    leaves its places to the others, *probably* first."""
    by_state: dict[State, list[str]] = {s: [] for s in STATES}
    for name in sorted(guesses):
        by_state[guesses[name].state].append(name)
    out: list[str] = []
    rest: list[str] = []
    for state in STATES:
        names = by_state[state]
        rng.shuffle(names)
        out += names[: SHARES[state]]
        rest += names[SHARES[state] :]
    out += rest[: sum(SHARES.values()) - len(out)]
    rng.shuffle(out)
    return out


def kitchen_folder(folder: Path, kitchen: HomeBase) -> Path:
    """Each kitchen has its own rounds, and may ask about what another one did. Its id
    keeps apart two whose names read alike, such as "Main" and "Main!", and finds the
    rounds of one that was renamed."""
    key = kitchen.id.hex[-8:]
    started = sorted(folder.glob(f"*-{key}"))
    return started[0] if started else folder / f"{slugify(kitchen.name, 'kitchen')}-{key}"


def _kitchen_of(folder: Path) -> str:
    """The name of the kitchen whose rounds these are, as its last sheet had it."""
    kept = _paths(folder, rounds(folder))[1].read_text(encoding="utf-8")
    return json.loads(kept)["kitchen"]


def only_folder(folder: Path, name: str | None) -> Path:
    """The folder of the kitchen named, or of the only one with a round."""
    started = sorted(p for p in folder.glob("*") if rounds(p)) if folder.is_dir() else []
    if name is not None:
        started = [p for p in started if _kitchen_of(p).casefold() == name.casefold()]
    if not started:
        raise SheetError("There is no such round: start one with kerp at-home sheet.")
    if len(started) > 1:
        raise SheetError("Several kitchens have a sheet: name one with --kitchen.")
    return started[0]


def _paths(folder: Path, number: int) -> tuple[Path, Path]:
    return folder / f"round-{number}-sheet.txt", folder / f"round-{number}-guesses.json"


def rounds(folder: Path) -> int:
    """How many rounds have been started."""
    number = 0
    while _paths(folder, number + 1)[1].exists():
        number += 1
    return number


def _guesses(folder: Path, number: int) -> dict[str, Guess]:
    kept = json.loads(_paths(folder, number)[1].read_text(encoding="utf-8"))
    return {name: Guess(**g) for name, g in kept["guesses"].items()}


def write_round(
    folder: Path, kitchen: str, guesses: dict[str, Guess], today: date, rng: random.Random
) -> tuple[Path, int]:
    """Start the next round with names no earlier round asked about."""
    # One line each: a name may hold a line break.
    guesses = {" ".join(name.split()): g for name, g in guesses.items()}
    done = rounds(folder)
    asked = {name for n in range(1, done + 1) for name in _guesses(folder, n)}
    names = pick({n: g for n, g in guesses.items() if n not in asked}, rng)
    if not names:
        raise SheetError("There is no ingredient left to ask about.")
    sheet, kept = _paths(folder, done + 1)
    folder.mkdir(parents=True, exist_ok=True)
    sheet.write_text(HEAD + "".join(f"_ {name}\n" for name in names), encoding="utf-8")
    record = {
        "kitchen": kitchen,
        "day": today.isoformat(),
        "values": asdict(VALUES),
        "guesses": {name: asdict(guesses[name]) for name in sorted(names)},
    }
    kept.write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
    return sheet, len(names)


def score_round(folder: Path, number: int) -> Score:
    sheet, kept = _paths(folder, number)
    if number < 1 or not kept.exists() or not sheet.exists():
        raise SheetError("There is no such round: start one with kerp at-home sheet.")
    guesses = _guesses(folder, number)
    score = Score()
    seen: set[str] = set()
    for at, line in enumerate(sheet.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip() or line.startswith("#"):
            continue
        mark, _, name = line.strip().partition(" ")
        name = name.strip()
        if name not in guesses or name in seen or mark.lower() not in ("y", "n", "yes", "no", "_"):
            raise SheetError(
                f"Line {at} of the sheet can't be read: y, n or _, then the name as it was."
            )
        seen.add(name)
        if mark == "_":
            score.skipped += 1
            continue
        here = mark.lower().startswith("y")
        found = guesses[name]
        score.answered[found.state] += 1
        # For *unlikely*, right is not having it. The others say how often it was there.
        good = not here if found.state == "unlikely" else here
        score.right[found.state] += good
        if not good and found.state in ("probably", "unlikely"):
            score.missed.append(f"{name}: {found.state}. {found.reason}")
    score.skipped += len(guesses) - len(seen)
    return score
