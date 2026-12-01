import os
import sys
import types
import unittest
from unittest import mock


# The utility logger reads its YAML configuration during import.  Keep these
# unit tests dependency-free while exercising the network-control code.
if "yaml" not in sys.modules:
    yaml_stub = types.ModuleType("yaml")
    yaml_stub.safe_load = lambda _stream: {"LOG_LEVEL": "DEBUG"}
    sys.modules["yaml"] = yaml_stub

REPOSITORY_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NATE_ROOT = os.path.join(REPOSITORY_ROOT, "NATE")
sys.path.insert(0, REPOSITORY_ROOT)
sys.path.insert(0, NATE_ROOT)

from NATE.network_injector.adb_network import ADBCommandResult, ADBNetwork
from NATE.network_injector.injection_data import InjectStrategy
from NATE.network_injector.injector import Injector


def command_result(args, returncode=0, stdout="", stderr=""):
    return ADBCommandResult(" ".join(args), returncode, stdout, stderr)


class AirplaneModeControlTests(unittest.TestCase):
    def setUp(self):
        self.device_id = "test-device"

    def test_modern_command_succeeds_without_legacy_commands(self):
        calls = []

        def fake_run(args):
            calls.append(args)
            if args[-4:] == ["settings", "get", "global", "airplane_mode_on"]:
                return command_result(args, stdout="1")
            return command_result(args)

        with mock.patch.object(ADBNetwork, "_run_adb", side_effect=fake_run):
            self.assertTrue(ADBNetwork.open_airplane_mode(self.device_id))

        self.assertEqual(
            calls[0][-4:], ["cmd", "connectivity", "airplane-mode", "enable"]
        )
        flattened = [item for call in calls for item in call]
        self.assertNotIn("broadcast", flattened)
        self.assertNotIn("put", flattened)

    def test_non_root_failure_never_sends_protected_broadcast(self):
        calls = []

        def fake_run(args):
            calls.append(args)
            if args[-4:] == ["settings", "get", "global", "airplane_mode_on"]:
                return command_result(args, stdout="0")
            return command_result(args, returncode=1, stderr="unsupported")

        with mock.patch.object(ADBNetwork, "_run_adb", side_effect=fake_run), \
                mock.patch.object(ADBNetwork, "AIRPLANE_STATE_RETRIES", 1), \
                mock.patch(
                    "NATE.network_injector.adb_network.ADBSystemOperation.is_root",
                    return_value=False,
                ):
            self.assertFalse(ADBNetwork.open_airplane_mode(self.device_id))

        flattened = [item for call in calls for item in call]
        self.assertNotIn("broadcast", flattened)
        self.assertNotIn("put", flattened)

    def test_root_device_uses_legacy_fallback_after_modern_failure(self):
        calls = []

        def fake_run(args):
            calls.append(args)
            if args[-4:] == ["settings", "get", "global", "airplane_mode_on"]:
                return command_result(args, stdout="1")
            if "airplane-mode" in args:
                return command_result(args, returncode=1, stderr="unknown command")
            return command_result(args)

        with mock.patch.object(ADBNetwork, "_run_adb", side_effect=fake_run), \
                mock.patch.object(ADBNetwork, "AIRPLANE_STATE_RETRIES", 1), \
                mock.patch(
                    "NATE.network_injector.adb_network.ADBSystemOperation.is_root",
                    return_value=True,
                ):
            self.assertTrue(ADBNetwork.open_airplane_mode(self.device_id))

        flattened = [item for call in calls for item in call]
        self.assertIn("put", flattened)
        self.assertIn("broadcast", flattened)


class InjectorResultTests(unittest.TestCase):
    def test_failed_airplane_mode_is_recorded_as_failed_injection(self):
        with mock.patch(
            "NATE.network_injector.injector.ADBSystemOperation.is_root",
            return_value=False,
        ), mock.patch.object(
            ADBNetwork, "close_airplane_mode", return_value=True
        ), mock.patch.object(
            ADBNetwork, "open_airplane_mode", return_value=False
        ), mock.patch.object(
            ADBNetwork, "open_mobile_data", return_value=True
        ), mock.patch.object(
            ADBNetwork, "close_mobile_data", return_value=True
        ), mock.patch.object(
            ADBNetwork, "open_wifi", return_value=True
        ), mock.patch.object(
            ADBNetwork, "close_wifi", return_value=True
        ), mock.patch(
            "NATE.network_injector.injector.time.sleep"
        ):
            injector = Injector("test-device", thread_mode=False, tag="test")
            result = injector.inject(InjectStrategy.STRATEGY_1)

        self.assertFalse(result)
        self.assertFalse(injector.get_last_injection_result())
        self.assertTrue(
            any(
                record.detail.endswith("failed")
                for record in injector._injector_recorder._record
            )
        )


if __name__ == "__main__":
    unittest.main()
