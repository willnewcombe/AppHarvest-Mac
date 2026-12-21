# Keeping your App Store Connect data private

- Use a dedicated team key with the smallest role that covers your reports. AppHarvest starts in read-only mode. A key retains its original Apple permissions even while read-only mode is on.
- The app stores the private key in macOS Keychain. Back up your original key securely. Keep `~/AppHarvest Data`, `~/Library/Application Support/AppHarvest` and any exported files outside Git.
- AppHarvest contacts Apple during sync, downloads Python dependencies at setup and can check GitHub for managed updates. It has no telemetry or hosted analytics service. Anyone with write access to the update branch could supply executable code. Only install builds you trust.
- [MCP](docs/mcp.md) is optional. An AI client can share summaries with an external provider. Review what you share, including screenshots and support logs.

## Reporting a problem

For general bugs, report the macOS version, app version, steps and expected result. Reproduce with made-up data if possible. Remove identifiers and commercial details. Never post credentials, raw reports, signed download URLs or unredacted logs.

For vulnerabilities, use GitHub's private **Report a vulnerability** option if available. If it is unavailable, open an issue requesting private contact without disclosing sensitive details. If a key may have leaked, revoke it in App Store Connect. Changing the key in AppHarvest does not revoke it at Apple.
