import re
from difflib import SequenceMatcher

from jpsucc.deals import FORMS, clean, name_key

# Words too common in company names to suggest shared ownership.
COMMON_WORDS = re.compile("|".join((
    *FORMS, "ホールディングス", "グループ", "ジャパン", "日本", "東京", "大阪", "関東", "関西",
    "九州", "東北", "北海道", "サービス", "システム", "商事", "工業", "産業", "製作所", "建設",
    "不動産", "開発", "企画", "興業", "物流", "運輸", "販売",
)))


def _block(address: str) -> str:
    # Address up to the lot number, ignoring building and floor.
    text = re.sub("丁目|番地|番|号", "-", clean(address)).replace(" ", "")
    found = re.match(r".*?\d+(?:-\d+)*", text)
    return found.group() if found else text


def _related_names(a: str, b: str) -> bool:
    a, b = (COMMON_WORDS.sub("", name_key(name)) for name in (a, b))
    shorter = min(len(a), len(b))
    if shorter < 2:
        return False
    shared = SequenceMatcher(None, a, b, autojunk=False).find_longest_match().size
    return shared >= 3 or shared == shorter
