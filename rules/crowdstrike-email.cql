// Falcon Next-Gen SIEM: an email came from a Throughline name, or anything under it.
// Needs crowdstrike.csv uploaded as throughline.csv, in the repository this query runs in.
//
// Check the field names first. CrowdStrike's parsing standard puts addresses in email.*.address, but
// each email product fills in different ones: open one of your email events and see which it has.
regex("@(?<host>[^@>\\s]+)", field="email.from.address[0]", strict=false)
| regex("@(?<host>[^@>\\s]+)", field=email.sender.address, strict=false)
| host=*
| match(file="throughline.csv", field=host, column=pattern, mode=glob, ignoreCase=true,
        include=[domain, level, action, confidence, brand, campaign])
| in(level, values=["confirmed", "likely"])     // add "possible" when hunting
| table([@timestamp, host, domain, level, action, brand, campaign, "email.to.address[0]", email.subject],
        limit=1000)

// Links in email, and web traffic: the same match, on the field that holds the site's host name.
// url.domain=*
// | match(file="throughline.csv", field=url.domain, column=pattern, mode=glob, ignoreCase=true,
//         include=[domain, level, action, confidence, brand, campaign])
