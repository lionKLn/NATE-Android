import os
import sys
import types
import unittest
from subprocess import CompletedProcess
from unittest import mock


if "yaml" not in sys.modules:
    yaml_stub = types.ModuleType("yaml")
    yaml_stub.safe_load = lambda _stream: {"LOG_LEVEL": "DEBUG"}
    sys.modules["yaml"] = yaml_stub

REPOSITORY_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NATE_ROOT = os.path.join(REPOSITORY_ROOT, "NATE")
sys.path.insert(0, REPOSITORY_ROOT)
sys.path.insert(0, NATE_ROOT)

from NATE.network_monitor.monitor import NetworkMonitor
from NATE.network_monitor.monitor_data import GetCurrentNetworkStats, NetFlowStrategy


class NetFlowStrategyDetectionTests(unittest.TestCase):
    def setUp(self):
        self.device_id = "test-device"
        self.app_uids = ["10273"]

    def test_prefers_mAppUidStatsMap_when_target_uid_is_parsable(self):
        mapp_output = "entry 10273 100 1 200 2\n"
        result = CompletedProcess([], 0, stdout=mapp_output, stderr="")

        with mock.patch(
            "NATE.network_monitor.monitor_data.subprocess.run",
            return_value=result,
        ) as run_mock:
            strategy = GetCurrentNetworkStats.detect_strategy(
                self.app_uids, self.device_id
            )

        self.assertEqual(strategy, NetFlowStrategy.mAppUidStatsMap)
        self.assertEqual(run_mock.call_count, 1)

    def test_falls_back_to_xt_qtaguid(self):
        no_mapp_uid = CompletedProcess([], 0, stdout="unrelated data\n", stderr="")
        xt_output = (
            "idx iface acct_tag_hex uid_tag_int cnt_set rx_bytes "
            "rx_packets tx_bytes tx_packets\n"
            "2 wlan0 0x0 10273 0 100 1 200 2\n"
        )
        xt_result = CompletedProcess([], 0, stdout=xt_output, stderr="")

        with mock.patch(
            "NATE.network_monitor.monitor_data.subprocess.run",
            side_effect=[no_mapp_uid, xt_result],
        ):
            strategy = GetCurrentNetworkStats.detect_strategy(
                self.app_uids, self.device_id
            )

        self.assertEqual(strategy, NetFlowStrategy.xt_qtaguid)

    def test_raises_when_no_strategy_is_supported(self):
        unavailable = CompletedProcess(
            [], 1, stdout="", stderr="permission denied"
        )

        with mock.patch(
            "NATE.network_monitor.monitor_data.subprocess.run",
            side_effect=[unavailable, unavailable],
        ):
            with self.assertRaisesRegex(
                RuntimeError, "No supported network statistics strategy"
            ):
                GetCurrentNetworkStats.detect_strategy(
                    self.app_uids, self.device_id
                )

    def test_explicit_strategy_skips_detection(self):
        package_output = "Package [example.app] uid=10273\n"

        with mock.patch(
            "NATE.network_monitor.monitor.subprocess.check_output",
            return_value=package_output,
        ), mock.patch.object(
            GetCurrentNetworkStats, "detect_strategy"
        ) as detect_mock:
            monitor = NetworkMonitor(
                self.device_id,
                "example.app",
                netflow_strategy=NetFlowStrategy.xt_qtaguid,
            )

        self.assertEqual(monitor._netflow_strategy, NetFlowStrategy.xt_qtaguid)
        detect_mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
