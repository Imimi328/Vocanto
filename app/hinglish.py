"""Turns the model's textbook romanisation into the way people actually type Hinglish."""
import re

WORDS = {
    "yah": "ye", "vah": "wo", "vo": "wo", "ve": "wo", "vahi": "wahi", "vahin": "wahin",
    "vahaan": "wahan", "vaala": "wala", "vaale": "wale", "vaali": "wali", "vaisa": "waisa", "vaise": "waise",
    "vaisi": "waisi", "vaapas": "wapas", "vajah": "wajah", "vakt": "waqt", "varna": "warna",
    "nahin": "nahi", "kyon": "kyun", "kyonki": "kyunki", "thik": "theek", "mainne": "maine", "unhonne": "unhone",
    "inhonne": "inhone", "jinhonne": "jinhone", "shuroo": "shuru", "chiz": "cheez", "chizen": "cheezein",
    "chizon": "cheezon", "bich": "beech", "pichhe": "peeche", "niche": "neeche", "kuchh": "kuch", "achchha": "accha",
    "achchhe": "acche", "achchhi": "acchi", "sirph": "sirf", "kaaphi": "kaafi",
    "saaph": "saaf", "maaph": "maaf", "taraph": "taraf", "barph": "barf", "gae": "gaye", "gai": "gayi",
    "kie": "kiye", "lie": "liye", "die": "diye", "chaahie": "chahiye", "chaahiye": "chahiye",
    "aae": "aaye", "aaie": "aaiye", "jaaie": "jaiye", "dekhie": "dekhiye", "kijie": "kijiye", "dijie": "dijiye",
    "lijie": "lijiye", "sunie": "suniye", "bataie": "bataiye", "islie": "isliye", "isalie": "isliye", "banae": "banaye",
    "bataen": "batayein", "karen": "karein", "dekhen": "dekhein", "len": "lein", "den": "dein", "haalaanki": "halanki",
    "pachchis": "pachees", "zyaada": "zyada", "jyaada": "zyada", "savaal": "sawal",
    "javaab": "jawab", "svaagat": "swagat", "chhote": "chote", "chhota": "chota", "chhoti": "choti",
}
# These are also English words, so they only change when a Hindi neighbour gives them away.
AFTER_HINDI = {"lie": {"ke", "ka", "ki", "mere", "tere", "hamaare", "tumhaare", "iske", "uske", "kis", "jis", "is", "us",
                       "apne", "unke", "inke", "kiske", "jiske", "sabke", "aapke"},
               "die": {"kar", "de", "kah", "bana", "rakh", "bhej", "ne", "nahin", "chhod", "likh", "paise"}}
ENGLISH_AFTER_TOO = set("much many long late early big small good bad hard fast slow high low easy expensive cheap old young "
                        "close far short often soon little few busy tired hot cold loud strong weak complex simple".split())
VOWELS = re.compile(r"[aeiou]+")
WORD = re.compile(r"[A-Za-z]+")


def _respell(word):
    """kharaab -> kharab, bataoonga -> bataunga, jaega -> jayega; short words such as baat, yaar, haan stay."""
    word = re.sub(r"ae(?=$|n$|ga$|gi$|ge$|nge$|ngi$)|oe(?=ga$|gi$|ge$|nge$|ngi$)", lambda m: m.group()[0] + "ye", word)
    word = re.sub(r"^(dekh|rakh|soch|likh|sikh)a([nt][aei])$", r"\1\2", word)
    if len(VOWELS.findall(word)) > 1:
        word = re.sub(r"(?<=a)oo", "u", word)
        word = re.sub(r"(?<=[^aeiou])aa", "a", word)
    return word


def natural(text):
    words = [w.lower() for w in WORD.findall(text)]
    index = -1

    def fix(match):
        nonlocal index
        index += 1
        word = match.group()
        low = word.lower()
        before = words[index - 1] if index else ""
        after = words[index + 1] if index + 1 < len(words) else ""
        if low in AFTER_HINDI and before not in AFTER_HINDI[low]:
            return word
        if low == "too":
            ends_sentence = not re.match(r"\s+[A-Za-z]", text[match.end():])
            new = word if ends_sentence or after in ENGLISH_AFTER_TOO else "tu"
        elif low == "van" and re.match(r"(ja|ga|ra|ka|ch|sa)", after):
            new = "ban"
        else:
            new = WORDS.get(low) or _respell(low)
        if new.lower() == low:
            return word
        return new.capitalize() if word[0].isupper() else new

    return WORD.sub(fix, text)
