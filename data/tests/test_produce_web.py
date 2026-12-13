import json
import sys
import time
from datetime import datetime, timedelta, timezone

import produce_orders
import produce_web
from events import TOPICS, check_event, make_event
from produce_web import WATERMARK_MINUTES, rate_pct, web_events

NOW = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc)
# L'écart de l'énoncé, écrit ici en dur : une constante du producteur changée ne doit pas passer inaperçue.
GAP = timedelta(minutes=30)


def ts(event):
    return datetime.fromisoformat(event["event_time"].replace("Z", "+00:00"))


def sessionize(events):
    # Référence écrite à part : les événements de panier d'un même session_id, coupés à chaque écart de plus de 30 min.
    carts, seen = {}, set()
    for e in events:
        if e["event_type"] in ("cart_updated", "checkout_started") and e["event_id"] not in seen:
            seen.add(e["event_id"])
            carts.setdefault(e["payload"]["session_id"], []).append(e)
    sessions = []
    for sid, evs in carts.items():
        evs.sort(key=ts)
        current = [evs[0]]
        for e in evs[1:]:
            if ts(e) - ts(current[-1]) > GAP:
                sessions.append(current)
                current = []
            current.append(e)
        sessions.append(current)
    return {(s[0]["payload"]["session_id"], s[0]["event_time"]): s for s in sessions}


def test_every_event_is_valid_and_keyed_by_session():
    events, _, _, _ = web_events(80, rate=2, seed=1, duplicates=0.2, late=5, now=NOW)

    assert all(check_event(e) == [] for e in events)
    assert {TOPICS[e["event_type"]] for e in events} == {"web.events"}
    assert all(e["aggregate_id"] == e["payload"]["session_id"] for e in events)


def test_sessions_follow_the_30_minute_gap():
    events, _, closed, stats = web_events(200, rate=2, seed=2, late=0, now=NOW)

    found = sessionize(events)
    closing = next(e for e in events if e["event_id"] == stats["closing_event"])
    found.pop((closing["payload"]["session_id"], closing["event_time"]))
    expected = {(s["session_id"], s["start"]): s for s in closed}
    assert sorted(found) == sorted(expected)
    for key, evs in found.items():
        s = expected[key]
        checkout = [e for e in evs if e["event_type"] == "checkout_started"]
        assert s["updates"] == sum(e["event_type"] == "cart_updated" for e in evs)
        assert s["checked_out"] == bool(checkout) and s["abandoned"] == (not checkout)
        assert (s["items_count"], s["cart_total_cents"]) == (evs[-1]["payload"]["items_count"],
                                                             evs[-1]["payload"]["cart_total_cents"])
        assert s["end"] == (ts(evs[-1]) + GAP).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    # Des sessions reprises après une pause donnent deux sessions pour un même session_id.
    assert stats["resumed"] > 0
    assert len({s["session_id"] for s in closed}) < len(closed)


def test_abandoned_sessions_are_the_alerts():
    _, _, closed, stats = web_events(300, rate=2, seed=3, abandon=0.3, now=NOW)

    abandoned = [s for s in closed if s["abandoned"]]
    assert stats["alerts"] == {s["alert_id"]: s["cart_total_cents"] for s in abandoned}
    assert 0.2 < len(abandoned) / len(closed) < 0.4
    assert all(s["alert_id"].startswith(f"panier_abandonne:{s['session_id']}:") for s in closed)
    assert len(stats["alerts"]) == stats["abandoned"]


def test_each_session_closes_with_the_first_event_past_its_end():
    events, _, closed, _ = web_events(150, rate=2, seed=4, now=NOW)

    carts = [e for e in events if e["event_type"] in ("cart_updated", "checkout_started")]
    order = {e["event_id"]: n for n, e in enumerate(carts)}
    wm = timedelta(minutes=WATERMARK_MINUTES)
    for s in closed:
        end = datetime.fromisoformat(s["end"].replace("Z", "+00:00"))
        n = order[s["closed_by"]]
        assert ts(carts[n]) - wm > end
        assert all(ts(e) - wm <= end for e in carts[:n])


def test_late_updates_are_sent_last_and_before_the_final_watermark():
    events, at, closed, stats = web_events(150, rate=2, seed=5, late=6, now=NOW)

    late = events[-6:]
    assert [e["event_id"] for e in late] == stats["late"]
    regular = [e for e in events[:-6] if e["event_type"] in ("cart_updated", "checkout_started")]
    final_watermark = max(ts(e) for e in regular) - timedelta(minutes=WATERMARK_MINUTES)
    ended = {s["session_id"]: datetime.fromisoformat(s["end"].replace("Z", "+00:00")) for s in closed}
    for e in late:
        assert ts(e) < final_watermark - timedelta(minutes=WATERMARK_MINUTES)
        assert ts(e) < ended[e["payload"]["session_id"]]
    # Envoyés juste après l'événement de clôture, pas à leur heure simulée.
    assert at[-6:] == [at[-7]] * 6


