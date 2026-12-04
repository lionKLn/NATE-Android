# ----------------------
# @Time  : 2025 May
# @Author: Yuanhong Lan
# ----------------------
import re
import subprocess
from enum import Enum
from typing import NamedTuple

from NATE.android_testing_utils.log import my_logger


class NetFlowItem(NamedTuple):
    float_time: float
    rx_bytes: int
    tx_bytes: int


class NetFlowStrategy(Enum):
    AUTO = "AUTO"
    mAppUidStatsMap = "mAppUidStatsMap"
    xt_qtaguid = "xt_qtaguid"


class GetCurrentNetworkStats:
    @classmethod
    def detect_strategy(cls, app_uids, device_id: str) -> NetFlowStrategy:
        """Select the first supported strategy for the target app and device."""
        if cls.probe_mAppUidStatsMap(app_uids, device_id):
            strategy = NetFlowStrategy.mAppUidStatsMap
        elif cls.probe_xt_qtaguid(app_uids, device_id):
            strategy = NetFlowStrategy.xt_qtaguid
        else:
            raise RuntimeError(
                "No supported network statistics strategy found for "
                f"device {device_id}, app UIDs: {app_uids}"
            )

        my_logger.auto_hint(
            my_logger.LogLevel.INFO,
            cls,
            True,
            f"Automatically selected netflow strategy: {strategy.value}",
        )
        return strategy

    @classmethod
    def probe_mAppUidStatsMap(cls, app_uids, device_id: str) -> bool:
        try:
            result = subprocess.run(
                ["adb", "-s", device_id, "shell", "dumpsys", "netstats"],
                capture_output=True,
                text=True,
            )
        except OSError as error:
            my_logger.auto_hint(
                my_logger.LogLevel.WARNING,
                cls,
                True,
                f"mAppUidStatsMap probe failed to execute: {error}",
            )
            return False

        if result.returncode != 0:
            my_logger.auto_hint(
                my_logger.LogLevel.WARNING,
                cls,
                True,
                "mAppUidStatsMap probe failed: "
                f"returncode={result.returncode}, stderr={result.stderr.strip()!r}",
            )
            return False

        for uid in app_uids:
            if re.search(rf"\b{re.escape(str(uid))}\s+\d+\s+\d+\s+\d+\s+\d+\b", result.stdout):
                return True

        my_logger.auto_hint(
            my_logger.LogLevel.WARNING,
            cls,
            True,
            f"mAppUidStatsMap probe found no parsable rows for UIDs: {app_uids}",
        )
        return False

    @classmethod
    def probe_xt_qtaguid(cls, app_uids, device_id: str) -> bool:
        try:
            result = subprocess.run(
                [
                    "adb", "-s", device_id, "shell", "cat",
                    "/proc/net/xt_qtaguid/stats",
                ],
                capture_output=True,
                text=True,
            )
        except OSError as error:
            my_logger.auto_hint(
                my_logger.LogLevel.WARNING,
                cls,
                True,
                f"xt_qtaguid probe failed to execute: {error}",
            )
            return False

        if result.returncode != 0:
            my_logger.auto_hint(
                my_logger.LogLevel.WARNING,
                cls,
                True,
                "xt_qtaguid probe failed: "
                f"returncode={result.returncode}, stderr={result.stderr.strip()!r}",
            )
            return False

        target_uids = {str(uid) for uid in app_uids}
        for line in result.stdout.splitlines():
            parts = line.split()
            if len(parts) < 8 or parts[3] not in target_uids:
                continue
            try:
                int(parts[5])
                int(parts[7])
                return True
            except ValueError:
                continue

        my_logger.auto_hint(
            my_logger.LogLevel.WARNING,
            cls,
            True,
            f"xt_qtaguid probe found no parsable rows for UIDs: {app_uids}",
        )
        return False

    @classmethod
    def get_current_network_stats(cls, netflow_strategy: NetFlowStrategy, app_uids, device_id: str):
        if netflow_strategy == NetFlowStrategy.AUTO:
            netflow_strategy = cls.detect_strategy(app_uids, device_id)

        func_map = {
            NetFlowStrategy.mAppUidStatsMap: cls.__get_current_network_stats_by_mAppUidStatsMap,
            NetFlowStrategy.xt_qtaguid: cls.__get_current_network_stats_by_xt_qtaguid,
        }
        if netflow_strategy not in func_map:
            raise ValueError(f"Unsupported netflow strategy: {netflow_strategy}")
        return func_map[netflow_strategy](app_uids, device_id)

    @classmethod
    def __get_current_network_stats_by_mAppUidStatsMap(cls, app_uids, device_id: str):
        total_rx_bytes = 0
        total_tx_bytes = 0

        try:
            output = subprocess.check_output(
                ["adb", "-s", device_id, "shell", "dumpsys", "netstats"],
                text=True,
            )

            for uid in app_uids:
                match_res = re.search(rf"{uid} (\d+) \d+ (\d+) \d+", output)

                if match_res:
                    rx_bytes = match_res.group(1)
                    tx_bytes = match_res.group(2)
                    if rx_bytes and tx_bytes:
                        my_logger.auto_hint(my_logger.LogLevel.DEBUG, cls, True, f"UID: {uid}, RX: {rx_bytes}, TX: {tx_bytes}")
                        total_rx_bytes += int(rx_bytes)
                        total_tx_bytes += int(tx_bytes)
                    else:
                        my_logger.auto_hint(my_logger.LogLevel.WARNING, cls, True, f"Missing RX or TX bytes for UID: {uid}")
                else:
                    my_logger.auto_hint(my_logger.LogLevel.WARNING, cls, True,
                                        f"No match found for UID: {uid} in network stats")

            my_logger.auto_hint(my_logger.LogLevel.DEBUG, cls, True,
                                f"Total RX bytes: {total_rx_bytes}, Total TX bytes: {total_tx_bytes}")

        except subprocess.CalledProcessError as e:
            my_logger.auto_hint(my_logger.LogLevel.EXCEPTION, cls, True, f"Error getting network stats: {e}")

        return total_rx_bytes, total_tx_bytes

    @classmethod
    def __get_current_network_stats_by_xt_qtaguid(cls, app_uids, device_id: str):
        total_rx_bytes = 0
        total_tx_bytes = 0

        try:
            for uid in app_uids:
                cmd = f"adb -s {device_id} shell cat /proc/net/xt_qtaguid/stats | grep {uid}"
                result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
                if not result.stdout:
                    my_logger.auto_hint(my_logger.LogLevel.WARNING, cls, True, f"No match found for UID: {uid} in network stats")
                    continue
                lines = result.stdout.strip().split('\n')
                rx_bytes = 0
                tx_bytes = 0
                for line in lines:
                    parts = line.split()
                    rx_bytes += int(parts[5])
                    tx_bytes += int(parts[7])
                if rx_bytes and tx_bytes:
                    my_logger.auto_hint(my_logger.LogLevel.DEBUG, cls, True, f"UID: {uid}, RX: {rx_bytes}, TX: {tx_bytes}")
                    total_rx_bytes += int(rx_bytes)
                    total_tx_bytes += int(tx_bytes)
                else:
                    my_logger.auto_hint(my_logger.LogLevel.WARNING, cls, True, f"Missing RX or TX bytes for UID: {uid}")

            my_logger.auto_hint(my_logger.LogLevel.DEBUG, cls, True, f"Total RX bytes: {total_rx_bytes}, Total TX bytes: {total_tx_bytes}")

        except subprocess.CalledProcessError as e:
            my_logger.auto_hint(my_logger.LogLevel.EXCEPTION, cls, True, f"Error getting network stats: {e}")

        return total_rx_bytes, total_tx_bytes


if __name__ == '__main__':
    # print(GetCurrentNetworkStats.get_current_network_stats(
    #     netflow_strategy=NetFlowStrategy.mAppUidStatsMap,
    #     app_uids=[10192],
    #     device_id="emulator-5576"
    # ))
    print(GetCurrentNetworkStats.get_current_network_stats(
        netflow_strategy=NetFlowStrategy.xt_qtaguid,
        app_uids=[10087],
        device_id="emulator-5566"
    ))
