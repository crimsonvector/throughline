// Falcon Next-Gen SIEM: a device looked up a Throughline name, or anything under it.
// Needs crowdstrike.csv uploaded as throughline.csv, in the repository this query runs in.
#event_simpleName=DnsRequest
| match(file="throughline.csv", field=DomainName, column=pattern, mode=glob, ignoreCase=true,
        include=[domain, level, action, confidence, brand, campaign])
| in(level, values=["confirmed", "likely"])     // add "possible" when hunting
| groupBy([ComputerName, aid, domain, level, action, confidence, brand, campaign],
          function=[count(as=lookups), min(@timestamp, as=first_lookup), max(@timestamp, as=last_lookup),
                    collect([DomainName], limit=10)], limit=max)
| first_lookup := formatTime("%Y-%m-%d %H:%M:%S", field=first_lookup, timezone="UTC")
| last_lookup := formatTime("%Y-%m-%d %H:%M:%S", field=last_lookup, timezone="UTC")
| sort(confidence, order=desc, limit=1000)
