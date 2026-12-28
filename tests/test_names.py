import pytest

from throughline.names import brand_finder, read, split_domain, worth_checking


@pytest.mark.parametrize("domain, brand, style", [
    ("201581-ledger.com", "ledger", "{num6+} {brand}"),
    ("843628coinbase.com", "coinbase", "{num6+} {brand}"),
    ("59835coinbase.com", "coinbase", "{num4-5} {brand}"),
    ("com-google-l84w.com", "google", "{address} {brand} {code}"),
    ("support-ledgerdevice.com", "ledger", "support {brand} device"),
    ("trustwalletverify.global", "trustwallet", "{brand} verify"),
    ("ledger2026.net", "ledger", "{brand} {year}"),
    ("login.kraken-help.co", "kraken", "{brand} help"),
    ("q-ctrl-login.com", "qctrl", "{brand} login"),
    ("my-q-ctrlhelp.com", "qctrl", "my {brand} help"),
    ("qctrl-login.com", "qctrl", "{brand} login"),
    ("assistance-tmobile.com", "tmobile", "{word} {brand}"),
    ("t-mobile-login.com", "tmobile", "{brand} login"),
    ("microsoft-mobile.com", "microsoft", "{brand} {word}"),
    ("ezpass-md.com", "ezpass", "{brand} {word}"),
    ("usps-tracking.com", "usps", "{brand} tracking"),
    ("us05webzoom.com", "zoom", "{word} {num} web {brand}"),
    ("secure-cibcverify.com", "cibc", "secure {brand} verify"),
    ("loginchasebank.com", "chasebank", "login {brand}"),
])
def test_brand_and_style(brands, domain, brand, style):
    r = read(domain, brands)
    assert (r.brand, r.style) == (brand, style)


@pytest.mark.parametrize("domain", [
    "coinbase.com", "login.coinbase.com", "q-ctrl.com", "faq-ctrl.com", "t-mobile.com",
    "interac.ca", "westpac.com.au", "discordapp.com",
    "example.com", "pineapple.com", "scoreledgers.com", "xn--coinbase-x1a.com", "", "com"])
def test_not_a_brand_name(brands, domain):
    assert read(domain, brands) is None


def test_every_brand_in_the_file_can_be_found(brands):
    finder = brand_finder(brands)
    written = {b.written: b.name for b in brands.values()}
    found = {w: read(f"482019-{w}.net", brands, finder) for w in written}
    assert {w: r and r.brand for w, r in found.items()} == written


def test_ordinary_words_need_support(brands):
    assert not worth_checking(read("block-n-mortar.com", brands), brands)
    assert worth_checking(read("block-login.com", brands), brands)
    assert not worth_checking(read("vanguard-goods.com", brands), brands)
    assert worth_checking(read("restorefidelity.com", brands), brands)
    assert worth_checking(read("482019-crypto.com", brands), brands)
    assert worth_checking(read("482019keystone.com", brands), brands)
    assert not worth_checking(read("keystone-goods.com", brands), brands)
    assert worth_checking(read("my-coinbase-thing.com", brands), brands)


@pytest.mark.parametrize("domain, brand", [
    ("482019coinspo.com", "coinspot"),
    ("482019-swyft.com", "swyftx"),
    ("482019-tangrem.com", "tangem"),
])
def test_a_misspelling_counts_as_the_brand_it_copies(brands, domain, brand):
    r = read(domain, brands)
    assert r.brand == brand
    assert worth_checking(r, brands)


def test_a_misspelling_needs_a_number(brands):
    assert not worth_checking(read("swyft-goods.com", brands), brands)
    assert not worth_checking(read("swyftcaredesk.com", brands), brands)     # both are lures
    assert worth_checking(read("swyftxcaredesk.com", brands), brands)
    assert worth_checking(read("swyftx-media.com", brands), brands)


def test_two_part_endings():
    assert split_domain("help.example.co.uk") == ("example", "co.uk")
    assert split_domain("com.au") == ("com", "au")


def test_official_two_part_address_is_not_reported(brands):
    assert read("coinspot.com.au", brands) is None
    assert read("coinspot-help.com.au", brands).brand == "coinspot"


def test_split_domain_ignores_subdomains_and_case():
    assert split_domain("A.B.Example.COM.") == ("example", "com")
