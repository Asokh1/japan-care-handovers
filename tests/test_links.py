from jpsucc import links
from jpsucc.deals import clean


def test_entries_are_read_by_section():
    text = clean(
        "（連結子会社）株式会社青葉物流 東京都港区 16百万円 物流 100.0 役員の兼任あり"
        "（持分法適用関連会社）若草テック株式会社 （注）2 兵庫県尼崎市 1,739 製造 21.54 "
        "(株)テンファイブ 東京都中央区 60 システム 42.20 SAKATA INC 米国 100 印刷 50.0"
        "（その他の関係会社）株式会社親元 大阪府大阪市 500 持株 －（25.0）"
    )
    assert [(kind, name) for kind, name, _ in links.extract(text)] == [
        ("subsidiary", "株式会社青葉物流"),
        ("affiliate", "若草テック株式会社"),
        ("affiliate", "(株)テンファイブ"),
    ]


def test_affiliates_mentioned_in_footnotes_are_ignored():
    text = clean("(注) 1. 持分法適用関連会社を除く記載です。議決権の割合は間接所有を含みます。")
    assert links.extract(text) == []


def test_a_name_joined_to_the_text_before_it_can_still_be_found():
    names = links._possible_names("役員の兼任ありニッコー(株)")
    assert names[0] == "役員の兼任ありニッコー(株)" and "ニッコー(株)" in names
    assert links._possible_names("株式会社日本農業") == ["株式会社日本農業"]
