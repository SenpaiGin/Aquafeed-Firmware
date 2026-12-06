"""AquaFeedPro monitoring and device-API sync process."""

from __future__ import annotations

import asyncio
import json
import os
import signal
import stat
import sys
from pathlib import Path

from .client import DeviceClient
from .feeding import process_manual_command
from .hardware import Actuators, Sensors
from .journal import Journal
from .safety import SafetyError, validate_commissioning
from .telemetry import apply_acknowledgements, sample_payload, sync_payload


def load_config() -> dict:
    path = Path(os.environ.get("AQUAFEED_CONFIG", "/etc/aquafeed/config.json"))
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"cannot read configuration {path}") from exc
    if not isinstance(value, dict):
        raise RuntimeError("configuration root must be a JSON object")
    return value


def read_credential(config: dict) -> str | None:
    path = config.get("credential_file")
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
            journal.db.close()
        print(f"AquaFeedPro startup failed ({type(exc).__name__}); outputs remain off", file=sys.stderr)
        return 2

    try:
        validate_commissioning(config)
        print("AquaFeedPro: commissioned local feed profile loaded; command-specific checks still apply")
    except SafetyError as exc:
        print(f"AquaFeedPro: feeding disabled: {exc}")
    if sensors.load_cell_error:
        print("AquaFeedPro: HX711 library unavailable; feed inventory will be reported unavailable")

    client = None
    try:
        credential = read_credential(config)
        if credential and config.get("supabase_url") and config.get("supabase_publishable_key"):
            client = DeviceClient(config, credential)
        else:
            print("AquaFeedPro: API sync disabled until project settings and private device credential are installed")
    except Exception as exc:
        print(f"AquaFeedPro: API sync disabled ({type(exc).__name__})", file=sys.stderr)

    interval = max(5.0, min(float(config.get("sample_interval_seconds", 30)), 3600.0))
    stopping = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stopping.set)
        except NotImplementedError:
            pass

    print(f"AquaFeedPro boot={journal.boot_id}; sampling every {interval:g}s; outputs off")
    try:
        while not stopping.is_set():
            feed, dissolved_oxygen = await sensors.read()
            sequence, sample = sample_payload(
                config, journal, feed, dissolved_oxygen,
                sensors.load_cell.calibration_revision if sensors.load_cell else None,
            )
            do_local = "unavailable" if dissolved_oxygen.value is None else f"{dissolved_oxygen.value:.2f} mg/L"
            feed_local = "unavailable" if feed.value is None else f"{feed.value:.1f} g"
            print(f"sample={sequence} DO={do_local}({dissolved_oxygen.quality}) "
                  f"hopper={feed_local}({feed.quality}) telemetry_feed={sample['feed_quality']}")
            if client:
                try:
                    body = journal.pending_sync()
                    if body is None:
                        body = sync_payload(config, journal, sample)
                        journal.enqueue_sync(body)
                    response = client.sync(body)
                    apply_acknowledgements(journal, response, body)
                    journal.complete_sync(body["request_id"])
                    if response.get("command"):
                        if process_manual_command(
                            response["command"], body["request_id"], config,
                            journal, actuators, sensors,
                        ):
                            # Upload the newly journaled run events promptly. The
                            # sequence ID journal prevents a replay from actuating twice.
                            continue
                except Exception as exc:
                    print(f"AquaFeedPro: sync deferred ({type(exc).__name__})", file=sys.stderr)
            try:
                await asyncio.wait_for(stopping.wait(), timeout=interval)
            except asyncio.TimeoutError:
                pass
    finally:
        actuators.close()
        sensors.close()
        journal.db.close()
        print("AquaFeedPro stopped; actuator outputs off")
    return 0


def main() -> int:
    try:
        return asyncio.run(run())
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
