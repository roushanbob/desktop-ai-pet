"""Small vocabulary for spoken numbers and commands. Never normalize dictated prose here."""
import re

NUMBERS = {}
for n, group in enumerate((
    "zero shunya शून्य", "one ek एक", "two do दो", "three teen तीन", "four char chaar चार",
    "five panch paanch पांच पाँच", "six chhe chhah che chah छः छह छे", "seven saat सात",
    "eight aath ath आठ", "nine nau नौ", "ten das दस", "eleven gyarah gyaarah ग्यारह",
    "twelve barah baarah बारह", "thirteen terah तेरह", "fourteen chaudah चौदह",
    "fifteen pandrah pandra पंद्रह पन्द्रह", "sixteen solah सोलह", "seventeen satrah सत्रह",
    "eighteen atharah अठारह", "nineteen unnis उन्नीस", "twenty bees bis बीस",
)):
    NUMBERS.update(dict.fromkeys(group.split(),str(n)))
for n,group in {
    25:"pachis pachees pachchis पच्चीस",30:"tees tis thirty तीस",35:"paintees पैंतीस",
    40:"forty chalis chaalis चालीस",45:"paintalis पैंतालीस",50:"fifty pachas pachaas पचास",
    55:"pachpan पचपन",60:"sixty saath साठ",65:"painsath पैंसठ",
    70:"seventy sattar सत्तर",75:"pachhattar pachattar पचहत्तर",80:"eighty assi अस्सी",
    90:"ninety nabbe नब्बे",100:"hundred sau सौ",
}.items():
    NUMBERS.update(dict.fromkeys(group.split(),str(n)))

DIGITS=str.maketrans("०१२३४५६७८९","0123456789")


def number(word):
    return NUMBERS.get(word.lower(),word.translate(DIGITS))


def level(text):
    # Only the level slot is numeric. In "khol do", do is a verb.
    m = re.fullmatch(r"((?:set )?(?:volume|sound|awaz|awaaz|awaj|brightness)(?: ko| to)? )(\S+?)(?:\s*(?:percent|per cent|pratishat|%))?((?: pe| par)?(?: set)?(?: karo| kar do| kar| rakho)?)",text,re.I)
    if m and number(m[2]).isdecimal():
        name = "brightness" if "brightness" in m[1].lower() else "volume"
        return name+" "+number(m[2])+"%"
    return text


def duration(text):
    text = re.sub(r"^(?:adha|aadha|adhe|aadhe|आधा|आधे|half(?: an)?) (?:ghanta|ghante|घंटा|घंटे|hour|hours)(?= |$)", "30 minute",text)
    text = re.sub(r"^(?:dedh|derh|डेढ़|डेढ|1\.5) (?:ghanta|ghante|घंटा|घंटे|hour|hours)(?= |$)", "90 minute",text)
    return re.sub(r"^(?:dhai|ढाई|2\.5) (?:ghanta|ghante|घंटा|घंटे|hours)(?= |$)", "150 minute",text)


def clock(text):
    def convert(m):
        hour=number(m[2])
        if not hour.isdecimal() or not 1<=int(hour)<=12:
            return m[0]
        if m[1] in ("paune","paunay","पौने"):
            return f"{(int(hour)-2)%12+1}:45"
        minute="30" if m[1] in ("saade","sadhe","saadhe","sade","साढ़े","साढे") else "15"
        return hour+":"+minute
    return re.sub(r"(?<!\S)(saade|sadhe|saadhe|sade|साढ़े|साढे|sava|sawa|सवा|paune|paunay|पौने) (\S+)(?= baje| bje|$)",convert,text,count=1)
