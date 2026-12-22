"""
Emergency Monitor worker (TRD 2.4 / 2.8).

Lanes push emergency vehicles onto a thread-safe channel the moment they are
enqueued. This thread blocks on that channel, detects each emergency and
asks the SignalController for safe preemption. The controller performs the
signal-safety part (yellow, all-red, clear box) - see signal_controller.py.
"""

import queue
import threading


class EmergencyManager(threading.Thread):
    def __init__(self, channel: queue.Queue, controller, logger, stop_event: threading.Event):
        super().__init__(name="EmergencyMonitor", daemon=True)
        self._channel = channel
        self._controller = controller
        self._logger = logger
        self._stop_event = stop_event
        self.detected = 0

    def run(self) -> None:
        while not self._stop_event.is_set():
            try:
                vehicle = self._channel.get(timeout=0.1)
            except queue.Empty:
                continue
            self.detected += 1
            kind = vehicle.vehicle_type.replace("_", " ").title()
            self._logger.log("EMERGENCY", f"{kind} #{vehicle.vehicle_id} detected in "
                                          f"{vehicle.direction} queue - preemption requested")
            self._controller.request_preemption(vehicle.direction, vehicle)
