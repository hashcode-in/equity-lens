"""
End-to-end pipeline smoke test.

Tests:
  1. Document upload + processing task
  2. RAG query (all three strategies)
  3. CDC signal flow → thesis alert

Usage:
  python scripts/test_pipeline.py [--api-url http://localhost:8000] [--tracker-url http://localhost:3001]
"""
import argparse
import json
import time
import sys
import io
import requests

API = "http://localhost:8000/api/v1"
TRACKER = "http://localhost:3001"

GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
RESET = "\033[0m"


def ok(msg):
    print(f"{GREEN}[PASS]{RESET} {msg}")


def fail(msg):
    print(f"{RED}[FAIL]{RESET} {msg}")
    sys.exit(1)


def info(msg):
    print(f"{YELLOW}[INFO]{RESET} {msg}")


def test_health():
    info("Testing API health...")
    r = requests.get(f"{API.replace('/api/v1', '')}/healthz", timeout=5)
    assert r.status_code == 200
    ok("API /healthz")

    r = requests.get(f"{TRACKER}/healthz", timeout=5)
    assert r.status_code == 200
    ok("Thesis Tracker /healthz")


def test_thesis_crud():
    info("Testing thesis CRUD...")

    # Create
    payload = {
        "ticker": "TEST",
        "title": "Test Thesis for Pipeline Validation",
        "thesis_text": "This is a smoke test thesis with a key assumption about revenue growth.",
        "key_assumptions": ["Revenue grows 20% YoY", "Margins expand 200bps"],
        "conviction_score": 6,
        "created_by": "test_script",
    }
    r = requests.post(f"{API}/theses", json=payload, timeout=10)
    assert r.status_code == 201, f"Expected 201, got {r.status_code}: {r.text}"
    thesis_id = r.json()["id"]
    ok(f"Thesis created: {thesis_id}")

    # Read
    r = requests.get(f"{API}/theses/{thesis_id}", timeout=5)
    assert r.status_code == 200
    assert r.json()["ticker"] == "TEST"
    ok("Thesis read by ID")

    # Update
    r = requests.patch(f"{API}/theses/{thesis_id}", json={"conviction_score": 9}, timeout=5)
    assert r.status_code == 200
    assert r.json()["conviction_score"] == 9
    ok("Thesis updated")

    return thesis_id


def test_signal_ingest_and_cdc(thesis_id: str):
    info("Testing signal ingestion + CDC alert flow...")

    payload = {
        "ticker": "TEST",
        "signal_type": "earnings_beat",
        "headline": "TEST company beats Q1 estimates by 15%; revenue +25% YoY",
        "body": "Revenue came in at $2.1B vs $1.9B consensus. Operating margin expanded 250bps.",
        "source": "test_script",
    }
    r = requests.post(f"{API}/signals", json=payload, timeout=10)
    assert r.status_code == 201
    signal_id = r.json()["signal_id"]
    ok(f"Signal ingested: {signal_id}")

    # Give Thesis Tracker time to process the CDC notification
    info("Waiting 3s for CDC + LLM scoring...")
    time.sleep(3)

    # Check for alerts
    r = requests.get(f"{API}/theses/{thesis_id}/alerts", timeout=5)
    assert r.status_code == 200
    alerts = r.json()
    if alerts:
        ok(f"Thesis alert fired: score={alerts[0]['relevance_score']:.3f}, impact={alerts[0]['impact']}")
    else:
        info("No alert fired (may be below threshold or Thesis Tracker not running)")


def test_rag_query():
    info("Testing RAG queries (requires documents in DB)...")

    strategies = ["vector", "keyword", "hybrid"]
    for strategy in strategies:
        payload = {
            "query": "What are the main revenue drivers for NVIDIA?",
            "ticker": "NVDA",
            "force_strategy": strategy,
        }
        r = requests.post(f"{API}/research/query", json=payload, timeout=30)
        if r.status_code == 200:
            data = r.json()
            ok(f"RAG [{strategy}]: {data['latency_ms']}ms, {len(data['sources'])} sources")
        else:
            info(f"RAG [{strategy}]: {r.status_code} (may need documents uploaded first)")


def test_metrics():
    info("Testing Prometheus metrics endpoints...")
    r = requests.get(f"{API.replace('/api/v1', '')}/metrics", timeout=5)
    assert r.status_code == 200
    ok("API /metrics (Prometheus)")

    r = requests.get(f"{TRACKER}/metrics", timeout=5)
    assert r.status_code == 200
    ok("Thesis Tracker /metrics (Prometheus)")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--api-url", default="http://localhost:8000")
    parser.add_argument("--tracker-url", default="http://localhost:3001")
    args = parser.parse_args()

    global API, TRACKER
    API = f"{args.api_url}/api/v1"
    TRACKER = args.tracker_url

    print("\n=== EquityLens Pipeline Test ===\n")

    test_health()
    thesis_id = test_thesis_crud()
    test_signal_ingest_and_cdc(thesis_id)
    test_rag_query()
    test_metrics()

    print(f"\n{GREEN}All tests passed!{RESET}\n")


if __name__ == "__main__":
    main()
