# AquaFeed Pro mobile app

The Git repository root is the parent `AquaFeedPro/` directory; this folder is the Expo application. See the [repository README](../README.md) for setup, environment boundaries, and platform status. The shared protocol baseline and exact validator commands are in [`contracts/README.md`](../contracts/README.md).

## Install and start

This checkout targets Expo SDK 58. Use Expo Go for SDK 58 on the physical Android
test phone. The SDK upgrade also requires rebuilding any existing development
client before using it with this checkout.

From this directory, install the committed dependency graph and open Expo Go:

```powershell
npm.cmd ci
npm.cmd run start -- --go
```

On other platforms, use the same commands with `npm` instead of `npm.cmd`.

## Checks

```powershell
npm.cmd run format:check
npm.cmd run lint
npm.cmd run typecheck
```

Use `npm` in place of `npm.cmd` outside Windows. TypeScript loads Expo's `expo/types` declarations directly, so typechecking does not depend on the ignored, generated `expo-env.d.ts` file. CI runs these checks on pull requests and pushes to `main`.

## Local Android preview delivery for PR #79

Once mobile, backend, simulator, and contract CI pass, the
`android-preview-ready` job publishes the tested merge commit. The Windows
task checks open, ready, same-repository PRs from the repository owner and
builds that exact commit locally. It saves the signed APK to the configured
output directory. Run `scripts/sync-preview-apks.ps1 -CheckOnly` with the
task's state and output directories to check eligibility.

The task uses Node, Python, GitHub CLI, and the Android SDK. Its state
directory contains the reference APK configuration, the matching Metro
asset hashes, and Android signing credentials protected by Windows for the
task's account. It reuses the verified native shell when only JavaScript or
development files change and the packaged assets match. Native or asset
changes take the Gradle release path. The latest run writes to
`last-run.log` in the state directory.
