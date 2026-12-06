"""Hardware boundaries for the Revision B Raspberry Pi controller.

GPIO is imported only after the explicit commissioning gate. The load-cell
adapter never tares automatically and the BLE adapter only accepts fresh
BLE-9100 FF01/FF02 frames.
"""

from __future__ import annotations

import asyncio
import json
import math
import time
from dataclasses import dataclass
from pathlib import Path
from statistics import median


@dataclass(frozen=True)
class Reading:
    value: float | None
    quality: str
    acquired_monotonic: float | None = None


class HardwareUnavailable(RuntimeError):
    pass


class FeedStartExpired(HardwareUnavailable):
    """The start window elapsed before actuator outputs were enabled."""


def decode_ble9100(frame: bytes) -> float:
    """Decode only DO mg/L from the app's documented 24-byte BLE frame."""
    if len(frame) != 24:
        raise ValueError("BLE-9100 frame must contain 24 bytes")
    data = bytearray(frame)
    for i in range(len(data) - 1, 0, -2):
        current, previous = data[i], data[i - 1]
        data[i] = (~((((current & 0x55) << 1) | ((previous & 0xAA) >> 1)))) & 0xFF
        data[i - 1] = (~((((previous & 0x55) << 1) | ((current & 0xAA) >> 1)))) & 0xFF
    value = ((data[3] << 8) | data[4]) / 100.0
    if not math.isfinite(value) or not 0 <= value <= 30:
        raise ValueError("decoded dissolved oxygen is outside the BLE-9100 range")
    return value


class LoadCell:
    """HX711 adapter; calibration is explicit and automatic tare is disabled."""

    def __init__(self, config: dict):
        self.pins = config["pins_bcm"]
        self.calibration = None
        tolerance = config.get("load_cell_stability_tolerance_g")
        self.stability_tolerance_g = (
            float(tolerance)
            if isinstance(tolerance, (int, float)) and not isinstance(tolerance, bool) and tolerance > 0
            else None
        )
        calibration_file = config.get("calibration_file")
        if calibration_file:
            try:
                calibration = json.loads(Path(calibration_file).read_text(encoding="utf-8"))
                zero = float(calibration["zero_raw"])
                scale = float(calibration["counts_per_gram"])
                revision = calibration["revision"]
                if not math.isfinite(zero) or not math.isfinite(scale) or scale == 0:
                    raise ValueError
                if type(revision) is not int or revision < 1:
                    raise ValueError
                self.calibration = (zero, scale, revision)
            except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
                self.calibration = None
        try:
            from hx711 import HX711
        except ImportError as exc:
            raise HardwareUnavailable("Install the commissioned HX711 library for this Pi") from exc
        self.hx = HX711(dout_pin=self.pins["hx711_dout"], pd_sck_pin=self.pins["hx711_sck"], channel="A", gain=128)
        self.hx.reset()

    def read(self, samples: int = 7) -> Reading:
        try:
            readings = [float(value) for value in self.hx.get_raw_data(samples)]
            raw = float(median(readings))
            if not math.isfinite(raw):
                raise ValueError("non-finite HX711 result")
            if self.calibration is None:
                return Reading(None, "uncalibrated", time.monotonic())
            zero, scale, _revision = self.calibration
            spread_g = (max(readings) - min(readings)) / abs(scale)
            weight = (raw - zero) / scale
            if not math.isfinite(weight) or weight < -1000:
                raise ValueError("implausible calibrated load-cell reading")
            if self.stability_tolerance_g is None:
                return Reading(max(0.0, weight), "uncalibrated", time.monotonic())
            if spread_g > self.stability_tolerance_g:
                return Reading(None, "error", time.monotonic())
            return Reading(max(0.0, weight), "valid", time.monotonic())
        except Exception:
            return Reading(None, "error", time.monotonic())

    @property
    def calibration_revision(self) -> int | None:
        return self.calibration[2] if self.calibration else None


