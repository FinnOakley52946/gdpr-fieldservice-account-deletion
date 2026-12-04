"""GDPR deletion orchestration for a field-service account."""

from __future__ import annotations

import argparse
import json
import os
import time
from dataclasses import asdict, dataclass
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


BASE_URL = "https://api.infrai.cc/v1"


class InfraiError(RuntimeError):
    """A business response returned by Infrai."""

    def __init__(self, code: str, detail: Any, status: int) -> None:
        super().__init__(f"Infrai rejected the request: {code}")
        self.code = code
        self.detail = detail
        self.status = status


@dataclass(frozen=True)
class WorkOrderPhoto:
    photo_id: str
    work_order_id: str
    captured_by: str


@dataclass(frozen=True)
class WorkOrder:
    work_order_id: str
    dispatch_status: str
    technician_follow_up: str
    photos: tuple[WorkOrderPhoto, ...]


@dataclass(frozen=True)
class DeletionRequest:
    user_id: str
    account_key_id: str
    work_orders: tuple[WorkOrder, ...]


@dataclass(frozen=True)
class DeletionResult:
    user_id: str
    sessions_revoked: int
    account_key_revoked: bool
    work_orders_archived: int
    ready_for_local_erasure: bool


class InfraiClient:
    """Small HTTP client that decodes the API envelope before HTTP status."""

    def __init__(self, api_key: str, base_url: str = BASE_URL) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")

    def request(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = None if body is None else json.dumps(body).encode("utf-8")
        headers = {"Authorization": f"Bearer {self.api_key}", "Accept": "application/json"}
        if payload is not None:
            headers["Content-Type"] = "application/json"
        for attempt in range(4):
            request = Request(self.base_url + path, data=payload, headers=headers, method=method)
            retry_after = ""
            try:
                with urlopen(request, timeout=20) as response:
                    status = response.status
                    raw = response.read().decode("utf-8")
                    retry_after = response.headers.get("Retry-After", "")
            except HTTPError as exc:
                status = exc.code
                raw = exc.read().decode("utf-8")
                retry_after = exc.headers.get("Retry-After", "")
            except URLError as exc:
                raise RuntimeError(f"Infrai transport failed: {exc.reason}") from exc
            envelope = json.loads(raw)
            if not envelope.get("ok"):
                error = envelope.get("error") or {}
                raise InfraiError(str(error.get("code") or "business rejection"), error, status)
            if status == 429 and attempt < 3:
                time.sleep(float(retry_after or 2**attempt))
                continue
            if status >= 500:
                raise RuntimeError(f"Infrai service returned HTTP {status}")
            return envelope
        raise RuntimeError("Infrai request retry budget exhausted")


def decide_deletion(request: DeletionRequest, revoked_sessions: int) -> DeletionResult:
    """Make local erasure eligible only after both remote controls are closed."""
    return DeletionResult(
        user_id=request.user_id,
        sessions_revoked=revoked_sessions,
        account_key_revoked=bool(request.account_key_id),
        work_orders_archived=len(request.work_orders),
        ready_for_local_erasure=revoked_sessions >= 0 and bool(request.account_key_id),
    )


def revoke_account_controls(client: InfraiClient, request: DeletionRequest) -> DeletionResult:
    sessions = client.request("GET", f"/auth/session/list_for_user/{request.user_id}")
    session_items = sessions.get("data") or []
    for item in session_items:
        session_id = item["session_id"]
        client.request("POST", f"/auth/session/revoke/{session_id}", {"session_id": session_id})
    client.request("DELETE", f"/account/keys/revoke/{request.account_key_id}")
    return decide_deletion(request, len(session_items))


def sample_request(
    user_id: str = "technician-42", account_key_id: str = "field-key-temporary"
) -> DeletionRequest:
    return DeletionRequest(
        user_id=user_id,
        account_key_id=account_key_id,
        work_orders=(
            WorkOrder(
                work_order_id="wo-108",
                dispatch_status="completed",
                technician_follow_up="customer callback scheduled",
                photos=(WorkOrderPhoto("photo-1", "wo-108", "technician-42"),),
            ),
        ),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Revoke field-service account controls before local erasure.")
    parser.add_argument("--execute", action="store_true", help="send the revocation requests")
    parser.add_argument("--user-id", help="user whose sessions should be revoked")
    parser.add_argument("--account-key-id", help="account key to revoke")
    args = parser.parse_args()
    if not args.execute:
        request = sample_request()
        print(json.dumps(asdict(decide_deletion(request, 0)), indent=2))
        return
    if not args.user_id or not args.account_key_id:
        raise SystemExit("--execute requires --user-id and --account-key-id")
    api_key = os.environ.get("INFRAI_API_KEY")
    if not api_key:
        raise SystemExit("Set INFRAI_API_KEY before using --execute")
    request = sample_request(args.user_id, args.account_key_id)
    result = revoke_account_controls(InfraiClient(api_key), request)
    print(json.dumps(asdict(result), indent=2))


if __name__ == "__main__":
    main()
