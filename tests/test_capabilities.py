"""Offline acceptance tests with synthetic observations and disposable storage."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "capabilities.py"
LIST = {"capability": "advertiser_list"}
READ = {"provider": "TikTok for Business", "access_type": "connector",
        "tool": "example.授权广告账户", "outcome": "success"}
FULL = dict(LIST, **READ, skill_status="loaded", skill_version="0.1.2", complete=True, account_count=3)
CAMPAIGN = dict(READ, capability="campaign_query", tool="example.campaigns",
                scope={"advertiser_id": "100", "shop_id": "200", "variant": "PRODUCT"})


class CapabilitiesTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "私有记录"
        self.state = self.root / "connections" / "desktop" / "account-a"
        self.file = self.state / "initialization.json"

    def invoke(self, action, data, *, state=None, code=0):
        cmd = [sys.executable, "-B", str(SCRIPT), action]
        if action != "evaluate":
            cmd.extend(["--state", str(state or self.state)])
        result = subprocess.run(cmd, input=json.dumps(data, ensure_ascii=False).encode(),
                                cwd=self.root.parent, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, code, (result.stdout, result.stderr))
        return json.loads(result.stdout)

    def lookup(self, data, **options):
        target = {k: data[k] for k in ("capability", "scope") if k in data}
        return self.invoke("lookup", target, **options)["status"]

    def test_doubao_and_minimax_feedback(self):
        deployed = dict(LIST, skill_status="deployed", skill_version="0.1.0")
        for sample in (dict(deployed, provider=READ["provider"], access_type="connector",
                            outcome="authorized_not_loaded"),
                       dict(deployed, outcome="not_found_in_session")):
            result = self.invoke("evaluate", sample)
            self.assertEqual(result["initialization_status"], "partial")
            self.assertEqual(result["mcp_status"], "not_executed")
            self.assertIsNone(result["account_count"])
        self.assertFalse(self.root.exists())

    def event(self, outcome, *, mode="connect", attempted=(), **fields):
        data = dict(LIST, provider=READ["provider"], access_type="connector",
                    skill_status="loaded", mode=mode, attempted=list(attempted), outcome=outcome)
        return self.invoke("evaluate", dict(data, **fields))

    def test_active_authorization_and_single_read_after_login(self):
        flow = [
            ("read_ready", [], "read_advertisers"),
            ("auth_required", [], "start_authorization"),
            ("auth_pending", ["authorize"], "wait_for_user"),
            ("auth_granted", ["authorize"], "refresh_and_read"),
            ("auth_granted", ["authorize", "verify"], "report"),
        ]
        for outcome, attempted, action in flow:
            with self.subTest(outcome=outcome, attempted=attempted):
                result = self.event(outcome, attempted=attempted, tool=READ["tool"])
                self.assertEqual(result["next_action"], action)
                self.assertEqual(result["initialization_status"], "partial")
                self.assertIsNone(result["account_count"])
                self.assertNotEqual(result["mcp_status"], "verified")
        final = self.invoke("evaluate", dict(FULL, mode="connect", attempted=["authorize", "verify"]))
        self.assertEqual((final["next_action"], final["initialization_status"]), ("report", "passed"))

    def test_checks_never_configure_or_initiate_login(self):
        for status in ("connection_disabled", "connection_missing", "auth_required", "auth_expired"):
            self.assertEqual(self.event(status, mode="check")["next_action"], "report")
        self.assertEqual(self.event("authorized_not_loaded", mode="check")["next_action"], "refresh_tools")
        self.assertEqual(self.event("authorized_not_loaded")["next_action"], "activate_and_refresh")
        self.assertEqual(self.event("authorized_not_loaded", attempted=["refresh"])["next_action"], "report")
        missing = self.invoke("evaluate", dict(LIST, outcome="connection_missing"))
        self.assertEqual(missing["next_action"], "report")

    def test_add_only_when_confirmed_and_authorized(self):
        for status, action in (("connection_disabled", "enable_connection"), ("connection_missing", "add_connection")):
            self.assertEqual(self.event(status)["next_action"], "ask_configuration")
            self.assertEqual(self.event(status, mode="configure")["next_action"], action)
            retried = self.event(status, mode="configure", attempted=["configure"])
            self.assertEqual(retried["next_action"], "report")
        unseen = self.event("not_found_in_session", mode="configure")
        self.assertEqual(unseen["next_action"], "refresh_tools")
        self.assertEqual(self.event("auth_required", require_mcp=True)["next_action"], "verify_source")
        self.assertEqual(self.event("auth_required", require_mcp=True, via_mcp=True)["next_action"],
                         "start_authorization")

    def test_no_repeat_after_refusal_or_error(self):
        for status in ("manual_required", "auth_cancelled", "auth_failed", "auth_expired", "auth_required",
                       "permission_denied", "transient_error", "incomplete", "invalid_response"):
            self.assertEqual(self.event(status, attempted=["authorize"], tool=READ["tool"])["next_action"],
                             "report")
        self.assertEqual(self.event("auth_expired")["next_action"], "start_authorization")

    def test_only_real_read_creates_route_and_no_auth_context_is_saved(self):
        event = dict(LIST, provider=READ["provider"], access_type="connector",
                     skill_status="loaded", mode="configure", attempted=["configure", "authorize"])
        for status in ("auth_pending", "auth_granted"):
            self.invoke("record", dict(event, outcome=status))
            self.assertEqual(self.lookup(LIST), "unverified")
        block = json.loads(self.file.read_text(encoding="utf-8"))["ads_access"]
        for key in ("mode", "attempted", "next_action"):
            self.assertNotIn(key, block["last_check"])
            self.assertNotIn(key, block["last_probe"])
        self.invoke("record", FULL)
        self.assertEqual(self.lookup(LIST), "candidate")
        self.invoke("record", dict(event, outcome="auth_expired"))
        self.assertEqual(self.lookup(LIST), "unverified")

    def test_connection_evidence_cannot_capture_secrets_or_invent_success(self):
        event = dict(LIST, outcome="auth_pending", provider=READ["provider"], access_type="connector")
        for bad in (dict(event, mode="unsafe"), dict(event, attempted=["arbitrary"]),
                    dict(event, callback_url="forbidden"), dict(event, authorization_code="forbidden"),
                    dict(event, account_count=0), dict(event, outcome="read_ready"),
                    dict(event, access_type=None), dict(CAMPAIGN, mode="connect"),
                    dict(event, tool="https://example.invalid/callback?code=forbidden")):
            self.assertEqual(self.invoke("record", bad, code=1)["status"], "error")
        self.assertFalse(self.root.exists())

    def test_all_routes_and_explicit_mcp(self):
        for access in ("connector", "plugin", "extension", "app", "skill", "native_tool", "cli", "mcp"):
            result = self.invoke("evaluate", dict(FULL, access_type=access))
            self.assertEqual(result["initialization_status"], "passed")
            self.assertEqual(result["mcp_status"], "verified" if access == "mcp" else "unconfirmed")
        self.assertEqual(self.invoke("evaluate", dict(FULL, require_mcp=True))["initialization_status"],
                         "partial")
        proven = dict(FULL, require_mcp=True, via_mcp=True)
        self.assertEqual(self.invoke("evaluate", proven)["initialization_status"], "passed")

    def test_explicit_mcp_filters_candidates_and_cache_is_untrusted(self):
        self.invoke("record", FULL)
        requested = dict(LIST, require_mcp=True)
        self.assertEqual(self.invoke("lookup", requested)["status"], "unverified")
        self.invoke("record", dict(FULL, via_mcp=True))
        self.assertEqual(self.invoke("lookup", requested)["status"], "candidate")
        doc = json.loads(self.file.read_text(encoding="utf-8"))
        doc["ads_access"]["capabilities"]["advertiser_list"][0]["tool"] = "invalid --command"
        self.file.write_text(json.dumps(doc), encoding="utf-8")
        self.assertEqual(self.invoke("lookup", LIST, code=1)["status"], "error")

    def test_zero_identity_and_incomplete(self):
        empty = self.invoke("evaluate", dict(FULL, account_count=0))
        self.assertEqual((empty["initialization_status"], empty["account_count"]), ("passed", 0))
        identity = dict(READ, capability="identity_read", access_type="mcp", skill_status="loaded")
        result = self.invoke("record", identity)
        self.assertEqual((result["initialization_status"], result["mcp_status"]), ("partial", "verified"))
        self.assertIsNone(result["account_count"])
        self.assertEqual(self.lookup(LIST), "unverified")
        incomplete = dict(READ, **LIST, outcome="incomplete", skill_status="loaded")
        self.assertIsNone(self.invoke("evaluate", incomplete)["account_count"])

    def test_bad_evidence_and_write_probe_are_rejected_before_storage(self):
        for bad in (dict(FULL, account_count=False), dict(FULL, account_count=-1),
                    dict(FULL, complete=False), dict(FULL, outcome="not_found_in_session"),
                    dict(FULL, access_type="mcp", via_mcp=False), dict(FULL, token="forbidden"),
                    dict(FULL, tool="example --token forbidden"), dict(FULL, provider=None),
                    dict(CAMPAIGN, scope={"advertiser_id": 100}), dict(CAMPAIGN, scope={}),
                    dict(CAMPAIGN, capability="campaign_update")):
            self.assertEqual(self.invoke("record", bad, code=1)["status"], "error")
        self.assertFalse(self.root.exists())

    def test_lookup_no_side_effect_and_isolation(self):
        self.assertEqual(self.lookup(CAMPAIGN), "unverified")
        self.assertFalse(self.root.exists())
        self.invoke("record", CAMPAIGN)
        self.assertEqual(self.lookup(CAMPAIGN), "candidate")
        for change in ({"advertiser_id": "101"}, {"shop_id": "201"}, {"variant": "LIVE"}):
            other = dict(CAMPAIGN, scope=dict(CAMPAIGN["scope"], **change))
            self.assertEqual(self.lookup(other), "unverified")
        for other in (self.state.with_name("account-b"), self.state.parent.parent / "cli" / self.state.name):
            self.assertEqual(self.lookup(CAMPAIGN, state=other), "unverified")
            self.assertFalse(other.exists())
        self.assertEqual(self.lookup(dict(CAMPAIGN, capability="campaign_update")), "unverified")

    def test_history_replacement_and_legacy_data(self):
        self.state.mkdir(parents=True)
        self.file.write_text('{"legacy":{"keep":true}}', encoding="utf-8")
        self.invoke("record", FULL)
        self.invoke("record", CAMPAIGN)
        self.invoke("record", dict(CAMPAIGN, tool="new.tool"))
        self.invoke("record", dict(CAMPAIGN, outcome="transient_error"))
        doc = json.loads(self.file.read_text(encoding="utf-8"))
        self.assertTrue(doc["legacy"]["keep"])
        block = doc["ads_access"]
        self.assertEqual(block["last_check"]["initialization_status"], "passed")
        self.assertEqual(block["last_probe"]["outcome"], "transient_error")
        self.assertEqual(len(block["capabilities"]["campaign_query"]), 1)
        self.assertEqual(self.invoke("lookup", {"capability": "campaign_query", "scope": CAMPAIGN["scope"]})
                         ["tool"], "new.tool")

    def test_invalidation_and_recovery(self):
        other = dict(CAMPAIGN, scope={"advertiser_id": "900"})
        for probe in (FULL, CAMPAIGN, other):
            self.invoke("record", probe)
        self.invoke("record", dict(CAMPAIGN, outcome="permission_denied"))
        self.assertEqual(self.lookup(CAMPAIGN), "unverified")
        self.assertEqual(self.lookup(other), "candidate")
        self.invoke("record", dict(CAMPAIGN, outcome="tool_unavailable"))
        self.assertEqual(self.lookup(other), "unverified")
        self.assertEqual(self.lookup(LIST), "candidate")
        self.invoke("record", CAMPAIGN)
        self.invoke("record", dict(CAMPAIGN, outcome="auth_expired"))
        self.assertEqual(self.lookup(LIST), "unverified")
        self.assertEqual(self.lookup(CAMPAIGN), "unverified")
        self.invoke("record", FULL)
        self.assertEqual(self.lookup(LIST), "candidate")
        self.assertEqual(self.lookup(CAMPAIGN), "unverified")

    def test_same_tool_on_another_channel_is_independent(self):
        self.invoke("record", CAMPAIGN)
        self.invoke("record", dict(CAMPAIGN, access_type="cli", outcome="tool_unavailable"))
        self.assertEqual(self.lookup(CAMPAIGN), "candidate")

    def test_storage_failure_preserves_result_and_existing_files(self):
        self.state.mkdir(parents=True)
        for corrupt in ("{", '{"ads_access":{"version":42}}'):
            self.file.write_text(corrupt, encoding="utf-8")
            result = self.invoke("record", FULL, code=1)
            self.assertEqual((result["storage"], result["initialization_status"]), ("failed", "passed"))
            self.assertEqual(self.file.read_text(encoding="utf-8"), corrupt)
        self.assertEqual(self.invoke("record", FULL, state=self.root / "installations",
                                     code=1)["storage"], "failed")


if __name__ == "__main__":
    unittest.main()
