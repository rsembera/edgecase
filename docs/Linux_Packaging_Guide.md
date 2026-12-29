# EdgeCase Equalizer - Linux .deb Packaging Guide

> This guide covers the **build** only. The full release ritual — gates, tag,
> checksums, website, GitHub Release, docs — is `Release_Checklist.md`.


This document describes how to build the Linux .deb package for EdgeCase Equalizer.

## Prerequisites

- Debian 13: the package runs only on the Python version it is built with
- Python 3.13 with venv support
- `dpkg-deb` (comes with Debian/Ubuntu)
- System packages: `python3-gi` (PyGObject/GTK bindings)

## Directory Structure

```
packaging/
├── icons/                    # App icons (tracked in git)
│   ├── edgecase-48x48.png
│   ├── edgecase-96x96.png
│   ├── edgecase-128x128.png
│   ├── edgecase-180x180.png
│   └── edgecase-256x256.png
└── deb/                      # Build directory (gitignored)
    ├── edgecase_2.0.0_amd64/ # Package staging
    └── edgecase_2.0.0_amd64.deb
```

## Build Steps

### 1. Create package directory structure

```bash
cd ~/Applications/edgecase/packaging/deb
rm -rf edgecase_2.0.0_amd64
mkdir -p edgecase_2.0.0_amd64/DEBIAN
mkdir -p edgecase_2.0.0_amd64/opt/edgecase
mkdir -p edgecase_2.0.0_amd64/usr/bin
mkdir -p edgecase_2.0.0_amd64/usr/share/applications
mkdir -p edgecase_2.0.0_amd64/usr/share/icons/hicolor/{48x48,96x96,128x128,180x180,256x256}/apps
```

### 2. Copy application files

```bash
cd ~/Applications/edgecase
cp -r ai core pdf web utils assets desktop.py main.py requirements.txt \
    packaging/deb/edgecase_2.0.0_amd64/opt/edgecase/
```

### 3. Create Python virtual environment and install dependencies

```bash
cd packaging/deb/edgecase_2.0.0_amd64/opt/edgecase
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Copy PyGObject (GTK bindings) from system

PyWebView requires GTK bindings which can't be installed via pip. Copy from system:

```bash
cp -r /usr/lib/python3/dist-packages/gi \
    packaging/deb/edgecase_2.0.0_amd64/opt/edgecase/venv/lib/python3.13/site-packages/
```

### 5. Create DEBIAN/control file

```bash
cat > packaging/deb/edgecase_2.0.0_amd64/DEBIAN/control << 'EOF'
Package: edgecase
Version: 2.0.0
Section: office
Priority: optional
Architecture: amd64
Maintainer: Richard Sembera <richard@lightinextension.ca>
Description: EdgeCase Equalizer - Practice management for independent therapists
 A local-first practice management application, designed to support
 PHIPA compliance, for solo therapy practitioners. Client management,
 session notes, billing, and encrypted data storage.
EOF
```

### 6. Create launcher script

```bash
cat > packaging/deb/edgecase_2.0.0_amd64/usr/bin/edgecase << 'EOF'
#!/bin/bash
cd /opt/edgecase
source venv/bin/activate
exec python desktop.py "$@"
EOF
chmod +x packaging/deb/edgecase_2.0.0_amd64/usr/bin/edgecase
```

### 7. Create desktop entry

```bash
cat > packaging/deb/edgecase_2.0.0_amd64/usr/share/applications/edgecase.desktop << 'EOF'
[Desktop Entry]
Name=EdgeCase Equalizer
Comment=Practice management for independent therapists
Exec=/usr/bin/edgecase
Icon=edgecase
Terminal=false
Type=Application
Categories=Office;
Keywords=therapy;practice;management;billing;
EOF
```

### 8. Copy icons

```bash
cp packaging/icons/edgecase-48x48.png \
    packaging/deb/edgecase_2.0.0_amd64/usr/share/icons/hicolor/48x48/apps/edgecase.png
cp packaging/icons/edgecase-96x96.png \
    packaging/deb/edgecase_2.0.0_amd64/usr/share/icons/hicolor/96x96/apps/edgecase.png
cp packaging/icons/edgecase-128x128.png \
    packaging/deb/edgecase_2.0.0_amd64/usr/share/icons/hicolor/128x128/apps/edgecase.png
cp packaging/icons/edgecase-180x180.png \
    packaging/deb/edgecase_2.0.0_amd64/usr/share/icons/hicolor/180x180/apps/edgecase.png
cp packaging/icons/edgecase-256x256.png \
    packaging/deb/edgecase_2.0.0_amd64/usr/share/icons/hicolor/256x256/apps/edgecase.png
```

### 9. Build the .deb package

```bash
cd ~/Applications/edgecase/packaging/deb
dpkg-deb --build edgecase_2.0.0_amd64
```

## Installation

```bash
sudo dpkg -i edgecase_2.0.0_amd64.deb
sudo gtk-update-icon-cache /usr/share/icons/hicolor/
```

## Uninstallation

```bash
sudo dpkg -r edgecase
```

## Notes

- The `packaging/deb/` directory is gitignored except for `packaging/icons/`
- Icons are tracked in git so they don't need to be regenerated each build
- The venv includes PyGObject copied from the system (not pip-installable)
- Application data is stored in `~/.local/share/edgecase/`
- **Crypto v2 migration (added 2026-06-14):** the attachment-encryption
  migration (Fernet → Argon2id / AES-256-GCM) runs automatically on first
  launch after update; data in `~/.local/share/edgecase/` is migrated in place
  and the runner takes its own verified backup first. No special packaging
  action is needed on Linux — step 3 builds the venv from `requirements.txt`
  (which now includes `argon2-cffi` for the Argon2id KDF), and step 2 copies the
  whole `core/` directory, so new modules like `encryption_v2` and the migration
  runner are included automatically. (Only the macOS py2app build must list new
  modules by hand.) Do **not** remove v1 (Fernet) read-compat for a release
  cycle or two after shipping — see `Architecture_Decisions.md`.

---

# macOS .dmg Packaging Assets

The following assets are stored in `packaging/` for macOS DMG builds:

```
packaging/
├── dmg_background.png        # DMG installer background with arrow
└── icons/                    # Shared with Linux (three-bar logo)
```

## DMG Background

The `dmg_background.png` shows "Drag to Applications to install" with a green arrow pointing from the app icon to the Applications folder alias.

## macOS Build Process

See `setup_app.py` for py2app configuration. The DMG is created manually using:

1. Build the .app bundle with py2app
2. Sign all binaries individually with Developer ID certificate
3. Sign the app bundle
4. Notarize with Apple
5. Staple the notarization ticket
6. Create DMG with background image

The macOS app icon is at `packaging/icons/edgecase.icns`.
