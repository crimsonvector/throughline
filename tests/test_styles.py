from throughline.styles import Style, learn, style_pattern


def rows(n, day="2026-01-01", style="{num6+} {brand}", watched=1):
    return [{"domain": f"{i}{day}{style}.com", "first_seen": day, "style": style,
             "brand": "ledger", "watched": watched} for i in range(n)]


def test_a_style_is_trusted_only_with_enough_confirmed_names():
    names = rows(20)
    confirmed = {n["domain"] for n in names[:16]}
    assert learn(names, confirmed, "2026-01-10")["{num6+} {brand}"].trusted
    assert not learn(names, set(), "2026-01-10")["{num6+} {brand}"].trusted
    assert not Style("x", 3, 3, 3).trusted           # perfect, but far too few


def test_new_names_do_not_count_yet():
    names = rows(20, day="2026-01-08")
    assert learn(names, {n["domain"] for n in names}, "2026-01-10") == {}


def test_unwatched_brands_do_not_teach():
    assert learn(rows(20, watched=0), set(), "2026-01-10") == {}


def test_pattern_finds_other_words_but_only_beside_a_long_number():
    p = style_pattern("{num6+} {brand}")
    assert p.fullmatch("5592042-coinspot")["brand"] == "coinspot"
    assert p.fullmatch("5592042coinspot")
    assert not p.fullmatch("42-coinspot")
    assert style_pattern("{brand} support") is None
    assert style_pattern("{word} {num6+} {brand}") is None
