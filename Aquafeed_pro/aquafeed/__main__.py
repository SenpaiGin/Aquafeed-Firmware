"""AquaFeedPro monitoring and device-API sync process."""

from __future__ import annotations

import asyncio
import json
import os
import signal
import stat
import sys
import time
from pathlib import Path
import uuid

from .client import DeviceApiError, DeviceClient, WaitUnsupported
from .feeding import process_manual_command
from .hardware import Actuators, Sensors
from .journal import Journal
from .safety import SafetyError, validate_commissioning
from .telemetry import (
    apply_acknowledgements,
    apply_desired_configuration,
    metric_observation,
    metric_sync_payload,
    sample_payload,
    sync_payload,
)


def load_config() -> dict:
    path = Path(os.environ.get("AQUAFEED_CONFIG", "/etc/aquafeed/config.json"))
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"cannot read configuration {path}") from exc
    if not isinstance(value, dict):
        raise RuntimeError("configuration root must be a JSON object")
    value["supabase_url"] = os.environ.get("AQUAFEED_SUPABASE_URL", value.get("supabase_url", ""))
    value["supabase_publishable_key"] = os.environ.get(
        "AQUAFEED_SUPABASE_PUBLISHABLE_KEY", value.get("supabase_publishable_key", ""))
    return value


def read_credential(config: dict) -> str | None:
    path = config.get("credential_file")
    path = os.environ.get("AQUAFEED_DEVICE_CREDENTIAL_FILE", path)
    if not path:
        return None
    try:
        info = Path(path).stat()
        if info.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
            raise RuntimeError("device credential file must not be accessible by group or other users")
        secret = Path(path).read_text(encoding="utf-8").strip()
        return secret or None
    except FileNotFoundError:
        return None


