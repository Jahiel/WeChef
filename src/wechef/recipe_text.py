"""Recipe structure from plain text, without a model: TikTok captions, text read on images,
text pasted by the owner.

Copies what the text says and never invents: a field it cannot find stays empty and the owner
completes it in the editor. Tuned on French TikTok captions.
"""

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from wechef.models import Category, Draft, Ingredient, TextRecipe

# --- lexicons -----------------------------------------------------------------------------------

# (canonical unit, pattern), longest forms first; matched right after a quantity.
_UNITS: tuple[tuple[str, str], ...] = (
    (
        "c. à soupe",
        r"(?:grosses?\s+|grandes?\s+|bonnes?\s+)?(?:cuill(?:è|e)res?|cuil\.?|c\.)\s*(?:à|a)\s+soupe"
        r"|c\.?\s?(?:à|a)\.?\s?s\.?|càs|cas|cs|c\.s\.|tbsp|tablespoons?",
    ),
    (
        "c. à café",
        r"(?:petites?\s+)?(?:cuill(?:è|e)res?|cuil\.?|c\.)\s*(?:à|a)\s+(?:café|cafe|thé)"
        r"|c\.?\s?(?:à|a)\.?\s?c\.?|càc|cac|cc|c\.c\.|tsp|teaspoons?",
    ),
    ("kg", r"kg|kilos?|kilogrammes?"),
    ("mg", r"mg"),
    ("g", r"g|gr|grs|grammes?|grams?"),
    ("ml", r"ml|millilitres?"),
    ("cl", r"cl|centilitres?"),
    ("dl", r"dl|décilitres?"),
    ("l", r"l|litres?|liters?"),
    ("oz", r"oz|ounces?"),
    ("lb", r"lbs?|pounds?"),
    ("tasse", r"tasses?|cups?"),
    ("verre", r"verres?"),
    ("bol", r"bols?"),
    ("pincée", r"pincées?|pinch(?:es)?"),
    ("sachet", r"sachets?"),
    ("gousse", r"gousses?|cloves?"),
    ("tranche", r"tranches?|slices?"),
    ("boîte", r"bo(?:î|i)tes?|cans?"),
    ("pot", r"pots?"),
    ("poignée", r"(?:petites?\s+|belles?\s+|grosses?\s+|bonnes?\s+)?poignées?|handfuls?"),
    ("brin", r"brins?"),
    ("botte", r"bottes?"),
    ("filet", r"filets?"),
    ("feuille", r"feuilles?"),
    ("boule", r"boules?"),
    ("cube", r"cubes?"),
    ("morceau", r"morceaux?"),
    ("goutte", r"gouttes?"),
    ("zeste", r"zestes?"),
)
_UNIT = "|".join(f"(?P<u{index}>{pattern})" for index, (_, pattern) in enumerate(_UNITS))

_WORD_NUMBERS = {
    "un": "1", "une": "1", "deux": "2", "trois": "3", "quatre": "4", "cinq": "5", "six": "6",
    "sept": "7", "huit": "8", "neuf": "9", "dix": "10", "onze": "11", "douze": "12",
    "quinze": "15", "vingt": "20", "demi": "0.5", "demie": "0.5", "one": "1", "two": "2",
    "three": "3", "four": "4", "five": "5", "half": "0.5",
}  # fmt: skip
_VULGAR = {"½": "1/2", "¼": "1/4", "¾": "3/4", "⅓": "1/3", "⅔": "2/3", "⅛": "1/8"}

_NUM = r"\d+(?:[.,]\d+)?(?:\s?/\s?\d+)?|[½¼¾⅓⅔⅛]"
_QTY = rf"(?:{_NUM})(?:\s?(?:-|–|à|/|ou)\s?(?:{_NUM}))?"
_WORD_NUM = "(?:" + "|".join(sorted(_WORD_NUMBERS, key=len, reverse=True)) + ")"

