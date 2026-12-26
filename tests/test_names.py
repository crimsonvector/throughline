import pytest

from throughline.names import read, split_domain, worth_checking


@pytest.mark.parametrize("domain, brand, style", [
    ("201581-ledger.com", "ledger", "{num6+} {brand}"),
    ("843628coinbase.com", "coinbase", "{num6+} {brand}"),
    ("59835coinbase.com", "coinbase", "{num4-5} {brand}"),
    ("com-google-l84w.com", "google", "{address} {brand} {code}"),
    ("support-ledgerdevice.com", "ledger", "support {brand} device"),
    ("trustwalletverify.global", "trustwallet", "{brand} verify"),
    ("ledger2026.net", "ledger", "{brand} {year}"),
    ("login.kraken-help.co", "kraken", "{brand} help"),
])
def test_brand_and_style(brands, domain, brand, style):
    r = read(domain, brands)
    assert (r.brand, r.style) == (brand, style)


@pytest.mark.parametrize("domain", [
    "coinbase.com", "login.coinbase.com", "example.com", "pineapple.com", "scoreledgers.com",
    "xn--coinbase-x1a.com", "", "com"])
def test_not_a_brand_name(brands, domain):
    assert read(domain, brands) is None


def test_ordinary_words_need_support(brands):
    assert not worth_checking(read("block-n-mortar.com", brands), brands)
    assert worth_checking(read("block-login.com", brands), brands)
    assert worth_checking(read("482019-crypto.com", brands), brands)
    assert worth_checking(read("my-coinbase-thing.com", brands), brands)


def test_two_part_endings():
    assert split_domain("help.example.co.uk") == ("example", "co.uk")
    assert split_domain("com.au") == ("com", "au")


def test_official_two_part_address_is_not_reported(brands):
    assert read("coinspot.com.au", brands) is None
    assert read("coinspot-help.com.au", brands).brand == "coinspot"


def test_split_domain_ignores_subdomains_and_case():
    assert split_domain("A.B.Example.COM.") == ("example", "com")
