"""Authenticated outbound v2 transport. Never writes directly to Supabase tables."""

from __future__ import annotations
import json
import urllib.error
import urllib.request
import uuid
from urllib.parse import urlparse


class WaitUnsupported(RuntimeError):
    """The deployed device API does not expose the optional wait route."""


class DeviceApiError(RuntimeError):
    def __init__(self, status: int):
        self.status = status
        super().__init__(f"device API returned HTTP {status}")


class DeviceClient:
    def __init__(self, config: dict, credential: str):
        project_url = str(config["supabase_url"]).rstrip("/")
        parsed = urlparse(project_url)
        if (parsed.scheme != "https" or not parsed.netloc or parsed.path
                or parsed.query or parsed.fragment or parsed.username or parsed.password):
            raise ValueError("Supabase project URL must be an HTTPS project origin")
        self.base = project_url + "/functions/v1/device-api/v2"
        self.key = config["supabase_publishable_key"]
        if not isinstance(self.key, str) or not self.key.strip():
            raise ValueError("Supabase publishable key is missing")
        self.key = self.key.strip()
        self.credential = credential.strip()
        if not self.credential:
            raise ValueError("device credential is empty")

    def post(self, route: str, body: dict, timeout: float = 20) -> dict:
        payload = json.dumps(body, separators=(",", ":"), allow_nan=False).encode()
        request_id = body["request_id"]
        request = urllib.request.Request(
            self.base + "/" + route,
            data=payload,
            headers={"Authorization": "Bearer " + self.credential,
                     "apikey": self.key, "Content-Type": "application/json",
                     "X-Protocol-Major": "2", "X-Request-Id": request_id},
            method="POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read(262145)
                if len(raw) > 262144:
                    raise ValueError("device API response exceeds the supported size")
                result = json.loads(raw)
        except urllib.error.HTTPError as exc:
            # Do not include request headers, response bodies or credentials in logs.
            if route == "wait" and exc.code == 404:
                raise WaitUnsupported("device API wait route is not deployed") from None
            raise DeviceApiError(exc.code) from None
        if not isinstance(result, dict):
            raise ValueError("device API response is not an object")
        return result

    def sync(self, body: dict) -> dict:
        if not body.get("request_id"):
            raise ValueError("sync request_id is required")
        return self.post("sync", body)

    def wait(self, seen_work_token: str | None) -> dict:
        if seen_work_token is not None and (not isinstance(seen_work_token, str) or len(seen_work_token) > 128):
            raise ValueError("wait token is malformed")
        request = {"protocol_major": 2, "request_id": str(uuid.uuid4()),
                   "seen_work_token": seen_work_token}
        result = self.post("wait", request, timeout=25)
        if (result.get("protocol_major") != 2 or result.get("request_id") != request["request_id"]
                or not isinstance(result.get("work_token"), str)
                or len(result["work_token"]) > 128 or type(result.get("changed")) is not bool):
            raise ValueError("device API wait response does not match its request")
        return result