# Stems of cooking verbs: a line starting with one of them is a step.
_VERBS = (
    "ajout|mélang|vers|chauff|fouett|coup|éminc|hach|mix|laiss|enfourn|préchauff|incorpor|"
    "dépos|étal|plac|réserv|garn|farc|roul|mett|met|pétri|petri|badigeonn|tremp|"
    "égoutt|râp|assaisonn|rinc|épluch|répart|dress|découp|tamis|recouvr|couvr|"
    "retir|filtr|infus|détend|poch|termin|rassembl|dégaz|divis|lav|séch|"
    "torréfi|concass|écras|saupoudr|napp|décor|démoul|refroid|congel|conserv|prépar|commenc|"
    "utilis|prend|plong|écoss|pass|ferm|rabatt|imbib|lanc|travaill|remplac|augment|émiett|"
    "fai|cui[st]|cuir|tourn|baiss|remu|étir|aplat|enroul|façonn|cisel|broy|blanch|"
    "add|stir|bake|cook|fry|boil|chop|whisk|combine|heat|slice|season|spread|fold|preheat|"
    "transfer|remove|blend|knead"
)
# Stems that are also nouns (huile, beurre, farine, fond, sel...): a step only with a verb ending.
_NOUN_VERBS = (
    "huil|beurr|farin|form|fond|zest|poivr|sal|dor|mont|port|sort|pos|pil|grill|rôt|serv|fri|"
    "press|pli"
)

