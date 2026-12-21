# Get automatic updates on your Mac

Use this optional installation if you trust the maintainers of this repository to supply updates. The standalone ZIP works without any update checks. Let an active sync finish, then quit AppHarvest. Use macOS 12 or later with an APFS home folder and [Python 3.10 or newer](https://www.python.org/downloads/macos/). Install the Apple Command Line Tools with `xcode-select --install` if needed.

Run this in Terminal. Cloning this public repository over HTTPS needs no GitHub account.

```bash
work=$(mktemp -d) &&
  git clone https://github.com/willnewcombe/AppHarvest-Mac.git "$work" &&
  bash "$work/Install.command"
```

The installer builds the current main commit, signs it locally, checks the signature, tests the volume's app swap support in temporary folders and opens **~/Applications/AppHarvest.app**. Keep the app there. If an older copy lives in /Applications or Downloads, update your Dock shortcut to the new copy. You can keep the older copy until you have checked the new one. The clone is disposable. Your archive and Apple credentials stay in their existing locations.

### Everyday use

- **Settings** shows the installed version and last check during this session. Automatic checks run once per launch. No background service runs between sessions. Syncing Apple data is still manual.
- A higher build is prepared in the background. **Restart & update** reopens it immediately when idle. You can also just quit as usual. The update waits for a sync started in that window to finish. A competing app session or external sync can defer the update.
- Switch off **Automatic updates** to cancel a pending automatic install and stop future checks. **Check now** still requests an update, including installation on quit.
- Offline? You can use the current app. Restore your connection, then click **Retry**. If you change Git protocol, repeat the one-time install.
- After an update, the previous app is in `~/Library/Application Support/AppHarvest/Updates/Previous/`. To recover, quit AppHarvest and open the copy there. It runs with updates disabled outside the managed path. Keep backups of your data separately.

### What you are trusting

Only enable automatic updates if you trust the people and tools that can push to this repository. Access to main can deliver executable code. Git checks the origin, reads main over HTTPS or SSH, accepts descendants of the installed commit and checks the app ID, version and source layout. The installed updater compiles the Mac host with Apple's tools and checks the bundle's local signature before switching the two app folders. GitHub only supplies source. Apple keys and report files are never part of the update request.

These personal builds use a local ad hoc signature. They have no Developer ID or Apple notarisation. Gatekeeper stays enabled. For signed, notarised standalone downloads, see [the optional distribution guide](../Source/Signing.md).
