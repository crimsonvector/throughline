# Throughline

Finds scam campaigns as their domains are registered, links the names that look like one operator's work, and shows the evidence for every link.

Each day it reads about 450,000 new registrations, keeps the hundred or so that mention a watched brand, looks up who registered them where and when, and writes a page, a JSON file and a CSV. It never opens a suspected site.

## Quick start

Needs Python 3.11 or newer. No API keys.

```bash
git clone https://github.com/crimsonvector/throughline.git && cd throughline
```

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
```

```bash
.venv/bin/throughline run --days 31
```

The first run collects a month, because naming styles are learned from names at least a week old. After that, run it daily without `--days`. It catches up on days it missed, up to a week back.

```bash
.venv/bin/throughline show 201581-ledger.com
```

`show` prints everything known about one name, with the source and time of each fact.

## What it writes

| File | Contents |
|---|---|
| `site/index.html` | The daily page: campaigns, unexplained groups, accuracy, source health |
| `site/campaigns.json` | Everything, including the reason for each link |
| `site/indicators.csv` | Confirmed and likely names only, for lookups in a SIEM |
| `data/throughline.db` | All facts. Back this file up |

`data/` and `site/` are ignored by git. Don't commit them.

## How it decides

| Level | Meaning | Listed later |
|---|---|---|
| Confirmed | On a curated list (MetaMask or CERT Polska) | – |
| Likely | Scam naming style **and** a link to a confirmed name | 72% (86 of 120) |
| Possible | One of the two | 27% (27 of 99) |
| Unproven | A brand name and nothing else. Counted, not reported as a scam | 3% (80 of 2,868) |

The last column comes from replaying 10 September to 3 October 2026 one day at a time. Each name was judged the day after it was registered, using only the listings that existed that day, and checked against MetaMask's list on 17 October. The link rules were chosen on other months. Registration records were fetched later and only for .com and .net, so treat the figures as a good estimate.

The tracker logs every judgement it makes before a list has the name. After a week, the page shows how those turned out.

**Naming style.** The name with its variable parts replaced: `201581-ledger.com` becomes `{num6+} {brand}`. A style is trusted once at least 8 older names used it and the pessimistic estimate of its confirmed share is 40% or more.

**Links.** Two rules:

- *Batch:* same registrar within a minute, or within five minutes in the same style.
- *Name servers:* same Cloudflare pair in the same style within two weeks, or at the same registrar within a day.

Sharing a server address was tested and dropped. It was barely better than chance.

## Limits

- **MetaMask is usually as fast.** In the replay, 570 names were already listed the day after registration. MetaMask added another 193 later, and the tracker had flagged 113 of those first, usually by one day. The main value is in the links and in names the lists miss.
- **"Confirmed" means listed.** MetaMask may itself list some names by pattern, so agreement is not proof that a site was harmful.
- **A link is not an identity.** Cloudflare gives the same pair to many customers. Links suggest one operator; they don't prove it.
- **Watched brands only.** Other targets appear only as suggestions under "Brands you may be missing". Add them to `config/brands.toml`; only days collected after that are searched in full.
- **Some registries refuse or limit lookups.** The tracker stops at the first refusal, remembers how long to wait, and lists it on the page. Those names can't be linked until then. Many country endings have no public lookup at all.

## Running it daily

Run it on a small server, not in GitHub Actions: Actions is for building and testing the project itself. With cron, at 05:20 UTC:

```
20 5 * * * cd /opt/throughline && .venv/bin/throughline run >> run.log 2>&1
```

The command exits with an error if the newest day is more than three days old or no scam list could be read, so a monitor can watch the exit code.

## Sources

| Source | Used for | Terms |
|---|---|---|
| [SANS Internet Storm Center](https://isc.sans.edu/) | New registrations | Credit required, no resale |
| [MetaMask eth-phishing-detect](https://github.com/MetaMask/eth-phishing-detect) | Confirming names | DBAD licence |
| [CERT Polska](https://cert.pl/en/warning-list/) | Confirming names | See site |
| [PhishDestroy](https://github.com/phishdestroy/destroylist), [phishunt](https://phishunt.io/), [ScamSniffer](https://github.com/scamsniffer/scam-database) | Mentioned beside a name, never used to confirm | ScamSniffer is GPL-3.0 and its open list runs about a week behind |
| Public RDAP servers, [Google Public DNS](https://dns.google/) | Registrar, dates, name servers, address | – |

Lists are downloaded at run time. Only the fact that a list contains one of our names is stored. Registrant details are never stored.

## Development

```bash
.venv/bin/pytest
```

Tests use no network.
