# Chrome Review Crawler

Independent Chrome extension review collector. Uses the documented Chrome-Stats MCP get_reviews tool, not the restricted Google Store review page or internal RPC.

## Activation
1. Make this repository **Private** before collecting any real reviews. The live job skips on public repositories. Do not publish or redistribute stored review text.
2. Obtain your own API key at https://chrome-stats.com/docs/api after reviewing provider terms. Use only data and storage permitted by the account plan. Free quota is advertised as 100 requests/month; actual get_reviews availability and quota must be tested.
3. In Settings > Secrets and variables > Actions > New repository secret, set CHROME_STATS_API_KEY. Never put the key into code or chat.
4. Actions > Chrome Store Review Collector > Run workflow. Choose an extension ID. A successful collect job with a nonempty response writes reviews_result.json privately. No data is committed if the request fails or is empty.
5. Only after a successful live test, set Actions repository variable LIVE_ENABLED to true to enable daily collection at 00:00 UTC (08:00 Beijing). Optionally set EXTENSION_ID to the scheduled target. Do not run against unapproved sources or exceed provider limits.

## Scope and current limitations
The default target is MetaMask (nkbihfbeogaeaoehlefnkodbefgpgknn). Eye Dropper is hmdcmlfkchdmnmnmheododdhjedfccka. The code discovers the provider tool schema at runtime, stops if it is unsupported, and makes a bounded first-page request. It preserves review text, rating and source date as returned, omits author names, merges by review ID or content hash, and fails without overwriting the old file on empty/invalid results. It does not claim full pagination, the latest 15 low ratings, verified original Google ordering, or live availability. Provider schema compatibility and real data remain unverified until a credentialed test. Synthetic tests are not real collection. Git history retains data; never switch the repository to public after collecting. No paid plan has been purchased.