_STEP_START = re.compile(
    r"^\W*(?:(?:et|puis|ensuite|enfin|alors|il faut|then|now)\s+)*"
    r"(?:(?:on|tu|vous|je)\s+(?:l'|la |le |les |y |en |se |s'|vas |va |allez |peux |dois )?"
    rf"(?:{_VERBS}|{_NOUN_VERBS})\w*"
    rf"|(?:l'|la |le |les |y |en |se |s')?(?:{_VERBS})"
    r"(?:er|ez|e|es|ons|ent|é|ée|és|ir|is|it|issez|re|s|t|ing|ed)?\b"
    rf"|(?:{_NOUN_VERBS})(?:er|ez|ons|é|ée|és|ir|issez)\b)",
    re.I,
)
_SEQUENCE_START = re.compile(
    r"^\W*(?:dans (?:un|une|le|la)|pendant|une fois|quand|lorsque|apr[èe]s|avant|"
    r"en fin de|à la sortie|au moment|in a|once|when|after|meanwhile)\b",
    re.I,
)
_INFINITIVE = re.compile(rf"\b(?:{_VERBS}|{_NOUN_VERBS})(?:er|ir)\b", re.I)
_INGREDIENTS_HEADER = re.compile(
    r"\b(?:ingr[ée]dients?|ingredients?|ce qu'il (?:te|vous) faut|liste des courses)\b"
    r"|^\W*la recette\s*:?\s*$",
    re.I,
)
_STEPS_HEADER = re.compile(
    r"^\W*(?:pr[ée]paration|[ée]tapes?(?: de pr[ée]paration)?|instructions?|m[ée]thode|"
    r"d[ée]roul[ée]|how to(?: cook| make)?|method|directions|steps)\b[^.!?]{0,40}$",
    re.I,
)
_STEPS_HEADER_INLINE = re.compile(
    r"^\W*(?:instructions?|pr[ée]paration|[ée]tapes?|m[ée]thode|method|directions)\s*:\s*"
    r"(?P<rest>.{20,})$",
    re.I,
)
_NOTE = re.compile(
    r"^\W*(?:astuces?|conseils?|petit conseil|tips?|notes?|variantes?|conservation|"
    r"bon à savoir|ajustements?|à savoir|remarques?)\b",
    re.I,
)
# Calls to action and signatures: never recipe content.
_CTA = re.compile(
    r"abonne|enregistr|en commentaire|follow\b|link in bio|lien en bio|en bio\b|partage|"
    r"dis[- ]moi|dites[- ]moi|n'oublie|www\.|https?://|\.fr\b|\.com\b|^\W*ib\s*:|"
    r"consultations?|rdv\b|save this|qui valide|team\b|bon dimanche|bonne? app[ée]tit|"
    r"c'est (?:incroyable|trop bon|une tuerie)|en vid[ée]o\b|nutritionniste|naturopathe|coach\b",
    re.I,
)
# The same recipe again in another language: everything after it is a repeat.
_LANGUAGE_SWITCH = re.compile(r"🇬🇧|🇺🇸|\benglish(?: version)?\s*:|^\s*EN\s*[:\-]", re.I)
_SERVINGS = re.compile(
    r"(?:pour|for|serves?|makes?)\s*(?:~|environ\s+)?(?P<n>\d{1,3})\s*"
    r"(?P<what>personnes?|pers\.?|parts?|portions?|people|servings?|[a-zéèêûô']{3,15})",
    re.I,
)
_SERVINGS_PAREN = re.compile(
    r"\((?:pour\s*)?~?(?P<n>\d{1,3})\s*(?P<what>[a-zéèêûô']{3,15})\)", re.I
)
_DURATION = r"\s*:?\s*(?P<n>\d{1,3})\s*(?P<u>min|minutes?|h|heures?)(?:\s*(?P<m>\d{1,2})\b)?"
_COOK = re.compile(r"cuisson" + _DURATION, re.I)
_PREP = re.compile(r"pr[ée]paration" + _DURATION, re.I)
_NUMBERED = re.compile(
    r"^\s*(?:(?:[ée]tape|step)\s*)?(?P<n>\d{1,2})(?:\s*[.)]|\s+(?=[A-ZÀ-Ý]))\s*(?P<rest>.*)$"
)
_BULLET = re.compile(r"^\s*(?:[•·▪◦■●◆*\-–—]|\.(?=\s))\s*")  # OCR reads some "•" as "."
_EMOJI = re.compile(
    "[\U0001f000-\U0001faff\u2600-\u27bf\u2b00-\u2bff\ufe0f\u200d\u2190-\u21ff\u2300-\u23ff"
    "\u20e3\U000e0000-\U000e007f]+"
)
_HASHTAG = re.compile(r"(?:^|\s)#\S+")
_SERIES = re.compile(r"^.*?\b(?:ep(?:isode)?|[ée]pisode|part(?:ie)?)\s*\d+\s*[:\-—–]?\s*", re.I)
_ARTICLE = re.compile(
    r"^(?:et\s+)?(?:(?:de\s+la|du|des|de|la|le|les|un|une|quelques|some|a|an|the)\s+"
    r"|(?:de\s+l|l|d)'\s*)",
    re.I,
)
_LEAD = re.compile(
    rf"^(?:environ\s+|~\s*|about\s+)?(?P<q>{_QTY}|{_WORD_NUM}(?!\s+peu\b))\s*"
    rf"(?:(?P<unit>{_UNIT})(?![a-zà-ÿ])\.?\s*)?(?:de\s+|d'|of\s+)?(?P<name>.+)$",
    re.I,
)
_TRAIL = re.compile(
    rf"^(?P<name>[^:]+?)\s*(?::|\s-\s|\s–\s)\s*(?:environ\s+)?(?P<q>{_QTY}|{_WORD_NUM})?\s*"
    rf"(?P<unit>{_UNIT})?(?![a-zà-ÿ])\.?\s*(?P<rest>.*)$",
    re.I,
)
_TRAIL_NO_SEPARATOR = re.compile(
    rf"^(?P<name>[^\d:]+?)\s+(?P<q>{_QTY})\s*(?P<unit>{_UNIT})(?![a-zà-ÿ])\.?\s*(?P<rest>.*)$",
    re.I,
)
_INLINE = re.compile(
    rf"(?P<q>\d+(?:[.,]\d+)?)\s*(?P<unit>{_UNIT})(?![a-zà-ÿ])\.?\s+(?:de\s+|d')"
    r"(?P<name>[^,.;()]+?)(?=\s+et\s+\d|\s*[,.;()]|\s+(?:pour|dans|avec)\b|$)",
    re.I,
)
_METRIC_PAREN = re.compile(rf"\((?P<q>{_QTY})\s*(?P<unit>g|ml|cl|kg|l)\)", re.I)
_QUANTIFIED = re.compile(r"\d+\s*(?:g|ml|cl)\b")
_NOT_A_QUANTITY = re.compile(r"^\d+\s*(?:min|h\b|°|%|fois|x\b)")

