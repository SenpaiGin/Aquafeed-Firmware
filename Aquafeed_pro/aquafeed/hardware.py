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
        self.hx = HX711(dout_pin=pins["hx711_dout"], pd_sck_pin=pins["hx711_sck"], channel="A", gain=128)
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

        characteristic = self.settings.get("characteristic_uuid", "0000ff02-0000-1000-8000-00805f9b34fb")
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
            self.parts = [DispensingMotor(1, pins), DispensingMotor(2, pins),
                          SwingMotor(pins), BlowerRelay(pins["blower_relay"], self.config["physical_profile"]["blower_relay_active_level"])]
            self.all_off()
        except Exception:
            self.all_off()
            raise

    def all_off(self) -> None:
        for part in reversed(self.parts):
            try:
                part.stop()
            except Exception:
                pass

    def execute(self, targets: list[dict]) -> None:
        raise HardwareUnavailable("feed command execution needs a commissioned dose/settling profile and verified independent stop")

    def close(self) -> None:
        self.all_off()
        for part in reversed(self.parts):
            try:
                part.close()
            except Exception:
                pass
        self.parts.clear()
