### TL;DR

- Save two snapshots of the same documentation URLs, then compare the extracted Markdown and generate a report with source links.
- Keep collection timestamps in metadata so the act of taking a new snapshot does not create a text change.
- Compare only accepted page results. Failed requests, empty bodies and truncated responses stay visible as gaps in the report.
- The included offline demo uses fictional documentation. It runs without an API key and shows an edited paragraph alongside results that need review.

A documentation change report should show the edited lines and make it clear which pages could not be checked. A failed request should leave the earlier snapshot available for the next comparison.

This example keeps each observation in a separate directory. It compares the page text for matching URLs and writes a Markdown report, a JSON report and a unified diff for every changed page. Page bodies and collection metadata stay separate, which makes the comparison easier to inspect.

The collector uses the [Nstdata Crawl Python SDK](https://docs.nstdata.io/docs/sdks/python/overview) to request Markdown with main-content extraction. The local Python code stores the snapshots, decides which page results can be compared and builds the report.

## Try a comparison before connecting a service

Run the offline demo to see the complete snapshot-to-report workflow using local fixtures.

With Python 3.10 or later, open a terminal in the repository directory and run:

```bash
python3 watch.py demo --out runs/demo
```

The demo creates a before snapshot, an after snapshot and a report. Its pages are fictional, and every snapshot is marked `mode: "demo"`. It makes no service requests and does not require the SDK.

Its terminal output is:

```text
{"added": 1, "baseline_needed": 1, "changed": 1, "not_observed": 1, "skipped": 2, "unchanged": 2}
Report: runs/demo/report/changes.md
```

The fixtures include an authentication paragraph that changed, a page whose only difference is its line endings, a truncated response and a failed page request. There is also a newly watched URL, a page without an accepted baseline and an earlier URL that is absent from the later snapshot.

Open the [example change report](examples/demo/report/changes.md) and the [JSON report](examples/demo/report/changes.json) to inspect the supplied output. The [before snapshot](examples/demo/before/snapshot.json) and [after snapshot](examples/demo/after/snapshot.json) retain the observations behind each decision.

For example, the diff for the fictional authentication page includes these lines:

```diff
-API keys expire after 30 days.
+API keys expire after 7 days.
```

Use a new output directory for another run, such as `runs/demo-002`. Capture, compare and demo commands refuse to overwrite an existing output directory.

## Define the comparison boundary

This detector checks the text returned for an explicit URL list with the same capture settings.

That scope is deliberate. A heading edit, a changed API example or a revised limit can appear in the diff. The program does not decide whether that edit is important to your project. Read the surrounding lines before turning a reported difference into an action.

The normalizer converts Windows and older Mac line endings to `\n` and adds a final newline when one is missing. It preserves indentation, inline spaces, Markdown hard breaks, existing blank lines, dates, version numbers and other digits. These can all carry meaning in documentation.

Main-content extraction can reduce navigation text. Some pages still include menus, generated timestamps or other changing text in the extracted body. Start with a small section you can check against the original pages. If you later change selectors or other extraction options, record those settings and establish a matching baseline.

The comparison rejects snapshots with different recorded settings, normalizer versions or demo/live modes. Matching metadata helps keep the inputs consistent; it does not guarantee that the source website rendered identical content for every visitor.

## Collect a baseline and a later snapshot

Online capture reads a short URL list and writes a new snapshot directory for each observation.

Edit [urls.txt](urls.txt) to select documentation you maintain or public pages you have permission to collect. The supplied list contains two Python tutorial chapters. This example accepts at most 20 distinct URLs per capture and processes them sequentially; it does not discover links across a website.

For online capture, create a Python 3.10+ environment and install the pinned dependency from [requirements.txt](requirements.txt). These commands are for macOS and Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

The SDK has been installed and its request/response handling checked with local test responses. Authenticated webpage collection has not been verified for this article. The committed example snapshots contain fictional text.

The collector reads `NSTDATA_API_TOKEN` from the environment. If it is unset in an interactive terminal, the script asks for the key without echoing it. Keep credentials in your local environment or credential store.

The following commands call the live service and use account credits. An authenticated end-to-end capture is still unverified. Run the first capture for your baseline and the second at a later observation time, using the same URL list:

```bash
python watch.py capture --urls urls.txt --out snapshots/before
python watch.py capture --urls urls.txt --out snapshots/after
```

Each snapshot keeps the requested URL, local collection time, available task identifier, target HTTP status, truncation flag and page status in `snapshot.json`. The Markdown is saved as a separate file, without a fresh timestamp inserted into its body.

Before reading the body, the collector checks the task result. The [SDK usage guide](https://github.com/nstdata-ai/crawl-py/blob/main/docs/guide.md) distinguishes task completion, content retrieval and truncation. This example accepts a page for comparison only when the task completed successfully, its HTTP status is in the 2xx range, the body is nonblank and `truncated` is explicitly `false`.

A capture can finish with pages that do not meet those checks. Keep the snapshot so those outcomes remain visible, then inspect the affected pages before using them as baselines.

## Compare the snapshots and read the gaps

The compare command reads two existing snapshots and writes a fresh report directory.

It does not call the service, so you can rerun a comparison without collecting the pages again:

```bash
python3 watch.py compare --before snapshots/before --after snapshots/after --out reports/check-001
```

The human-readable result is `changes.md`; `changes.json` provides the corresponding records for another script. Changed pages also get individual unified diff files. Python's [difflib.unified_diff](https://docs.python.org/3.12/library/difflib.html#difflib.unified_diff) produces the changed lines with surrounding context.

The report uses these statuses:

| Status | Meaning | What to review |
|---|---|---|
| `changed` | Both observations were accepted and the normalized text differs | Read the diff and check the original page |
| `unchanged` | Both observations were accepted and the normalized text matches | No text edit was detected under the recorded settings |
| `added` | An accepted URL in the later snapshot was absent from the earlier one | It is new to this comparison's monitored set |
| `baseline_needed` | The later result is accepted, but the earlier result was not | Choose or collect an accepted baseline before making a change claim |
| `skipped` | The later result is not accepted | Inspect the collection result; keep the earlier snapshot |
| `not_observed` | An earlier URL is absent from the later snapshot | Check the URL list and capture scope |

`added` does not establish when a webpage was published. Likewise, `not_observed` does not mean the webpage was deleted. A later 404 or other failed observation is recorded as a comparison gap rather than an empty replacement for the old body.

A completed comparison returns exit code `0` when all records can be handled without gaps. It returns `2` when `skipped`, `baseline_needed` or `not_observed` records need attention, while still writing the report. The demo intentionally includes these cases and returns `0` when its own workflow finishes normally.

## Keep the baseline you trust

Treat snapshots as observations you can revisit, and choose the baseline explicitly for each comparison.

The tool reads the before and after directories without modifying either. It never promotes a later snapshot automatically. If a page failed in the latest capture, the previous body is still available in its earlier directory.

For a later run, compare against an accepted observation for the page you care about. Pointing every run at the immediately preceding snapshot can leave you without a usable baseline after a failed capture; the report makes that gap explicit.

A local timeout also leaves the remote request's outcome uncertain. The collector does not automatically resubmit a synchronous scrape. A returned task identifier is kept for diagnosis and is not assumed to support asynchronous recovery.

## Run the local checks

The repository includes standard-library tests for the comparison rules and failure cases.

Run them from the repository root:

```bash
python3 -m unittest discover -s tests -v
```

The checks cover text edits, line endings, code indentation, invalid observations, mismatched snapshot settings, paths that escape a snapshot directory and existing output directories. They use local data and make no live collection requests.

Start with the supplied demo, then try a small URL list and inspect both the report and its underlying page files. Keep the same settings between observations and retain the snapshot you want to use as your next baseline.

## FAQ

**Q: Does a changed page mean the documentation changed in an important way?**

It means the extracted text differs after the documented normalization. The report shows the lines so you can judge their significance for your project.

**Q: Will main-content extraction remove every navigation item or timestamp?**

It depends on the page. Inspect a representative capture before relying on the comparison, and keep extraction settings consistent between snapshots.

**Q: Can I use the detector without an API key?**

You can run the demo, the tests and comparisons of existing snapshots without a key. Collecting new pages through the service requires credentials, access and available credits.

**Q: What happens when a page fails or returns truncated text?**

The result remains in the snapshot and is excluded from text comparison. The report identifies the gap, and the earlier snapshot stays unchanged.

**Q: Does the tool run on a schedule or update the baseline automatically?**

You run each capture and comparison explicitly. The example has no background scheduler, notification service or automatic baseline promotion.
