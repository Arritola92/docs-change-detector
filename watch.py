#!/usr/bin/env python3
"""Capture a small documentation URL list and compare accepted Markdown snapshots."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import difflib
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace
from urllib.parse import quote, urlsplit, urlunsplit


MAX_URLS = 20  # A limit of this example, not a service limit.
SETTINGS = {"formats": ["markdown"], "onlyMainContent": True, "task_timeout_ms": 60000,
            "normalizer_version": "line-endings-v1"}
PAGE_STATUSES = {"pending", "in_progress", "accepted", "review", "failed", "empty", "not_completed"}
CHANGE_STATUSES = ("changed", "unchanged", "added", "baseline_needed", "skipped", "not_observed")
ERROR_KINDS = {"http", "api", "timeout", "transport", "invalid_json", "invalid_response",
               "response_limit", "poll_limit", "wait_limit", "page_limit", "repeated_cursor"}


class InputError(ValueError):
    """A concise input error safe to display without raw upstream messages."""


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def value(obj, key, default=None):
    return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)


def clean_urls(lines):
    urls = []
    for line in lines:
        url = line.strip()
        if not url or url.startswith("#"):
            continue
        if any(char.isspace() or ord(char) < 32 for char in url):
            raise InputError("URLs cannot contain whitespace or control characters")
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            raise InputError("Use absolute HTTP(S) URLs")
        if parts.username is not None or parts.password is not None:
            raise InputError("Keep credentials out of URLs")
        url = urlunsplit(parts._replace(fragment=""))
        if url not in urls:
            urls.append(url)
    if not 1 <= len(urls) <= MAX_URLS:
        raise InputError("Supply between 1 and 20 distinct URLs")
    return urls


def write_json(path, document):
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def normalize(markdown):
    """Normalize line endings; preserve spaces, indentation and existing blank lines."""
    text = markdown.replace("\r\n", "\n").replace("\r", "\n")
    return text if text.endswith("\n") else text + "\n"


def interpret(result, record):
    record["api_status"] = value(result, "status")
    success = value(result, "success")
    record["api_success"] = success if isinstance(success, bool) else None
    task_id = value(result, "id")
    record["task_id"] = task_id if isinstance(task_id, str) else None
    data = value(result, "data")
    metadata = value(data, "metadata")
    title = value(metadata, "title")
    record["title"] = title if isinstance(title, str) else None
    code = value(metadata, "statusCode")
    record["http_status"] = code if type(code) is int else None
    truncated = value(data, "truncated")
    record["truncated"] = truncated if isinstance(truncated, bool) else None
    if record["api_status"] in {"failed", "expired"} or success is False:
        record.update(status="failed", error_kind="task_failed")
        return None
    if record["api_status"] != "completed" or success is not True:
        record.update(status="not_completed", error_kind="task_not_completed")
        return None
    if data is None:
        record.update(status="failed", error_kind="missing_data")
        return None
    if record["http_status"] is not None and record["http_status"] >= 400:
        record.update(status="failed", error_kind="target_http_error")
        return None
    body = data.get_markdown()  # A getter may fetch referenced content; keep the client open.
    if body is None:
        record.update(status="failed", error_kind="missing_markdown")
        return None
    if not isinstance(body, str):
        raise InputError("Expected Markdown text")
    if not body.strip():
        record.update(status="empty", error_kind="empty_markdown")
        return None
    accepted = (record["http_status"] is not None and 200 <= record["http_status"] < 300
                and record["truncated"] is False)
    record["status"] = "accepted" if accepted else "review"
    return body


def capture(urls, out, fetch, mode="live"):
    """Write a new snapshot, recording progress before every request."""
    out = Path(out)
    urls = clean_urls(urls)
    out.mkdir(parents=True, exist_ok=False)
    (out / "pages").mkdir()
    rows = [{"url": url, "captured_at": None, "task_id": None,
             "api_status": None, "api_success": None, "status": "pending",
             "http_status": None, "truncated": None, "title": None,
             "file": None, "error_kind": None} for url in urls]
    snapshot = {"schema_version": 1, "mode": mode, "settings": dict(SETTINGS),
                "captured_at": utc_now(), "pages": rows}
    if mode == "demo":
        snapshot["note"] = "Fictional local fixtures; no website or API was contacted."
    path = out / "snapshot.json"
    write_json(path, snapshot)
    try:
        for number, row in enumerate(rows, 1):
            row.update(status="in_progress", captured_at=utc_now())
            write_json(path, snapshot)
            try:
                body = interpret(fetch(row["url"]), row)
                if body is not None:
                    digest = hashlib.sha256(row["url"].encode("utf-8")).hexdigest()[:12]
                    relative = "pages/{:03d}-{}.md".format(number, digest)
                    # Raw body only: collection times and task IDs remain in the manifest.
                    (out / relative).write_bytes(body.encode("utf-8"))
                    row["file"] = relative
            except OSError:
                row.update(status="failed", error_kind="local_io")
            except Exception as error:
                kind = getattr(error, "kind", None)
                row.update(status="failed", error_kind=kind if kind in ERROR_KINDS else "unexpected_error")
            write_json(path, snapshot)
    except KeyboardInterrupt:
        snapshot["interrupted_at"] = utc_now()
        write_json(path, snapshot)
        raise
    snapshot["finished_at"] = utc_now()
    write_json(path, snapshot)
    return snapshot


def contained_file(root, relative):
    if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
        raise InputError("Snapshot content paths must be nonempty relative paths")
    candidate = (root / relative).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError:
        raise InputError("Snapshot content path escapes its directory") from None
    if not candidate.is_file():
        raise InputError("A snapshot content file is missing")
    return candidate


def load_snapshot(directory):
    root = Path(directory)
    document = json.loads((root / "snapshot.json").read_text(encoding="utf-8"))
    if not isinstance(document, dict) or type(document.get("schema_version")) is not int or document["schema_version"] != 1:
        raise InputError("Unsupported snapshot schema")
    if (not isinstance(document.get("mode"), str)
            or document["mode"] not in {"demo", "live"}
            or document.get("settings") != SETTINGS):
        raise InputError("Snapshot mode or extraction/normalizer settings are unsupported")
    if not isinstance(document.get("captured_at"), str):
        raise InputError("Snapshot capture time is missing")
    rows = document.get("pages")
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_URLS:
        raise InputError("Snapshot must contain between 1 and 20 page records")
    indexed = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("url"), str):
            raise InputError("Malformed snapshot page record")
        url = row["url"]
        if (clean_urls([url]) != [url] or url in indexed
                or not isinstance(row.get("status"), str) or row["status"] not in PAGE_STATUSES):
            raise InputError("Snapshot URLs and statuses must be valid and unique")
        file = row.get("file")
        content = None
        if file is not None:
            content = contained_file(root, file).read_bytes().decode("utf-8")
        if row["status"] == "accepted":
            code = row.get("http_status")
            if (row.get("api_status") != "completed" or row.get("api_success") is not True
                    or type(code) is not int or not 200 <= code < 300
                    or row.get("truncated") is not False or content is None or not content.strip()):
                raise InputError("An accepted record is missing successful content evidence")
        indexed[url] = {"record": row, "body": content}
    return document, indexed


def relative_link(path, directory):
    return Path(os.path.relpath(path, directory)).as_posix()


def compare(before, after, out):
    """Read two immutable snapshots and write a new report directory."""
    before, after, out = Path(before), Path(after), Path(out)
    for source in (before, after):
        try:
            out.resolve().relative_to(source.resolve())
        except ValueError:
            continue
        raise InputError("Reports must be outside both snapshot directories")
    old_meta, old = load_snapshot(before)
    new_meta, new = load_snapshot(after)
    if old_meta["mode"] != new_meta["mode"] or old_meta["settings"] != new_meta["settings"]:
        raise InputError("Compare snapshots captured with the same mode and settings")
    changes = []
    for number, url in enumerate(list(new) + [u for u in old if u not in new], 1):
        previous, current = old.get(url), new.get(url)
        previous_row = previous["record"] if previous else None
        current_row = current["record"] if current else None
        diff = ""
        if current is None:
            status = "not_observed"
        elif current_row["status"] != "accepted":
            status = "skipped"
        elif previous is None:
            status = "added"
        elif previous_row["status"] != "accepted":
            status = "baseline_needed"
        else:
            old_text, new_text = normalize(previous["body"]), normalize(current["body"])
            status = "unchanged" if old_text == new_text else "changed"
            if status == "changed":
                diff = "".join(difflib.unified_diff(old_text.splitlines(keepends=True),
                                                  new_text.splitlines(keepends=True),
                                                  fromfile="before", tofile="after"))
        row = {"url": url, "status": status,
               "before_status": previous_row["status"] if previous_row else None,
               "after_status": current_row["status"] if current_row else None,
               "before_file": relative_link(before / previous_row["file"], out) if previous_row and previous_row.get("file") else None,
               "after_file": relative_link(after / current_row["file"], out) if current_row and current_row.get("file") else None,
               "diff_file": None}
        if diff:
            digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]
            row["diff_file"] = "diffs/{:03d}-{}.diff".format(number, digest)
        changes.append((row, diff))
    counts = Counter(row["status"] for row, _ in changes)
    report = {"schema_version": 1, "mode": old_meta["mode"], "compared_at": utc_now(),
              "before_snapshot": relative_link(before / "snapshot.json", out),
              "after_snapshot": relative_link(after / "snapshot.json", out),
              "settings": old_meta["settings"],
              "counts": {key: counts[key] for key in CHANGE_STATUSES},
              "pages": [row for row, _ in changes]}
    out.mkdir(parents=True, exist_ok=False)
    (out / "diffs").mkdir()
    lines = ["# Documentation changes", "", "Data mode: **{}**".format(report["mode"]), ""]
    if report["mode"] == "demo":
        lines += ["This report uses fictional local fixtures. No website was contacted.", ""]
    lines += ["Baseline: [snapshot.json]({})".format(quote(report["before_snapshot"])),
              "Current: [snapshot.json]({})".format(quote(report["after_snapshot"])), "",
              "## Summary", ""]
    lines += ["- {}: {}".format(key, counts[key]) for key in CHANGE_STATUSES]
    lines += ["", "`added` means a newly watched URL. `not_observed` does not mean a webpage was deleted.",
              "Invalid current results are `skipped`; an invalid earlier result needs a fresh baseline.", ""]
    for number, (row, diff) in enumerate(changes, 1):
        lines += ["## {}. {}".format(number, row["status"]), "",
                  "[Source]({})".format(quote(row["url"], safe=":/?&=#%+-,._~")), "",
                  "Capture status: `{}` → `{}`.".format(row["before_status"], row["after_status"]), ""]
        for label, key in (("Before", "before_file"), ("After", "after_file")):
            if row[key]:
                lines += ["{}: [Markdown]({})".format(label, quote(row[key])), ""]
        if diff:
            (out / row["diff_file"]).write_text(diff, encoding="utf-8")
            fence = "`" * max(3, max((len(m.group()) for m in re.finditer(r"`+", diff)), default=0) + 1)
            lines += ["[Unified diff]({})".format(row["diff_file"]), "", fence + "diff", diff.rstrip("\n"), fence, ""]
    write_json(out / "changes.json", report)
    (out / "changes.md").write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return report


def fixture_fetcher(rows):
    by_url = {row["url"]: row for row in rows}
    def fetch(url):
        row = by_url[url]
        raw = row.get("data")
        data = None if raw is None else SimpleNamespace(
            metadata=raw.get("metadata"), truncated=raw.get("truncated"),
            get_markdown=lambda: raw.get("markdown"))
        return SimpleNamespace(id=row.get("id"), status=row.get("status"),
                               success=row.get("success"), data=data)
    return fetch


def run_demo(out):
    fixture = json.loads(Path(__file__).with_name("fixtures").joinpath("demo.json").read_text(encoding="utf-8"))
    out.mkdir(parents=True, exist_ok=False)
    for name in ("before", "after"):
        rows = fixture[name]
        capture([row["url"] for row in rows], out / name, fixture_fetcher(rows), mode="demo")
    return compare(out / "before", out / "after", out / "report")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="Run fictional local fixtures without the SDK or network")
    demo.add_argument("--out", type=Path, required=True)
    collect = commands.add_parser("capture", help="Collect a small explicit list of permitted public pages")
    collect.add_argument("--urls", type=Path, required=True)
    collect.add_argument("--out", type=Path, required=True)
    difference = commands.add_parser("compare", help="Compare accepted text from two existing snapshots")
    difference.add_argument("--before", type=Path, required=True)
    difference.add_argument("--after", type=Path, required=True)
    difference.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "demo":
            report = run_demo(args.out)
        elif args.command == "compare":
            report = compare(args.before, args.after, args.out)
        else:
            if sys.version_info < (3, 10):
                raise InputError("Online capture requires Python 3.10 or later")
            urls = clean_urls(args.urls.read_text(encoding="utf-8").splitlines())
            if args.out.exists():
                raise InputError("Choose a new output directory")
            token = os.environ.get("NSTDATA_API_TOKEN", "").strip()
            if not token and sys.stdin.isatty():
                token = getpass.getpass("Nstdata API key: ").strip()
            if not token:
                raise InputError("Provide an API key at the prompt or set NSTDATA_API_TOKEN")
            from nstdata_ai_crawl import NstDataClient, ScrapeRequestDto
            with NstDataClient(token) as client:
                def fetch(url):
                    return client.submit_scrape_task_sync(ScrapeRequestDto(
                        url=url, formats=SETTINGS["formats"], onlyMainContent=SETTINGS["onlyMainContent"],
                        timeout=SETTINGS["task_timeout_ms"]))
                snapshot = capture(urls, args.out, fetch)
            counts = Counter(row["status"] for row in snapshot["pages"])
            print(json.dumps(dict(sorted(counts.items()))))
            print("Snapshot: " + str(args.out / "snapshot.json"))
            return 0 if all(row["status"] == "accepted" for row in snapshot["pages"]) else 2
    except KeyboardInterrupt:
        print("Interrupted. Inspect the snapshot; a submitted remote request may still finish.", file=sys.stderr)
        return 130
    except InputError as error:
        print("Invalid input: " + str(error), file=sys.stderr)
        return 1
    except (OSError, ValueError, ImportError, EOFError):
        # Raw provider, network and filesystem messages may contain sensitive context.
        print("Unable to finish. Check input files, compatible settings, a new output directory and required dependencies.", file=sys.stderr)
        return 1
    print(json.dumps(report["counts"], sort_keys=True))
    print("Report: " + str(args.out / ("report/changes.md" if args.command == "demo" else "changes.md")))
    needs_review = any(report["counts"][key] for key in ("skipped", "baseline_needed", "not_observed"))
    return 0 if args.command == "demo" or not needs_review else 2


if __name__ == "__main__":
    raise SystemExit(main())
