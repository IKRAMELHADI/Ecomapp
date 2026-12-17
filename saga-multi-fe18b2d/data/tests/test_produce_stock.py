from collections import defaultdict
from datetime import datetime, timedelta, timezone

from events import TOPICS, check_event
from produce_stock import WAREHOUSE_CAPACITIES, fill_pct, iso_minute, stock_events, warehouse_events

NOW = datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc)


def unique(events):
    seen, kept = set(), []
    for e in events:
        if e["event_id"] not in seen:
            seen.add(e["event_id"])
            kept.append(e)
    return kept


def line(e):
    return e["payload"]["product_id"], e["payload"]["warehouse_id"]


def test_every_event_is_valid_and_keyed_by_line():
    events, _ = stock_events(300, rate=5, seed=1, duplicates=0.2, late=0.1, now=NOW)

    assert all(check_event(e) == [] for e in events)
    assert {TOPICS[e["event_type"]] for e in events} == {"inventory.events"}
    assert all(e["aggregate_id"] == "{}-{}".format(*line(e)) for e in events)


def test_availability_follows_each_movement():
    events, _ = stock_events(400, rate=5, seed=2, now=NOW)

    last = {}
    for e in events:
        kind, p = e["event_type"], e["payload"]
        before = last.get(line(e))
        if kind == "stock_reserved" and before is not None:
            assert p["available_quantity"] == before - p["quantity"]
        if kind == "stock_confirmed":
            assert p["available_quantity"] == before
        if kind == "stock_released":
            assert p["available_quantity"] == before + p["quantity"]
        assert p["available_quantity"] >= 0
        last[line(e)] = p["available_quantity"]


def test_sale_outcome_shares_the_correlation_of_its_reservation():
    events, _ = stock_events(100, seed=3, now=NOW)

    reserved = {e["payload"]["reservation_id"]: e for e in events if e["event_type"] == "stock_reserved"}
    outcomes = [e for e in events if e["event_type"] in ("stock_confirmed", "stock_released")]
    assert len(outcomes) == len(reserved)
    assert all(e["correlation_id"] == reserved[e["payload"]["reservation_id"]]["correlation_id"] for e in outcomes)


def test_expected_alerts_are_the_low_minutes_of_each_line():
    events, stats = stock_events(600, rate=5, seed=4, threshold=5, duplicates=0.1, now=NOW)

    lows = defaultdict(lambda: 10**9)
    for e in unique(events):
        key = "{}:{}:{}".format(*line(e), iso_minute(datetime.fromisoformat(e["event_time"])))
        lows[key] = min(lows[key], e["payload"]["available_quantity"])
    assert stats["alerts"] == {k: v for k, v in sorted(lows.items()) if v <= 5}
    assert any(v == 0 for v in stats["alerts"].values()) and any(v > 0 for v in stats["alerts"].values())


def test_each_rupture_knows_since_when_its_line_was_low():
    events, stats = stock_events(2000, rate=5, seed=5, now=NOW)

    by_line = defaultdict(list)
    for e in unique(events):
        by_line[line(e)].append((e["event_time"], e["payload"]["available_quantity"]))
    for r in stats["ruptures"]:
        history = by_line[(r["product_id"], r["warehouse_id"])]
        assert (r["at"], 0) in history
        # Juste avant le passage sous le seuil, la ligne était au-dessus ; ensuite, elle n'y est pas remontée
        # jusqu'à la rupture (une annulation au même instant peut la faire remonter juste après).
        before = [q for t, q in history if t < r["low_since"]]
        assert not before or before[-1] > 5
        assert all(q <= 5 for t, q in history if r["low_since"] <= t < r["at"])
        assert r["lead_seconds"] >= 0
    # Le scénario de la preuve doit montrer les deux cas : une baisse progressive et une ligne vidée d'un coup.
    leads = [r["lead_seconds"] for r in stats["ruptures"]]
    assert min(leads) == 0 and max(leads) >= 10


def test_event_time_follows_rate_per_movement():
    events, stats = stock_events(20, rate=2, seed=6, now=NOW)

    starts = [e for e in events if e["event_type"] in ("stock_reserved", "stock_adjusted")]
    assert len(starts) == stats["operations"] == 20
    assert [e["event_time"] for e in starts][-1] == "2026-12-13T10:00:09.500Z"


def test_late_movements_are_backdated_and_left_out_of_the_oracle():
    events, stats = stock_events(10, rate=0, seed=7, late=1.0, late_minutes=15, now=NOW)

    assert stats["late"] == 10
    assert {e["event_time"] for e in events} == {"2026-12-13T09:45:00.000Z"}
    assert (stats["alerts"], stats["ruptures"]) == ({}, [])


def test_same_seed_gives_same_movements():
    first = stock_events(200, rate=5, seed=8, now=NOW)
    second = stock_events(200, rate=5, seed=8, now=NOW)

    assert first[1] == second[1]
    assert [e["payload"] for e in first[0]] == [e["payload"] for e in second[0]]