# Hashtags that say nothing about the dish.
_NOISE_TAGS = {
    "fyp", "foryou", "foryoupage", "pourtoi", "viral", "tiktok", "trend", "trending",
    "recette", "recettes", "recipe", "recipes", "cuisine", "food", "foodtiktok", "tiktokfood",
    "cooking", "recettefacile", "recettesimple", "recetterapide", "easyrecipe", "fypシ",
}  # fmt: skip
MAX_TAGS = 6


@dataclass
class _Item:
    name: str
    quantity: str | None
    unit: str | None
    remark: str = ""


# --- line helpers -------------------------------------------------------------------------------


def _clean(line: str) -> str:
    line = line.replace("\u200b", "").replace("’", "'").replace("\xa0", " ")
    line = _EMOJI.sub(" ", _HASHTAG.sub(" ", line))
    return re.sub(r"\s+", " ", line).strip(" \t|")


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-Ýa-z])", text)
    return [part.strip() for part in parts if len(part.strip()) > 2]


def _is_noise(line: str) -> bool:
    """Separators, and short calls to action; a long line keeps its content."""
    if not line.strip(" -–—_⸻=~.·•*"):
        return True
    return bool(_CTA.search(line)) and len(line.split()) <= 15


def _drop_cta_sentences(line: str) -> str:
    if len(line.split()) <= 15 or not _CTA.search(line):
        return line
    return " ".join(part for part in _sentences(line) if not _CTA.search(part))


def _unit_of(match: re.Match[str]) -> str:
    for index, (canonical, _) in enumerate(_UNITS):
        if match.group(f"u{index}"):
            return canonical
    raise ValueError("no unit in match")


def _unit_from_text(text: str | None) -> str | None:
    match = re.fullmatch(_UNIT, text.strip(), re.I) if text else None
    return _unit_of(match) if match else None


def _quantity(raw: str) -> str:
    """'½' -> '0.5', 'deux' -> '2', '20/25' -> '20-25' (a range), '2 à 3' -> '2-3'."""
    raw = raw.strip().lower()
    for char, written in _VULGAR.items():
        raw = raw.replace(char, written)
    raw = _WORD_NUMBERS.get(raw, raw)
    raw = re.sub(r"\s*(?:-|–|à|ou)\s*", "-", raw)
    raw = re.sub(r"(\d)\s*/\s*(\d)", r"\1/\2", raw).replace(",", ".")
    fraction = re.fullmatch(r"(\d+)/(\d+)", raw)
    # A fraction's numerator is below a small denominator: "20/25 cl" is a range.
    if fraction and (
        int(fraction.group(1)) >= int(fraction.group(2)) or int(fraction.group(2)) > 8
    ):
        return f"{fraction.group(1)}-{fraction.group(2)}"
    if fraction:
        return {"1/2": "0.5", "1/4": "0.25", "3/4": "0.75"}.get(raw, raw)
    return raw


def _strip_name(name: str) -> str:
    name = _ARTICLE.sub("", name.strip(" ,;:.-–!"))
    return name.strip(" ,;:.-–!")


def _item(name: str, quantity: str | None, unit: str | None, remark: str = "") -> _Item:
    """A long parenthesis is a remark, not part of the name: it goes to the notes."""
    paren = re.search(r"\(([^)]*)\)?", name)
    if paren and len(paren.group(1)) > 25:
        remark = " ".join(filter(None, [paren.group(1).strip(), remark]))
        name = (name[: paren.start()] + name[paren.end() :]).strip()
    return _Item(_strip_name(name), quantity, unit, remark.strip(" ,()"))