def test_accelerated_time_paces_the_sends():
    events, at, _, _ = web_events(40, rate=2, seed=6, speed=60, now=NOW)

    assert at == sorted(at)
    assert all(abs(a - (ts(e) - NOW).total_seconds() / 60) < 1e-6 for e, a in zip(events, at))
    assert web_events(40, rate=0, seed=6, now=NOW)[1] is None


def test_real_time_by_default():
    # Le job réel garde un seul watermark : un temps accéléré le pousserait dans le futur.
    events, at, _, _ = web_events(20, rate=2, seed=6, now=NOW)

    assert all(abs(a - (ts(e) - NOW).total_seconds()) < 1e-6 for e, a in zip(events, at))


def test_duplicates_follow_their_original():
    events, _, _, stats = web_events(60, rate=2, seed=7, duplicates=0.3, now=NOW)

    pairs = sum(a["event_id"] == b["event_id"] for a, b in zip(events, events[1:]))
    assert pairs == stats["duplicates"] > 0


def test_rate_per_day_rounds_half_up():
    assert rate_pct(1, 8) == 12.5
    assert rate_pct(1, 16) == 6.3
    assert rate_pct(2, 3) == 66.7
    assert rate_pct(0, 0) is None

    _, _, closed, stats = web_events(120, rate=2, seed=8, now=NOW)
    total = sum(d["sessions"] for d in stats["by_day"].values())
    assert total == len(closed) == stats["sessions"]


def test_sessions_count_on_the_day_they_close():
    # Des sessions commencent avant minuit et se closent après : elles comptent pour le lendemain, comme dans l'API.
    _, _, closed, stats = web_events(80, rate=2, seed=10, now=datetime(2026, 11, 30, 23, 20, tzinfo=timezone.utc))

    by_day = {}
    for s in closed:
        day = by_day.setdefault(s["end"][:10], {"sessions": 0, "abandoned": 0})
        day["sessions"] += 1
        day["abandoned"] += s["abandoned"]
    assert stats["by_day"] == {d: {**v, "rate_pct": rate_pct(v["abandoned"], v["sessions"])} for d, v in by_day.items()}
    assert any(s["start"][:10] != s["end"][:10] for s in closed)
    assert sorted(stats["by_day"]) == ["2026-11-30", "2026-12-01"]


def test_send_follows_the_given_send_times(monkeypatch):
    sent = []

    class FakeProducer:
        def __init__(self, config):
            pass

        def produce(self, topic, key, value, on_delivery):
            sent.append((time.monotonic(), topic))

        def poll(self, timeout):
            return 0

        def flush(self, timeout):
            return 0

    monkeypatch.setattr(produce_orders, "Producer", FakeProducer)
    events = [make_event("product_clicked", "s", {"session_id": "s", "product_id": 1001}) for _ in range(3)]

    start = time.monotonic()
    errors, _ = produce_orders.send(events, "kafka:9092", rate=1000, paced=(), at=[0, 0.3, 0.6])

    assert errors == 0
    assert [topic for _, topic in sent] == ["web.events"] * 3
    assert [round(t - start, 1) for t, _ in sent] == [0.0, 0.3, 0.6]


def test_same_seed_gives_same_sessions():
    first = web_events(30, rate=2, seed=9, duplicates=0.2, late=3, now=NOW)
    second = web_events(30, rate=2, seed=9, duplicates=0.2, late=3, now=NOW)

    strip = lambda events: [(e["event_type"], e["event_time"], e["payload"]) for e in events]
    assert strip(first[0]) == strip(second[0])
    assert [{k: v for k, v in s.items() if k != "closed_by"} for s in first[2]] == \
           [{k: v for k, v in s.items() if k != "closed_by"} for s in second[2]]


def test_oracle_file_keeps_the_closed_sessions(monkeypatch, tmp_path):
    oracle = tmp_path / "oracle.json"
    monkeypatch.setattr(produce_web, "send", lambda events, bootstrap, rate, topic, paced, at: (0, 1.0))
    monkeypatch.setattr(sys, "argv", ["produce_web.py", "--count", "20", "--seed", "3", "--oracle", str(oracle)])

    assert produce_web.main() == 0

    written = json.loads(oracle.read_text(encoding="utf-8"))
    assert len(written["closed"]) == written["sessions"] > 0
    assert len(written["alerts"]) == written["abandoned"]
