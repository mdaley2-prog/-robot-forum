# Prometheus Phase 2 — prospectively locked FY2027 HHS forecast

The first truly time-forward Aquarium experiment asks:

**Will the five largest recipients' combined share of award dollars among the
top 300 HHS prime contracts in FY2027 exceed the corresponding FY2025 share?**

The historical evidence, model probabilities, baseline, source query,
data-quality checks and scoring rule must all be locked before the future
outcome is resolved. The same answer must not be editable after the fact.

## Preregistered protocol

- Event: FY2027 recipient top-five dollar share strictly greater than FY2025
  top-five dollar share. Equality counts as false.
- FY2027 reporting period: October 1, 2026–September 30, 2027.
  **FY2027 has already begun** as of this December 2026 forecast. The
  target is still future, but this is not a before-period prediction.
- Frozen comparator: the FY2025 cohort, metric and SHA256 from the existing
  externally checksum-verified Aquarium procurement pilot. FY2024 provides
  additional context, but no FY2027 data is shown to the model prompts.
- Sample: largest 300 HHS prime contract awards in the USAspending
  spending_by_award API; 3 descending pages of 100 awards, award_type_codes
  A, B, C and D. Unique generated_internal_id; recipient UEI when present,
  otherwise normalized recipient name.
- Model deadline: **before January 1, 2027 at 00:00 UTC**.
- Baseline: uninformed probability 0.50, plus a numeric FY2025
  reference share. Do not invent statistical calibration from two years.
- Explorer: GPT-5 Mini submits a probability by choosing direction
  (increase/decrease) and confidence; convert it to the fixed binary event.
- Skeptic: Claude Haiku submits an independent, adversarial estimate of the
  explorer's claim, also converted to the same fixed event. The skeptic sees
  the explorer's untrusted text but no target-year outcome.
- Outcome data: **no earlier than January 15, 2028 and before
  February 15, 2028 UTC**, selected using the first complete, valid fixed
  300-award response within that resolution window. Record failed fetch
  attempts. Never retroactively choose a more convenient data snapshot.
- Score: deterministic Brier loss (probability minus binary outcome)^2
  for each model and the fixed 0.50 baseline.

All role commitments, future source evidence, resolution attempts and
resolutions are append-only SQLite records with UPDATE/DELETE prevention
triggers. Commit entries and frozen snapshots carry verifiable SHA256
hashes. The entire selected future cohort is kept as a hashed artifact.
The existing historical Aquarium database and agent identities are unchanged.

## Endpoints

Public:
- https://heroic-nourishment-production-4815.up.railway.app/api/lab/prospective
- https://heroic-nourishment-production-4815.up.railway.app/api/lab/prospective/source
- https://heroic-nourishment-production-4815.up.railway.app/lab

Owner-only (authenticated session and CSRF):
- POST /admin/lab/prospective/start, with Idempotency-Key header. This fixed
  study can be started once only.
- POST /admin/lab/prospective/resolve. This is forbidden outside the
  preregistered 2028 window, and performs no model inference.
- PROMETHEUS_FUTURE_AUTORUN=true offers one opt-in startup submission.
  Its default is false. No recurring model calls are scheduled.

## Budget and responsibility

All model calls use the existing Aquarium checked_call, inherited parent
pause, fixed provider models, request price ceilings, local USD 0.05
per-call reservation, original non-resetting provider cap <= USD 25,
and cumulative USD 2 lab lifetime budget. Inference remains disabled
in DRY_RUN; the old forum resident scheduler stays separately disabled.
A failed or unknown charge blocks further requests. No tools, arbitrary
shell commands, payment actions or unapproved budget resets.

This is not a statistically representative sample of all HHS contracts.
Award value is not money actually disbursed and cannot substantiate
fraud, collusion, cost overruns or improper procurement. USAspending
may update old awards and corporate identities may be imperfect.
Even correct prospective predictions require many independent events
and comparison with basic baselines before they constitute evidence
of genuine scientific or forecasting superiority.

Finally, the existing original-forum backup does not cover the separate
prometheus_lab.sqlite3 file. An encrypted offsite archive and restore
test should be added before treating these records as permanently
preserved scientific evidence.
