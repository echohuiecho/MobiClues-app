_GENERIC = "Look again at how it is used, not at what it is called."


def _folded(text: str) -> str:
    return "".join(text.casefold().split())


def leaks_name(text: str, name: str, aliases: list[str]) -> bool:
    haystack = _folded(text)
    needles = [_folded(name), *(_folded(alias) for alias in aliases)]
    return any(needle and needle in haystack for needle in needles)


def choose_clue(draft: str, fallback: str, name: str, aliases: list[str]) -> tuple[str, bool]:
    if not leaks_name(draft, name, aliases):
        return draft, True
    if not leaks_name(fallback, name, aliases):
        return fallback, True
    return _GENERIC, not leaks_name(_GENERIC, name, aliases)
