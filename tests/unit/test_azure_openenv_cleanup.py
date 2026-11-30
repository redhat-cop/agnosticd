"""Offline safety regressions: python3 -m unittest discover -s tests/unit."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "cleanup", ROOT / "ansible/module_utils/azure_openenv_cleanup/cleanup.py")
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)


def arm(rg, suffix=""):
    return "/subscriptions/sub/resourceGroups/" + rg + suffix


def cluster(rg="customer", state="Succeeded"):
    return NS(id=arm(rg, "/providers/Microsoft.RedHatOpenShift/openShiftClusters/aro"),
              name="aro", provisioning_state=state,
              cluster_profile=NS(resource_group_id=arm("managed")),
              master_profile=NS(subnet_id=arm("network", "/providers/Microsoft.Network/virtualNetworks/v/subnets/s")),
              worker_profiles=[])


class ScopeTests(unittest.TestCase):
    def test_empty_scope_is_noop_before_credentials(self):
        with patch.object(c, "get_credential") as auth:
            result = c.cleanup_azure_subscription("sub", only_resource_groups=[])
        self.assertTrue(result.ok)
        self.assertFalse(result.changed)
        auth.assert_not_called()

    def test_full_subscription_requires_explicit_opt_in(self):
        with self.assertRaisesRegex(ValueError, "explicitly"):
            c.cleanup_azure_subscription("sub")

    def test_scope_and_full_subscription_conflict(self):
        with self.assertRaisesRegex(ValueError, "mutually exclusive"):
            c.cleanup_azure_subscription("sub", full_subscription=True, only_resource_groups=[])

    def test_scope_validation_and_case(self):
        self.assertEqual(c._normalize_rg_filter(["MyRG"]), {"myrg": "MyRG"})
        self.assertFalse(c._rg_allowed("other", {}))
        with self.assertRaises(ValueError):
            c._normalize_rg_filter([""])

    def test_shared_subnet_does_not_authorize_cluster_deletion(self):
        self.assertFalse(c._aro_cluster_in_scope(cluster(), {"network": "network"}))
        self.assertFalse(c._aro_cluster_in_scope(cluster(), {"managed": "managed"}))
        self.assertTrue(c._aro_cluster_in_scope(cluster(), {"customer": "customer"}))

    def test_missing_sdk_fails_closed(self):
        with patch.object(c, "HAS_AZURE", True), patch.object(c, "HAS_ARO", False):
            with self.assertRaisesRegex(RuntimeError, "execution environment"):
                c.cleanup_azure_subscription("sub", full_subscription=True)

    def test_deletion_order_consumers_first_and_cycles_retained(self):
        self.assertEqual(c.deletion_order(["vnet", "cluster", "ip"],
                         {"cluster": {"vnet"}, "vnet": {"ip"}}), ["cluster", "vnet", "ip"])
        self.assertEqual(set(c.deletion_order(["a", "b"], {"a": {"b"}, "b": {"a"}})), {"a", "b"})


class AzureTests(unittest.TestCase):
    def setUp(self):
        self.resource = Mock()
        self.resource.resource_groups.list.return_value = [NS(name="customer")]
        self.aro = Mock()
        self.aro.open_shift_clusters.list.return_value = []
        self.network = Mock()
        for name, value in [("HAS_AZURE", True), ("HAS_ARO", True),
                            ("ResourceManagementClient", Mock(return_value=self.resource)),
                            ("AzureRedHatOpenShiftClient", Mock(return_value=self.aro)),
                            ("NetworkManagementClient", Mock(return_value=self.network))]:
            p = patch.object(c, name, value)
            p.start()
            self.addCleanup(p.stop)

    def run_cleanup(self, **kwargs):
        return c.cleanup_azure_subscription("sub", credential=object(), log=lambda msg: None, **kwargs)

    def test_aro_discovery_failure_prevents_any_delete(self):
        self.aro.open_shift_clusters.list.side_effect = RuntimeError("discovery unavailable")
        with self.assertRaisesRegex(RuntimeError, "discovery unavailable"):
            self.run_cleanup(full_subscription=True)
        self.resource.resource_groups.begin_delete.assert_not_called()
        self.network.subnets.begin_create_or_update.assert_not_called()

    def test_all_cluster_resource_groups_protected(self):
        self.aro.open_shift_clusters.list.return_value = [cluster()]
        self.assertEqual(c.aro_protected_resource_groups(self.aro), {"customer", "managed", "network"})
        self.resource.resource_groups.list.return_value = [NS(name=n) for n in ["customer", "managed", "network", "other"]]
        with patch.object(c, "collect_rg_dependencies", return_value={}):
            c.delete_resource_groups(self.resource, object(), "sub", "sub", False)
        self.resource.resource_groups.begin_delete.assert_called_once_with("other")

    def test_deleting_cluster_waits_without_nat_updates(self):
        self.aro.open_shift_clusters.list.return_value = [cluster(state="Deleting")]
        with patch.object(c, "wait_for_aro_absent", return_value=True) as wait:
            c.delete_aro_clusters(object(), "sub", "sub", False)
        wait.assert_called_once()
        self.network.subnets.get.assert_not_called()
        self.aro.open_shift_clusters.begin_delete.assert_not_called()

    def test_nat_outside_scope_is_not_modified(self):
        self.aro.open_shift_clusters.list.return_value = [cluster()]
        c.delete_aro_clusters(object(), "sub", "sub", False, {"customer": "customer"})
        self.network.subnets.get.assert_not_called()
        self.network.nat_gateways.begin_delete.assert_not_called()
        self.aro.open_shift_clusters.begin_delete.assert_called_once_with("customer", "aro")

    def test_request_not_allowed_deleting_waits(self):
        self.aro.open_shift_clusters.list.return_value = [cluster()]
        self.aro.open_shift_clusters.begin_delete.side_effect = RuntimeError("RequestNotAllowed: Deleting")
        with patch.object(c, "wait_for_aro_absent", return_value=True) as wait:
            c.delete_aro_clusters(object(), "sub", "sub", False, {"customer": "customer"})
        wait.assert_called_once()

    def test_dry_run_never_mutates_azure(self):
        self.aro.open_shift_clusters.list.return_value = [cluster()]
        with patch.object(c, "delete_blocking_resources"):
            result = self.run_cleanup(full_subscription=True, dry_run=True)
        self.assertTrue(result.changed)
        self.aro.open_shift_clusters.begin_delete.assert_not_called()
        self.resource.resource_groups.begin_delete.assert_not_called()
        self.network.subnets.begin_create_or_update.assert_not_called()

    def test_ignored_failed_rg_does_not_fail_cleanup(self):
        with patch.object(c, "delete_blocking_resources"), patch.object(c, "delete_resource_groups", return_value=["VisualStudioOnline-billing"]), patch.object(c, "leftover_resource_groups", return_value=["VisualStudioOnline-billing"]):
            result = self.run_cleanup(full_subscription=True, ignore_leftover_prefixes=["visualstudioonline-"])
        self.assertTrue(result.ok)

    def test_scoped_verification_failure_is_fatal(self):
        with patch.object(c, "delete_blocking_resources"), patch.object(c, "delete_resource_groups", return_value=[]), patch.object(c, "leftover_resource_groups", side_effect=RuntimeError("cannot verify")):
            with self.assertRaisesRegex(RuntimeError, "cannot verify"):
                self.run_cleanup(only_resource_groups=["customer"])

    def test_second_pass_catches_stragglers_and_is_bounded(self):
        for leftovers, expected_ok in [([["new"], []], True), ([["new"], ["new"]], False)]:
            with self.subTest(leftovers=leftovers), patch.object(c, "delete_blocking_resources"), patch.object(c, "delete_resource_groups", return_value=[]) as delete, patch.object(c, "leftover_resource_groups", side_effect=leftovers):
                result = self.run_cleanup(full_subscription=True)
                self.assertEqual(delete.call_count, 2)
                self.assertEqual(result.ok, expected_ok)

    def test_empty_subscription_reports_unchanged(self):
        self.resource.resource_groups.list.return_value = []
        with patch.object(c, "delete_blocking_resources"):
            result = self.run_cleanup(full_subscription=True)
        self.assertFalse(result.changed)

    def test_protected_rgs_excluded_from_blocker_cleanup(self):
        self.aro.open_shift_clusters.list.return_value = [cluster(state="Deleting")]
        with patch.object(c, "wait_for_aro_absent", return_value=False), patch.object(c, "delete_blocking_resources") as blockers, patch.object(c, "collect_rg_dependencies", return_value={}):
            result = self.run_cleanup(full_subscription=True)
        self.assertFalse(result.ok)
        self.assertEqual(blockers.call_args.kwargs["only_resource_groups"], {})


class ArmTests(unittest.TestCase):
    def setUp(self):
        import requests
        p = patch.object(c, "requests", requests)
        p.start()
        self.addCleanup(p.stop)
        self.cred = Mock()
        self.cred.get_token.return_value.token = "test-only"

    def test_lists_follow_next_link(self):
        pages = [Mock(status_code=200, json=Mock(return_value={"value": [1], "nextLink": c.ARM_BASE + "/next"})), Mock(status_code=200, json=Mock(return_value={"value": [2]}))]
        with patch.object(c.requests, "get", side_effect=pages) as get:
            self.assertEqual(c._arm_get(self.cred, "/list", "v"), (200, {"value": [1, 2]}))
        self.assertEqual(get.call_args_list[1].args[0], c.ARM_BASE + "/next")

    def test_transient_transport_errors_are_bounded(self):
        with patch.object(c.requests, "get", side_effect=c.requests.exceptions.Timeout) as get, patch.object(c.time, "sleep"):
            self.assertEqual(c._arm_get(self.cred, "/list", "v"), (503, {}))
        self.assertEqual(get.call_count, 3)

    def test_transport_retry_can_recover(self):
        page = Mock(status_code=200, json=Mock(return_value={"value": [1]}))
        with patch.object(c.requests, "get", side_effect=[c.requests.exceptions.ConnectionError, page]), patch.object(c.time, "sleep"):
            self.assertEqual(c._arm_get(self.cred, "/list", "v"), (200, {"value": [1]}))

    def test_pagination_cannot_send_token_to_another_host(self):
        page = Mock(status_code=200, json=Mock(return_value={"value": [], "nextLink": "https://example.org/steal"}))
        with patch.object(c.requests, "get", return_value=page) as get:
            with self.assertRaisesRegex(RuntimeError, "pagination"):
                c._arm_get(self.cred, "/list", "v")
        self.assertEqual(get.call_count, 1)


if __name__ == "__main__":
    unittest.main()
