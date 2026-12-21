# AppHarvest releases

The main branch supplies managed Mac installations. When shipping a new version of the app, increment the integer CFBundleVersion and update the three-part CFBundleShortVersionString in AppHarvest.app/Contents/Info.plist. A documentation-only edit can keep the same build number.

Run the tests described in CONTRIBUTING.md and check compatibility with the previous installed updater. Keep signing identities, private keys, account settings, reports and generated binaries out of Git. Managed installs track main. The Mac release workflow builds a standalone ZIP on a version change. Keep LICENSE identical to AppHarvest.app/Contents/Resources/LICENSE.txt, which ships with the app. See CONTRIBUTING.md for tests.
