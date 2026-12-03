# Polymarket taker fee: 6c -> 7c x p(1-p) (2026-12-03)

Recent live fills were charged 0.0693-0.0712 x p(1-p) per contract (one 2026-12-02
fill was 11.5%, probably per-fill rounding). The trader assumed 0.06, so its
net-of-fee edge check was up to 0.25c per contract too generous. Operator approved
7.0. It only makes the edge check stricter; threshold, sizing and limits unchanged.
