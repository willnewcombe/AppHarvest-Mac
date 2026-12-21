# Optional Developer ID release

Use this when distributing a downloadable Mac ZIP. Personal installations that update from GitHub can skip this step. This standalone build leaves automatic updates off. Each new distributed version needs its own signature and notarisation.

On a Mac with current Xcode, install your **Developer ID Application** certificate and its private key in Keychain. The App Store Connect reporting key serves a different purpose. List your identities and create a notary profile once if needed.

```bash
security find-identity -v -p codesigning
xcrun notarytool store-credentials "AppHarvest-notary"
```

Enter credentials only in Apple's local prompts. Keep the private key and passwords out of chat, scripts and Git. Review the release commit, especially everything under `AppHarvest.app/Contents/Resources`. From the trusted checkout root, paste the full identity name from the list when prompted.

```bash
printf 'Developer ID Application identity (without quotation marks) > '
read -r identity
bash Source/notarize.sh --submit "$identity" "AppHarvest-notary"
```

This builds an Intel and Apple silicon app from committed source, signs it with the hardened runtime and a secure timestamp, then uploads the signed app to **Apple** for notarisation. On acceptance it staples the ticket to the app, verifies the signature and Gatekeeper assessment, and creates a fresh ZIP under Downloads. It publishes nothing to GitHub. Test the downloaded ZIP on a second Mac before distributing it widely. A standard first-open confirmation can still appear.

If Apple rejects the submission, inspect the returned ID using `xcrun notarytool log SUBMISSION_ID --keychain-profile "AppHarvest-notary"`.

[Apple’s notarisation workflow](https://developer.apple.com/documentation/security/customizing-the-notarization-workflow)
