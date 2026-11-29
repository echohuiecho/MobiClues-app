from app.safety.leak import choose_clue, leaks_name


def test_a_named_clue_falls_back_to_the_ladder() -> None:
    draft = "This is a Bamboo dim sum steamer."
    fallback = "Water below me never touches what I hold."
    text, passed = choose_clue(draft, fallback, "Bamboo dim sum steamer", ["蒸籠"])
    assert text == fallback
    assert passed
    assert not leaks_name(text, "Bamboo dim sum steamer", ["蒸籠"])


def test_a_clean_clue_is_kept() -> None:
    text, passed = choose_clue("We stack.", "unused", "Bamboo dim sum steamer", ["蒸籠"])
    assert text == "We stack."
    assert passed
