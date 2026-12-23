# Documentation changes

Data mode: **demo**

This report uses fictional local fixtures. No website was contacted.

Baseline: [snapshot.json](../before/snapshot.json)
Current: [snapshot.json](../after/snapshot.json)

## Summary

- changed: 1
- unchanged: 2
- added: 1
- baseline_needed: 1
- skipped: 2
- not_observed: 1

`added` means a newly watched URL. `not_observed` does not mean a webpage was deleted.
Invalid current results are `skipped`; an invalid earlier result needs a fresh baseline.

## 1. unchanged

[Source](https://docs.example.com/getting-started)

Capture status: `accepted` → `accepted`.

Before: [Markdown](../before/pages/001-e18cf1bcd385.md)

After: [Markdown](../after/pages/001-e18cf1bcd385.md)

## 2. changed

[Source](https://docs.example.com/authentication)

Capture status: `accepted` → `accepted`.

Before: [Markdown](../before/pages/002-d10a5d8c205b.md)

After: [Markdown](../after/pages/002-d10a5d8c205b.md)

[Unified diff](diffs/002-d10a5d8c205b.diff)

````diff
--- before
+++ after
@@ -1,6 +1,6 @@
 # Authentication
 
-API keys expire after 30 days.
+API keys expire after 7 days.
 
 ```python
 if token:
````

## 3. unchanged

[Source](https://docs.example.com/retry-policy)

Capture status: `accepted` → `accepted`.

Before: [Markdown](../before/pages/003-1326d918952a.md)

After: [Markdown](../after/pages/003-1326d918952a.md)

## 4. skipped

[Source](https://docs.example.com/rate-limits)

Capture status: `accepted` → `review`.

Before: [Markdown](../before/pages/004-5bf9ab11f481.md)

After: [Markdown](../after/pages/004-5bf9ab11f481.md)

## 5. skipped

[Source](https://docs.example.com/exports)

Capture status: `accepted` → `failed`.

Before: [Markdown](../before/pages/005-c788055ea4ad.md)

## 6. added

[Source](https://docs.example.com/new-guide)

Capture status: `None` → `accepted`.

After: [Markdown](../after/pages/006-490fc1f5a976.md)

## 7. baseline_needed

[Source](https://docs.example.com/import-guide)

Capture status: `failed` → `accepted`.

After: [Markdown](../after/pages/007-14b12809ea1f.md)

## 8. not_observed

[Source](https://docs.example.com/legacy-guide)

Capture status: `accepted` → `None`.

Before: [Markdown](../before/pages/007-ea1c15146c22.md)