def _looks_like_step(text: str) -> bool:
    words = len(text.split())
    if _INFINITIVE.search(text) and words >= 4 and not _QUANTIFIED.search(text):
        return True
    if _STEP_START.match(text) and words >= 3:
        return True
    if _SEQUENCE_START.match(text) and words >= 4:
        return True
    return words > 10 and text.rstrip().endswith((".", "!"))


def _ingredients(line: str, in_section: bool) -> list[_Item] | None:
    """The ingredient(s) on `line`, or None when it does not read as an ingredient line."""
    bulleted = bool(_BULLET.match(line))
    text = _BULLET.sub("", line).strip()
    if not text or len(text) > 160:
        return None
    metric = _METRIC_PAREN.search(text)
    lead = _LEAD.match(text)
    if lead:
        first = lead.group("q")[0]
        unit = _unit_of(lead) if lead.group("unit") else None
        # Outside an ingredient list, "Une idée toute simple..." is not an ingredient.
        written = in_section or bulleted or ((first.isdigit() or first in _VULGAR) and unit)
        name = lead.group("name")
        if (
            written
            and not _NOT_A_QUANTITY.match(text)
            and name
            and not (len(name.split()) > 8 and _looks_like_step(name))
        ):
            quantity: str | None = _quantity(lead.group("q"))
            if metric and unit in {"oz", "lb", "tasse"}:  # "1 cup (250 g)": keep the metric one
                quantity, unit = _quantity(metric.group("q")), metric.group("unit").lower()
                name = _METRIC_PAREN.sub("", name)
            return [_item(name, quantity, unit)]
    if _looks_like_step(text) and not (in_section and len(text.split()) <= 4):
        inline = list(_INLINE.finditer(text))
        if in_section and inline:  # "J'ai mis 5 g de graines et 3 g de poivre."
            return [_item(m.group("name"), _quantity(m.group("q")), _unit_of(m)) for m in inline]
        return None
    for pattern in (_TRAIL, _TRAIL_NO_SEPARATOR):
        trail = pattern.match(text)
        if not trail or not (trail.group("q") or trail.group("unit") or in_section or bulleted):
            continue
        name, rest = trail.group("name"), trail.group("rest").strip()
        if len(name.split()) > 8 or (len(rest.split()) > 8 and _looks_like_step(rest)):
            continue
        quantity = _quantity(trail.group("q")) if trail.group("q") else None
        unit = _unit_from_text(trail.group("unit"))
        if metric and unit in {"oz", "lb", "tasse", None}:
            quantity, unit = _quantity(metric.group("q")), metric.group("unit").lower()
            rest = _METRIC_PAREN.sub("", rest)
        if quantity is None and unit is None and not (in_section or bulleted):
            continue
        return [_item(name, quantity, unit, rest)]
    if (in_section or bulleted) and len(text.split()) <= 9 and not text.endswith(("!", "?")):
        if "(" not in text:  # "Sel, poivre" or "sel et poivre": one ingredient each
            parts = [part for part in re.split(r",|\bet\b|&|\+", text) if part.strip()]
            if len(parts) > 1 and all(len(part.split()) <= 3 for part in parts):
                return [_item(part, None, None) for part in parts]
        return [_item(text, None, None)]
    return None


def _is_ingredients_header(line: str) -> bool:
    return (
        bool(_INGREDIENTS_HEADER.search(line))
        and len(line.split()) <= 9
        and not _QUANTIFIED.search(line)
    )


def _is_subheader(line: str) -> bool:
    """'Pour la garniture :', 'Ganache chocolat :', 'LA SAUCE' style section names."""
    if _BULLET.match(line) or re.search(r"\d", line):
        return False
    words = len(line.split())
    if (line.endswith(":") and words <= 8) or (line.isupper() and words <= 4):
        return True
    return bool(re.match(r"^pour (?:la|le|les|l'|un|une|des)\b", line, re.I)) and words <= 8


def _title(line: str) -> str:
    """The dish name in a caption's first line: before the first sentence end or separator."""
    title = _SERIES.sub("", line) if _SERIES.search(line) else line
    title = re.split(r"\s*[.!?]\s|,\s|\s[-–—]\s|:\s", title, maxsplit=1)[0]
    title = re.sub(r"\s+\d+/\d+$", "", title).strip(" ,;:.-–!")
    if title.isupper():
        title = title.capitalize()
    return title[:1].upper() + title[1:120]


