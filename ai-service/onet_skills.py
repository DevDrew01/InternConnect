import csv
from functools import lru_cache
import re
from pathlib import Path
from typing import Iterable


ONET_DATA_DIR = Path(__file__).resolve().parent / 'onet_data'
SKILL_COLUMNS = {
    'essential_skills.csv': 'Element Name',
    'transferable_skills.csv': 'Element Name',
    'software_skills.csv': 'Workplace Example',
}


def _lookup_key(skill: str) -> str:
    return re.sub(r'\s+', ' ', skill).strip().casefold()


# Common ways people write a skill that O*NET names differently (PLAN.md row 18). Reviewed by hand: each entry points
# to the exact O*NET 31.0 name, and one whose O*NET name is missing from the loaded catalog is ignored. Plain words that
# are also other things ("Access", "Project", "Fields") are left out on purpose, and nothing here guesses at meaning:
# soft skills such as "Communication" or "Teamwork" have no single O*NET name and are kept as typed.
SKILL_ALIASES = {
    'excel': 'Microsoft Excel', 'word': 'Microsoft Word', 'powerpoint': 'Microsoft PowerPoint', 'ppt': 'Microsoft PowerPoint',
    'outlook': 'Microsoft Outlook', 'sharepoint': 'Microsoft SharePoint', 'power bi': 'Microsoft Power BI',
    'visual basic': 'Microsoft Visual Basic', 'java': 'Oracle Java', 'autocad': 'Autodesk AutoCAD',
    'quickbooks': 'Intuit QuickBooks', 'photoshop': 'Adobe Photoshop', 'illustrator': 'Adobe Illustrator',
    'premiere pro': 'Adobe Premiere Pro', 'indesign': 'Adobe InDesign',
    'js': 'JavaScript', 'java script': 'JavaScript', '.net': 'Microsoft .NET Framework', 'dotnet': 'Microsoft .NET Framework',
    'visual studio': 'Microsoft Visual Studio', 'asp.net': 'Microsoft ASP.NET', 'node': 'Node.js', 'nodejs': 'Node.js', 'node js': 'Node.js', 'vue': 'Vue.js', 'vuejs': 'Vue.js',
    'reactjs': 'React', 'react.js': 'React', 'react js': 'React',
    'sql': 'Structured query language SQL', 'html': 'Hypertext markup language HTML', 'html5': 'Hypertext markup language HTML',
    'css': 'Cascading style sheets CSS', 'css3': 'Cascading style sheets CSS',
    'problem solving': 'Complex Problem Solving', 'problem-solving': 'Complex Problem Solving',
    'listening': 'Active Listening', 'math': 'Mathematics', 'maths': 'Mathematics',
}
VENDOR_SHORT_FORMS = {'ms': 'Microsoft'}   # "MS Excel" -> "Microsoft Excel" when that name exists
ACRONYM_AT_END = re.compile(r'[A-Z][A-Z0-9]{1,5}')


def _acronyms(canonical_by_key: dict[str, str]) -> dict[str, str]:
    """'UML' -> 'Unified modeling language UML': names that end in the capitals of their own words. Only an abbreviation
    that points to one name is kept, and it is used only when typed in capitals (see normalize_skills)."""
    found: dict[str, set[str]] = {}
    for name in canonical_by_key.values():
        words = name.split()
        last = words[-1] if words else ''
        if len(words) >= 3 and ACRONYM_AT_END.fullmatch(last) and ''.join(word[0] for word in words[:-1]).upper() == last:
            found.setdefault(last, set()).add(name)
    return {short: next(iter(names)) for short, names in found.items() if len(names) == 1 and _lookup_key(short) not in canonical_by_key}


def _canonical_map(catalog: Iterable[str]) -> dict[str, str]:
    canonical_by_key = {}
    for term in catalog:
        cleaned = term.strip()
        if cleaned:
            canonical_by_key.setdefault(_lookup_key(cleaned), cleaned)
    return canonical_by_key


def _full_lookup(catalog: Iterable[str]) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    """(exact names, reviewed aliases, capital abbreviations), each by lookup key; an exact O*NET name always wins."""
    exact = _canonical_map(catalog)
    aliases = {key: exact[_lookup_key(target)] for key, target in SKILL_ALIASES.items()
               if key not in exact and _lookup_key(target) in exact}
    return exact, aliases, _acronyms(exact)


def _canonical(skill: str, exact: dict[str, str], aliases: dict[str, str], acronyms: dict[str, str]) -> str:
    key = _lookup_key(skill)
    if key in exact:
        return exact[key]
    if key in aliases:
        return aliases[key]
    first, _, rest = re.sub(r'^ms-', 'ms ', key).partition(' ')   # "MS-Excel" is written like "MS Excel"
    if first in VENDOR_SHORT_FORMS and rest:
        longer = _lookup_key(VENDOR_SHORT_FORMS[first] + ' ' + rest)
        if longer in exact:
            return exact[longer]
    if skill in acronyms:   # capitals only: "UML" is the modeling language, "Grass" is not a GIS package
        return acronyms[skill]
    return skill


@lru_cache(maxsize=4)
def _cached_canonical_map(catalog: tuple[str, ...]) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    return _full_lookup(catalog)


def normalize_skills(skills: Iterable[str], catalog: Iterable[str]) -> list[str]:
    """Use the O*NET name for exact matches (any case and spacing), reviewed aliases, "MS X" and capital abbreviations;
    keep anything else as typed.

    The service's catalog is a fixed tuple, so its lookup is built once (PLAN.md Phase 8: building it on every call took
    about 0.5 s per match request, and 20 students at once waited about 13 s). The result is the same either way.
    """
    lookup = _cached_canonical_map(catalog) if isinstance(catalog, tuple) else _full_lookup(catalog)

    normalized = []
    seen = set()
    for skill in skills:
        cleaned = re.sub(r'\s+', ' ', skill).strip()
        if not cleaned:
            continue
        canonical = _canonical(cleaned, *lookup)
        key = _lookup_key(canonical)
        if key not in seen:
            normalized.append(canonical)
            seen.add(key)
    return normalized


def load_skill_catalog(data_dir: Path = ONET_DATA_DIR) -> list[str]:
    """Read the locally downloaded O*NET 31.0 skill vocabularies, if present."""
    terms = []
    for filename, column in SKILL_COLUMNS.items():
        csv_path = data_dir / filename
        if not csv_path.is_file():
            continue
        with csv_path.open('r', encoding='utf-8-sig', newline='') as source:
            for row in csv.DictReader(source):
                term = row.get(column, '').strip()
                if term:
                    terms.append(term)
    return list(dict.fromkeys(terms))
