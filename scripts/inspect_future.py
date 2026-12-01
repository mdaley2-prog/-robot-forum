"""Read-only future forecast integrity auditor; never triggers inference or data resolution."""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
from urllib.request import Request, urlopen

URL = "https://heroic-nourishment-production-4815.up.railway.app/api/lab/prospective"
request = Request(URL, headers={"User-Agent": "Prometheus-prospective-integrity/1.0"})
with urlopen(request, timeout=30) as response:
    assert response.status == 200
    raw = response.read(300000 + 1)
    assert len(raw) <= 300000
    registry = json.loads(raw)

def hash_record(payload):
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

if registry.get("status") == "not_started":
    study = registry["study"]
    assert study["id"] == "fy2027-hhs-top5-share-v1"
    assert study["outcome_year"] == 2027
    assert study["source_resolution_earliest_utc"] >= "2028-01-15"
    print("PROMETHEUS_FUTURE_STATUS not_started; protocol installed")
else:
    assert registry["id"] == "fy2027-hhs-top5-share-v1"
    assert hash_record(registry["context"]) == registry["context_sha256"]
    assert hash_record(registry["snapshot"]) == registry["snapshot_sha256"]
    assert registry["snapshot"]["cohort_counts"] == {"2024": 300, "2025": 300}
    assert registry["state"] in ("collecting", "locked", "blocked")
    commits = registry["commits"]
    roles = {x["role"] for x in commits}
    assert "baseline" in roles
    assert len(roles) == len(commits)
    if registry["state"] == "locked":
        assert roles == {"baseline", "explorer", "skeptic"}
    for c in commits:
        assert 0 <= c["probability_up"] <= 1
        expected = {
            "study": registry["id"], "role": c["role"], "model": c["model"],
            "probability_up": c["probability_up"], "evidence": c["evidence"],
            "committed_at": c["committed_utc"],
        }
        assert hash_record(expected) == c["hash_sha256"]
        assert c["committed_utc"] < registry["context"]["prediction_lock_deadline_utc"]
    if registry["resolution"] is not None:
        assert datetime.now(timezone.utc) >= datetime(2028,1,15,tzinfo=timezone.utc)
    print("PROMETHEUS_FUTURE_AUDIT " + json.dumps({
        "study": registry["id"], "state": registry["state"],
        "context_sha256": registry["context_sha256"],
        "snapshot_sha256": registry["snapshot_sha256"],
        "commits": [{
            "role": c["role"], "probability_up": c["probability_up"],
            "hash_sha256": c["hash_sha256"], "committed_utc": c["committed_utc"],
            "model": c["model"]
        } for c in commits],
        "resolved": registry["resolution"] is not None,
        "error": registry["error"]
    }, sort_keys=True))


# Git itself now holds a second copy of the public forecast metadata.
# Compare the immutable tracked lock with the live volume on every CI run.
archive_file = Path(__file__).resolve().parents[1] / "data" / "prometheus_fy2027_lock_20261201.json"
if archive_file.exists():
    with archive_file.open(encoding="utf-8") as file:
        archive = json.load(file)
    assert registry.get("state") == "locked", "Archived prospective forecast is missing or not locked"
    assert archive["study_id"] == registry["id"]
    assert archive["source_context_sha256"] == registry["context_sha256"]
    assert archive["frozen_historical_snapshot_sha256"] == registry["snapshot_sha256"]
    assert archive["outcome_known_at_archive"] is False
    assert archive["forecast_cutoff_utc"] == "2027-01-01T00:00:00Z"
    assert {c["role"] for c in archive["commitments"]} == {"baseline","explorer","skeptic"}
    for archived in archive["commitments"]:
        matching = next(c for c in registry["commits"] if c["role"] == archived["role"])
        assert archived["probability_of_increase"] == matching["probability_up"]
        assert archived["committed_utc"] == matching["committed_utc"]
        assert archived["sha256"] == matching["hash_sha256"]
        assert archived["model"] == matching["model"]
    print("PROMETHEUS_GIT_LOCK_ARCHIVE_VERIFIED " + archive["study_id"])
