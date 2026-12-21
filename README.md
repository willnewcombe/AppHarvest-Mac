<p align="center"><img src="AppHarvest.app/Contents/Resources/mark.svg" width="74" alt="AppHarvest"></p>
<h1 align="center">AppHarvest</h1>
<p align="center"><strong>App Store Connect analytics for Mac</strong></p>
<p align="center">
  <a href="https://github.com/willnewcombe/AppHarvest-Mac/releases/latest/download/AppHarvest-Mac.zip"><strong>Download for Mac ↓</strong></a> ·
  <a href="https://github.com/willnewcombe/AppHarvest-Mac/releases/latest">Release notes</a> ·
  <a href="#connect-your-apps">First sync</a> ·
  <a href="docs/mcp.md">Connect an AI assistant</a> ·
  <a href="docs/updates.md">Automatic updates</a>
</p>

**Which app is worth your next weekend?** AppHarvest brings downloads, estimated proceeds, acquisition funnels and subscription trends into one Mac dashboard. Compare your apps side by side, spot gaps in Apple's reports and keep a local history you can come back to.

![AppHarvest Mac dashboard showing daily App Store proceeds, downloads, report coverage and five apps ranked by proceeds](docs/overview.png)

*All screenshots use fictional apps and sample figures.*

## Get the Mac app

1. Download [AppHarvest-Mac.zip](https://github.com/willnewcombe/AppHarvest-Mac/releases/latest/download/AppHarvest-Mac.zip). You can also find the [release notes and checksum](https://github.com/willnewcombe/AppHarvest-Mac/releases/latest) on GitHub.
2. Use **macOS 12 or later**, Apple silicon or Intel. If you need Python, install [Python 3.12 for Mac](https://www.python.org/downloads/macos/) or another supported version from 3.10 onwards.
3. Unzip the download, move **AppHarvest.app** to Applications and open it. Stay online the first time so it can install the reporting software.

The standalone ZIP uses a local signature and has no Apple notarisation. macOS can block it. Keep Gatekeeper enabled and [review Apple's guidance](https://support.apple.com/en-gb/102445). For automatic updates, use the [one-time source installer](docs/updates.md).

## Connect your apps

Open **Settings** in AppHarvest. You'll need access to your Apple developer team's [App Store Connect](https://appstoreconnect.apple.com/) account.

| What AppHarvest asks for | Where to look |
| --- | --- |
| Issuer ID and Key ID | **Users and Access → Integrations → App Store Connect API → Team Keys** |
| Vendor number | Beside your organisation in **Payments and Financial Reports**. Separate multiple numbers with commas. |
| Private key | Choose the matching `.p8` file in the Mac file picker. Keep a secure backup. Never paste it into a chat. |

Leave **Read-only sync** on. A **Sales and Reports** key can download sales and existing analytics. Some app details and finance reports require other permissions. An Admin can set up new analytics requests when needed. See [Apple's guide to team keys](https://developer.apple.com/help/app-store-connect/get-started/app-store-connect-api) and [analytics permissions](https://developer.apple.com/documentation/appstoreconnectapi/downloading-analytics-reports).

Choose **Quick sync** from the arrow beside **Sync now** to get started. Use **Full sync** for older financial reports, more sales report types, reviews and catalogue data. The first full run can take over an hour. You decide when to refresh. There is no scheduled collection.

## Where to spend your time

| Question | Open | What to look for |
| --- | --- | --- |
| Which app could repay a weekend of work? | **Priorities** | Compare download growth and proceeds, then enter your hours and the value of your time. |
| Where do people drop out before downloading? | **Acquisition** | Compare impressions, product page views and first downloads by source. Direct downloads appear separately. |
| Which markets are worth translating for? | **Countries** | Check which storefronts have demand, paid units and proceeds in your chosen currency. |
| Are subscriptions growing? | **Subscriptions** | Read the latest paid and trial counts alongside starts, renewals and cancellations. |
| Can I share a short report? | **Exports** | Review selected CSV files for ChatGPT or save a Markdown brief from Priorities. |

AppHarvest keeps currencies separate. Estimated proceeds include refunds and can differ from final payments. Missing days stay visible. [How the dashboard calculates each number](docs/dashboard.md)

## Is it still syncing?

**Sync centre** shows the current app, the next stage, files saved and retry countdowns. Choose **Analytics → Waiting** to see which apps have no files ready. **Check analytics** checks existing requests without repeating the sales or finance download.

![Sync centre showing an active App Store Connect import, queued apps, ready reports and two waiting requests](docs/sync.png)

A first request can take a day or two. Some apps have too little eligible data. Run a sync when you return to the app. [Apple limits how long some reports stay available](https://developer.apple.com/help/app-store-connect/reference/reporting/sales-and-trends-reports-availability/), so a later sync may leave historical gaps.

## Ask an AI assistant

The optional **App Store Connect MCP server** gives Codex and compatible desktop clients six read-only tools for your local reports. In **Settings**, enable **Allow local AI tools**, copy the setup and restart your AI client.

> Which of my apps gained downloads but lost proceeds in GBP? Check the report coverage first, then suggest one experiment for the strongest candidate.

[Connect your client, see all six tools and try sample questions](docs/mcp.md)

Prefer a file upload? Choose **Exports → Open Share folder** and review the summaries before uploading. This works with AI tools switched off.

## What stays on your Mac?

Reports live in `~/AppHarvest Data`. The app saves your private key in macOS Keychain. No AppHarvest account, hosted database or telemetry is involved. MCP is off by default. Your AI client can forward summaries to its provider. [Privacy and security](SECURITY.md)

## About the project

AppHarvest is an independent Mac app for people who publish on the App Store. It is unaffiliated with Apple. Released under the [MIT licence](LICENSE).

[Report a bug](https://github.com/willnewcombe/AppHarvest-Mac/issues/new/choose) · [Build and test locally](CONTRIBUTING.md) · [Detailed guide](Start%20here.txt)