class DissolvedOxygen:
    """BLE-9100 reader using Bleak; no temperature/ORP/saturation are exposed."""

    def __init__(self, config: dict):
        self.settings = config.get("bluetooth_sensor") or {}
        self.last = Reading(None, "unavailable")

    async def read(self) -> Reading:
        if not self.settings.get("enabled", False):
            return Reading(None, "unavailable")
        try:
            from bleak import BleakClient, BleakScanner
        except ImportError:
            return Reading(None, "unavailable")

        service_uuid = self.settings.get("service_uuid", "0000ff01-0000-1000-8000-00805f9b34fb")
        characteristic_uuid = self.settings.get("characteristic_uuid", "0000ff02-0000-1000-8000-00805f9b34fb")
        wanted_name = self.settings.get("name")
        wanted_address = self.settings.get("address")
        timeout = min(max(float(self.settings.get("scan_seconds", 5)), 1), 15)
        try:
            found = await BleakScanner.discover(timeout=timeout, return_adv=True)
            device = None
            for candidate, advertisement in found.values():
                name = candidate.name or advertisement.local_name
                if wanted_address and candidate.address.lower() == wanted_address.lower():
                    device = candidate
                    break
                if not wanted_address and wanted_name and name == wanted_name:
                    device = candidate
                    break
            if device is None:
                return Reading(None, "unavailable")

            samples: list[float] = []
            async with BleakClient(device, timeout=10) as client:
                service = client.services.get_service(service_uuid)
                characteristic = service.get_characteristic(characteristic_uuid) if service else None
                if characteristic is None:
                    return Reading(None, "error")
                try:
                    raw = await client.read_gatt_char(characteristic)
                    samples.append(decode_ble9100(bytes(raw)))
                except Exception:
                    pass
                if not samples:
                    event = asyncio.Event()

                    def notification(_sender, data: bytearray) -> None:
                        try:
                            samples.append(decode_ble9100(bytes(data)))
                        except ValueError:
                            return
                        event.set()

                    await client.start_notify(characteristic, notification)
                    try:
                        await asyncio.wait_for(event.wait(), timeout=5)
                    finally:
                        await client.stop_notify(characteristic)
            if not samples:
                return Reading(None, "error")
            self.last = Reading(samples[-1], "valid", time.monotonic())
            if self.settings.get("calibration_verified") is not True:
                return Reading(self.last.value, "uncalibrated", self.last.acquired_monotonic)
            return self.last
        except asyncio.TimeoutError:
            return Reading(None, "unavailable")
        except Exception:
            return Reading(None, "unavailable")


class Sensors:
    def __init__(self, config: dict):
        self.pins = config["pins_bcm"]
        self.load_cell_error = False
        try:
            self.load_cell = LoadCell(config)
        except HardwareUnavailable:
            self.load_cell = None
            self.load_cell_error = True
        self.do_sensor = DissolvedOxygen(config)

    async def read(self) -> tuple[Reading, Reading]:
        feed = self.load_cell.read() if self.load_cell else Reading(None, "unavailable")
        dissolved_oxygen = await self.do_sensor.read()
        return feed, dissolved_oxygen

    def close(self) -> None:
        if not self.load_cell:
            return
        try:
            from RPi import GPIO
            GPIO.cleanup([self.pins["hx711_dout"], self.pins["hx711_sck"]])
        except Exception:
            pass


