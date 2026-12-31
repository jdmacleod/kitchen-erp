"""``price_current`` as it stood at ``:before``: the prices recorded by then and not yet
voided (04, 2D; #590). Only ``offer_replay`` reads the past; nothing else should."""

PRICES_AT = """(
    SELECT coalesce(op.merged_into, o.product_id) AS product_id, o.observed_at,
           n.norm_unit_price, n.status AS norm_status
    FROM price_observation o
    JOIN product op ON op.id = o.product_id
    LEFT JOIN price_norm n ON n.observation_id = o.id
    WHERE o.source <> 'listing' AND o.created_at < :before AND NOT EXISTS (
        SELECT 1 FROM price_observation_void v
        WHERE v.observation_id = o.id AND v.voided_at < :before)
) AS prices_at"""
