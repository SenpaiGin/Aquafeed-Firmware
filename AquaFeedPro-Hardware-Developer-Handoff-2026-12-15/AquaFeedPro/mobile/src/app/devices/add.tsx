import { router, useFocusEffect } from "expo-router";
import { useCallback, useRef, useState } from "react";
import {
  AppPage,
  BentoCard,
  Button,
  Notice,
  ScreenHeader,
  TextField,
} from "@/components/app-shell";
import { useDeviceAccess } from "@/lib/device-access";
import { validDeviceLogin } from "@/lib/device-access-state";

export default function AddDeviceScreen() {
  const { installationId } = useDeviceAccess();
  return <DeviceLogin key={installationId} />;
}

function DeviceLogin() {
  const { connectDevice, selectDevice, installationId } = useDeviceAccess();
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const generation = useRef(0);
  const pending = useRef(false);
  useFocusEffect(
    useCallback(
      () => () => {
        generation.current++;
        setPassword("");
      },
      [],
    ),
  );
  async function submit() {
    if (pending.current || !installationId) return;
    if (!validDeviceLogin(name, password)) {
      setError("Check your device name and password.");
      return;
    }
    const current = generation.current;
    pending.current = true;
    setBusy(true);
    setError("");
    try {
      const device = await connectDevice({
        device_name: name.trim(),
        password,
      });
      if (current !== generation.current) return;
      setPassword("");
      await selectDevice(device.deviceId);
      if (current === generation.current) router.replace("/");
    } catch (reason) {
      if (current === generation.current)
        setError(
          reason instanceof Error
            ? reason.message
            : "Could not connect. Try again.",
        );
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }
  return (
    <AppPage>
      <ScreenHeader
        title="Connect your feeder"
        back={{ label: "Back to Settings", fallback: "/device" }}
      />
      <BentoCard>
        <TextField
          label="Device name"
          placeholder="AquaFeed-001"
          value={name}
          onChangeText={setName}
          autoCapitalize="none"
          autoCorrect={false}
          disabled={busy}
        />
        <TextField
          label="Password"
          value={password}
          onChangeText={setPassword}
          secureTextEntry
          autoCapitalize="none"
          autoCorrect={false}
          disabled={busy}
          onSubmitEditing={() => void submit()}
        />
        {error ? <Notice tone="error">{error}</Notice> : null}
        <Button
          loading={busy}
          disabled={busy || !installationId || !name.trim() || !password}
          onPress={() => void submit()}
        >
          Connect device
        </Button>
      </BentoCard>
    </AppPage>
  );
}
