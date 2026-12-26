# Corporate number (法人番号): 13 digits, the first a check digit.


def is_valid(number: str) -> bool:
    if len(number) != 13 or not (number.isascii() and number.isdigit()):
        return False
    # Weights alternate 1, 2 from the rightmost digit.
    total = sum(int(d) * (1 + i % 2) for i, d in enumerate(reversed(number[1:])))
    return int(number[0]) == 9 - total % 9
