"""Match whole strings with literal characters and two glob wildcards."""


def glob_match(pattern: str, text: str) -> bool:
    """Match case-sensitively, retrying only the most recent star."""
    pattern_index = text_index = 0
    star = -1
    retry = 0
    while text_index < len(text):
        if pattern_index < len(pattern) and pattern[pattern_index] == "*":
            star = pattern_index
            retry = text_index
            pattern_index += 1
        elif pattern_index < len(pattern) and (
            pattern[pattern_index] == "?" or pattern[pattern_index] == text[text_index]
        ):
            pattern_index += 1
            text_index += 1
        elif star >= 0:
            retry += 1
            text_index = retry
            pattern_index = star + 1
        else:
            return False
    while pattern_index < len(pattern) and pattern[pattern_index] == "*":
        pattern_index += 1
    return pattern_index == len(pattern)
