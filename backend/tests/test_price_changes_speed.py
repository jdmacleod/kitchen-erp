"""The price changes page's time budget (20, Y14): 500 ms with 10,000 purchase lines."""

from __future__ import annotations

import statistics
import time

from tests.pricebook_helpers import make_location

# 500 purchases over two years, 20 lines each, of 400 invented products.
_SEED = """
WITH food AS (
    INSERT INTO ingredient (id, name, canonical_unit, slug, category)
    SELECT gen_random_uuid(), 'food ' || n, 'g', 'local.food-' || n, 'pantry'
    FROM generate_series(1, 400) n RETURNING id, name
), item AS (
    INSERT INTO product (id, ingredient_id, name, kind)
    SELECT gen_random_uuid(), id, 'Market ' || name, 'loose' FROM food RETURNING id
), numbered AS (
    SELECT id, row_number() OVER (ORDER BY id) - 1 AS n FROM item
), bought AS (
    INSERT INTO purchase (id, vendor_location_id, purchased_at, total, status, source, entered_by)
    SELECT gen_random_uuid(), $1, now() - make_interval(hours => n * 35), 60, 'committed',
           'manual', $2
    FROM generate_series(1, 500) n RETURNING id, purchased_at
), trip AS (
    SELECT id, purchased_at, row_number() OVER (ORDER BY purchased_at) - 1 AS n FROM bought
), line AS (
    INSERT INTO purchase_line (id, purchase_id, seq, product_id, qty, unit, unit_price,
                               line_total, resolution)
    SELECT gen_random_uuid(), trip.id, s, numbered.id, 1, 'lb', 3 + ((trip.n + s) % 7) * 0.1,
           3 + ((trip.n + s) % 7) * 0.1, 'manual'
    FROM trip CROSS JOIN generate_series(1, 20) s
    JOIN numbered ON numbered.n = (trip.n * 20 + s) % 400
    RETURNING id, purchase_id, product_id, line_total
)
INSERT INTO price_observation (id, product_id, vendor_location_id, observed_at, price, qty, unit,
                               source, entered_by, purchase_line_id)
SELECT gen_random_uuid(), line.product_id, $1, trip.purchased_at, line.line_total, 1, 'lb',
       'manual', $2, line.id
FROM line JOIN trip ON trip.id = line.purchase_id
"""
# A discount attached to every fourth line: matching them up must not cost lines x discounts.
_DISCOUNTS = """
INSERT INTO purchase_line (id, purchase_id, seq, line_kind, line_total, parent_line_id, resolution)
SELECT gen_random_uuid(), purchase_id, seq + 100, 'discount', 0.1, id, 'unmatched'
FROM purchase_line WHERE seq % 4 = 0
"""


async def test_the_summary_answers_within_500_ms(admin_client, admin, owner_conn):
    loc = await make_location(admin_client, "Lantern Market", "Lantern Market")
    await owner_conn.execute(_SEED, loc["id"], admin.id)
    await owner_conn.execute(_DISCOUNTS)
    await owner_conn.execute(
        "ANALYZE product; ANALYZE purchase; ANALYZE purchase_line; ANALYZE price_observation"
    )

    async def measured_median() -> float:
        timings = []
        for _ in range(5):
            started = time.perf_counter()
            r = await admin_client.get("/api/v1/price-changes")
            timings.append((time.perf_counter() - started) * 1000)
            assert r.status_code == 200, r.text
        assert r.json()["total"] is not None
        return statistics.median(timings)

    rounds = [await measured_median()]
    if rounds[0] >= 500:
        rounds.append(await measured_median())
    assert min(rounds) < 500, f"median over {len(rounds)} round(s): {rounds}"
