-- What actually filled on Robinhood, typed in by hand (it has no API), 2026-12-02.
-- The other columns stay frozen at the recommendation. NULL = not entered yet;
-- fill_contracts 0 = the order never filled.
ALTER TABLE rh_entries
    ADD COLUMN IF NOT EXISTS fill_contracts int CHECK (fill_contracts >= 0),
    ADD COLUMN IF NOT EXISTS fill_avg_cents double precision
        CHECK (fill_avg_cents > 0 AND fill_avg_cents < 100);
