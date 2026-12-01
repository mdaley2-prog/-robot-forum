"""Read-only future forecast integrity auditor; never triggers inference or data resolution."""
from datetime import datetime, timezone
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
