"""
RCAE Algorithm — standalone demo
Run: python example.py
"""

from rcae_service import RCAEService
from datetime import date, time


# ── Mock database ─────────────────────────────────────────────
# Simulates existing reservations without needing PostgreSQL
class MockReservation:
    def __init__(self, date_, time_, guests, table_id, status="CONFIRMED"):
        self.reservation_date = date_
        self.reservation_time = time_
        self.guests    = guests
        self.table_id  = table_id
        self.status    = status


class MockDB:
    def __init__(self, reservations):
        self._data = reservations

    def query(self, model):
        return self

    def filter(self, *args):
        return self

    def order_by(self, *args):
        return self

    def first(self):
        return None

    def all(self):
        return self._data


# ── Test scenarios ────────────────────────────────────────────

def run():
    today = date.today()

    # Scenario 1: Empty restaurant — any slot should score high
    print("=" * 55)
    print("Scenario 1: Empty restaurant")
    print("=" * 55)
    db = MockDB([])
    result = RCAEService.evaluate(
        db,
        proposed_date=today,
        proposed_time=time(19, 0),
        guests=4,
        table_id=1,
    )
    print(f"  Score:      {result['score']}")
    print(f"  Confidence: {result['confidence']}")
    print(f"  Recommend:  {result['recommend']}")
    print(f"  Warnings:   {result['warnings'] or 'None'}")
    print(f"  Breakdown:  {result['breakdown']}")
    print()

    # Scenario 2: Kitchen overload — 4 tables already starting at 7 PM
    print("=" * 55)
    print("Scenario 2: Kitchen overload at 7 PM")
    print("=" * 55)
    existing = [
        MockReservation(today, time(19, 0),  4, table_id=2),
        MockReservation(today, time(19, 5),  6, table_id=3),
        MockReservation(today, time(19, 10), 3, table_id=4),
        MockReservation(today, time(19, 15), 5, table_id=5),
    ]
    db = MockDB(existing)
    result = RCAEService.evaluate(
        db,
        proposed_date=today,
        proposed_time=time(19, 0),
        guests=4,
        table_id=1,
    )
    print(f"  Score:      {result['score']}")
    print(f"  Confidence: {result['confidence']}")
    print(f"  Recommend:  {result['recommend']}")
    print(f"  Warnings:   {result['warnings']}")
    print()

    # Scenario 3: Large party cascade risk
    print("=" * 55)
    print("Scenario 3: Large party (8 guests) cascade risk")
    print("=" * 55)
    existing = [
        MockReservation(today, time(21, 0), 4, table_id=1),  # next booking on same table
    ]
    db = MockDB(existing)
    result = RCAEService.evaluate(
        db,
        proposed_date=today,
        proposed_time=time(19, 0),
        guests=8,
        table_id=1,
    )
    print(f"  Score:      {result['score']}")
    print(f"  Confidence: {result['confidence']}")
    print(f"  Recommend:  {result['recommend']}")
    print(f"  Warnings:   {result['warnings']}")
    print()

    # Scenario 4: Turnover cluster — 3 tables finishing simultaneously
    print("=" * 55)
    print("Scenario 4: Turnover cluster at 9 PM")
    print("=" * 55)
    existing = [
        MockReservation(today, time(19, 0), 4, table_id=2),
        MockReservation(today, time(19, 0), 6, table_id=3),
        MockReservation(today, time(19, 0), 3, table_id=4),
    ]
    db = MockDB(existing)
    result = RCAEService.evaluate(
        db,
        proposed_date=today,
        proposed_time=time(19, 0),
        guests=4,
        table_id=1,
    )
    print(f"  Score:      {result['score']}")
    print(f"  Confidence: {result['confidence']}")
    print(f"  Recommend:  {result['recommend']}")
    print(f"  Warnings:   {result['warnings']}")
    print()
    print(f"Label: {RCAEService.score_label(result['score'])}")


if __name__ == "__main__":
    run()