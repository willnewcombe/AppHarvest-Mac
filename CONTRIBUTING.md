# Working on AppHarvest

Please describe the question you wanted the dashboard to answer, what happened instead and the smallest change that would help. Use fictional examples. Keep team identifiers, report exports, real figures, private keys and screenshots of your own apps out of issues and pull requests.

## Run the app

On a Mac with Python 3.10 or later and Xcode or Apple Command Line Tools, run `bash "Build from source.command"` from a clean checkout. The script puts an unmanaged, locally signed copy in Downloads. It uses the same data folder and Keychain as other AppHarvest installs for that macOS user. Use a separate test user for experiments with sample data.

- `Source/desktop.m` hosts the AppKit window and WebKit dashboard.
- `AppHarvest.app/Contents/Resources/desktop.py` handles the private pipe between the UI and local engine.
- `harvest.py` and `export.py` collect and index reports. `agent.py` and `agent_reports.py` expose the optional local MCP interface.
- New UI controls need a keyboard path, a clear empty state and a check at a narrow window width. Include the result of testing your changes in your pull request.

## Run the tests

Tests use synthetic reports and temporary directories. No Apple API key is needed. Use a development environment outside the app's own Python environment.

```bash
python3 -m venv .venv
resources="$PWD/AppHarvest.app/Contents/Resources"
.venv/bin/python -m pip install -r "$resources/requirements.txt" 'mcp==1.29.0'
PYTHONPATH="$resources" .venv/bin/python -B -m unittest discover -s Source -v
```

The optional MCP package is a test client. The app starts its own stdio server without it. The native build and swap test requires a Mac with Xcode tools and APFS.

## Package a build

Run `bash Source/package.sh` from a clean committed Mac checkout. This creates a universal ZIP and SHA-256 checksum in a new Downloads folder. Keep the root licence and the bundled copy identical. See [Apple signing and notarisation](Source/Signing.md) for Developer ID distribution.

When releasing a new build, update both version fields in `AppHarvest.app/Contents/Info.plist`, run the tests and check that the previous updater can read the new tree. Pushing that change to the main branch runs the [Mac release workflow](.github/workflows/release.yml). It tests before publishing an ad hoc signed ZIP, leaves existing tags alone and can also run manually. A managed installation follows main directly, so review and test before merging.
