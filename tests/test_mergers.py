import pytest

from jpsucc import mergers


@pytest.mark.parametrize(("a", "b", "related"), [
    ("株式会社ヤマト商事", "ヤマトホールディングス株式会社", True),
    ("株式会社青空サービス", "株式会社海山サービス", False),
    ("東京工業株式会社", "東京産業株式会社", False),
])
def test_related_names_ignore_common_words(a, b, related):
    assert mergers._related_names(a, b) == related


def test_addresses_match_up_to_the_lot_number():
    assert mergers._block("東京都港区芝１丁目２番３号") == mergers._block("東京都港区芝１－２－３　海ビル５階")
