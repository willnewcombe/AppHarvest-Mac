# Ask an AI about your App Store data

AppHarvest includes a local [Model Context Protocol](https://modelcontextprotocol.io/) server for Mac. It reads the last local export, even with the dashboard closed. It never starts a sync or contacts Apple. Start in the Mac app so you can check what data is available.

## Connect once

1. Run **Quick sync** in AppHarvest. If you already have an archive, choose **Exports → Rebuild exports** to refresh it offline.
2. In **Settings**, switch on **Allow local AI tools**. This is off by default.
3. Choose your client below, then restart it. Ask it to list the AppHarvest tools.

![AppHarvest settings with buttons to copy the Codex command or MCP configuration](ai.png)

### Codex

Choose **Copy Codex command**. If you have the Codex CLI installed, paste the command into Terminal and press Return. It registers the server under `appharvest` for your local Codex user. To remove that registration later, run `codex mcp remove appharvest`.

### Other desktop clients

Choose **Copy setup** for clients that support local MCP over standard input and output (stdio). Paste the JSON into the client's MCP settings. Already have an `mcpServers` object? Merge just the `appharvest` entry into it. Both buttons use the real paths to the app and its Python environment. Repeat setup after moving the app.

### ChatGPT file upload

For a chat without a local stdio client, choose **Exports → Open Share folder**. Review the files and upload only the summaries needed for the question. This works with the MCP switch off. Keep your private key, raw archive and local database out of the upload.

## Try a question

> Check how current my reports are. Which apps are waiting on Apple? Which comparisons should I avoid?

> I have four hours to improve one app. Compare the latest 30 days with the previous 30 in GBP. Show which app has growing downloads but weak proceeds. Explain any gaps and suggest one change I can measure.

> Where do lots of people view a product page but few download? Separate direct downloads, give the sample size and flag any missing days.

## Tool reference

| Tool | What it reads | Optional inputs |
| --- | --- | --- |
| `sync_status` | Run status, coverage, issues and waiting requests by app | None |
| `list_apps` | App names, App Store IDs and available proceeds currencies | None |
| `sales_summary` | Estimated proceeds, new downloads, coverage and a previous period when complete | `app_id`, `start`, `end`, `currency` |
| `acquisition` | Discovery sources, impressions, page views and first downloads | `app_id`, `start`, `end` |
| `countries` | Downloads, paid units and estimated proceeds by storefront | `app_id`, `start`, `end`, `currency` |
| `subscriptions` | Latest subscription snapshot and events in the period | `app_id`, `start`, `end` |

Dates use inclusive `YYYY-MM-DD` windows of 1 to 366 days. By default each report ends on its own latest available day and covers 30 days. Use explicit dates to align different reports. Omit `app_id` to query the whole portfolio. Choose a single currency such as `GBP` (default) or `USD`. Downloads span currencies and money is never converted. Missing values do not imply zero. Sales estimates can differ from final financial reports.

## Access and privacy

The server communicates over a local pipe. It offers six fixed summaries, with no arbitrary queries, raw file access, Keychain operations or write tools. The switch applies to the Mac user account. It is not a per-client permission system or a sandbox for other software you install. The reports can contain sensitive business figures, and the AI client may send them to its provider.

Switch off **Allow local AI tools** to block subsequent requests, including calls from connected clients. This cannot recall data already sent. If the tool list is empty after switching access on, restart the client. If reports are stale or unavailable, check **Sync centre** and rebuild exports after a sync finishes.