async def run() -> int:
    actuators = None
    sensors = None
    journal = None
    try:
        config = load_config()
        data_dir = Path(config.get("data_dir", "/var/lib/aquafeed"))
        journal = Journal(str(data_dir / "journal.sqlite3"))
        actuators = Actuators(config)
        actuators.all_off()
        sensors = Sensors(config)
    except Exception as exc:
        if actuators is not None:
            actuators.close()
        if sensors is not None:
            sensors.close()
        if journal is not None:
            journal.close()
        print(f"AquaFeedPro startup failed ({type(exc).__name__}); outputs remain off", file=sys.stderr)
        return 2

    try:
        validate_commissioning(config)
        print("AquaFeedPro: commissioned local feed profile loaded; command-specific checks still apply")
    except SafetyError as exc:
        print(f"AquaFeedPro: feeding disabled: {exc}")
    if sensors.load_cell_error:
        print("AquaFeedPro: HX711 library unavailable; feed inventory will be reported unavailable")
    if sensors.do_sensor.settings.get("enabled"):
        print("AquaFeedPro: DO returns unavailable; no instrument-specific Bluetooth protocol has been verified")

    client = None
    identity_ready = False
    try:
        credential = read_credential(config)
        try:
            uuid.UUID(str(config.get("device_id", "")))
            identity_ready = True
        except (ValueError, TypeError, AttributeError):
            identity_ready = False
        # device-api derives the feeder identity from its private machine
        # credential. The UUID is not part of the sync URL or request body.
        # Keep local UUID validation for command admission and commissioning,
        # but allow an authenticated telemetry-only connection without it.
        capability_revision_ready = (type(config.get("capabilities_revision")) is int
                                     and config["capabilities_revision"] > 0)
        if (credential and config.get("supabase_url") and config.get("supabase_publishable_key")
                and capability_revision_ready):
            client = DeviceClient(config, credential)
        else:
            missing = []
            if not credential:
                missing.append("private machine credential")
            if not config.get("supabase_url") or not config.get("supabase_publishable_key"):
                missing.append("Supabase project settings")
            if not capability_revision_ready:
                missing.append("owner-approved capability revision")
            print("AquaFeedPro: API sync disabled until " + " and ".join(missing) + " are installed")
        if client and not identity_ready:
            print("AquaFeedPro: telemetry sync can connect; feed commands remain disabled until the local device UUID is installed")
    except Exception as exc:
        print(f"AquaFeedPro: API sync disabled ({type(exc).__name__})", file=sys.stderr)

    interval = max(5.0, min(float(config.get("sample_interval_seconds", 30)), 3600.0))
    stopping = asyncio.Event()
    wake_sync = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stopping.set)
        except NotImplementedError:
            pass

    metric_mode = config.get("independent_telemetry_v1") is True
    _applied_snapshot, config_state = journal.load_configuration()
    oxygen_interval = config_state.get("oxygen_report_interval_seconds")
    do_interval = oxygen_interval if type(oxygen_interval) is int else interval
    next_do = 0.0
    next_sync = 0.0

    async def wait_worker() -> None:
        if client is None:
            return
        backoff = 2.0
        while not stopping.is_set():
            try:
                response = await asyncio.to_thread(client.wait, journal.get_meta("seen_work_token"))
                journal.set_meta("seen_work_token", response["work_token"])
                backoff = 2.0
                if response["changed"]:
                    wake_sync.set()
            except WaitUnsupported:
                print("AquaFeedPro: wait route unavailable; using timed sync fallback")
                return
            except Exception as exc:
                message = str(exc) if isinstance(exc, DeviceApiError) else type(exc).__name__
                print(f"AquaFeedPro: wait deferred ({message})", file=sys.stderr)
                try:
                    await asyncio.wait_for(stopping.wait(), timeout=backoff)
                except asyncio.TimeoutError:
                    pass
                backoff = min(backoff * 2.0, 60.0)

    wait_task = asyncio.create_task(wait_worker()) if client else None
    print(f"AquaFeedPro boot={journal.boot_id}; sampling every {interval:g}s; outputs off; "
          f"telemetry={'metric 2.8' if metric_mode else 'legacy-compatible'}")
    try:
        while not stopping.is_set():
            feed = await asyncio.to_thread(sensors.read_feed)
            sequence = journal.live_sequence() if metric_mode else None
            current_metrics: dict[str, dict] = {}
            if metric_mode:
                current_metrics["feed"] = metric_observation(
                    config, journal, "feed", feed, sequence,
                    sensors.load_cell.calibration_revision if sensors.load_cell else None)
            dissolved_oxygen = None
            if time.monotonic() >= next_do:
                if sensors.do_sensor.settings.get("enabled"):
                    dissolved_oxygen = await sensors.read_do()
                elif not metric_mode:
                    dissolved_oxygen = await sensors.read_do()
                next_do = time.monotonic() + do_interval
                if metric_mode and dissolved_oxygen is not None:
                    current_metrics["do"] = metric_observation(config, journal, "do", dissolved_oxygen, sequence)
            sample = None
            if not metric_mode:
                if dissolved_oxygen is None:
                    dissolved_oxygen = await sensors.read_do()
                sequence, sample = sample_payload(
                    config, journal, feed, dissolved_oxygen,
                    sensors.load_cell.calibration_revision if sensors.load_cell else None,
                    sequence=sequence)
            do_local = "not sampled" if dissolved_oxygen is None else (
                "unavailable" if dissolved_oxygen.value is None else f"{dissolved_oxygen.value:.2f} mg/L")
            feed_local = "unavailable" if feed.value is None else f"{feed.value:.1f} g"
            print(f"sample={sequence} DO={do_local} "
                  f"hopper={feed_local}({feed.quality})")
            should_sync = client and (time.monotonic() >= next_sync or wake_sync.is_set())
            if should_sync:
                wake_sync.clear()
                try:
                    body = journal.pending_sync()
                    if body is None:
                        body = metric_sync_payload(config, journal, current_metrics) if metric_mode else sync_payload(config, journal, sample)
                        journal.enqueue_sync(body)
                    response = await asyncio.to_thread(client.sync, body)
                    apply_acknowledgements(journal, response, body)
                    journal.complete_sync(body["request_id"])
                    print("AquaFeedPro: sync acknowledged "
                          f"request={body['request_id']} "
                          f"metrics={len(response.get('acknowledged_metrics', []))} "
                          f"samples={len(response.get('acknowledged_samples', []))} "
                          f"events={len(response.get('acknowledged_events', []))}")
                    configuration_changed = False
                    if response.get("desired_configuration") is not None:
                        applied = apply_desired_configuration(journal, response["desired_configuration"])
                        if applied:
                            _snapshot, config_state = journal.load_configuration()
                            oxygen_interval = config_state.get("oxygen_report_interval_seconds")
                            do_interval = oxygen_interval if type(oxygen_interval) is int else interval
                            next_do = min(next_do, time.monotonic())
                            next_sync = 0.0
                            configuration_changed = True
                            print("AquaFeedPro: desired configuration applied and journaled")
                        else:
                            print("AquaFeedPro: desired configuration rejected; schedules are not enabled")
                    delay_ms = response.get("next_sync_after_ms")
                    if type(delay_ms) is int and delay_ms > 0:
                        next_sync = time.monotonic() + min(max(delay_ms / 1000.0, 1.0), 3600.0)
                    else:
                        next_sync = time.monotonic() + interval
                    if configuration_changed:
                        next_sync = 0.0
                    if response.get("command"):
                        if not identity_ready:
                            print("AquaFeedPro: feed command held; local device UUID is required to verify command identity")
                        elif process_manual_command(
                                response["command"], body["request_id"], config,
                                journal, actuators, sensors,
                        ):
                            # Upload the newly journaled run events promptly. The
                            # sequence ID journal prevents a replay from actuating twice.
                            next_sync = 0.0
                            continue
                except Exception as exc:
                    # A NameError identifies a missing Python symbol and does not
                    # contain request data or credentials; include its message so
                    # an installation can report the actionable source of failure.
                    message = (str(exc) if isinstance(exc, (DeviceApiError, NameError))
                               else type(exc).__name__)
                    print(f"AquaFeedPro: sync deferred ({message})", file=sys.stderr)
                    next_sync = time.monotonic() + interval
            timeout = max(0.1, min(interval, next_sync - time.monotonic()) if next_sync > time.monotonic() else interval)
            stop_task = asyncio.create_task(stopping.wait())
            wake_task = asyncio.create_task(wake_sync.wait())
            done, pending = await asyncio.wait((stop_task, wake_task), timeout=timeout,
                                                return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
    finally:
        if wait_task:
            wait_task.cancel()
        actuators.close()
        sensors.close()
        journal.close()
        print("AquaFeedPro stopped; actuator outputs off")
    return 0


def main() -> int:
    try:
        return asyncio.run(run())
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
