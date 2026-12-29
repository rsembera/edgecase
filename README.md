# EdgeCase Equalizer

Practice management software for independent therapists.

Web-based for convenience, but single-user and local-only by design. Your data stays yours.

**Website:** [edgecaseequalizer.ca](https://edgecaseequalizer.ca)

**Status:** Stable. In daily use by the author since January 2026.

## Downloads

Pre-built packages are available:

- **macOS** (Apple Silicon, macOS 27 or later): [EdgeCase-2.1.0.dmg](https://edgecaseequalizer.ca/downloads/EdgeCase-2.1.0.dmg)
- **Linux** (Debian 13, 64-bit Intel or AMD): [edgecase_2.1.0_amd64.deb](https://edgecaseequalizer.ca/downloads/edgecase_2.1.0_amd64.deb)

Or run from source (see below).

![Main View](docs/screenshots/main_view_detailed.png)

![Client File](docs/screenshots/client_file.png)

*Screenshots show fictional test data.*

## Features

- Client records with encrypted database (SQLCipher)
- Session notes, communications, billing items
- PDF invoice generation with payment tracking
- Guardian billing for minor clients
- Couples/family/group therapy support
- Income and expense tracking
- Calendar integration (.ics export, Apple Calendar)
- Full backup/restore system
- Locked clinical records with full edit history and redaction support
- Configurable retention periods with secure end-of-retention deletion
- Features intended to support PHIPA workflows (locked records, retention periods, audit trail)
- Local AI assistant for session notes (optional)

## Installing from source

You need Python 3.11 or later (tested on 3.13 and 3.14) and Git. On Debian or
Ubuntu: `sudo apt install python3-venv git`.

```bash
git clone https://github.com/rsembera/edgecase.git
cd edgecase
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -e .
```

Tested on macOS (Apple Silicon) and Debian. Windows hasn't been tested.

### With AI features (optional)

```bash
pip install -e ".[ai]"
```

This compiles a component, so it needs a C++ compiler: `xcode-select --install`
on a Mac, `sudo apt install build-essential` on Debian or Ubuntu.

### Updating

Make a backup in EdgeCase first, then:

```bash
git pull
source venv/bin/activate
pip install -e .   # or ".[ai]"
```

## Running

```bash
python main.py
```

Then open http://localhost:8080 in your browser.

### Options

```bash
python main.py --port=9000    # Use a different port
python main.py --dev          # Development mode (auto-reload)
```

You can also set environment variables:

- `EDGECASE_PORT` - Port number (default: 8080)
- `EDGECASE_DATA` - Custom data directory (for testing or alternate databases)

## License

GNU Affero General Public License v3.0 (AGPL-3.0)

This ensures EdgeCase remains free software for therapists while preventing proprietary SaaS derivatives.

## Author

Richard Sembera
