# Throughline

Finds scam campaigns as their domains are registered, links the names that look like one operator's work, and shows the evidence for every link.

Each day it reads about 450,000 new registrations, keeps the few hundred that mention a watched brand, looks up who registered them where and when, and writes a page, a JSON file and a CSV. It never opens a suspected site.

## Quick start

Needs Python 3.11 or newer. No API keys.

```bash
git clone https://github.com/crimsonvector/throughline.git && cd throughline
```

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
```

```bash
.venv/bin/throughline run
```

The first run collects a month, because naming styles are learned from names at least a week old. After that, run it daily. It catches up on days it missed, up to a week back, and reads recent days again because SANS adds to them for about four days.

```bash
.venv/bin/throughline show 201581-ledger.com
```

`show` prints everything known about one name, with the source and time of each fact.

## What it writes

| File | Contents |
|---|---|
| `site/index.html` | The daily page: campaigns, unexplained groups, 90 days of charts, accuracy, source health. One file that loads nothing from the network |
| `site/campaigns.json` | Everything, including the reason for each link |
| `site/indicators.csv` | Confirmed and likely names only, for lookups in a SIEM |
| `site/feed/` | The list for CrowdStrike Next-Gen SIEM, Microsoft Sentinel, MISP and OpenCTI: see [using the list in security tools](docs/feed.md) |
| `data/throughline.db` | All facts. Back this file up |

`data/` and `site/` are ignored by git. Don't commit them.

## How it decides

| Level | Meaning | Listed later |
|---|---|---|
| Confirmed | On a curated list (MetaMask or CERT Polska) | – |
| Likely | Scam naming style **and** a link to a confirmed name | 72% (86 of 120) |
| Possible | One of the two | 27% (27 of 99) |
| Unproven | A brand name and nothing else. Counted, not reported as a scam | 3% (80 of 2,868) |

The last column comes from replaying 10 September to 3 October 2026 one day at a time. Each name was judged the day after it was registered, using only the listings that existed that day, and checked against MetaMask's list on 17 October. The link rules were chosen on other months. Registration records were fetched later and only for .com and .net, and SANS adds to each day's file for about four days, so on the day itself the tracker may see less than the replay did.

The tracker logs every judgement it makes before a list has the name. After a week, the page shows how those turned out.

**Naming style.** The name with its variable parts replaced: `201581-ledger.com` becomes `{num6+} {brand}`. A style is trusted once at least 8 older names used it and the pessimistic estimate of its confirmed share is 40% or more.

**Links.** Two rules:

- *Batch:* same registrar within a minute, or within five minutes in the same style.
- *Name servers:* same Cloudflare pair in the same style within two weeks, or at the same registrar within a day.

Sharing a server address was tested and dropped. It was barely better than chance.

## Limits

- **MetaMask is usually as fast.** In the replay, 570 names were already listed the day after registration. MetaMask added another 193 later, and the tracker had flagged 113 of those first, usually by one day. The main value is in the links and in names the lists miss.
- **"Confirmed" means listed.** MetaMask may itself list some names by pattern, so agreement is not proof that a site was harmful. MetaMask covers crypto and CERT Polska covers Poland, so names using other brands, such as banks, delivery or phone companies, usually stay unproven.
- **A link is not an identity.** Cloudflare gives the same pair to many customers. Links suggest one operator; they don't prove it.
- **Watched brands only.** Other targets appear only as suggestions under "Brands you may be missing". Add them to `config/brands.toml`, or under `misspelled` when the word is a wrong spelling of a watched brand; only days collected after that are searched in full.
- **Some registries refuse or limit lookups.** The tracker stops at the first refusal, remembers how long to wait, and lists it on the page. Those names can't be linked until then. The page also says which endings have no registration record for most of their names. Many country endings have no public lookup at all.

## Running it on a server

Run it on a small server of its own, not in GitHub Actions: Actions is for building and testing the project itself. A run peaks at about 300 MB of memory, so 1 GB is enough. The database grows by about 5 MB a month.

Create an Ubuntu 24.04 server and paste [`deploy/install.sh`](deploy/install.sh) as its start-up script, or run it as root afterwards. It installs the tracker, lets only SSH in, and runs it twice a day. The tracker has its own account, which can't change its own code. Run the script again to update.

```bash
systemctl list-timers throughline.timer
```

```bash
journalctl -u throughline -n 50
```

The page is `/var/lib/throughline/site/index.html`. Turn on your provider's backups: old registration records and logged judgements can't be downloaded again.

The command exits with an error if the newest day is more than three days old or no scam list could be read.

### Alerts when a run fails

The server can't report its own death, so an outside service has to notice the silence. The tracker can signal [Healthchecks.io](https://healthchecks.io/) (free for 20 jobs), which tells you by email or other channels if a run fails, takes more than an hour, or never starts.

1. Create a check there with the cron schedule `20 5,17 * * *`, time zone UTC and a grace time of 1 hour, and make sure a notification method is on for it.
2. Copy its ping address, then store it on the server as root. Treat it as a secret: anyone who has it can fake a healthy run.

   ```bash
   mkdir -p /etc/throughline && (umask 077; read -rp "Ping address: " u; echo "ALERT_URL=$u" > /etc/throughline/alert.env)
   ```

3. Run `systemctl start throughline` and see that the check turns green.

Only the start of a run, and whether and how it failed (such as `exit-code, status 1`), are sent; never names or logs. Without an address, nothing is sent.

## Sources

| Source | Used for | Terms |
|---|---|---|
| [SANS Internet Storm Center](https://isc.sans.edu/) | New registrations | Credit required, no resale |
| [MetaMask eth-phishing-detect](https://github.com/MetaMask/eth-phishing-detect) | Confirming names | DBAD licence |
| [CERT Polska](https://cert.pl/en/warning-list/) | Confirming names | See site |
| [PhishDestroy](https://github.com/phishdestroy/destroylist), [phishunt](https://phishunt.io/), [ScamSniffer](https://github.com/scamsniffer/scam-database) | Mentioned beside a name, never used to confirm | ScamSniffer is GPL-3.0 and its open list runs about a week behind |
| Public RDAP servers, [Google Public DNS](https://dns.google/) | Registrar, dates, name servers, address | – |

The page's typefaces, Ubuntu Sans and Ubuntu Sans Mono, are in `src/throughline/web/fonts/` under the [Ubuntu Font Licence](src/throughline/web/fonts/LICENCE.txt), not this repository's licence.

Lists are downloaded at run time. Only the fact that a list contains one of our names is stored. Registrant details are never stored.

## Development

```bash
.venv/bin/pytest
```

On Windows, use `.venv\Scripts\` in place of `.venv/bin/`.

Tests use no outside network. Those that run `deploy/alert.sh` or check the timer need Linux with `curl` and systemd, and are skipped elsewhere.