def test_duplicates_repeat_the_same_event():
    events, stats = stock_events(30, seed=9, duplicates=1.0, now=NOW)

    assert len(events) == 2 * len(unique(events))
    assert stats["duplicates"] == len(unique(events))
    assert all(events[n] == events[n + 1] for n in range(0, len(events), 2))


def test_order_ids_do_not_repeat_between_runs():
    first, _ = stock_events(10, seed=10, now=NOW)
    later, _ = stock_events(10, seed=10, now=NOW + timedelta(minutes=1))

    ids = lambda events: {e["payload"]["order_id"] for e in events if "order_id" in e["payload"]}
    assert ids(first).isdisjoint(ids(later))


def test_fill_rate_is_rounded_up_so_the_threshold_stays_exact():
    assert (fill_pct(900, 1000), fill_pct(901, 1000), fill_pct(1000, 1000), fill_pct(0, 800)) == (90, 91, 100, 0)


def test_every_warehouse_event_is_valid_and_keyed_by_warehouse():
    events, _ = warehouse_events(300, rate=5, seed=1, duplicates=0.2, late=0.1, now=NOW)

    assert all(check_event(e) == [] for e in events)
    assert {TOPICS[e["event_type"]] for e in events} == {"logistics.events"}
    assert all(e["aggregate_id"] == str(e["payload"]["warehouse_id"]) for e in events)
    assert {e["payload"]["warehouse_id"] for e in events} == set(WAREHOUSE_CAPACITIES)


def test_stock_stays_within_capacity():
    events, _ = warehouse_events(2000, rate=5, seed=2, now=NOW)

    assert all(0 <= e["payload"]["stock_quantity"] <= e["payload"]["capacity_units"] for e in events)
    assert all(e["payload"]["capacity_units"] == WAREHOUSE_CAPACITIES[e["payload"]["warehouse_id"]] for e in events)


def test_expected_alerts_are_the_minutes_above_the_threshold():
    events, stats = warehouse_events(900, rate=3, seed=6, duplicates=0.1, now=NOW)

    peaks, at_limit = {}, set()
    for e in unique(events):
        p = e["payload"]
        key = "{}:{}".format(p["warehouse_id"], iso_minute(datetime.fromisoformat(e["event_time"])))
        # Recalcul en fractions exactes plutôt qu'avec fill_pct.
        if p["stock_quantity"] * 100 > 90 * p["capacity_units"]:
            pct = -(-p["stock_quantity"] * 100 // p["capacity_units"])
            peaks[key] = max(peaks.get(key, 0), pct)
        elif p["stock_quantity"] * 100 > 89 * p["capacity_units"]:
            at_limit.add(key)
    assert stats["alerts"] == dict(sorted(peaks.items()))
    assert any(v == 100 for v in peaks.values()) and any(90 < v < 100 for v in peaks.values())
    # Une minute monte entre 89 et 90 % sans dépasser 90 % : pas d'alerte.
    assert at_limit - set(peaks)


def test_last_state_of_each_warehouse():
    events, stats = warehouse_events(500, rate=5, seed=4, now=NOW)

    last = {}
    for e in events:
        p = e["payload"]
        last[str(p["warehouse_id"])] = {"stock_quantity": p["stock_quantity"], "capacity_units": p["capacity_units"],
                                        "at": e["event_time"]}
    assert stats["fills"] == last


def test_each_saturation_knows_since_when_its_warehouse_was_high():
    events, stats = warehouse_events(900, rate=3, seed=5, now=NOW)

    by_warehouse = defaultdict(list)
    for e in unique(events):
        p = e["payload"]
        by_warehouse[p["warehouse_id"]].append((e["event_time"], p["stock_quantity"] * 100 / p["capacity_units"]))
    for s in stats["saturations"]:
        history = by_warehouse[s["warehouse_id"]]
        assert (s["at"], 100.0) in history
        before = [f for t, f in history if t < s["high_since"]]
        assert not before or before[-1] <= 90
        assert all(f > 90 for t, f in history if s["high_since"] <= t <= s["at"])
        assert s["lead_seconds"] >= 0
    # Le scénario de la preuve doit montrer les deux cas : une montée pas à pas et un entrepôt rempli d'un coup.
    leads = [s["lead_seconds"] for s in stats["saturations"]]
    assert min(leads) == 0 and max(leads) >= 10


def test_late_warehouse_events_are_backdated_and_left_out_of_the_oracle():
    events, stats = warehouse_events(10, rate=0, seed=6, late=1.0, late_minutes=15, now=NOW)

    assert stats["late"] == 10
    assert {e["event_time"] for e in events} == {"2026-12-13T09:45:00.000Z"}
    assert (stats["alerts"], stats["fills"], stats["saturations"]) == ({}, {}, [])


def test_same_seed_gives_same_warehouse_events():
    first = warehouse_events(200, rate=5, seed=7, now=NOW)
    second = warehouse_events(200, rate=5, seed=7, now=NOW)

    assert first[1] == second[1]
    assert [(e["event_time"], e["payload"]) for e in first[0]] == [(e["event_time"], e["payload"]) for e in second[0]]
