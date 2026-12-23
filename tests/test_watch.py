"""Offline regression tests. No SDK installation, credentials or network are needed."""

import contextlib
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("watch", ROOT / "watch.py")
watch = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(watch)
URL = "https://docs.example.com/guide"


def response(body="# Guide\n\nKeep a source record.\n", code=200, truncated=False,
             status="completed", success=True, metadata_object=False):
    metadata = {"title": "Guide", "statusCode": code}
    if metadata_object:
        metadata = SimpleNamespace(**metadata)
    return SimpleNamespace(id="fixture-task", status=status, success=success,
                           data=SimpleNamespace(metadata=metadata, truncated=truncated,
                                                get_markdown=lambda: body))


def edit_manifest(folder, edit):
    path = folder / "snapshot.json"
    document = json.loads(path.read_text())
    edit(document)
    watch.write_json(path, document)


def fingerprints(folder):
    return {str(path.relative_to(folder)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in folder.rglob("*") if path.is_file()}


class DetectorTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def snapshot(self, name, urls=None, fetch=None):
        folder = self.root / name
        watch.capture(urls or [URL], folder, fetch or (lambda url: response()), mode="demo")
        return folder

    def compare_one(self, before_result, after_result):
        before = self.snapshot("before", fetch=lambda url: before_result)
        after = self.snapshot("after", fetch=lambda url: after_result)
        report = watch.compare(before, after, self.root / "report")
        return report["pages"][0], report

    def test_demo_has_expected_counts_and_readable_changed_text(self):
        out = self.root / "demo"
        report = watch.run_demo(out)
        self.assertEqual(report["counts"], {"changed": 1, "unchanged": 2, "added": 1,
                                           "baseline_needed": 1, "skipped": 2, "not_observed": 1})
        changed = next(row for row in report["pages"] if row["status"] == "changed")
        diff = (out / "report" / changed["diff_file"]).read_text()
        self.assertIn("-API keys expire after 30 days.", diff)
        self.assertIn("+API keys expire after 7 days.", diff)
        self.assertNotIn("captured_at", diff)
        self.assertEqual(report["mode"], "demo")
        self.assertIn("fictional", (out / "report/changes.md").read_text())

    def test_line_endings_and_missing_final_newline_are_equivalent(self):
        row, _ = self.compare_one(response("# Guide\r\n\r\nText."), response("# Guide\n\nText.\n"))
        self.assertEqual(row["status"], "unchanged")

    def test_normalizer_preserves_indentation_hard_breaks_and_blank_lines(self):
        original = "# Guide\n\nLine with a hard break.  \nNext line.\n\n```python\n    print(1)\n```\n\n"
        self.assertEqual(watch.normalize(original), original)
        row, _ = self.compare_one(response(original), response(original.replace("    print", "  print")))
        self.assertEqual(row["status"], "changed")

    def test_timestamps_titles_and_task_ids_do_not_change_the_body(self):
        before, after = self.snapshot("before"), self.snapshot("after")
        def metadata_only(document):
            document["captured_at"] = "2031-02-03T04:05:06Z"
            document["pages"][0].update(captured_at="2031-02-03T04:05:07Z", title="Another title", task_id="another-id")
        edit_manifest(after, metadata_only)
        report = watch.compare(before, after, self.root / "report")
        self.assertEqual(report["pages"][0]["status"], "unchanged")

    def test_invalid_current_result_is_skipped_and_baseline_remains_unchanged(self):
        before = self.snapshot("before")
        after = self.snapshot("after", fetch=lambda url: response("# Error\n", code=404))
        original = fingerprints(before)
        report = watch.compare(before, after, self.root / "report")
        self.assertEqual(report["pages"][0]["status"], "skipped")
        self.assertEqual(fingerprints(before), original)
        self.assertNotIn("removed", report["counts"])

    def test_invalid_baseline_requires_baseline_instead_of_a_false_change(self):
        row, _ = self.compare_one(response(None), response())
        self.assertEqual(row["status"], "baseline_needed")
        self.assertIsNone(row["diff_file"])

    def test_new_watch_list_url_is_added_and_missing_one_is_not_observed(self):
        before = self.snapshot("before", urls=[URL])
        new_url = "https://docs.example.com/other"
        after = self.snapshot("after", urls=[new_url])
        report = watch.compare(before, after, self.root / "report")
        self.assertEqual([(row["url"], row["status"]) for row in report["pages"]],
                         [(new_url, "added"), (URL, "not_observed")])

    def test_raw_capture_body_has_no_metadata_header_and_preserves_crlf(self):
        raw = "# Guide\r\n\r\nBody.\r\n"
        snapshot = self.snapshot("capture", fetch=lambda url: response(raw))
        row = json.loads((snapshot / "snapshot.json").read_text())["pages"][0]
        self.assertEqual((snapshot / row["file"]).read_bytes(), raw.encode())
        self.assertEqual(row["status"], "accepted")

    def test_only_nonblank_2xx_untruncated_completed_content_is_accepted(self):
        cases = [
            (response(metadata_object=True), "accepted", None),
            (response(code=302), "review", None),
            (response(code=None), "review", None),
            (response(truncated=None), "review", None),
            (response(truncated=True), "review", None),
            (response(body=None), "failed", "missing_markdown"),
            (response(body=" \n\t"), "empty", "empty_markdown"),
            (response(status="expired", success=False), "failed", "task_failed"),
            (response(status="processing"), "not_completed", "task_not_completed"),
        ]
        for number, (result, expected, kind) in enumerate(cases):
            with self.subTest(expected=expected, kind=kind):
                folder = self.snapshot(str(number), fetch=lambda url, value=result: value)
                row = json.loads((folder / "snapshot.json").read_text())["pages"][0]
                self.assertEqual(row["status"], expected)
                self.assertEqual(row["error_kind"], kind)

    def test_empty_or_failed_results_never_read_a_body_before_validation(self):
        bad = response(status="failed", success=False)
        bad.data.get_markdown = lambda: self.fail("Failed task must not read content")
        folder = self.snapshot("failed", fetch=lambda url: bad)
        self.assertEqual(json.loads((folder / "snapshot.json").read_text())["pages"][0]["status"], "failed")

    def test_mode_or_settings_mismatch_is_rejected_before_creating_report(self):
        before = self.snapshot("before")
        after = self.snapshot("after")
        edit_manifest(after, lambda doc: doc.update(mode="live"))
        with self.assertRaises(watch.InputError):
            watch.compare(before, after, self.root / "mixed-mode")
        self.assertFalse((self.root / "mixed-mode").exists())
        edit_manifest(after, lambda doc: doc.update(mode="demo", settings={**watch.SETTINGS, "onlyMainContent": False}))
        with self.assertRaises(watch.InputError):
            watch.compare(before, after, self.root / "mixed-settings")
        self.assertFalse((self.root / "mixed-settings").exists())

    def test_bad_schema_duplicate_url_and_dishonest_accepted_row_are_rejected(self):
        for number, edit in enumerate([
                lambda doc: doc.update(schema_version=2),
                lambda doc: doc["pages"].append(copy.deepcopy(doc["pages"][0])),
                lambda doc: doc["pages"][0].update(http_status=404),
                lambda doc: doc["pages"][0].update(truncated=None)]):
            folder = self.snapshot("invalid-{}".format(number))
            edit_manifest(folder, edit)
            with self.subTest(number=number), self.assertRaises(watch.InputError):
                watch.load_snapshot(folder)

    def test_malformed_mode_and_status_types_raise_input_error(self):
        for number, edit in enumerate([
                lambda doc: doc.update(mode={"unexpected": "object"}),
                lambda doc: doc["pages"][0].update(status=["accepted"])]):
            folder = self.snapshot("bad-type-{}".format(number))
            edit_manifest(folder, edit)
            with self.subTest(number=number), self.assertRaises(watch.InputError):
                watch.load_snapshot(folder)

    def test_traversal_absolute_and_symlink_escape_paths_are_rejected(self):
        outside = self.root / "private.md"
        outside.write_text("Do not read this into a report")
        for number, bad_path in enumerate(["../private.md", str(outside)]):
            folder = self.snapshot("bad-path-{}".format(number))
            edit_manifest(folder, lambda doc: doc["pages"][0].update(file=bad_path))
            with self.subTest(path=bad_path), self.assertRaises(watch.InputError):
                watch.load_snapshot(folder)
        folder = self.snapshot("symlink")
        (folder / "pages/link.md").symlink_to(outside)
        edit_manifest(folder, lambda doc: doc["pages"][0].update(file="pages/link.md"))
        with self.assertRaises(watch.InputError):
            watch.load_snapshot(folder)

    def test_missing_content_file_is_an_explicit_input_error(self):
        folder = self.snapshot("missing-file")
        edit_manifest(folder, lambda doc: doc["pages"][0].update(file="pages/absent.md"))
        with self.assertRaisesRegex(watch.InputError, "missing"):
            watch.load_snapshot(folder)

    def test_report_cannot_be_written_inside_a_snapshot(self):
        before, after = self.snapshot("before"), self.snapshot("after")
        original = fingerprints(before)
        with self.assertRaises(watch.InputError):
            watch.compare(before, after, before / "report")
        self.assertEqual(fingerprints(before), original)

    def test_existing_capture_demo_and_report_directories_are_not_overwritten(self):
        before, after = self.snapshot("before"), self.snapshot("after")
        original = fingerprints(before)
        with self.assertRaises(FileExistsError):
            watch.capture([URL], before, lambda url: self.fail("Must not submit"), "demo")
        watch.compare(before, after, self.root / "report")
        report_original = fingerprints(self.root / "report")
        with self.assertRaises(FileExistsError):
            watch.compare(before, after, self.root / "report")
        with self.assertRaises(FileExistsError):
            watch.run_demo(before)
        self.assertEqual(fingerprints(before), original)
        self.assertEqual(fingerprints(self.root / "report"), report_original)

    def test_interruption_preserves_finished_current_and_pending_records(self):
        urls = [URL + suffix for suffix in ("/one", "/two", "/three")]
        def fetch(url):
            if url.endswith("two"):
                raise KeyboardInterrupt
            return response()
        folder = self.root / "interrupted"
        with self.assertRaises(KeyboardInterrupt):
            watch.capture(urls, folder, fetch, "demo")
        document = json.loads((folder / "snapshot.json").read_text())
        self.assertEqual([row["status"] for row in document["pages"]],
                         ["accepted", "in_progress", "pending"])
        self.assertIn("interrupted_at", document)

    def test_raw_exception_messages_are_not_written_into_snapshots(self):
        class UpstreamError(Exception):
            kind = "timeout"
        def fetch(url):
            raise UpstreamError("do-not-write-a-secret")
        folder = self.snapshot("error", fetch=fetch)
        text = (folder / "snapshot.json").read_text()
        self.assertNotIn("do-not-write", text)
        self.assertEqual(json.loads(text)["pages"][0]["error_kind"], "timeout")

    def test_report_links_are_relative_and_resolve_after_copying(self):
        out = self.root / "demo"
        report = watch.run_demo(out)
        report_root = out / "report"
        for key in ("before_snapshot", "after_snapshot"):
            self.assertFalse(Path(report[key]).is_absolute())
            self.assertTrue((report_root / report[key]).is_file())
        for row in report["pages"]:
            for key in ("before_file", "after_file", "diff_file"):
                if row[key] is not None:
                    self.assertFalse(Path(row[key]).is_absolute())
                    self.assertTrue((report_root / row[key]).is_file())

    def test_urls_are_bounded_deduplicated_and_have_no_embedded_credentials(self):
        self.assertEqual(watch.clean_urls(["# comment", "", URL + "#one", URL + "#two"]), [URL])
        for urls in [[], ["ftp://docs.example.com/guide"], ["https://user:password@docs.example.com/"],
                     [URL + "\nnext"], [URL + str(i) for i in range(21)]]:
            with self.subTest(urls=urls), self.assertRaises(watch.InputError):
                watch.clean_urls(urls)

    def test_cli_missing_key_and_cancelled_prompt_create_no_snapshot(self):
        url_file = self.root / "urls.txt"
        url_file.write_text(URL + "\n")
        for terminal, prompt in [(False, ""), (True, ""), (True, KeyboardInterrupt())]:
            out = self.root / "credentials"
            argv = ["watch.py", "capture", "--urls", str(url_file), "--out", str(out)]
            with self.subTest(terminal=terminal, prompt=prompt), \
                    mock.patch.object(watch.sys, "argv", argv), \
                    mock.patch.object(watch.sys, "version_info", (3, 12)), \
                    mock.patch.dict(watch.os.environ, {}, clear=True), \
                    mock.patch.object(watch.sys.stdin, "isatty", return_value=terminal), \
                    mock.patch.object(watch.getpass, "getpass", return_value=prompt,
                                      side_effect=prompt if isinstance(prompt, BaseException) else None), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertIn(watch.main(), (1, 130))
                self.assertFalse(out.exists())

    def test_compare_cli_returns_review_code_but_writes_a_report(self):
        demo = self.root / "demo"
        watch.run_demo(demo)
        out = self.root / "review-report"
        argv = ["watch.py", "compare", "--before", str(demo / "before"),
                "--after", str(demo / "after"), "--out", str(out)]
        with mock.patch.object(watch.sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(watch.main(), 2)
        self.assertTrue((out / "changes.md").is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)
