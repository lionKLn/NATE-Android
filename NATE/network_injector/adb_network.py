# ----------------------
# @Time  : 2026 Dec
# @Author: NATE contributors
# ----------------------
"""NATE-specific ADB network compatibility helpers.

The shared ``android_testing_utils`` project still contains the legacy
airplane-mode implementation.  Keeping the compatibility layer here lets
NATE support production (non-root) devices without changing the shared Git
submodule for every consumer.
"""

import shlex
import subprocess
import time
from typing import List, NamedTuple

from NATE.android_testing_utils.log import my_logger
from NATE.android_testing_utils.tool.adb_cmd import (
    ADBNetwork as BaseADBNetwork,
    ADBSystemOperation,
)


class ADBCommandResult(NamedTuple):
    command: str
    returncode: int
    stdout: str
    stderr: str


class ADBNetwork(BaseADBNetwork):
    """ADB network operations with verified airplane-mode control."""

    AIRPLANE_STATE_RETRIES = 5
    AIRPLANE_STATE_RETRY_INTERVAL_SECONDS = 0.5

    @classmethod
    def _run_adb(cls, args: List[str]) -> ADBCommandResult:
        command = " ".join(shlex.quote(arg) for arg in args)
        my_logger.auto_hint(
            my_logger.LogLevel.INFO, cls, True, f"Executing ADB command: {command}"
        )

        try:
            completed = subprocess.run(
                args,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
            )
            result = ADBCommandResult(
                command=command,
                returncode=completed.returncode,
                stdout=(completed.stdout or "").strip(),
                stderr=(completed.stderr or "").strip(),
            )
        except OSError as error:
            result = ADBCommandResult(
                command=command,
                returncode=-1,
                stdout="",
                stderr=str(error),
            )

        log_level = (
            my_logger.LogLevel.INFO
            if result.returncode == 0
            else my_logger.LogLevel.ERROR
        )
        my_logger.auto_hint(
            log_level,
            cls,
            True,
            "ADB command result: "
            f"returncode={result.returncode}, stdout={result.stdout!r}, "
            f"stderr={result.stderr!r}",
        )
        return result

    @classmethod
    def _query_airplane_mode(cls, device_id: str):
        result = cls._run_adb([
            "adb", "-s", device_id, "shell", "settings", "get", "global",
            "airplane_mode_on",
        ])
        if result.returncode != 0:
            return None
        if result.stdout == "1":
            return True
        if result.stdout == "0":
            return False

        my_logger.auto_hint(
            my_logger.LogLevel.WARNING,
            cls,
            True,
            f"Unexpected airplane-mode state output: {result.stdout!r}",
        )
        return None

    @classmethod
    def _wait_for_airplane_mode(cls, device_id: str, expected_enabled: bool) -> bool:
        for attempt in range(1, cls.AIRPLANE_STATE_RETRIES + 1):
            actual_enabled = cls._query_airplane_mode(device_id)
            if actual_enabled is expected_enabled:
                my_logger.auto_hint(
                    my_logger.LogLevel.INFO,
                    cls,
                    True,
                    f"Airplane mode verified as "
                    f"{'enabled' if expected_enabled else 'disabled'} "
                    f"on attempt {attempt}",
                )
                return True
            if attempt < cls.AIRPLANE_STATE_RETRIES:
                time.sleep(cls.AIRPLANE_STATE_RETRY_INTERVAL_SECONDS)

        my_logger.auto_hint(
            my_logger.LogLevel.ERROR,
            cls,
            True,
            f"Airplane mode did not become "
            f"{'enabled' if expected_enabled else 'disabled'} after "
            f"{cls.AIRPLANE_STATE_RETRIES} checks",
        )
        return False

    @classmethod
    def _set_airplane_mode(cls, device_id: str, enabled: bool) -> bool:
        mode_argument = "enable" if enabled else "disable"
        result = cls._run_adb([
            "adb", "-s", device_id, "shell", "cmd", "connectivity",
            "airplane-mode", mode_argument,
        ])

        # The modern command is self-contained: do not additionally write the
        # setting or send the protected broadcast when it succeeds.
        if result.returncode == 0 and cls._wait_for_airplane_mode(device_id, enabled):
            return True

        my_logger.auto_hint(
            my_logger.LogLevel.WARNING,
            cls,
            True,
            "Modern airplane-mode command failed or was not reflected in state; "
            "checking whether the root-only legacy fallback is available",
        )

        # The AIRPLANE_MODE broadcast is protected on production devices.  It
        # is therefore only used after root has been positively confirmed.
        if not ADBSystemOperation.is_root(device_id):
            my_logger.auto_hint(
                my_logger.LogLevel.ERROR,
                cls,
                True,
                "Airplane-mode control failed on a non-root device; protected "
                "legacy broadcast was not attempted",
            )
            return False

        state_value = "1" if enabled else "0"
        broadcast_value = "true" if enabled else "false"
        settings_result = cls._run_adb([
            "adb", "-s", device_id, "shell", "settings", "put", "global",
            "airplane_mode_on", state_value,
        ])
        broadcast_result = cls._run_adb([
            "adb", "-s", device_id, "shell", "am", "broadcast", "-a",
            "android.intent.action.AIRPLANE_MODE", "--ez", "state",
            broadcast_value,
        ])
        commands_succeeded = (
            settings_result.returncode == 0 and broadcast_result.returncode == 0
        )
        return commands_succeeded and cls._wait_for_airplane_mode(device_id, enabled)

    @classmethod
    def open_airplane_mode(cls, device_id: str) -> bool:
        my_logger.auto_hint(
            my_logger.LogLevel.INFO, cls, True, "Opening airplane mode"
        )
        return cls._set_airplane_mode(device_id, True)

    @classmethod
    def close_airplane_mode(cls, device_id: str) -> bool:
        my_logger.auto_hint(
            my_logger.LogLevel.INFO, cls, True, "Closing airplane mode"
        )
        return cls._set_airplane_mode(device_id, False)

    @classmethod
    def _set_svc_state(
            cls, device_id: str, service: str, enabled: bool
    ) -> bool:
        state_argument = "enable" if enabled else "disable"
        result = cls._run_adb([
            "adb", "-s", device_id, "shell", "svc", service, state_argument,
        ])
        return result.returncode == 0

    @classmethod
    def open_mobile_data(cls, device_id: str) -> bool:
        my_logger.auto_hint(
            my_logger.LogLevel.INFO, cls, True, "Opening mobile data"
        )
        return cls._set_svc_state(device_id, "data", True)

    @classmethod
    def close_mobile_data(cls, device_id: str) -> bool:
        my_logger.auto_hint(
            my_logger.LogLevel.INFO, cls, True, "Closing mobile data"
        )
        return cls._set_svc_state(device_id, "data", False)

    @classmethod
    def open_wifi(cls, device_id: str) -> bool:
        my_logger.auto_hint(
            my_logger.LogLevel.INFO, cls, True, "Opening wifi"
        )
        return cls._set_svc_state(device_id, "wifi", True)

    @classmethod
    def close_wifi(cls, device_id: str) -> bool:
        my_logger.auto_hint(
            my_logger.LogLevel.INFO, cls, True, "Closing wifi"
        )
        return cls._set_svc_state(device_id, "wifi", False)
