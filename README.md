# RCAE — Reservation Conflict Anticipation Engine

An original algorithm for forward operational stress scoring
in restaurant reservation systems.

## The Problem

Every existing reservation platform — OpenTable, Resy, SevenRooms
— answers one question:

> "Is there capacity right now?"

None of them ask:

> "What operational problems will this booking create
>  in the next two hours?"

## What RCAE Does

RCAE evaluates a proposed reservation against four forward-looking
operational stress factors and returns a composite score from 0.0
(high stress) to 1.0 (ideal slot).

## Scoring Formula

RCAE Score = (0.30 × Turnover Clustering Score)
+ (0.25 × Cascade Risk Score)
+ (0.25 × Kitchen Load Score)
+ (0.20 × Dead Time Score)

## The Four Factors

| Factor | Weight | What it detects |
|--------|--------|-----------------|
| Turnover Clustering | 30% | Multiple tables finishing in the same 15-min window — floor staff overwhelmed |
| Cascade Risk | 25% | Large party lateness pushing into the next booking on the same table |
| Kitchen Load | 25% | Too many orders starting in a 20-min window — kitchen overload |
| Dead Time Detection | 20% | Gaps between bookings too short to clean, too long to fill |

## Score Interpretation

| Score | Confidence | Label |
|-------|------------|-------|
| 0.70 – 1.00 | HIGH | Optimal |
| 0.50 – 0.69 | MEDIUM | Acceptable |
| 0.30 – 0.49 | LOW | Caution |
| 0.00 – 0.29 | LOW | High Risk |

## Usage

```python
from rcae_service import RCAEService
from datetime import date, time

result = RCAEService.evaluate(
    db,
    proposed_date=date(2026, 7, 10),
    proposed_time=time(19, 0),
    guests=6,
    table_id=3,
)

print(result)
# {
#   "score": 0.8125,
#   "confidence": "HIGH",
#   "recommend": True,
#   "warnings": [],
#   "breakdown": {
#     "turnover_clustering": 1.0,
#     "cascade_risk": 1.0,
#     "kitchen_load": 0.75,
#     "dead_time": 0.7
#   }
# }
```

## Run the Demo

```bash
pip install sqlalchemy
python example.py
```

## Design Decisions

**No training data required** — RCAE uses deterministic scoring
based on existing bookings. It is operational from day one with
zero historical data.

**Advisory, not blocking** — the score informs the manager
dashboard and recommendation engine. It does not override the
customer's booking choice.

**Configurable weights** — the four weights in `WEIGHTS` can be
tuned by any restaurant operator to match their kitchen capacity
and floor staff model.

## Author

Aditya vijay Kumar — built as part of restaurant
reservation management system (2026).