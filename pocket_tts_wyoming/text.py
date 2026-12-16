"""Deterministic speech preparation. Only commit complete spans of input."""

import re
from datetime import date

_SMALL = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
_TENS = [
    "zero",
    "ten",
    "twenty",
    "thirty",
    "forty",
    "fifty",
    "sixty",
    "seventy",
    "eighty",
    "ninety",
]
_MONTHS = [
    "_",
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]
_ORDINAL = [
    "zeroth",
    "first",
    "second",
    "third",
    "fourth",
    "fifth",
    "sixth",
    "seventh",
    "eighth",
    "ninth",
    "tenth",
    "eleventh",
    "twelfth",
]


def cardinal(n: int) -> str:
    if n < 20:
        return _SMALL[n]
    if n < 100:
        return _TENS[n // 10] + (" " + cardinal(n % 10) if n % 10 else "")
    for scale, name in (
        (10**9, "billion"),
        (10**6, "million"),
        (1000, "thousand"),
        (100, "hundred"),
    ):
        if n >= scale:
            count, rest = divmod(n, scale)
            words = f"{cardinal(count)} {name}"
            if rest:
                words += (" and " if rest < 100 else " ") + cardinal(rest)
            return words


def year(n: int) -> str:
    if n < 1000 or 2000 <= n <= 2009 or n % 1000 == 0:
        return cardinal(n)
    century, rest = divmod(n, 100)
    if not rest:
        return cardinal(century) + " hundred"
    return cardinal(century) + (" oh " if rest < 10 else " ") + cardinal(rest)


def ordinal(day: int) -> str:
    if day <= 12:
        return _ORDINAL[day]
    if day in (20, 30):
        return cardinal(day)[:-1] + "ieth"
    if day > 20:
        return cardinal(day // 10 * 10) + " " + _ORDINAL[day % 10]
    return cardinal(day).removesuffix("t") + "th"


_UNITS = {
    "°C": "degree Celsius",
    "°F": "degree Fahrenheit",
    "°": "degree",
    "kg": "kilogram",
    "g": "gram",
    "km": "kilometre",
    "m": "metre",
    "cm": "centimetre",
    "mm": "millimetre",
    "mph": "mile per hour",
    "km/h": "kilometre per hour",
    "m/s": "metre per second",
    "W": "watt",
    "kW": "kilowatt",
    "kWh": "kilowatt hour",
    "V": "volt",
    "Hz": "hertz",
    "h": "hour",
    "min": "minute",
    "s": "second",
    "ms": "millisecond",
    "L": "litre",
    "ml": "millilitre",
    "%": "percent",
}
_ABBR = {
    "dr.": "Doctor",
    "mr.": "Mister",
    "mrs.": "Missus",
    "prof.": "Professor",
    "e.g.": "for example",
    "i.e.": "that is",
    "etc.": "et cetera",
    "a.m.": "A M",
    "p.m.": "P M",
    "u.s.": "U S",
    "u.k.": "U K",
}
_TOKEN = re.compile(
    r"(?<!\w)(?:"
    r"(?P<date>\d{4}-\d\d-\d\d|\d{1,2}/\d{1,2}/\d{4})(?!\w)"
    r"|(?P<time>\d{1,2}:\d\d)(?:\s*(?P<suffix>(?i:[ap]\.?m\.?)))?(?!\w)"
    r"|(?P<abbr>(?i:" + "|".join(map(re.escape, _ABBR)) + r"))"
    r"|(?P<num>[-+−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)"
    r"(?:\s*(?P<unit>"
    + "|".join(map(re.escape, sorted(_UNITS, key=len, reverse=True)))
    + r"))?(?!\w))"
)
_YEAR_CONTEXT = re.compile(
    r"\b(?:in|since|until|during|from|by|of|year|years|born|circa|between|to|around|"
    r"January|February|March|April|May|June|July|August|September|October|November|December)"
    r"\s+$",
    re.IGNORECASE,
)


def _expand(match: re.Match) -> str:
    if raw := match["date"]:
        if "-" in raw:
            y, m, d = map(int, raw.split("-"))
        else:
            d, m, y = map(int, raw.split("/"))
        try:
            date(y, m, d)
        except ValueError:
            return raw
        return f"the {ordinal(d)} of {_MONTHS[m]} {year(y)}"
    if raw := match["time"]:
        h, m = map(int, raw.split(":"))
        suffix = match["suffix"]
        if h > 23 or m > 59 or (suffix and not 1 <= h <= 12):
            return match[0]
        if suffix:
            end = " " + suffix[0].upper() + " M"
        else:
            end = " A M" if h < 12 else " P M"
        minutes = (" oh " if m < 10 else " ") + cardinal(m) if m else ""
        return cardinal(h % 12 or 12) + minutes + end
    if match["abbr"]:
        return _ABBR[match[0].lower()]

    raw = match["num"]
    sign = {"-": "minus ", "−": "minus ", "+": "plus "}.get(raw[0], "")
    whole, _, fraction = raw.lstrip("-−+").replace(",", "").partition(".")
    unit = match["unit"]
    if len(whole) > 12 or (len(whole) > 1 and whole.startswith("0")):
        words = " ".join(cardinal(int(c)) for c in whole)
    else:
        n = int(whole)
        before = match.string[: match.start()]
        after = match.string[match.end() :]
        is_year = (
            len(raw) == 4
            and raw.isdecimal()
            and 1000 <= n <= 2199
            and not unit
            and (
                _YEAR_CONTEXT.search(before)
                or re.match(r"\s*(?:[.,!?;:)]|$|and\b|to\b|AD\b|BC\b)", after)
            )
        )
        words = year(n) if is_year else cardinal(n)
    if fraction:
        words += " point " + " ".join(cardinal(int(c)) for c in fraction)
    if unit:
        name = _UNITS[unit]
        if (whole != "1" or fraction.strip("0")) and unit not in ("Hz", "%"):
            if unit == "kWh":
                name += "s"
            else:
                name = name.replace(" ", "s ", 1) if " " in name else name + "s"
        words += " " + name
    return sign + words


def normalize(text: str, language: str = "english") -> str:
    return _TOKEN.sub(_expand, text) if language == "english" else text


_END = re.compile(r"""[.!?…]+["'’”)]*|[\r\n]+""")
_SHORT = re.compile(
    r"(?:(?<!°)\b[A-Za-z]\.|" + "|".join(r"\b" + re.escape(k) for k in _ABBR) + r")$", re.IGNORECASE
)
_CLAUSE = re.compile(r"[,;:]\s+|\s+(?=(?:and|but|which|with|so|because)\s)", re.IGNORECASE)
# A fallback for long unpunctuated LLM output. Keep digits, units and titles together.
_WORD_BREAK = re.compile(r"(?<=[^\W\d_])\s+(?=[^\W\d_])")


class Sentences:
    def __init__(self):
        self.pending = ""

    def feed(self, fragment: str, *, final: bool = False) -> list[str]:
        self.pending += fragment
        result = []
        while self.pending:
            text = self.pending
            end = None
            for m in _END.finditer(text):
                if m[0] == ".":
                    # "19." might become "19.5". Wait for lookahead even across calls.
                    if m.end() == len(text) and m.start() and text[m.start() - 1].isdigit():
                        continue
                    if m.end() < len(text) and not text[m.end()].isspace():
                        continue
                    if _SHORT.search(text[: m.end()]):
                        continue
                end = m.end()
                break
            # Also release long clauses before the first sentence finishes.
            limit = end or len(text)
            if limit >= 100 and (clause := _CLAUSE.search(text, 70, min(limit, 160))):
                end = clause.end()
            elif limit >= 160 and (gap := _WORD_BREAK.search(text, 120, limit)):
                end = gap.end()
            if end is None and not final:
                break
            span = text[:end].strip()
            self.pending = text[end:] if end else ""
            if span and any(c.isalnum() for c in span):
                result.append(span)
        return result
