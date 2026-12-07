import os
import sys
import json
import time
import socket
import sqlite3
import tempfile
import subprocess

from pathlib import Path
from uuid import uuid4
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor

import httpx


ROOT = Path(__file__).resolve().parents[2]

QUESTION = "내일 운동 루틴 추천해줘"


def find_port():

    with socket.socket() as sock:

        sock.bind(("127.0.0.1", 0))

        return sock.getsockname()[1]


def wait_until(condition, timeout=15):

    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:

        if condition():
            return

        time.sleep(0.1)

    raise AssertionError("Condition timeout")


def read_events(response):

    event = None

    for line in response.iter_lines():

        if line.startswith("event: "):
            event = line[7:]

        elif line.startswith("data: "):

            yield event, json.loads(line[6:])


def main():

    os.chdir(ROOT)

    directory = Path(
        tempfile.mkdtemp(
            prefix="step28-fault-",
            dir=ROOT / "data",
        )
    )

    database = directory / "fault_test.db"
    logfile = directory / "server.log"

    port = find_port()

    origin = f"http://127.0.0.1:{port}"
    base = f"{origin}/api/v1/chat"

    env = os.environ.copy()

    env.update({
        "APP_ENV": "local",
        "USE_MOCK_API": "true",
        "USE_MOCK_LLM": "true",
        "USE_MCP_TOOLS": "true",
        "USE_PERSISTENT_SESSIONS": "true",
        "USE_USAGE_LIMITS": "true",
        "USE_IDEMPOTENCY": "true",
        "SESSION_DATABASE_PATH": str(database),
    })

    process = None
    results = []

    def passed(name):

        results.append(name)

        print(name + ": PASSED", flush=True)

    def stop_server(force=False):

        nonlocal process

        if process is None:
            return

        if process.poll() is None:

            if force:
                process.kill()
            else:
                process.terminate()

            try:
                process.wait(timeout=10)

            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)

        process = None

    def start_server():

        nonlocal process

        with logfile.open("a") as log:

            process = subprocess.Popen(
                [
                    sys.executable,
                    str(
                        ROOT / "tests/manual/fault_test_server.py"
                    ),
                    str(port),
                ],
                cwd=ROOT,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )

        def ready():

            if process.poll() is not None:

                raise RuntimeError(
                    f"Server exited. See {logfile}"
                )

            try:

                response = httpx.get(
                    f"{base}/usage",
                    timeout=1,
                )

                return response.status_code == 200

            except httpx.HTTPError:

                return False

        wait_until(ready, timeout=20)

    def request(key, message=QUESTION):

        return httpx.post(
            base,
            headers={"Idempotency-Key": key},
            json={
                "message": message,
                "session_id": None,
            },
            timeout=15,
        )

    def usage():

        response = httpx.get(
            f"{base}/usage",
            timeout=5,
        )

        response.raise_for_status()

        return response.json()

    def request_state(key):

        # 서버 DB는 읽기 전용으로 조회
        with closing(sqlite3.connect(
            database.as_uri() + "?mode=ro",
            uri=True,
            timeout=5,
        )) as conn:

            row = conn.execute(
                """
                SELECT status
                FROM chat_idempotency_requests
                WHERE idempotency_key = ?
                """,
                (key,),
            ).fetchone()

            return row[0] if row else None

    def message_count():

        with closing(sqlite3.connect(
            database.as_uri() + "?mode=ro",
            uri=True,
        )) as conn:

            return conn.execute(
                "SELECT COUNT(*) FROM chat_messages"
            ).fetchone()[0]

    try:

        start_server()

        assert usage()["used"] == 0
        assert usage()["reserved"] == 0

        passed("Isolated Test Server")

        # 1. 동일 키 동시 HTTP 요청
        key = str(uuid4())

        with ThreadPoolExecutor(max_workers=2) as pool:

            first = pool.submit(request, key)

            wait_until(
                lambda: (
                    request_state(key) == "processing"
                    and usage()["reserved"] == 1
                )
            )

            duplicate = request(key)

            assert duplicate.status_code == 409

            assert duplicate.json()["detail"]["code"] == (
                "request_in_progress"
            )

            original = first.result()

        original.raise_for_status()

        saved_response = original.json()

        assert saved_response["success"] is True
        assert usage()["used"] == 1
        assert usage()["reserved"] == 0
        assert message_count() == 2

        passed("Concurrent HTTP Duplicate Protection")

        # 2. 완료 응답 재사용
        replay = request(key)

        assert replay.json() == saved_response
        assert usage()["used"] == 1
        assert message_count() == 2

        passed("Completed Response Replay")

        # 3. 실제 SSE 연결 중단
        disconnect_key = str(uuid4())
        disconnect_message = "장애 검증용 부분 응답"

        with httpx.Client(timeout=10) as client:

            with client.stream(
                "POST",
                f"{base}/stream",
                headers={
                    "Idempotency-Key": disconnect_key,
                },
                json={
                    "message": disconnect_message,
                    "session_id": None,
                },
            ) as response:

                response.raise_for_status()

                received_delta = False

                for event, data in read_events(response):

                    if event == "delta":

                        received_delta = True

                        assert request_state(
                            disconnect_key
                        ) == "processing"

                        assert usage()["reserved"] == 1

                        # 스트리밍을 끝까지 소비하지 않고 종료
                        break

                assert received_delta

        wait_until(
            lambda: (
                request_state(disconnect_key) == "failed"
                and usage()["reserved"] == 0
            )
        )

        assert usage()["used"] == 1
        assert message_count() == 2

        passed("Real SSE Disconnect Cleanup")

        # 4. 실패한 요청을 REST로 재시도
        retry = request(
            disconnect_key,
            disconnect_message,
        )

        retry.raise_for_status()

        assert retry.json()["success"] is True
        assert usage()["used"] == 2
        assert message_count() == 4

        passed("Cross-Channel Retry After Disconnect")

        # 5. 부분 답변 이후 오류 이벤트 검증
        failure_key = str(uuid4())

        response = httpx.post(
            f"{base}/stream",
            headers={
                "Idempotency-Key": failure_key,
            },
            json={
                "message": "장애 검증용 오류 응답",
            },
            timeout=15,
        )

        response.raise_for_status()

        events = list(read_events(response))

        assert any(
            event == "delta"
            for event, _ in events
        )

        assert events[-1][0] == "error"

        assert events[-1][1]["code"] == (
            "partial_stream_failed"
        )

        assert events[-1][1]["retryable"] is True

        wait_until(
            lambda: (
                request_state(failure_key) == "failed"
                and usage()["reserved"] == 0
            )
        )

        assert usage()["used"] == 2
        assert message_count() == 4

        passed("Partial Stream Error Protection")

        # 6. 스트리밍 처리 중 서버 프로세스 강제 종료
        crash_key = str(uuid4())
        crash_message = "장애 검증용 부분 응답"

        with httpx.Client(timeout=10) as client:

            with client.stream(
                "POST",
                f"{base}/stream",
                headers={
                    "Idempotency-Key": crash_key,
                },
                json={
                    "message": crash_message,
                },
            ) as response:

                response.raise_for_status()

                received_delta = False

                for event, data in read_events(response):

                    if event == "delta":

                        received_delta = True

                        assert request_state(
                            crash_key
                        ) == "processing"

                        assert usage()["reserved"] == 1

                        # 이 스크립트가 생성한 서버만 종료
                        stop_server(force=True)

                        break

                assert received_delta

        assert request_state(crash_key) == "processing"
        assert message_count() == 4

        passed("Server Process Crash Simulation")

        # 7. 서버 재시작 및 미완료 요청 복구
        start_server()

        assert request_state(crash_key) == "failed"

        assert usage()["reserved"] == 0
        assert usage()["used"] == 2
        assert message_count() == 4

        passed("Crash Recovery")

        # 8. 서버 재시작 이후 완료 요청 복구
        replay = request(key)

        assert replay.json() == saved_response

        assert usage()["used"] == 2
        assert message_count() == 4

        passed("Completed Response Recovery After Restart")

        # 9. 강제 종료된 요청 재시도
        retry = request(
            crash_key,
            crash_message,
        )

        retry.raise_for_status()

        assert retry.json()["success"] is True

        assert usage()["used"] == 3
        assert usage()["reserved"] == 0
        assert message_count() == 6

        passed("Interrupted Request Retry")

        # 10. 최종 DB 무결성 및 상태 검사
        with closing(sqlite3.connect(
            database.as_uri() + "?mode=ro",
            uri=True,
        )) as conn:

            assert conn.execute(
                "PRAGMA integrity_check"
            ).fetchone()[0] == "ok"

            assert conn.execute(
                "PRAGMA user_version"
            ).fetchone()[0] == 3

            assert not conn.execute(
                "PRAGMA foreign_key_check"
            ).fetchall()

            assert conn.execute(
                """
                SELECT COUNT(*)
                FROM chat_usage_requests
                WHERE status = 'reserved'
                """
            ).fetchone()[0] == 0

            assert conn.execute(
                """
                SELECT COUNT(*)
                FROM chat_idempotency_requests
                WHERE status = 'processing'
                """
            ).fetchone()[0] == 0

        passed("Final Database Integrity")

        report = {
            "passed": results,
            "passed_count": len(results),
            "final_usage": usage(),
            "stored_messages": message_count(),
        }

        (directory / "result.json").write_text(
            json.dumps(
                report,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        print()
        print("Passed Scenarios:", len(results))
        print("Final Usage:", report["final_usage"])
        print("Stored Messages:", message_count())
        print("STEP 28 Fault Integration: PASSED")

    finally:

        stop_server()

        print("Test Directory:", directory)
        print("Server Log:", logfile)


if __name__ == "__main__":
    main()