class Actuators:
    """Motor/relay adapter. It refuses GPIO unless the complete gate passes."""

    def __init__(self, config: dict):
        self.config = config
        self.enabled = False
        self.parts = []
        self.nozzles = {}
        self.swing = None
        self.blower = None
        if config.get("gpio_enabled") is True:
            from .safety import actuator_permission
            if not actuator_permission(config):
                raise HardwareUnavailable("GPIO requested without complete approved commissioning evidence")
            self._initialize()
            self.enabled = True

    def _initialize(self) -> None:
        try:
            import RPi.GPIO as GPIO
        except ImportError as exc:
            raise HardwareUnavailable("RPi.GPIO is available only on Raspberry Pi") from exc
        GPIO.setmode(GPIO.BCM)
        GPIO.setwarnings(False)
        pins = self.config["pins_bcm"]
        from .motors import BlowerRelay, DispensingMotor, SwingMotor
        try:
            self.nozzles[1] = DispensingMotor(1, pins)
            self.parts.append(self.nozzles[1])
            self.nozzles[2] = DispensingMotor(2, pins)
            self.parts.append(self.nozzles[2])
            self.swing = SwingMotor(pins)
            self.parts.append(self.swing)
            self.blower = BlowerRelay(
                pins["blower_relay"],
                self.config["dispersion"]["blower_relay_active_level"],
            )
            self.parts.append(self.blower)
            self.all_off()
        except Exception:
            self.close()
            raise

    def all_off(self) -> None:
        for part in reversed(self.parts):
            try:
                part.stop()
            except Exception:
                pass

    @staticmethod
    def _positive(settings: dict, key: str, maximum: float | None = None) -> float:
        value = settings.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            raise HardwareUnavailable(f"dispersion setting {key} is missing or invalid")
        if maximum is not None and value > maximum:
            raise HardwareUnavailable(f"dispersion setting {key} exceeds its approved limit")
        return float(value)

    def _settled_weight(self, load_cell: LoadCell, settings: dict) -> float:
        tolerance = self._positive(settings, "settle_tolerance_g")
        window = settings.get("settle_window_samples")
        timeout = self._positive(settings, "maximum_settling_seconds")
        if type(window) is not int or window < 3:
            raise HardwareUnavailable("settle_window_samples must be an integer of at least 3")
        deadline = time.monotonic() + timeout
        readings: list[float] = []
        while time.monotonic() < deadline:
            reading = load_cell.read()
            if reading.quality != "valid" or reading.value is None:
                readings.clear()
            else:
                readings.append(float(reading.value))
                readings = readings[-window:]
                if len(readings) == window and max(readings) - min(readings) <= tolerance:
                    return sum(readings) / len(readings)
            time.sleep(0.2)
        raise HardwareUnavailable("load cell did not reach a valid stable reading")

    def _dispense_one(self, nozzle: int, amount_g: float, load_cell: LoadCell,
                      settings: dict, not_after_monotonic: float | None = None,
                      on_start=None) -> float:
        mode_map = settings.get("mode_by_nozzle")
        modes = mode_map if isinstance(mode_map, dict) else {}
        mode = modes.get(str(nozzle))
        if mode not in ("direct_drop", "scatter"):
            raise HardwareUnavailable(f"dispersion.mode_by_nozzle.{nozzle} must be direct_drop or scatter")
        duties = settings.get("motor_pwm_duty_percent")
        duties = duties if isinstance(duties, dict) else {}
        duty = self._positive({"duty": duties.get(str(nozzle))}, "duty", 100)
        limits = settings.get("maximum_actuation_seconds")
        limits = limits if isinstance(limits, dict) else {}
        max_seconds = self._positive({"limit": limits.get(str(nozzle))}, "limit")
        capabilities = (self.config.get("physical_profile") or {}).get("nozzles", {})
        approved_ms = capabilities.get(str(nozzle), {}).get("max_actuation_ms") if isinstance(capabilities, dict) else None
        if type(approved_ms) is not int or approved_ms <= 0:
            raise HardwareUnavailable(f"nozzle {nozzle} has no approved actuation-time bound")
        max_seconds = min(max_seconds, approved_ms / 1000.0)
        swing_duty = swing_interval = None
        if mode == "scatter":
            swing_duty = self._positive(settings.get("swing", {}), "pwm_duty_percent", 100)
            swing_interval = self._positive(settings.get("swing", {}), "maximum_travel_seconds")

        before = self._settled_weight(load_cell, settings)
        if not_after_monotonic is not None and time.monotonic() >= not_after_monotonic:
            raise FeedStartExpired("feed start deadline expired while waiting for a stable baseline")
        if before < amount_g:
            raise HardwareUnavailable("current hopper stock is below the requested dose")

        if on_start is not None:
            on_start()
        motor = self.nozzles[nozzle]
        started = time.monotonic()
        leg_started = started
        direction = "forward"
        try:
            if mode == "scatter":
                self.blower.start()
                self.swing.drive(direction, swing_duty)
            motor.start(duty)
            while True:
                reading = load_cell.read()
                if reading.quality != "valid" or reading.value is None:
                    raise HardwareUnavailable("load-cell reading became invalid during dispensing")
                if before - float(reading.value) >= amount_g:
                    break
                now = time.monotonic()
                if now - started >= max_seconds:
                    raise HardwareUnavailable("maximum actuation time reached before requested mass was dispensed")
                if mode == "scatter" and now - leg_started >= swing_interval:
                    self.swing.stop()
                    time.sleep(0.15)
                    direction = "reverse" if direction == "forward" else "forward"
                    leg_started = time.monotonic()
                    self.swing.drive(direction, swing_duty)
                time.sleep(0.1)
        finally:
            # The wiring gives the dispensing drivers no active brake; stop all outputs
            # and leave the independent cutoff in control of any stalled hardware.
            try:
                motor.stop()
            finally:
                try:
                    self.swing.stop()
                finally:
                    self.blower.stop()

        after = self._settled_weight(load_cell, settings)
        measured = before - after
        if not math.isfinite(measured) or measured < 0:
            raise HardwareUnavailable("settled load-cell change is invalid")
        return measured

    def execute(self, targets: list[dict], load_cell: LoadCell,
                not_after_monotonic: float | None = None, on_start=None) -> list[dict]:
        """Run gram targets sequentially, choosing each nozzle's locally approved mode."""
        if not self.enabled:
            raise HardwareUnavailable("actuator GPIO is disabled by commissioning settings")
        if load_cell is None or load_cell.calibration is None or load_cell.stability_tolerance_g is None:
            raise HardwareUnavailable("a calibrated, stable load cell is required for feeding")
        if not isinstance(targets, list) or not 1 <= len(targets) <= 2:
            raise HardwareUnavailable("feed command must contain one or two nozzle targets")
        nozzles = [target.get("nozzle_number") for target in targets if isinstance(target, dict)]
        if len(nozzles) != len(targets) or any(type(n) is not int or n not in (1, 2) for n in nozzles):
            raise HardwareUnavailable("feed command contains an invalid nozzle target")
        if nozzles not in ([1], [2], [1, 2]):
            raise HardwareUnavailable("two-nozzle commands must run nozzle 1 before nozzle 2")

        settings = self.config.get("dispersion")
        if not isinstance(settings, dict):
            raise HardwareUnavailable("dispersion settings are not configured")
        # Validate every step before any actuator is energized.
        normalized: list[tuple[int, float]] = []
        modes = settings.get("mode_by_nozzle")
        duties = settings.get("motor_pwm_duty_percent")
        max_times = settings.get("maximum_actuation_seconds")
        for target in targets:
            dose = target.get("dose")
            if not isinstance(dose, dict) or dose.get("mode") != "grams":
                raise HardwareUnavailable("only calibrated gram doses are supported by this firmware")
            amount = dose.get("amount_g")
            if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(amount) or amount <= 0:
                raise HardwareUnavailable("requested gram dose must be finite and positive")
            nozzle = target["nozzle_number"]
            if not isinstance(modes, dict) or modes.get(str(nozzle)) not in ("direct_drop", "scatter"):
                raise HardwareUnavailable(f"dispersion mode is not configured for nozzle {nozzle}")
            if not isinstance(duties, dict):
                raise HardwareUnavailable("motor PWM settings are missing")
            self._positive({"value": duties.get(str(nozzle))}, "value", 100)
            if not isinstance(max_times, dict):
                raise HardwareUnavailable("maximum actuation settings are missing")
            self._positive({"value": max_times.get(str(nozzle))}, "value")
            normalized.append((nozzle, float(amount)))
        if any(modes.get(str(nozzle)) == "scatter" for nozzle, _amount in normalized):
            self._positive(settings.get("swing", {}), "pwm_duty_percent", 100)
            self._positive(settings.get("swing", {}), "maximum_travel_seconds")
            if settings.get("blower_relay_active_level") not in ("HIGH", "LOW"):
                raise HardwareUnavailable("blower relay polarity must be configured as HIGH or LOW")

        results = []
        for nozzle, amount in normalized:
            measured = self._dispense_one(nozzle, amount, load_cell, settings,
                                          not_after_monotonic, on_start)
            results.append({"nozzle_number": nozzle, "measured_dispensed_g": measured,
                            "measurement_quality": "valid"})
        return results

    def close(self) -> None:
        self.all_off()
        for part in reversed(self.parts):
            try:
                part.close()
            except Exception:
                pass
        self.parts.clear()
