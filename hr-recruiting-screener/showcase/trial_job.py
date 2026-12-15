import secrets
import time

from fastapi.testclient import TestClient
from showcase.worker import create_app


def trial(marker, runner, on_error=None, checkpoint=None, *, payload=None, dual=False):
    key = secrets.token_hex(32)
    headers = {"Authorization":"Bearer "+key, "X-Client":secrets.token_hex(32)}
    with TestClient(create_app(key, runner, on_error=on_error, checkpoint=checkpoint, dual=dual), headers=headers) as client:
        # Atomic across processes. Never automatically retry a partially billed job.
        marker.touch(mode=0o600, exist_ok=False)
        response = client.post("/public/jobs", json={"sample":1} if payload is None else payload)
        response.raise_for_status()
        ticket = response.json()["ticket"]
        previous = None
        while True:
            response = client.post("/public/status", json={"ticket":ticket})
            response.raise_for_status()
            body = response.json()
            state = body["state"]
            stage = body.get("stage",state)
            if stage != previous:
                print(stage,flush=True)
                previous = stage
            if state=="failed":
                raise SystemExit("평가 미완료 · 중복 과금을 막기 위해 이 작업을 다시 제출하지 않습니다.")
            if state=="done":
                return body["result"]
            time.sleep(2)