def _minutes(match: re.Match[str]) -> int:
    hours = match.group("u").lower().startswith("h")
    return int(match.group("n")) * (60 if hours else 1) + int(match.group("m") or 0) * hours


def _servings(line: str) -> int | None:
    found = _SERVINGS.search(line) or _SERVINGS_PAREN.search(line)
    if found is None:
        return None
    what = found.group("what")
    if re.match(r"min|h\b|°", what, re.I) or re.fullmatch(_UNIT, what, re.I):
        return None  # "pour 2 litres" is a quantity
    count = int(found.group("n"))
    return count if 1 <= count <= 100 else None


def _tags(hashtags: Iterable[str]) -> list[str]:
    tags = (tag.strip().lstrip("#").lower() for tag in hashtags)
    return [tag for tag in dict.fromkeys(tags) if tag and tag not in _NOISE_TAGS][:MAX_TAGS]


# --- parser -------------------------------------------------------------------------------------


class _Reader:
    """Reads a recipe line by line: intro -> ingredients <-> steps, then an outro (signature)."""

    def __init__(self) -> None:
        self.state = "intro"
        self.title: str | None = None  # None until the first content line
        self.servings: int | None = None
        self.prep: int | None = None
        self.cook: int | None = None
        self.items: list[_Item] = []
        self.steps: list[str] = []
        self.notes: list[str] = []
        self.current: list[str] = []  # lines of the step being read
        self.bulleted = 0  # bulleted ingredient lines seen

    def flush(self) -> None:
        if self.current:
            self.steps.append(" ".join(self.current).strip())
            self.current.clear()

    def add_step(self, text: str) -> None:
        self.flush()
        if len(text) > 240:
            self.steps.extend(_sentences(text))
        else:
            self.current.append(text)

    def read(self, raw: str) -> bool:
        """Read one line; False once the rest of the text is a repeat in another language."""
        if _LANGUAGE_SWITCH.search(raw):
            return False
        line = _drop_cta_sentences(_clean(raw))
        if _is_noise(line):
            if _CTA.search(line) and (self.items or self.steps):
                self.flush()
                self.state = "outro"  # only a new ingredient list restarts
            return True
        self._numbers(line)
        if self.title is None:
            self.title = ""
            section = _is_subheader(line) and not line.isupper()  # "CHIPS DE CREVETTES" is a title
            if not (_is_ingredients_header(line) or section or _BULLET.match(line)):
                self.title = _title(line)
                return True
        self._content(line)
        return True

    def _numbers(self, line: str) -> None:
        if self.servings is None:
            self.servings = _servings(line)
        if self.cook is None and (cook := _COOK.search(line)):
            self.cook = _minutes(cook)
        if self.prep is None and (prep := _PREP.search(line)):
            self.prep = _minutes(prep)

    def _content(self, line: str) -> None:
        if _NOTE.match(line):
            self.flush()
            self.notes.append(_NOTE.sub("", line).strip(" :-–") or line)
            return
        if inline := _STEPS_HEADER_INLINE.match(line):  # "Instructions: Dans un saladier..."
            self.flush()
            self.state = "steps"
            self.steps.extend(_sentences(inline.group("rest")))
            return
        quantified_bullet = bool(_BULLET.match(line) and re.search(r"\d", line))
        if self.state == "outro" and not (_is_ingredients_header(line) or quantified_bullet):
            return
        if _STEPS_HEADER.match(line) and len(line.split()) <= 6:
            self.flush()
            self.state = "steps"
            rest = line.split(":", 1)[1].strip() if ":" in line else ""
            if len(rest.split()) > 4:
                self.steps.extend(_sentences(rest))
            return
        if _is_ingredients_header(line):
            self.flush()
            self.state = "ingredients"
            return
        if _COOK.search(line) and len(line.split()) <= 6:
            self.notes.append(line)  # "Cuisson : 15 min à 180°C"
            return
        numbered = _NUMBERED.match(line)
        if numbered and not (
            self.state == "ingredients"
            and _ingredients(line, True)
            and not _looks_like_step(numbered.group("rest"))
        ):
            self.flush()
            self.state = "steps"
            rest = numbered.group("rest").strip()
            # "1. Prépare la pâte :" or "1 Les petits pois": a group title, its text follows
            short = len(rest.split()) <= 5
            if rest and not (short and (rest.endswith(":") or not _looks_like_step(rest))):
                self.current.append(rest)
            return
        if quantified_bullet and (items := _ingredients(line, in_section=True)):
            self.flush()  # a quantified bullet always is an ingredient, even after steps
            self.state = "ingredients"
            self.bulleted += 1
            self.items.extend(items)
            return
        if _is_subheader(line):
            self.flush()
            if self.state != "steps":
                self.state = "ingredients"
            return
        if (
            self.state == "ingredients"
            and self.bulleted >= 2
            and not _BULLET.match(line)
            and not re.search(r"\d", line)
            and len(line.split()) <= 6
            and not _looks_like_step(line)
        ):
            return  # a sub-section name between bulleted groups
        if self.state != "steps" and (
            items := _ingredients(line, in_section=self.state == "ingredients")
        ):
            self.state = "ingredients"
            self.bulleted += bool(_BULLET.match(line))
            self.items.extend(items)
            return
        if self.state == "steps" or _looks_like_step(line):
            self.state = "steps"
            wrapped = self.current and not self.current[-1].rstrip().endswith((".", "!", ":"))
            if wrapped and not _STEP_START.match(line):
                self.current.append(line)  # continuation of a step cut over two lines
            else:
                self.add_step(line)

    def draft(self, hashtags: Iterable[str]) -> Draft:
        self.flush()
        notes = [*self.notes, *(f"{i.name} : {i.remark}" for i in self.items if i.remark)]
        return Draft(
            title=self.title or "",
            servings=self.servings,
            prep_time_min=self.prep,
            cook_time_min=self.cook,
            ingredients=[
                Ingredient(name=item.name, quantity=item.quantity, unit=item.unit)
                for item in self.items
                if item.name
            ],
            steps=self.steps,
            notes="\n".join(notes),
            tags=_tags(hashtags),
        )


