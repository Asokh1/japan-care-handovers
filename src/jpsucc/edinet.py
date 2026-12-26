# Everything fetched is cached, so an interrupted run resumes. The API reports
# errors with HTTP status 200, so reply bodies are checked.

import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from datetime import date, timedelta
from pathlib import Path

BASE = "https://api.edinet-fsa.go.jp/api/v2"
ANNUAL_REPORT = "120"
CORPORATE_DISCLOSURE = "010"  # ordinance code: excludes investment funds
RETRY_WAITS = (60, 300, 900)
TEMPORARY = {"429", "500", "502", "503", "504"}

Fetch = Callable[[str], tuple[str, bytes]]


class EdinetError(RuntimeError):
    pass


def read_key(env_file: Path = Path(".env")) -> str:
    key = os.environ.get("EDINET_API_KEY", "")
    if not key and env_file.exists():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "EDINET_API_KEY":
                key = value.strip().strip("\"'")
    if not key:
        raise EdinetError("EDINET_API_KEY is not set. Add it to .env (see .env.example).")
    return key


def _http_get(url: str) -> tuple[str, bytes]:
    try:
        with urllib.request.urlopen(url, timeout=60) as response:
            return response.headers.get("Content-Type", ""), response.read()
    except urllib.error.HTTPError as error:
        return "application/json", json.dumps({"StatusCode": error.code}).encode()


class Client:
    def __init__(self, key: str, cache: Path, interval: float = 1.0,
                 fetch: Fetch = _http_get, sleep: Callable[[float], None] = time.sleep):
        self._key = key
        self._cache = cache
        self._interval = interval
        self._fetch = fetch
        self._sleep = sleep

    def _get(self, path: str, query: str) -> tuple[str, bytes]:
        # The URL holds the key, so it must never appear in errors or logs.
        url = f"{BASE}/{path}?{query}&Subscription-Key={self._key}"
        for wait in (*RETRY_WAITS, None):
            self._sleep(self._interval)
            try:
                content_type, body = self._fetch(url)
            except OSError as error:
                problem = f"network error ({type(error).__name__})"
                if wait is not None:
                    self._sleep(wait)
                continue
            if "json" not in content_type:
                return content_type, body
            try:
                reply = json.loads(body)
            except ValueError:
                raise EdinetError(f"{path}: unreadable reply") from None
            status = str(reply.get("StatusCode") or reply.get("metadata", {}).get("status"))
            if status == "200":
                return content_type, body
            problem = f"EDINET returned status {status}"
            if status not in TEMPORARY:
                raise EdinetError(f"{path}: {problem}")
            if wait is not None:
                self._sleep(wait)
        raise EdinetError(f"{path}: {problem} after several tries; run again later")

    def filings(self, day: date) -> list[dict]:
        cached = self._cache / "lists" / f"{day}.json"
        if cached.exists():
            return json.loads(cached.read_text(encoding="utf-8"))
        _, body = self._get("documents.json", f"date={day}&type=2")
        results = json.loads(body).get("results") or []
        if day < date.today():  # today's list is still growing
            _write(cached, json.dumps(results, ensure_ascii=False).encode("utf-8"))
        return results

    def annual_reports(self, start: date, end: date) -> Iterator[dict]:
        for offset in range((end - start).days + 1):
            for filing in self.filings(start + timedelta(days=offset)):
                if (
                    filing.get("docTypeCode") == ANNUAL_REPORT
                    and filing.get("ordinanceCode") == CORPORATE_DISCLOSURE
                    and filing.get("csvFlag") == "1"
                    and filing.get("withdrawalStatus") == "0"
                ):
                    yield filing

    def csv_zip(self, doc_id: str) -> Path:
        if not doc_id.isalnum():
            raise EdinetError("Unexpected document ID")
        cached = self._cache / "docs" / f"{doc_id}.zip"
        if not cached.exists():
            content_type, body = self._get(f"documents/{doc_id}", "type=5")
            if "octet-stream" not in content_type:
                raise EdinetError(f"{doc_id}: expected a zip, got {content_type}")
            _write(cached, body)
        return cached


def _write(path: Path, body: bytes) -> None:
    # Write then rename, so an interrupted run leaves no half-written file.
    path.parent.mkdir(parents=True, exist_ok=True)
    # The process ID keeps two collectors from writing to the same temporary file.
    partial = path.with_suffix(f".{os.getpid()}.part")
    partial.write_bytes(body)
    for wait in (0.2, 1, 5, None):
        try:
            partial.replace(path)
            return
        except PermissionError:
            # Windows refuses while another program, such as a virus scanner, has it open.
            if wait is None:
                raise
            time.sleep(wait)
