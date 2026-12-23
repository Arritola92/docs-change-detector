# Publish this repository on GitHub

Suggested repository name: `docs-change-detector`

Suggested description:

> Compare documentation snapshots and generate Markdown change reports with source links and per-page status.

1. Unzip the release package and open its `docs-change-detector` folder.
2. Create a public repository under your own GitHub account. The package already includes a README and `.gitignore`.
3. Open the repository's file upload page. Upload the contents of the extracted folder, preserving the `fixtures`, `examples` and `tests` directories.
4. Check that `README.md` and `watch.py` are at the repository root. Include `.gitignore`; in macOS Finder, press Command + Shift + Period to show hidden files.
5. Commit the upload. The English article in `README.md` will appear on the repository homepage.

The package includes fictional demo snapshots and a generated change report. Actual captures and local report directories are excluded by `.gitignore`. Keep API keys in your local environment or enter them at the terminal prompt.

To try the project locally, open the extracted folder in a terminal and follow the README's offline demo command.
