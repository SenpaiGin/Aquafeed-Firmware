# Simulator 2222 with PR #97

The [bundled Python simulator](../AquaFeedPro/supabase/scripts/art31_simulator.py) and [repository launcher](../AquaFeedPro/supabase/scripts/run-demo.ps1) come from PR #97 at `56d5b422`. This folder's launcher selects independent telemetry and the live simulator 2222 profile (revision 6). The data is synthetic and the simulator has no GPIO integration.

## Connect the Android app

If the owner already runs this simulator, skip the launcher. Open **Settings > Feeders > Add** in the PR #97 app. Enter **AquaFeed-001** and the private password supplied by the owner. Tap **Connect device**. The shared display label may read **Dev 1**. Check the latest contact and reading times.

The phone password cannot start the simulator. The launcher uses the machine credential and the existing SQLite journal. Keep both outside the handoff. See [device login and recovery](../AquaFeedPro/docs/DEVICE-LOGIN.md).

## Run an offline check first

Install Python 3.14, which the PR's CI uses, and make `python` available in PowerShell. On Windows install timezone data with `python -m pip install tzdata` if needed for schedule checks. From this folder run:

```powershell
python ../AquaFeedPro/supabase/scripts/art31_simulator.py --self-test
python ../AquaFeedPro/supabase/tests/backend_metric_simulator_check.py
python ../AquaFeedPro/supabase/tests/backend_reporting_simulator_check.py
```

## Connect to the development simulator

1. Obtain the current `device-22222222-2222-4222-8222-222222222222-credential.json` from the owner and keep it outside the packet. Use the owner's environment file with `EXPO_PUBLIC_SUPABASE_URL` and `EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY`. See [the variable template](../AquaFeedPro/mobile/.env.example). The verified development host is `https://giilhohmrytpgyeyysir.supabase.co`.
2. Stop the previous simulator instance for 2222. Use the directory holding the authoritative `demo-22222222-2222-4222-8222-222222222222.sqlite3`; the owner laptop normally uses `$env:USERPROFILE/.aquafeedpro`. Keep the existing journal and its state. A fresh journal for an existing shared device can lose occurrence and command replay evidence. Ask the owner which journal to continue if there are multiple copies.
3. From this folder, substituting your actual credential and environment paths, run:

```powershell
.\run-demo.ps1 -SecretsDir 'C:\private\aquafeed-secrets' -EnvFile 'C:\private\aquafeed.env' -JournalDir "$env:USERPROFILE\.aquafeedpro"
```

Stop with Ctrl+C. With the current development credential the launcher can update simulated telemetry, apply queued configuration and process pending simulated work. Confirm fixture ownership and pending work before starting. This launch has no bulk backfill option. To test a deliberate sensor failure on an approved fixture, pass `-TelemetryScenario do-unavailable`.

For Windows PowerShell policy issues, use a process-only invocation:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\run-demo.ps1 -SecretsDir 'C:\private\aquafeed-secrets' -EnvFile 'C:\private\aquafeed.env' -JournalDir "$env:USERPROFILE\.aquafeedpro"
```

A missing journal or credential is a local setup issue. An authentication failure calls for verifying the owner-issued credential. A capability mismatch calls for checking the target and approved profile revision. Preserve the journal through retries. At this PR pin the simulator sends paired synthetic observations on sync even when it acknowledges an oxygen interval. Use the simulator for protocol and ACK verification. Verify actual time-based reporting on the Pi.
