import re
import unicodedata

PAIRS = """キャ kya キュ kyu キョ kyo シャ sha シュ shu ショ sho チャ cha チュ chu チョ cho ニャ nya ニュ nyu
ニョ nyo ヒャ hya ヒュ hyu ヒョ hyo ミャ mya ミュ myu ミョ myo リャ rya リュ ryu リョ ryo ギャ gya ギュ gyu
ギョ gyo ジャ ja ジュ ju ジョ jo ビャ bya ビュ byu ビョ byo ピャ pya ピュ pyu ピョ pyo ファ fa フィ fi フェ fe
フォ fo ティ ti ディ di トゥ tu ドゥ du ウィ wi ウェ we ウォ wo ヴァ va ヴィ vi ヴェ ve ヴォ vo シェ she ジェ je
チェ che デュ dyu フュ fyu ツァ tsa ア a イ i ウ u エ e オ o カ ka キ ki ク ku ケ ke コ ko サ sa シ shi ス su セ se
ソ so タ ta チ chi ツ tsu テ te ト to ナ na ニ ni ヌ nu ネ ne ノ no ハ ha ヒ hi フ fu ヘ he ホ ho マ ma ミ mi
ム mu メ me モ mo ヤ ya ユ yu ヨ yo ラ ra リ ri ル ru レ re ロ ro ワ wa ヲ o ン n ガ ga ギ gi グ gu ゲ ge ゴ go
ザ za ジ ji ズ zu ゼ ze ゾ zo ダ da ヂ ji ヅ zu デ de ド do バ ba ビ bi ブ bu ベ be ボ bo パ pa ピ pi プ pu
ペ pe ポ po ヴ vu ァ a ィ i ゥ u ェ e ォ o ャ ya ュ yu ョ yo""".split()
TABLE = dict(zip(PAIRS[::2], PAIRS[1::2]))


def romaji(reading: str) -> str:
    # Hepburn without long-vowel marks. The register gives readings without word breaks.
    text = unicodedata.normalize("NFKC", reading or "")
    out, i, double = "", 0, False
    while i < len(text):
        for size in (2, 1):
            if (sound := TABLE.get(text[i:i + size])) is not None:
                if double:
                    out += "t" if sound.startswith("ch") else sound[0]
                out, double, i = out + sound, False, i + size
                break
        else:
            double = text[i] == "ッ"
            if text[i] not in "ッー":
                out += text[i]
            i += 1
    return re.sub(r"\b[a-z]", lambda m: m.group().upper(), re.sub(r"\s+", " ", out).strip())
