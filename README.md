# Chrome Review Crawler
Independent Python + Playwright browser implementation, based on Gemini's design. No external data provider, API key, account login, internal RPC capture, or proxy.

## Run
Python 3.12; install Playwright 1.51.0 and its Chromium on Ubuntu 24.04.
- python -m unittest -v
- python main.py --target hmdcmlfkchdmnmnmheododdhjedfccka
- python main.py --target hmdcmlfkchdmnmnmheododdhjedfccka --reviews

The first live command reads official robots policy and tests an allowed product detail page; it does not collect reviews. The second checks the review policy and exits nonzero if disallowed. Even if policy changes, live review collection needs independently confirmed source permission, exact UI sort/language verification, valid complete DOM cards, and the requested number of matching reviews (default 100, minimum 1). It does not call internal RPC or bypass blocks. No account credentials needed. Current Chrome Web Store robots policy disallows review paths; do not enable scheduled collection.

The supplied original script had a malformed URL and wrote only truncated RPC snippets, not reviews. This version uses DOM extraction and exact text/date/rating validation, bounded pagination, atomic incremental JSON saving, and preserves the old file on failure. Browser fixture is synthetic; live selectors and complete coverage remain unverified. Do not publish review data. The repository is currently public according to API; workflow does not upload or commit review text. No automatic daily run until source access and actual collection are validated.

Default ranking is lowest_rating; use --sort newest for recent reviews. --limit 1..100. The code preserves source order and fails on incorrect ordering or insufficient samples rather than relabeling them as top 100.

Change EXTENSION_ID in main.py or use --target / Actions input. Default: Eye Dropper. MetaMask ID: nkbihfbeogaeaoehlefnkodbefgpgknn.
