# EdgeCase Equalizer - macOS Packaging Guide

> This guide covers the **build** only. The full release ritual — gates, tag,
> checksums, website, GitHub Release, docs — is `Release_Checklist.md`.


This document describes how to build, sign, notarize, and package the macOS .app and .dmg for EdgeCase Equalizer.

## Prerequisites

- macOS with Xcode command line tools
- Python 3.13+ with py2app
- Apple Developer ID certificate (for signing)
- Apple Developer account (for notarization)
- App-specific password for notarization

## Directory Structure

```
packaging/
├── dmg_background.png        # DMG installer background (tracked in git)
└── icons/                    # Shared with Linux

assets/
└── icon.icns                 # macOS app icon

dist/
├── EdgeCase Equalizer.app/   # Built application
└── EdgeCase-2.0.0.dmg        # Final distributable
```

## Signing Credentials

- **Certificate:** `Developer ID Application: RICHARD L SEMBERA (YOURTEAMID)`
- **Team ID:** `YOURTEAMID`
- **Keychain Profile:** `EdgeCase Notarization`
- **Apple ID:** `you@example.com`

## Build Steps

### 0. Crypto migration — pre-build checklist (updated 2026-08-21)

Encryption migrations run automatically on each user's first launch after
updating (v1 Fernet → v2 Argon2id/AES-GCM → v3 envelope with recovery keys);
their data in `~/Library/Application Support/EdgeCase/` is migrated in place,
and the migration runner takes its own verified backup first. Before building,
confirm in `setup_app.py`:

- **`includes` lists every crypto module** py2app can't auto-detect:
  `core.encryption_v2`, `core.encryption_v3`, and `core.migrate_crypto`.
  `tests/test_packaging_manifest.py` asserts this — a green suite is the check.
- **`argon2` and `_argon2_cffi_bindings` are in `packages`.** EdgeCase derives
  the Argon2id master key with `argon2-cffi` (cryptography's own Argon2id
  measured ~5× slower on the M4). Missing them is an ImportError at *login*
  in a packaged build that otherwise looks fine.
- **Do not remove v1 (Fernet) read-compat** for at least a release cycle or two
  after v2 shipped — see `Architecture_Decisions.md`. A user slow to update, or
  one whose migration failed and stayed on v1, must still be able to read files.

### 1. Build the .app bundle with py2app

**Build from a clean checkout of the tag, never the working folder.** The
bundle takes everything in `web/static`, and in a folder you use that includes
your own background pictures.

```bash
cd ~/Applications/edgecase
git worktree add --detach ~/edgecase-build vX.Y.Z
cd ~/edgecase-build
~/Applications/edgecase/venv/bin/python setup_app.py py2app
```

Do the remaining steps in that folder, then
`git worktree remove --force ~/edgecase-build`.

Note: `pyproject.toml` no longer needs to be renamed before building. Modern
setuptools feeds its `[project] dependencies` table into `install_requires`,
which py2app refuses — `setup_app.py` now clears the attribute in a py2app
subclass (see the comment there), so the build runs with the file in place.

### 2. Sign all binary files individually

**CRITICAL:** You must sign all `.so` and `.dylib` files individually BEFORE signing the app bundle, or notarization will fail.

```bash
cd ~/Applications/edgecase

# Find and sign all .so and .dylib files
find "dist/EdgeCase Equalizer.app" -type f \( -name "*.so" -o -name "*.dylib" \) | while read -r file; do
    codesign --force --options runtime --timestamp \
        --sign "Developer ID Application: RICHARD L SEMBERA (YOURTEAMID)" \
        "$file"
done
```

### 3. Sign the app bundle

```bash
codesign --force --options runtime --timestamp \
    --sign "Developer ID Application: RICHARD L SEMBERA (YOURTEAMID)" \
    --deep "dist/EdgeCase Equalizer.app"
```

### 4. Verify signature

```bash
codesign --verify --deep --strict "dist/EdgeCase Equalizer.app"
spctl --assess --type exec "dist/EdgeCase Equalizer.app"
```

### 5. Verify the macOS floor

```bash
packaging/check_macos_floor.sh
```

`LSMinimumSystemVersion` is only a label; the real minimum is the highest
`minos` of any Mach-O in the bundle, which with Homebrew Python is the build
machine's macOS. `setup_app.py` declares the build Python's deployment
target; this script measures the built bundle and fails if anything bundled
needs more than declared. The version it prints goes in the README and on
the website (download.html, docs/installation.html).

## Notarization

### 1. Create a ZIP for notarization

```bash
cd dist
ditto -c -k --keepParent "EdgeCase Equalizer.app" "EdgeCase_Equalizer.zip"
```

### 2. Submit for notarization

```bash
xcrun notarytool submit "EdgeCase_Equalizer.zip" \
    --keychain-profile "EdgeCase Notarization" \
    --wait
```

This will return a submission ID and wait for completion (usually 5-15 minutes).

### 3. Check notarization status (if needed)

```bash
xcrun notarytool log <submission-id> --keychain-profile "EdgeCase Notarization"
```

### 4. Staple the notarization ticket

```bash
xcrun stapler staple "EdgeCase Equalizer.app"
```

### 5. Clean up

```bash
rm EdgeCase_Equalizer.zip
```

## DMG Creation

### 1. Create a temporary DMG folder

```bash
cd ~/Applications/edgecase/dist
mkdir dmg_temp
cp -R "EdgeCase Equalizer.app" dmg_temp/
ln -s /Applications dmg_temp/Applications
cp ../packaging/dmg_background.png dmg_temp/.background.png
```

### 2. Create the DMG

```bash
hdiutil create -volname "EdgeCase Equalizer" \
    -srcfolder dmg_temp \
    -ov -format UDZO \
    "EdgeCase-2.0.0.dmg"
```

### 3. Clean up

```bash
rm -rf dmg_temp
```

## Setting up Keychain Profile (One-time)

To store notarization credentials in the keychain:

```bash
xcrun notarytool store-credentials "EdgeCase Notarization" \
    --apple-id "you@example.com" \
    --team-id "YOURTEAMID"
```

You'll be prompted for your app-specific password.

## Troubleshooting

### Notarization fails with "invalid signature"

Make sure you signed ALL binary files individually before signing the app bundle. Check how many files need signing:

```bash
find "dist/EdgeCase Equalizer.app" -type f \( -name "*.so" -o -name "*.dylib" \) | wc -l
```

### "Developer cannot be verified" warning

The app hasn't been notarized, or the ticket hasn't been stapled. Re-run notarization steps.

### py2app build fails

- Ensure `pyproject.toml` is renamed before building
- Check that all dependencies are in `requirements.txt`
- Verify Python version matches (3.13+)

## Notes

- The DMG background image (`packaging/dmg_background.png`) shows "Drag to Applications" with an arrow
- The app icon (`assets/icon.icns`) is the three-bar EdgeCase logo
- Application data is stored in `~/Library/Application Support/EdgeCase/`
- Notarization requires an internet connection and may take 5-15 minutes
