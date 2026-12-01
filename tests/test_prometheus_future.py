"""Prospective forecast: public evidence, immutable commitments, guarded model roles."""
import asyncio
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

import httpx

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"robot_forum"))
from db import Database
import prometheus
import prometheus_agents as agents
import prometheus_future as future


def records(year):
    return [{
        "year":year,"id":f"{year}-award-{i}",
        "award_id":f"AWD-{year}-{i}",
        "vendor":f"UEI-{i%16}",
        "recipient_name":f"Example Vendor {i%16}",
        "recipient_uei":f"UEI-{i%16}",
        "amount":float(2000000-i*1000)
    } for i in range(300)]

def nowdate(y=2026,m=12,d=1):
    return datetime(y,m,d,0,0,0,tzinfo=timezone.utc)

class ProspectiveTests(unittest.TestCase):
    def setUp(self):
        self.tdir=tempfile.TemporaryDirectory()
        self.db=Database(Path(self.tdir.name)/"forum.sqlite3")
        self.db.initialize(allow_empty=True)
        prometheus.initialize(self.db)
        agents.initialize(self.db)
        future.initialize(self.db)
        self.assertTrue(prometheus.start(self.db,future.LAB_PARENT_ID))
        prometheus.artifact(self.db,future.LAB_PARENT_ID,
                            "dataset",{"2024":records(2024),"2025":records(2025)})

    def tearDown(self):
        self.tdir.cleanup()

    def allow_inference(self):
        with self.db.tx() as c:
            c.execute("INSERT OR REPLACE INTO settings VALUES('paused','false')")
            c.execute("INSERT OR REPLACE INTO settings VALUES('inference_enabled','true')")

    def begin(self):
        self.assertTrue(future.begin(self.db,nowdate()))

    def test_spec_has_true_future_resolution_and_fixed_source(self):
        self.assertLess(nowdate(),datetime.fromisoformat(future.LOCK_DEADLINE))
        self.assertLess(datetime.fromisoformat(future.LOCK_DEADLINE),
                        datetime.fromisoformat(future.RESOLVE_AFTER))
        self.assertEqual(future.CONTEXT["outcome_year"],2027)
        q=future.future_payload(1)
        self.assertEqual(q["filters"]["time_period"],
                         [{"start_date":"2026-10-01","end_date":"2027-09-30"}])
        self.assertEqual(q["filters"]["agencies"][0]["name"],
                         "Department of Health and Human Services")
        self.assertEqual(q["limit"],100)
        self.assertEqual(q["sort"],"Award Amount")
        self.assertEqual(q["order"],"desc")

    def test_baseline_snapshot_is_frozen_and_source_checksummed(self):
        self.begin()
        item=future.public(self.db)
        self.assertEqual(item["state"],"collecting")
        self.assertEqual(item["snapshot"]["cohort_counts"],{"2024":300,"2025":300})
        self.assertEqual(item["context"]["id"],future.STUDY_ID)
        self.assertEqual(item["commits"][0]["role"],"baseline")
        self.assertEqual(item["commits"][0]["probability_up"],.5)
        self.assertEqual(item["snapshot"]["year_metrics"]["2025"]["top5_share"],
                         agents.metric_values(records(2025))["top5_share"])
        self.assertFalse(future.begin(self.db,nowdate()))
        self.assertEqual(len(future.public(self.db)["commits"]),1)
        with prometheus.connect(self.db) as c:
            for table in ("future_commits","future_source_artifacts",
                          "future_resolution_attempts","future_resolutions"):
                trigger=c.execute("SELECT 1 FROM sqlite_master WHERE type='trigger' "
                                  "AND name=?", (table+"_update_forbidden",)).fetchone()
                self.assertIsNotNone(trigger)

    def test_commits_are_append_only_and_ordered(self):
        self.begin()
        raw={"metric":"top5_share","direction":"decrease","confidence":.7,
             "rationale":"FY2024 to FY2025 top-five share slightly declined."}
        parsed, event=future.parse_researcher(json.dumps(raw))
        self.assertAlmostEqual(event["probability_up"],.3)
        future.commit_model(self.db,"explorer",agents.EXPLORER_MODEL,event,current=nowdate())
        review, event2=future.parse_adversary(
            '{"confidence":0.2,"critique":"The available history is too short to support an extrapolation."}',parsed)
        self.assertAlmostEqual(event2["probability_up"],.8)
        future.commit_model(self.db,"skeptic",agents.SKEPTIC_MODEL,event2,current=nowdate())
        item=future.public(self.db)
        self.assertEqual(len(item["commits"]),3)
        self.assertEqual({x["role"] for x in item["commits"]},
                         {"baseline","explorer","skeptic"})
        with self.assertRaises(sqlite3.IntegrityError):
            future.commit_model(self.db,"skeptic",agents.SKEPTIC_MODEL,event2,current=nowdate())
        with prometheus.connect(self.db) as c:
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute("UPDATE future_commits SET probability_up=0 WHERE role='explorer'")
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute("DELETE FROM future_commits")

    def test_lock_deadline_prevents_any_late_forecast(self):
        with self.assertRaises(agents.RoundError):
            future.begin(self.db,datetime.fromisoformat(future.LOCK_DEADLINE))
        self.begin()
        with self.assertRaises(agents.RoundError):
            future.commit_model(self.db,"explorer",agents.EXPLORER_MODEL,
                                {"probability_up":.55},current=nowdate(2027,1,2))

    def test_strict_researcher_event_only_top5_share(self):
        good='{"metric":"top5_share","direction":"increase","confidence":0.72,"rationale":"Past incumbent concentration supports a directional conjecture."}'
        _, item=future.parse_researcher(good)
        self.assertAlmostEqual(item["probability_up"],.72)
        with self.assertRaises(agents.RoundError):
            future.parse_researcher(good.replace("top5_share","hhi"))
        with self.assertRaises(agents.RoundError):
            future.parse_researcher(good.replace("0.72","9.7"))

    def test_no_early_or_too_late_resolution_can_fetch(self):
        self.begin()
        for t in (nowdate(2026,12,1),nowdate(2028,2,16)):
            with self.assertRaisesRegex(agents.RoundError,"resolution_not_in_preregistered_window"):
                asyncio.run(future.resolve(self.db,current=t))
        self.assertEqual(future.public(self.db)["resolution_attempts"],[])

    def test_record_source_is_strictly_page_limited(self):
        pages=[]
        def respond(req):
            self.assertEqual(req.method,"POST")
            self.assertEqual(req.url.host,"api.usaspending.gov")
            body=json.loads(req.content)
            pages.append(body["page"])
            self.assertEqual(body["filters"]["time_period"],
                             [{"start_date":"2026-10-01","end_date":"2027-09-30"}])
            i0=(body["page"]-1)*100
            return httpx.Response(200,json={"results":[{
                "generated_internal_id":f"2027-award-{i}",
                "Award ID":f"2027-{i}",
                "Recipient Name":f"Recipient {i%7}",
                "Recipient UEI":f"UEI-{i%7}",
                "Award Amount":float(900000-i*1000),
            } for i in range(i0,i0+100)]})
        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                return await future.fetch_outcome(client)
        cohort=asyncio.run(run())
        self.assertEqual(len(cohort),300)
        self.assertEqual(pages,[1,2,3])
        self.assertTrue(agents.metric_values(cohort)["top5_share"]>0)

    def test_duplicate_or_missing_source_fails_closed(self):
        def respond(req):
            return httpx.Response(200,json={"results":[{
                "generated_internal_id":"same",
                "Award ID":"same",
                "Recipient Name":"One",
                "Recipient UEI":"one",
                "Award Amount":100,
            } for i in range(100)]})
        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                return await future.fetch_outcome(client)
        with self.assertRaises(agents.RoundError):
            asyncio.run(run())

    def test_resolver_is_not_available_without_three_locked_commits(self):
        self.begin()
        with self.assertRaisesRegex(agents.RoundError,"locked_forecasts_missing"):
            asyncio.run(future.resolve(self.db,current=nowdate(2028,1,16)))

    def test_resolve_full_locked_forecast_and_preserve_records(self):
        self.begin()
        proposal={"metric":"top5_share","direction":"increase","confidence":.7,
                  "rationale":"Incumbency could raise top-share in the next fiscal cycle."}
        d, e=future.parse_researcher(json.dumps(proposal))
        future.commit_model(self.db,"explorer",agents.EXPLORER_MODEL,e,current=nowdate())
        _, review=future.parse_adversary(
            '{"confidence":0.3,"critique":"Year-on-year concentration is unstable and selection biased."}',d)
        future.commit_model(self.db,"skeptic",agents.SKEPTIC_MODEL,review,current=nowdate())
        future.complete(self.db,"locked")
        requests=[]
        def respond(req):
            post=json.loads(req.content)
            page=post["page"];requests.append(page)
            i0=(page-1)*100
            return httpx.Response(200,json={"results":[{
                "generated_internal_id":f"future-{i}",
                "Award ID":f"future-{i}",
                "Recipient Name":f"Vendor {i%5}",
                "Recipient UEI":f"UEI-{i%5}",
                "Award Amount":float(1000000-i*1000),
            } for i in range(i0,i0+100)]})
        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                return await future.resolve(self.db,current=nowdate(2028,1,16),client=client)
        out=asyncio.run(run())
        self.assertEqual(requests,[1,2,3])
        self.assertTrue(out["outcome"])
        result=future.public(self.db,include_source=True)
        self.assertEqual(result["resolution"]["event_occurred"],1)
        self.assertEqual(result["resolution"]["scoring"]["baseline"]["brier"],0.25)
        self.assertEqual(len(result["source_dataset"]["rows"]),300)
        self.assertEqual(result["source_dataset"]["year"],2027)
        self.assertEqual(result["resolution_attempts"][0]["status"],"complete")
        with prometheus.connect(self.db) as c:
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute("DELETE FROM future_resolutions")
        with self.assertRaises(agents.RoundError):
            asyncio.run(future.resolve(self.db,current=nowdate(2028,1,17)))

    def test_two_model_forecast_over_mocked_provider_lock(self):
        self.allow_inference()
        self.begin()
        model_queries=[]
        def responder(req):
            if req.method=="GET":
                self.assertTrue(str(req.url).endswith("/key"))
                return httpx.Response(200,json={"data":{
                    "limit":25,"limit_reset":None,"include_byok_in_limit":True,
                    "limit_remaining":20.0,"byok_usage":0}})
            payload=json.loads(req.content)
            model=payload["model"];model_queries.append(model)
            if model==agents.EXPLORER_MODEL:
                answer='{"metric":"top5_share","direction":"increase","confidence":0.75,"rationale":"Larger contracts may consolidate among incumbents."}'
                charge=.0008
            else:
                self.assertEqual(model,agents.SKEPTIC_MODEL)
                self.assertEqual(payload["response_format"]["type"],"json_schema")
                answer='{"confidence":0.30,"critique":"Two observations cannot establish concentration momentum."}'
                charge=.0012
            return httpx.Response(200,json={
                "model":model,"choices":[{"message":{"content":answer},"finish_reason":"stop"}],
                "usage":{"cost":charge}})
        original=httpx.AsyncClient
        def client_factory(**kw):
            return original(transport=httpx.MockTransport(responder))
        async def run():
            with patch.object(future.httpx,"AsyncClient",side_effect=client_factory):
                await future.execute(self.db,"fake-key",False)
        asyncio.run(run())
        self.assertEqual(model_queries,[agents.EXPLORER_MODEL,agents.SKEPTIC_MODEL])
        detail=future.public(self.db)
        self.assertEqual(detail["state"],"locked")
        self.assertEqual(len(detail["commits"]),3)
        self.assertEqual(detail["commits"][1]["role"],"explorer")
        self.assertEqual(detail["commits"][2]["role"],"skeptic")
        self.assertAlmostEqual(detail["commits"][1]["probability_up"],.75)
        self.assertAlmostEqual(detail["commits"][2]["probability_up"],.30)
        self.assertEqual(agents.public_round(self.db,future.STUDY_ID)["status"],"complete")
        self.assertEqual(agents.budget_summary(self.db)["charged_or_reserved_microusd"],2000)

    def test_parent_pause_remains_authoritative(self):
        self.begin()
        asyncio.run(future.execute(self.db,"fake-key",False))
        self.assertEqual(future.public(self.db)["state"],"blocked")
        self.assertEqual(future.public(self.db)["error"],"aquarium_inference_paused")
        self.assertEqual(len(future.public(self.db)["commits"]),1)

if __name__=="__main__":
    unittest.main()
