# ----------------------
# @Time  : 2025 Mar
# @Author: Yuanhong Lan
# ----------------------
import random
import threading
import time

from NATE.network_injector.injection_data import InjectStrategy, InjectorRecorder
from NATE.android_testing_utils.log import my_logger
from NATE.android_testing_utils.tool.adb_cmd import ADBSystemOperation
from NATE.network_injector.adb_network import ADBNetwork


class Injector:
    def __init__(self, device_id: str, thread_mode: bool = True, tag=""):
        self._injector_recorder = InjectorRecorder(f"{tag}_{device_id}_{time.strftime('%Y-%m-%d-%H:%M:%S')}")

        self._injector_recorder.add_a_record("Start")
        my_logger.auto_hint(my_logger.LogLevel.INFO, self, True, "Network Injector Started.")

        self._device_id = device_id
        self._thread_mode = thread_mode

        self._lock = threading.Lock()
        self._is_busy = False
        self._last_injection_succeeded = None

        self.__initialization()

        self._strategy_map = {
            InjectStrategy.STRATEGY_1: self.__disconnect_before_and_reconnect_after,
            InjectStrategy.STRATEGY_2: self.__disconnect_during_and_reconnect_after,
            InjectStrategy.STRATEGY_3: self.__unstable_network_switching,
        }

    def __initialization(self):
        self._injector_recorder.add_a_record("Initialize")
        my_logger.auto_hint(my_logger.LogLevel.INFO, self, True, "Initializing....")
        if not ADBSystemOperation.is_root(self._device_id):
            my_logger.auto_hint(
                my_logger.LogLevel.INFO,
                self,
                True,
                "Device is not rooted; using non-root network-control commands",
            )
        initialization_succeeded = self.__fully_open_network()
        if not initialization_succeeded:
            self._injector_recorder.add_a_record("Initialize network failed")
            my_logger.auto_hint(
                my_logger.LogLevel.WARNING,
                self,
                True,
                "Unable to verify airplane mode was disabled during initialization",
            )
        time.sleep(1)

    def __fully_open_network(self):
        airplane_mode_succeeded = ADBNetwork.close_airplane_mode(self._device_id)
        mobile_data_succeeded = ADBNetwork.open_mobile_data(self._device_id)
        wifi_succeeded = ADBNetwork.open_wifi(self._device_id)
        return all((airplane_mode_succeeded, mobile_data_succeeded, wifi_succeeded))

    def __fully_shutdown_network(self):
        airplane_mode_succeeded = ADBNetwork.open_airplane_mode(self._device_id)
        mobile_data_succeeded = ADBNetwork.close_mobile_data(self._device_id)
        wifi_succeeded = ADBNetwork.close_wifi(self._device_id)
        return all((airplane_mode_succeeded, mobile_data_succeeded, wifi_succeeded))

    def is_busy(self) -> bool:
        with self._lock:
            return self._is_busy

    def get_last_injection_result(self):
        """Return the last completed result, or ``None`` while not yet known."""
        with self._lock:
            return self._last_injection_succeeded

    def inject(self, current_inject_strategy: InjectStrategy) -> bool:
        with self._lock:
            if self._is_busy:
                my_logger.auto_hint(my_logger.LogLevel.INFO, self, True, "Injector is busy now.")
                return False
            self._is_busy = True
            self._last_injection_succeeded = None

        if not self._thread_mode:
            return self.__strategy_executor(current_inject_strategy)

        thread = threading.Thread(target=self.__strategy_executor, args=(current_inject_strategy,))
        thread.start()
        return True

    def __strategy_executor(self, current_inject_strategy: InjectStrategy):
        succeeded = False
        try:
            self._injector_recorder.add_a_record(f"Injecting {current_inject_strategy}")
            my_logger.auto_hint(
                my_logger.LogLevel.INFO, self, True,
                f"Injecting strategy: {current_inject_strategy}, {current_inject_strategy.value}"
            )
            succeeded = self._strategy_map[current_inject_strategy]()
            if succeeded:
                my_logger.auto_hint(
                    my_logger.LogLevel.INFO, self, True,
                    f"Injection of {current_inject_strategy} succeeded"
                )
                self._injector_recorder.add_a_record(
                    f"Injection of {current_inject_strategy} succeeded"
                )
            else:
                my_logger.auto_hint(
                    my_logger.LogLevel.ERROR, self, True,
                    f"Injection of {current_inject_strategy} failed"
                )
                self._injector_recorder.add_a_record(
                    f"Injection of {current_inject_strategy} failed"
                )
        except Exception as error:
            my_logger.auto_hint(
                my_logger.LogLevel.EXCEPTION,
                self,
                True,
                f"Injection of {current_inject_strategy} raised: {error}",
            )
            self._injector_recorder.add_a_record(
                f"Injection of {current_inject_strategy} failed: {error}"
            )
            succeeded = False
        finally:
            with self._lock:
                self._last_injection_succeeded = succeeded
                self._is_busy = False
        return succeeded

    def __disconnect_before_and_reconnect_after(self):
        disconnected = self.__fully_shutdown_network()
        time.sleep(5)
        reconnected = self.__fully_open_network()
        return disconnected and reconnected

    def __disconnect_during_and_reconnect_after(self):
        time.sleep(2)
        disconnected = self.__fully_shutdown_network()
        time.sleep(3)
        reconnected = self.__fully_open_network()
        return disconnected and reconnected

    def __unstable_network_switching(self):
        airplane_mode_succeeded = ADBNetwork.close_airplane_mode(self._device_id)
        command_results = [
            airplane_mode_succeeded,
            ADBNetwork.close_wifi(self._device_id),
            ADBNetwork.open_mobile_data(self._device_id),
        ]

        for i in range(4):
            lose_connection_time = random.random() * 0.2
            normal_connection_time = 1.25 - lose_connection_time

            command_results.append(ADBNetwork.close_mobile_data(self._device_id))
            time.sleep(lose_connection_time)
            command_results.append(ADBNetwork.open_mobile_data(self._device_id))
            time.sleep(normal_connection_time)

        command_results.append(ADBNetwork.open_mobile_data(self._device_id))
        command_results.append(ADBNetwork.open_wifi(self._device_id))
        return all(command_results)

    def persist_history(self):
        self._injector_recorder.persistent_records()