def parse_recipe(lines: Iterable[str], hashtags: Iterable[str] = ()) -> Draft:
    """The recipe written in `lines` (a caption, text read on images, pasted text)."""
    reader = _Reader()
    for line in lines:
        if not all(reader.read(part) for part in line.splitlines()):
            break
    return reader.draft(hashtags)


# --- chapter ------------------------------------------------------------------------------------

_CHAPTER_KEYWORDS = {
    Category.boisson: "cocktail mocktail smoothie limonade boisson latte milkshake spritz sangria "
    "jus citronnade infusion",
    Category.dessert: "gateau cake tarte tartelette cookie brownie muffin mousse tiramisu buche "
    "liegeois glace sorbet crepe madeleine biscuit shortbread napolitain flan clafoutis compote "
    "dessert patisserie gouter fondant cheesecake meringue chantilly brioche viennoiserie beignet "
    "cupcake financier cannele macaron praline crumble pudding granola",
    Category.aperitif: "apero aperitif dip tapas bouchee toast rillettes tartinade houmous hummus "
    "chips gressin feuillete amuse verrine trempette tapenade gougere blini cracker accra "
    "samoussa nem",
    Category.entree: "entree salade soupe veloute gaspacho tartare carpaccio terrine bouillon",
    Category.accompagnement: "frite puree gratin accompagnement legume riz "
    "patate pain focaccia galette poelee ratatouille",
    Category.base: "sauce pickle confiture vinaigrette pesto mayonnaise condiment "
    "marinade saumure caramel ganache coulis chutney ketchup",
}


