# Using the list in security tools

Each run writes the current list to `site/feed/`, in the forms these tools read. Your tools fetch the list and compare it with your own logs, so no company log ever reaches Throughline.

| File | For | Contents |
|---|---|---|
| `crowdstrike.csv` | CrowdStrike Falcon Next-Gen SIEM | A lookup file with two rows for each name: the name, and anything under it |
| `sentinel.json` | Microsoft Sentinel | STIX 2.1 indicators |
| `stix.json` | OpenCTI, and anything else that reads STIX 2.1 | The same indicators, plus campaigns and which names belong to them |
| `misp/` | MISP, and OpenCTI through its MISP feed connector | One event for each day names were first seen |
| `block.txt` | DNS filters and firewalls | Confirmed names only, one per line |

## What to do with each level

| Level | Suggested action | Confidence | Stays on the list for |
|---|---|---|---|
| Confirmed: a curated scam list has it | Block, or alert | 95 | 180 days |
| Likely: a scam naming style and a link to a confirmed name | Alert | 70 | 90 days |
| Possible: one of the two | Search for it, don't alert | 25 | 30 days |
| Unproven | Not sent | | |

The likely and possible figures come from a test on autumn 2026: 72% of likely names and 27% of possible ones were later listed as scams. 95 is a judgement, not a measurement.

Before you block anything, check that your own company's and suppliers' names aren't on the list. Match on the name and everything under it, because scams often run on addresses such as `login.example.com`. The rules here do that.

When a name expires or stops looking suspicious, it stays in the STIX and MISP files for 30 days marked `withdrawn`, so tools that keep their own copy drop it too.

## Rules

The rules in [`rules/`](../rules) look for names in DNS lookups and email. They follow each vendor's published field names, but **they have not been run on a live Sentinel or Falcon system**. Try them as a search first, then turn them into alerts.

### CrowdStrike Falcon Next-Gen SIEM

1. Go to **Next-Gen SIEM > Lookup files**, and import `crowdstrike.csv` under the name `throughline.csv`. A lookup file only works in the repository it was uploaded to, so choose the one you search in.
2. Open **Advanced event search** and run [`crowdstrike-dns.cql`](../rules/crowdstrike-dns.cql). It needs the Falcon sensor's `DnsRequest` events.
3. For email, check the field names in one of your own events, then run [`crowdstrike-email.cql`](../rules/crowdstrike-email.cql).
4. Save each search as a scheduled search or correlation rule.

To refresh the file automatically, build a scheduled Falcon Fusion workflow that downloads the file and then uses **Overwrite lookup file**. CrowdStrike publishes [a working example with another list](https://github.com/CrowdStrike/fusion-skills/blob/main/skills/authoring/examples/tutorials/intro-python-sslbl-lookup.yaml). A workflow can only overwrite a file that a workflow created, so let it create the first one. CrowdStrike asks for no more than one update an hour.

Matching with wildcards reads at most 20,000 rows, which is 10,000 names. If the list outgrows that, the least sure and oldest names are left out and the log says so.

### Microsoft Sentinel

1. Go to **Threat intelligence > Import > Import using a file**. Choose JSON, pick `sentinel.json`, and enter `Throughline` as the source. The rules look for that exact word.
2. Run [`sentinel-dns.kql`](../rules/sentinel-dns.kql) and [`sentinel-email.kql`](../rules/sentinel-email.kql) as searches.
3. Make each a scheduled analytics rule that runs every hour and looks back 14 days.

To refresh the list automatically, build a playbook that runs on a schedule, downloads `sentinel.json`, splits it into groups of 100 with `chunk()`, and passes each group to **Threat Intelligence - Upload STIX Objects**, with `Throughline` as the source system. The [upload API](https://learn.microsoft.com/azure/sentinel/stix-objects-api) takes 100 objects at a time and is still a preview.

Sentinel's built-in "TI map Domain entity" rules also use the list, but they only match a name exactly and ignore the level.

### MISP

Go to **Sync Actions > Feeds > Add feed**, choose **MISP Feed** as the format, and give the address of the `misp` folder. MISP adds `manifest.json` itself. A local folder works as well. Only confirmed and likely names are marked for detection (`to_ids`).

### OpenCTI

Import `stix.json` under **Data import**, or point OpenCTI's MISP feed connector at the `misp` folder to have it refreshed automatically.

## Sharing

Every entry is marked TLP:AMBER: for your own organization and those who need it to protect themselves. Some names on the list are only suspected. New registrations come from the SANS Internet Storm Center, whose data may not be resold.
