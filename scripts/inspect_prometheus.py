"""Read-only validation of the deployed Prometheus pilot. No credentials."""
import hashlib
import json
from urllib.request import Request, urlopen

BASE = "https://heroic-nourishment-production-4815.up.railway.app"
RUN = "/api/lab/runs/pilot-hhs-2024-2025-v1"

def get(path):
    with urlopen(Request(BASE + path, headers={
        "User-Agent": "Prometheus-public-evidence-check/1.0"}), timeout=30) as resp:
        assert resp.status == 200
        raw = resp.read(2000000 + 1)
        assert len(raw) <= 2000000, "Unexpectedly large public report"
        return json.loads(raw)

def canonical(item):
    return json.dumps(item, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

metadata = get("/api/lab/runs")
assert metadata["inference_enabled"] is False
assert metadata["experiment"]["id"] == "hhs-top-awards-concentration-v1"
data = get(RUN)
assert data["status"] == "complete", data["status"]
report = data["report"]
assert report["review"]["passed"]
assert report["review"]["independent_peer_review"] is False
assert set(report["results"]) == {"2024", "2025"}
print(json.dumps({
    "id": data["id"], "status": data["status"],
    "outcome": report["outcome"], "results": report["results"],
    "internal_checks": report["review"]["checks"],
    "created": report["generated_at"],
}, sort_keys=True))
# Validate artifact hashes against the exact public dataset.
snapshot = get(RUN + "/dataset")
raw_dataset = snapshot["dataset"]
assert set(raw_dataset) == {"2024", "2025"}
artifact = next(x for x in data["artifacts"] if x["kind"] == "dataset")
sha = hashlib.sha256(canonical(raw_dataset).encode()).hexdigest()
assert sha == artifact["sha256"], (sha, artifact["sha256"])
print(json.dumps({"dataset_hash_verified": True,
                  "award_counts": {k: len(v) for k, v in raw_dataset.items()},
                  "hash": sha}, sort_keys=True))


# Report production research-accounting state without collecting or printing
# hidden owner settings, API keys, agent prompts, or researcher answer content.
agents = get("/api/lab/agent-rounds")
budget = agents["budget"]
assert budget["lifetime_cap_microusd"] == 2_000_000
assert 0 <= budget["charged_or_reserved_microusd"] <= 2_000_000
assert budget["charged_or_reserved_microusd"] + budget["remaining_microusd"] == 2_000_000
print("PROMETHEUS_PRODUCTION_LEDGER " + json.dumps(budget, sort_keys=True))
print("PROMETHEUS_PRODUCTION_ROUNDS " + json.dumps([
    {"id": x["id"], "status": x["status"], "error": x["error"]}
    for x in agents["rounds"]
], sort_keys=True))
for rid in ("key-restored-20261120-01", "retry-billing-attested-20261121-01"):
    detail = get("/api/lab/agent-rounds/" + rid)
    print("PROMETHEUS_HISTORICAL_RECONCILIATION " + json.dumps({
        "id": rid, "status": detail["status"],
        "calls": [{
            "role": x["role"],
            "state": x["state"],
            "charged_microusd": x["charged_microusd"],
            "reserved_microusd": x["reserved_microusd"],
            "owner_attestation": bool(x.get("owner_attestation")),
            "billing_evidence_code": x.get("billing_evidence_code"),
        } for x in detail["inference_calls"]],
    }, sort_keys=True))

# The first November 23 two-agent attempt reached the skeptic but failed at
# JSON parsing. Inspect only safe metadata, never raw model responses.
recent_id = "bounded-reconciled-20261123-01"
recent = get("/api/lab/agent-rounds/" + recent_id)
print("PROMETHEUS_LATEST_ATTEMPT " + json.dumps({
    "id": recent["id"], "status": recent["status"],
    "error": recent["error"],
    "calls": [{
        "role": call["role"], "model": call["model"], "state": call["state"],
        "charged_microusd": call["charged_microusd"],
        "finish_reason": call.get("finish_reason"),
        "prompt_tokens": call.get("prompt_tokens"),
        "completion_tokens": call.get("completion_tokens"),
        "reasoning_tokens": call.get("reasoning_tokens"),
        "failure_category": call.get("failure_category"),
        "failure_http_status": call.get("failure_http_status"),
    } for call in recent["inference_calls"]],
}, sort_keys=True))


# Read-only follow-up for the one-shot schema-constrained December 1
# experiment. Publish only the already public research report and metering.
target_id = "schema-skeptic-20261201-01"
new_round = next((r for r in agents["rounds"] if r["id"] == target_id), None)
if new_round:
    detail = get("/api/lab/agent-rounds/" + target_id)
    summary = {
        "id": target_id, "status": detail["status"], "error": detail["error"],
        "calls": [{
            "role": x["role"], "model": x["model"], "state": x["state"],
            "charged_microusd": x["charged_microusd"],
            "finish_reason": x.get("finish_reason"),
            "failure_category": x.get("failure_category"),
            "failure_http_status": x.get("failure_http_status"),
        } for x in detail["inference_calls"]],
    }
    if detail.get("output"):
        summary["proposal"] = detail["output"]["explorer"]["proposal"]
        summary["skeptic"] = detail["output"]["skeptic"]["review"]
        summary["evaluation"] = detail["output"]["statistical_evaluation"]
    print("PROMETHEUS_DECEMBER_ONE_SHOT " + json.dumps(summary, sort_keys=True))
else:
    print("PROMETHEUS_DECEMBER_ONE_SHOT not_started")
