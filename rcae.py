"""
RCAE — Reservation Conflict Anticipation Engine
================================================
Original algorithm designed for The Urban Table (2026).

Unlike standard capacity checks that answer "is there space right now?",
RCAE scores the forward operational stress a booking creates across a
2-hour time window by evaluating four independent factors:

  1. Simultaneous Turnover Clustering  (weight: 0.30)
  2. Cascade Risk from Large Parties   (weight: 0.25)
  3. Kitchen Load Distribution         (weight: 0.25)
  4. Dead Time Gap Detection           (weight: 0.20)

A score above 0.60 is considered operationally safe.
A score below 0.40 triggers a warning to the manager.

Author: Aditya Kumar
"""

from datetime import datetime, timedelta, time
from sqlalchemy.orm import Session
from app.models.reservation import Reservation


# ── Weights ───────────────────────────────────────────────────
WEIGHTS = {
    "turnover_clustering": 0.30,
    "cascade_risk":        0.25,
    "kitchen_load":        0.25,
    "dead_time":           0.20,
}

RESERVATION_DURATION_HOURS = 2
TURNOVER_WINDOW_MINUTES    = 15   # tables finishing within this window = cluster
KITCHEN_WINDOW_MINUTES     = 20   # orders starting within this window  = overload
DEAD_TIME_MIN_MINUTES      = 10   # gaps shorter than this are fine
DEAD_TIME_MAX_MINUTES      = 45   # gaps longer than this waste revenue
LATENESS_BUFFER_PER_GUEST  = 3    # minutes of buffer per guest in party


# ── Internal helpers ──────────────────────────────────────────

def _to_datetime(d, t) -> datetime:
    """Combine a date and time (or string) into a datetime."""
    if isinstance(t, str):
        t = time.fromisoformat(t)
    return datetime.combine(d, t)


def _get_confirmed_reservations(db: Session, target_date) -> list:
    """Fetch all CONFIRMED reservations on the given date."""
    return (
        db.query(Reservation)
        .filter(
            Reservation.reservation_date == target_date,
            Reservation.status == "CONFIRMED",
        )
        .all()
    )


# ── Factor 1: Simultaneous Turnover Clustering ────────────────

def _turnover_clustering_score(
    db: Session,
    proposed_date,
    proposed_time,
) -> float:
    """
    Score based on how many tables will finish within the same
    15-minute window as the proposed reservation's end time.

    High concurrent endings = staff overwhelmed resetting tables.
    """
    proposed_dt  = _to_datetime(proposed_date, proposed_time)
    proposed_end = proposed_dt + timedelta(hours=RESERVATION_DURATION_HOURS)

    window_start = proposed_end - timedelta(minutes=TURNOVER_WINDOW_MINUTES)
    window_end   = proposed_end + timedelta(minutes=TURNOVER_WINDOW_MINUTES)

    reservations = _get_confirmed_reservations(db, proposed_date)

    concurrent_endings = [
        r for r in reservations
        if window_start
           <= _to_datetime(r.reservation_date, r.reservation_time)
              + timedelta(hours=RESERVATION_DURATION_HOURS)
           <= window_end
    ]

    count = len(concurrent_endings)
    if count == 0:
        return 1.0    # clean turnover
    elif count == 1:
        return 0.65   # one other table — manageable
    elif count == 2:
        return 0.35   # two others — stressed
    else:
        return 0.10   # three or more — critical cluster


# ── Factor 2: Cascade Risk from Large Parties ─────────────────

def _cascade_risk_score(
    db: Session,
    proposed_date,
    proposed_time,
    guests: int,
    table_id: int = None,
) -> float:
    """
    Large parties statistically arrive late.
    If a late arrival pushes into the next booking on the same table,
    that next guest waits — cascading dissatisfaction.

    Buffer = guests × 3 minutes of expected lateness.
    """
    if table_id is None:
        return 1.0   # no table assigned yet — skip

    proposed_dt  = _to_datetime(proposed_date, proposed_time)
    lateness     = timedelta(minutes=guests * LATENESS_BUFFER_PER_GUEST)
    projected_end = proposed_dt + timedelta(hours=RESERVATION_DURATION_HOURS) + lateness

    # Find the next booking on the same table
    next_booking = (
        db.query(Reservation)
        .filter(
            Reservation.table_id == table_id,
            Reservation.reservation_date == proposed_date,
            Reservation.reservation_time > proposed_time,
            Reservation.status == "CONFIRMED",
        )
        .order_by(Reservation.reservation_time)
        .first()
    )

    if not next_booking:
        return 1.0   # no next booking — no cascade risk

    next_dt         = _to_datetime(next_booking.reservation_date, next_booking.reservation_time)
    overlap_minutes = (projected_end - next_dt).total_seconds() / 60

    if overlap_minutes <= 0:
        return 1.0         # projected end before next booking — safe
    elif overlap_minutes <= 10:
        return 0.65        # slight risk
    elif overlap_minutes <= 20:
        return 0.35        # moderate cascade
    else:
        return 0.10        # serious cascade — next guest will wait


# ── Factor 3: Kitchen Load Distribution ───────────────────────

def _kitchen_load_score(
    db: Session,
    proposed_date,
    proposed_time,
) -> float:
    """
    If too many reservations start within the same 20-minute window,
    the kitchen receives simultaneous orders and gets overwhelmed.

    This is independent of total capacity — a restaurant can be at
    60% capacity but still overload the kitchen with poor timing.
    """
    proposed_dt  = _to_datetime(proposed_date, proposed_time)
    window_end   = proposed_dt + timedelta(minutes=KITCHEN_WINDOW_MINUTES)

    reservations = _get_confirmed_reservations(db, proposed_date)

    concurrent_starts = [
        r for r in reservations
        if proposed_dt
           <= _to_datetime(r.reservation_date, r.reservation_time)
           <= window_end
    ]

    count = len(concurrent_starts)
    if count <= 1:
        return 1.0    # only this booking in the window
    elif count == 2:
        return 0.75   # two concurrent — kitchen can handle
    elif count == 3:
        return 0.45   # three — approaching limit
    else:
        return 0.10   # four or more — kitchen will be overwhelmed