def chapter_of(title: str, tags: Iterable[str]) -> Category | None:
    """The book chapter named by keywords in the title (weight 3) and tags (weight 2), if any."""
    scores: Counter[Category] = Counter()
    for text, weight in [(title, 3), *((tag, 2) for tag in tags)]:
        words = {_singular(word) for word in _fold(text).split()}  # "Crêpes" names a crêpe
        for category, keywords in _CHAPTER_KEYWORDS.items():
            scores[category] += weight * len(words & {_singular(k) for k in keywords.split()})
    best = scores.most_common(1)
    return best[0][0] if best and best[0][1] > 0 else None


# --- grounding the Gemini backup ----------------------------------------------------------------

_STOPWORDS = {
    "de", "d", "du", "des", "la", "le", "les", "l", "a", "au", "aux", "en", "et", "ou", "un",
    "une", "pour", "avec", "sans", "sur", "dans", "par", "the", "of", "and", "or", "an", "with",
    "to", "frais", "fraiche", "fraiches", "bien", "petit", "petite", "gros", "grosse",
}  # fmt: skip
_NUMBER = re.compile(r"(\d+(?:[.,]\d+)?)(?:\s*/\s*(\d+))?")


def _fold(text: str) -> str:
    """Lowercase, no accents, ligatures spelt out, letters and digits only."""
    text = text.lower().replace("œ", "oe").replace("æ", "ae").replace("’", "'")
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _tokens(text: str) -> set[str]:
    """Content words, plural 's'/'x' cut: 'des œufs frais' -> {'oeuf'}."""
    words = (word for word in _fold(text).split() if word not in _STOPWORDS and len(word) > 1)
    return {_singular(word) for word in words}


def _singular(word: str) -> str:
    """A folded word without its plural 's'/'x': 'crepes' -> 'crepe', 'gateaux' -> 'gateau'."""
    return word[:-1] if len(word) > 3 and word.endswith(("s", "x")) else word


def _named_in(name: str, source_tokens: set[str]) -> bool:
    words = {word for word in _tokens(name) if not word.isdigit()}
    if not words:
        return True
    hits = len(words & source_tokens)
    return hits == len(words) if len(words) == 1 else hits / len(words) >= 0.5


def _number(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _numbers(text: str, words: bool = False) -> set[str]:
    """Numbers in `text` as canonical strings; '½' and '1/2' also give '0.5'."""
    for char, fraction in _VULGAR.items():
        text = text.replace(char, f" {fraction}")
    found = set()
    for whole, divisor in _NUMBER.findall(text):
        value = float(whole.replace(",", "."))
        found.add(_number(value))
        if divisor:
            found.add(_number(float(divisor)))
            if 0 < value < int(divisor):
                found.add(_number(value / int(divisor)))
    if words:  # "deux œufs" supports a "2" in the answer
        folded = set(_fold(text).split())
        found |= {value for word, value in _WORD_NUMBERS.items() if word in folded}
    return found


def ground(recipe: TextRecipe, source: str, *, check_names: bool) -> tuple[Draft, int]:
    """Keep what `source` supports; return the draft and how many items were cleared or dropped.

    A quantity whose numbers the source lacks is cleared, a step or note line with such a
    number is dropped and, with `check_names`, so is an ingredient the source does not name.
    `check_names` is for a French source only: a translation renames every ingredient.
    """
    numbers = _numbers(source, words=True)
    tokens = _tokens(source)
    changed = 0
    ingredients = []
    for ingredient in recipe.ingredients:
        if check_names and not _named_in(ingredient.name, tokens):
            changed += 1
            continue
        if ingredient.quantity and not _numbers(ingredient.quantity) <= numbers:
            ingredient = ingredient.model_copy(update={"quantity": None, "unit": None})
            changed += 1
        ingredients.append(ingredient)
    steps = [step for step in recipe.steps if _numbers(step) <= numbers]
    notes = [line for line in recipe.notes.splitlines() if _numbers(line) <= numbers]
    changed += len(recipe.steps) - len(steps) + len(recipe.notes.splitlines()) - len(notes)
    draft = Draft(title=recipe.title, ingredients=ingredients, steps=steps, notes="\n".join(notes))
    return draft, changed
