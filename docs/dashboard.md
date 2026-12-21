# Reading your App Store reports

## Tracking a sync

Open **Sync centre** in the sidebar or click **View sync** in the live banner. The top panel shows the app or report in progress, the number checked in that batch, what comes next and any retry countdown. A long wait is timed from the last recorded progress. Closing the window leaves the collector running. Reopen to follow it. Only the window that started a run can stop it.

- **Analytics** lists ongoing reports and historical snapshots for each app. Select **Waiting** and expand an app for its request and check times. Waiting means the previous check found no downloadable files or a request was just created. There may be no eligible data. Queued means your Mac has yet to check that app in this run.
- **Check analytics** reads existing requests for all visible apps, downloads available segments and rebuilds exports. It always runs read-only and skips sales and finance. Use it to refresh older results whose request type is unknown.
- **Stages** shows what is queued, complete, interrupted or skipped. Counts include cached and skipped dates. Files saved include refreshed copies. The bars measure checks within a stage, so they cannot predict the time left.
- **Needs review** groups access problems, failed requests and import errors with suggested actions. **Recent** includes expired and unavailable reports separately. **Run log** shows output for this window.

AppHarvest retains the most recent run and the previous Apple sync when rebuilding exports. Analytics availability is kept in the local index. A run started by a version before 0.6 can only show its latest index activity.

## Using the dashboard

- **Priorities** ranks by estimated proceeds, download growth or matched page views. Click an app to explore the evidence. The change columns use paired dates in equal adjacent periods, with at least 80% paired coverage. An unavailable comparison is hidden. Enter hours, hourly value and payback months to compare the extra monthly proceeds required against each app’s 30-day pace. This excludes other costs and taxes.
- **Acquisition** compares discovery channels and first downloads per 100 page views. Direct downloads are separate. Repeated events and missing reports mean this differs from a user conversion rate.
- **Countries** compares territories and flags pricing checks when an app with paid units elsewhere has downloads but no paid units in a territory. The threshold of ten downloads is a review prompt, not a statistical test.
- **Subscriptions** separates point-in-time state from period events. Daily state counts are never summed across dates. Missing recent snapshots and unknown auto-renew status are surfaced separately.
- **Exports** contains the selected summaries for chat. The local DuckDB file contains more sensitive data. Use one currency, report family and granularity per comparison.

See [Start here.txt](../Start%20here.txt) for operating details. The app defaults to read-only on each launch. Creating analytics requests needs an appropriate Apple role and explicitly disabling read-only mode. Analytics can take a day or two to appear.

## Data definitions

[Apple analytics reports](https://developer.apple.com/documentation/analytics-reports) · [Sales summary fields](https://developer.apple.com/help/app-store-connect/reference/reporting/summary-sales-report/) · [Report availability](https://developer.apple.com/help/app-store-connect/reference/reporting/sales-and-trends-reports-availability/)