# ── Factor 4: Dead Time Gap Detection ────────────────────────

def _dead_time_score(
    db: Session,
    proposed_date,
    proposed_time,
    table_id: int = None,
) -> float:
    """
    A gap between bookings on the same table that is:
      - Too short (< 10 min): next guest overlaps with cleaning
      - Too long (10–45 min): table sits empty, revenue lost

    Both are penalised. Ideal gap is either 0 (back-to-back)
    or > 45 minutes (enough time to fill with a new booking).
    """
    if table_id is None:
        return 1.0

    proposed_dt  = _to_datetime(proposed_date, proposed_time)
    proposed_end = proposed_dt + timedelta(hours=RESERVATION_DURATION_HOURS)
    score        = 1.0

    # Gap AFTER this booking before the next one on same table
    next_booking = (
        db.query(Reservation)
        .filter(
            Reservation.table_id == table_id,
            Reservation.reservation_date == proposed_date,
            Reservation.reservation_time > proposed_time,
            Reservation.status == "CONFIRMED",
        )
        .order_by(Reservation.reservation_time)
        .first()
    )
    if next_booking:
        next_dt     = _to_datetime(next_booking.reservation_date, next_booking.reservation_time)
        gap_after   = (next_dt - proposed_end).total_seconds() / 60
        if 0 < gap_after < DEAD_TIME_MIN_MINUTES:
            score -= 0.5   # cleaning overlap — guests will collide
        elif DEAD_TIME_MIN_MINUTES <= gap_after <= DEAD_TIME_MAX_MINUTES:
            score -= 0.3   # dead gap — revenue lost

    # Gap BEFORE this booking after the previous one on same table
    prev_booking = (
        db.query(Reservation)
        .filter(
            Reservation.table_id == table_id,
            Reservation.reservation_date == proposed_date,
            Reservation.reservation_time < proposed_time,
            Reservation.status == "CONFIRMED",
        )
        .order_by(Reservation.reservation_time.desc())
        .first()
    )
    if prev_booking:
        prev_end    = (
            _to_datetime(prev_booking.reservation_date, prev_booking.reservation_time)
            + timedelta(hours=RESERVATION_DURATION_HOURS)
        )
        gap_before  = (proposed_dt - prev_end).total_seconds() / 60
        if 0 < gap_before < DEAD_TIME_MIN_MINUTES:
            score -= 0.5
        elif DEAD_TIME_MIN_MINUTES <= gap_before <= DEAD_TIME_MAX_MINUTES:
            score -= 0.3

    return max(round(score, 4), 0.0)


# ══════════════════════════════════════════════════════════════
# Main RCAE Engine
# ══════════════════════════════════════════════════════════════

class RCAEService:
    """
    Reservation Conflict Anticipation Engine.

    Call evaluate() before confirming any reservation to get a
    forward-looking stress score and human-readable warnings.
    """

    @staticmethod
    def evaluate(
        db: Session,
        proposed_date,
        proposed_time,
        guests: int,
        table_id: int = None,
    ) -> dict:
        """
        Evaluate the operational stress of a proposed reservation.

        Returns:
            {
                "score":      float,   # 0.0 (high stress) to 1.0 (ideal)
                "confidence": str,     # HIGH / MEDIUM / LOW
                "recommend":  bool,
                "warnings":   list,
                "breakdown":  dict,    # individual factor scores
            }
        """
        # ── Score each factor ──────────────────────────────
        f1 = _turnover_clustering_score(db, proposed_date, proposed_time)
        f2 = _cascade_risk_score(db, proposed_date, proposed_time, guests, table_id)
        f3 = _kitchen_load_score(db, proposed_date, proposed_time)
        f4 = _dead_time_score(db, proposed_date, proposed_time, table_id)

        # ── Composite score ────────────────────────────────
        composite = round(
            WEIGHTS["turnover_clustering"] * f1 +
            WEIGHTS["cascade_risk"]        * f2 +
            WEIGHTS["kitchen_load"]        * f3 +
            WEIGHTS["dead_time"]           * f4,
            4,
        )

        # ── Confidence band ────────────────────────────────
        if composite >= 0.70:
            confidence = "HIGH"
        elif composite >= 0.45:
            confidence = "MEDIUM"
        else:
            confidence = "LOW"

        # ── Warnings ──────────────────────────────────────
        warnings = []
        if f1 < 0.40:
            warnings.append("Multiple tables finishing simultaneously — floor staff overload risk")
        if f2 < 0.40:
            warnings.append(f"Large party ({guests} guests) — late arrival may cascade to next booking")
        if f3 < 0.40:
            warnings.append("High concurrent order volume — kitchen overload risk at this time")
        if f4 < 0.50:
            warnings.append("Dead time gap detected on this table — consider an adjacent slot")

        return {
            "score":      composite,
            "confidence": confidence,
            "recommend":  composite >= 0.50,
            "warnings":   warnings,
            "breakdown":  {
                "turnover_clustering": round(f1, 4),
                "cascade_risk":        round(f2, 4),
                "kitchen_load":        round(f3, 4),
                "dead_time":           round(f4, 4),
            },
        }

    @staticmethod
    def score_label(score: float) -> str:
        if score >= 0.70: return "Optimal"
        if score >= 0.50: return "Acceptable"
        if score >= 0.30: return "Caution"
        return "High Risk"