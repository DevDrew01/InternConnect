"""Marks the risky parts of a resume bullet before it is approved (PLAN.md Phase 16, steps 16B and 16C).

Must be removed: phone numbers, emails, ID numbers, and any number, skill, leadership word or results word that the report
does not contain. Needs one tick: leadership and results words that are in the report, a likely name, a run-on sentence.
Needs a short reason: other words an edit adds, or a limiting word it takes out. The rules only look for wording: they
do not accuse anyone, they can mark an honest bullet and they can miss a risky one. English only, no language model.
"""
import re
import unicodedata
from decimal import Decimal

DASHES = str.maketrans({char: '-' for char in '‐‑‒–—−'} | {'’': "'", '‘': "'"})
MAX_WORDS = 35
MAX_JOINS = 3

REASONS = {
    'phone': 'This looks like a phone number.',
    'email': 'This looks like an email address.',
    'id': 'This looks like an ID or account number. Write amounts and lists with commas.',
    'number': 'This number is not in the report.',
    'claim': 'This claim is not in the report.',
    'skill': 'This skill is not in the report.',
    'leadership': 'This says the intern led or managed. Check that the report supports it.',
    'result': 'This claims a result. Check that the report supports it.',
    'name': 'This may be the name of a person. Remove it if it is not needed.',
    'run-on': 'This is long or lists several tasks. Check that it reads well.',
    'new word': 'This word is not in the report. Give a short reason.',
    'removed': 'The edit takes out a word that limits the claim. Give a short reason.',
    'left out': 'The system left this sentence out and it was edited. Give a short reason.',
}
BLOCKING = ('phone', 'email', 'id', 'number', 'claim', 'skill')
REASONED = ('new word', 'removed', 'left out')   # worst first; where marks meet, the first kind in REASONS is kept

EMAIL = re.compile(r"[\w.+-]{1,64}\s?(?:@|\(at\)|\[at\])\s?[\w-]{1,63}(?:\s?(?:\.|\bdot\b)\s?[A-Za-z][\w-]{1,62}){1,4}"
                   r"|[\w.+-]{2,64}@[\w-]{2,63}|[\w.+-]{2,64}\s+at\s+[\w-]{2,63}\s+dot\s+\w{2,20}", re.I)
MOBILE = re.compile(r'(?<![\d.])(?:\(?\+?63\)?|\(?0(?=[\s\-.()/]{0,2}9))[\s\-.()/]{0,3}9(?:[\s\-.()/]{0,2}\d){9}(?!\d)')
LANDLINE = re.compile(r'(?<![\d-])(?:\(0\d{1,2}\)\s?|0\d{1,2}[\s-])\d{3,4}[\s-]?\d{4}(?![\d-])')
NEAR_PHONE = re.compile(r'\b(?:tel|telephone|phone|landline|hotline|mobile|cell|cellphone|viber|contact|call(?:ed)?)\b[^\d]{0,25}((?:\d{1,2}[\s-])?\d{3,4}[\s-]?\d{4})(?![\d-])', re.I)
LABELLED_ID = re.compile(
    r"\b(?:(?:student|employee|emp|account|acct|member|license|licence|card|reference)\.?\s*(?:id|no\b\.?|numbers?|num|#)|id\s*(?:no\b\.?|number|#)|id(?=\s*[:#]|\s+\S*\d)"
    r"|(?:account|acct)(?=\s+\d{6})|sss|tin|gsis|philhealth|pag-?ibig|passport|umid)(?:\s*(?:no\b\.?|number|#))?\s*[:#]?\s*((?=[A-Za-z0-9-]{0,20}\d)(?:[A-Za-z]{0,3}-?)\d(?:[ -]?\d){2,20}[A-Za-z]?)(?![\w])", re.I)
DIGIT_RUN = re.compile(r'(?<![\d.,])\d(?:[ -]?\d){8,30}(?![\d,])')
# Dates and school years hold many digits but are not ID numbers.
NOT_ID = re.compile(r'(?<![\d-])(?:(?:19|20)\d\d-\d\d?-\d\d?|\d\d?-\d\d?-(?:19|20)\d\d|(?:19|20)\d\d ?- ?(?:19|20)\d\d)(?![\d-])')
SHORT_ID = re.compile(r'(?<![\d-])\d{2}-\d{4}-\d{4,6}(?![\d-])')

UNITS = {word: value for value, word in enumerate(
    'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split())}
TENS = {word: value for value, word in enumerate('twenty thirty forty fifty sixty seventy eighty ninety'.split(), start=2)}
SCALES = {'hundred': 100, 'thousand': 1000, 'million': 1000000}
_WORDS = '|'.join(list(TENS) + list(UNITS) + list(SCALES))
WORD_NUMBER = re.compile(rf'\b(?:(?:{_WORDS})(?:(?:[ -]| and )(?:{_WORDS}))*|hundreds|thousands|millions|dozens?)\b', re.I)
NUMBER = re.compile(r'(?<![\w.])\d[\d,]*(?:\.\d+)?(?:k\b\+?|\+|\s?%|\s(?:percent|per cent)\b)?', re.I)

LEADERSHIP = re.compile(r'\b(?:led|leading (?:the|a|an|our|my)|spearhead(?:ed|ing)|supervis(?:ed|ing)|manag(?:ed|ing)(?! to\b)|direct(?:ed|ing) (?:the|a|an)|oversaw|overseeing|'
                        r'headed (?:the|a|an)|mentored|mentoring|founded|in charge of|head of|(?:team|project|group|shift) (?:leader|lead|manager|head))\b', re.I)
RESULT = re.compile(r'\b(?:increas(?:e|es|ed|ing)|improv(?:e|es|ed|ing)|reduc(?:e|es|ed|ing)|decreas(?:e|es|ed|ing)|boost(?:s|ed|ing)?|'
                    r'doubl(?:ed|ing)|tripl(?:ed|ing)|optimiz(?:ed|ing)|streamlin(?:ed|ing)|enhanc(?:ed|ing)|maximiz(?:ed|ing)|minimiz(?:ed|ing)|'
                    r'eliminat(?:ed|ing)|exceed(?:ed|ing)|accelerat(?:ed|ing)|achiev(?:ed|ing)|surpass(?:ed|ing)|won|awarded)\b(?!-)', re.I)

CAP = r"[A-ZÑ][a-zñé]+(?:-[A-ZÑ][a-zñé]+)?"
PARTICLE = r'(?:(?:[Dd]ela|[Dd]e la|[Dd]el|[Dd]e los|[Dd]e|San|Sta\.|[Dd]elos)\s+)?'
TITLED = re.compile(r"\b(?:Mr|Mrs|Ms|Mx|Dr|Engr|Atty|Prof|Arch|Capt)\b\.?\s+" + PARTICLE + CAP + r'(?:\s+' + CAP + r')?'
                    r"|\b(?:Sir|Ma'am|Maam|Madam|Ate|Kuya|Chef)\s+" + PARTICLE + CAP)
ROLE_NAME = re.compile(r'\b(?:named|client|customer|guest|patient|student|supervisor|manager|teacher|classmate|officemate|co-intern|intern|colleague|coworker|co-worker|friend)\s+(' + CAP + r'(?:\s+' + CAP + r')?)')
NOT_NAMES = frozenset('service services relations council department dashboard records portal affairs information system systems office center centre '
                      'satisfaction support success desk accounts database list form forms handbook profile profiles experience manager team'.split())
FIRST_NAMES = frozenset('''juan jose maria ana anna pedro paolo paulo carlo carlos miguel gabriel rafael luis luisa antonio manuel ramon ricardo roberto
fernando francisco andres andrea angela angelica angelo patricia kristine christine cristina katrina kyla kyle john jhon james joshua justin jerome jericho
jayson jason jasmine janine jane jenny jennifer jessica jessa joana joanna joan maricel marites marivic michelle michael melissa nicole noel princess
rachelle rowena rosario rhea shiela sheila sofia sophia stephanie teresa theresa vanessa veronica vincent camille carmela cherry clarisse danica daniel
david dianne diana eduardo elena emmanuel erika erica eugene ferdinand geraldine gerald gloria harold ivan jacob joseph joel jomar julia julius karen
karl kenneth kevin kim leo leonardo lorna lourdes marco marvin matthew mary nathan neil oliver oscar raymond reymark rey robert rodel rodrigo ronald
rommel ruben ryan samantha samuel sandra sarah sean simon thomas tony trisha wilson aiesha andrew alfred allan arnel arvin benjie bianca bernard'''.split())
# As the first word of a bullet these are not read as names.
SURNAMES = frozenset('''santos reyes cruz garcia mendoza bautista villanueva ramos gonzales gonzalez fernandez torres aquino castillo rivera flores lopez
perez delacruz dizon pascual salazar mercado navarro santiago soriano valdez domingo castro aguilar agana resuello tolentino manalo magsaysay lim tan
sy ocampo panganiban dimaculangan macaraeg hernandez martinez rodriguez sanchez ramirez gutierrez morales estrada corpuz evangelista ignacio javier
miranda natividad pineda salvador trinidad velasco vergara'''.split())
WORD = re.compile(CAP)

# Small words an edit may add freely.
FREE_WORDS = frozenset("""a an the and or of to in on at by for from with as into per via both each this that these those their
its it they them his her who which while during after before within also then up out between among across about
is are was were be been being has have had use used using our my we i one through other including""".split())
# Taking one of these out of a sentence makes the claim bigger.
LIMITS = re.compile(r"\b(?:not|no|never|none|without|almost|nearly|partly|partially|about|around|tried|attempted|failed|helped|helping|assisted|assisting|"
                    r"supported|supporting|observed|observing|shadowed|shadowing|learned|learning|team|some|few|instead of|rather than)\b|n't\b", re.I)
IRREGULAR = {'built': 'build', 'led': 'lead', 'made': 'make', 'ran': 'run', 'sent': 'send', 'shot': 'shoot', 'took': 'take', 'taken': 'take',
             'taught': 'teach', 'wrote': 'write', 'written': 'write', 'bound': 'bind', 'brought': 'bring', 'bought': 'buy', 'drew': 'draw',
             'drawn': 'draw', 'found': 'find', 'gave': 'give', 'given': 'give', 'held': 'hold', 'kept': 'keep', 'met': 'meet', 'paid': 'pay',
             'sold': 'sell', 'swept': 'sweep', 'oversaw': 'oversee', 'won': 'win', 'did': 'do', 'done': 'do', 'spoke': 'speak', 'saw': 'see',
             'upsold': 'upsell', 'troubleshot': 'troubleshoot', 'people': 'person', 'children': 'child', 'men': 'man', 'women': 'woman'}
TOKEN = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?")


def clean(text):
    """One line, without invisible characters, so that what is checked is what a reader sees."""
    return ' '.join(''.join(char if char.isspace() else '' if unicodedata.category(char) in ('Cc', 'Cf') else char for char in text).split())


def _flat(text):
    """Same length as the text, with look-alike digits, dashes and quotes made plain."""
    plain = (unicodedata.normalize('NFKC', char) for char in text.translate(DASHES))
    return ''.join(new if len(new) == 1 else old for new, old in zip(plain, text.translate(DASHES)))


def _value(text):
    """A number as it is compared: '1,200' and '1.2k' are the same, '50' and '50%' are not."""
    text = text.lower()
    number = Decimal(re.match(r'[\d,.]*\d', text).group().replace(',', ''))
    if 'k' in text:
        number *= 1000
    return f'{number.normalize():f}' + ('%' if '%' in text or 'per' in text else '+' if '+' in text else '')


def _word_value(text):
    """'two hundred and five' is '205'. 'one' alone is not a number: it is mostly 'one of the'."""
    total = part = 0
    words = re.findall(r'[a-z]+', text.lower())
    if words == ['one'] or words[0] in ('hundreds', 'thousands', 'millions', 'dozen', 'dozens'):
        return None if words == ['one'] else words[0].rstrip('s')
    for word in words:
        if word in ('thousand', 'million'):
            total, part = total + (part or 1) * SCALES[word], 0
        elif word == 'hundred':
            part = (part or 1) * 100
        elif word != 'and':
            part += UNITS[word] if word in UNITS else TENS[word] * 10
    return str(total + part)


def _numbers(text):
    found = [(match, _value(match.group())) for match in NUMBER.finditer(text)]
    found += [(match, _word_value(match.group())) for match in WORD_NUMBER.finditer(text)]
    return [(match, value) for match, value in found if value is not None]


def _names(text):
    for match in TITLED.finditer(text):
        yield match.span()
    for match in ROLE_NAME.finditer(text):
        if not any(word.lower() in NOT_NAMES for word in match.group(1).split()):
            yield match.span(1)
    words = list(WORD.finditer(text))
    skip = -1
    for index, match in enumerate(words):
        if match.start() < skip or re.search(r'\b(?:San|Santa|Santo|Sta\.|Sto\.|St\.)\s$', text[max(0, match.start() - 7):match.start()]):
            continue
        following = words[index + 1] if index + 1 < len(words) and text[match.end():words[index + 1].start()] == ' ' else None
        if match.group().lower() in FIRST_NAMES or (match.start() and match.group().lower() in SURNAMES):
            end = following.end() if following and following.group().lower() in SURNAMES | FIRST_NAMES else match.end()
            skip = end
            yield match.start(), end


def _stem(word):
    """One form for 'test', 'tests', 'tested' and 'testing'."""
    word = re.sub(r"'s?$", '', word.lower())
    word = IRREGULAR.get(word, word)
    for ending, instead in (('ies', 'y'), ('ied', 'y'), ('ing', ''), ('ed', ''), ('es', ''), ('ly', ''), ('s', '')):
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            word = word[:-len(ending)] + instead
            break
    if len(word) > 3 and word[-1] == word[-2]:
        word = word[:-1]
    return word[:-1] if len(word) > 3 and word.endswith('e') else word


def _one_slip(first, second):
    """Whether two words differ by one letter added, dropped, changed or swapped with its neighbour."""
    if abs(len(first) - len(second)) > 1 or first[0] != second[0]:
        return False
    start = 0
    while start < min(len(first), len(second)) and first[start] == second[start]:
        start += 1
    rest = first[start:], second[start:]
    return rest[0][1:] == rest[1][1:] or rest[0][1:] == rest[1] or rest[0] == rest[1][1:] or (
        len(rest[0]) > 1 and len(rest[1]) > 1 and rest[0][:2] == rest[1][1::-1] and rest[0][2:] == rest[1][2:])


def _new_words(text, known_text):
    """Words that are not in the known text in any form. A corrected spelling of a long word is not new."""
    words = {word.lower() for word in TOKEN.findall(known_text)}
    stems = {_stem(word) for word in words}
    for match in TOKEN.finditer(text):
        word = match.group().lower()
        if word in FREE_WORDS or word in UNITS or word in TENS or word in SCALES or _stem(word) in stems:
            continue
        if len(word) >= 5 and any(_one_slip(word, other) for other in words if len(other) >= 5):
            continue
        yield match.span()


def plain(text):
    """The text without spaces, punctuation and capitals, to tell a real edit from a cosmetic one."""
    return re.sub(r'[\W_]', '', text.casefold())


# The only words a grammar fix may add or take out. Everything else must stay, in the same order.
LOOSE_WORDS = frozenset('a an the i my our also then'.split())
KEPT = re.compile(r"\d(?:[\d,.]*\d)?%?\+?|[^\W\d_]+(?:'[^\W\d_]+)?[+#]*")


def same_words(before, after):
    """Whether two lines say the same words and numbers in the same order. Endings, articles and punctuation may differ."""
    def words(text):
        found = KEPT.findall(_flat(clean(text)).lower())
        return [_stem(word) if word[-1].isalpha() else word for word in found if word not in LOOSE_WORDS]
    return words(before) == words(after)


def _spans(text, report):
    for match in EMAIL.finditer(text):
        yield 'email', match.span()
    for pattern in (MOBILE, LANDLINE):
        for match in pattern.finditer(text):
            yield 'phone', match.span()
    for match in NEAR_PHONE.finditer(text):
        yield 'phone', match.span(1)
    for match in LABELLED_ID.finditer(text):
        if sum(char.isdigit() for char in match.group(1)) >= 4:
            yield 'id', match.span(1)
    masked = NOT_ID.sub(lambda match: 'x' * len(match.group()), text)
    for pattern in (SHORT_ID, DIGIT_RUN):
        for match in pattern.finditer(masked):
            yield 'id', match.span()
    known = {value for _, value in _numbers(unicodedata.normalize('NFKC', report))}
    stems = {_stem(word) for word in TOKEN.findall(report)}
    for match, value in _numbers(text):
        if value not in known:
            yield 'number', match.span()
    for kind, pattern in (('leadership', LEADERSHIP), ('result', RESULT)):
        for match in pattern.finditer(text):
            words = [word for word in TOKEN.findall(match.group()) if word.lower() not in FREE_WORDS]
            yield kind if all(_stem(word) in stems for word in words) else 'claim', match.span()
    for span in _names(text):
        yield 'name', span


def find(text, report, draft=None, skills=(), left_out=False):
    """The warnings of one bullet, in reading order: [{kind, key, text, start, end, reason, blocks, needsReason}].

    A warning about the whole bullet marks no words (start equals end). `draft` is given when the text may be an edit of it;
    `skills` are the skills of the edit that its report does not name (ai-service), `left_out` is true when the bullet
    comes from a sentence the system left out."""
    flat = _flat(text)
    edited = draft is not None and plain(text) != plain(draft)
    order = list(REASONS)
    spans = set(_spans(flat, _flat(report)))
    if edited:
        for skill in skills:
            found = re.search(r'(?<!\w)' + re.escape(skill) + r'(?!\w)', flat, re.I)
            spans.add(('skill', found.span() if found else (len(text), len(text))))
    kept = []
    for kind, (start, end) in sorted(spans, key=lambda item: (order.index(item[0]), item[1][0] - item[1][1], item[1][0])):
        if not any(start < other_end and other_start < end for _, other_start, other_end in kept):
            kept.append((kind, start, end))
    whole = len(text), len(text)
    if len(flat.split()) > MAX_WORDS or len(re.findall(r'\b(?:and|then)\b', flat, re.I)) >= MAX_JOINS:
        kept.append(('run-on', *whole))
    reasoned = set()
    if edited:
        for start, end in _new_words(flat, _flat(report) + ' ' + _flat(draft)):
            met = [item for item in kept if item[1] < end and start < item[2]]
            reasoned.update(item for item in met if item[0] not in BLOCKING)
            if not met:
                kept.append(('new word', start, end))
        limits = lambda value: {match.lower() for match in LIMITS.findall(_flat(value))}
        if limits(draft) - limits(text):
            kept.append(('removed', *whole))
        if left_out:
            kept.append(('left out', *whole))
    named = ', '.join(skills)
    return [dict(kind=kind, key=f'{kind}:{text[start:end].lower()}', text=text[start:end], start=start, end=end,
                 reason=f'{REASONS[kind]} ({named})' if kind == 'skill' and start == end else REASONS[kind], blocks=kind in BLOCKING,
                 needsReason=kind in REASONED or (kind, start, end) in reasoned) for kind, start, end in sorted(kept, key=lambda item: item[1])]


def needs_tick(warning):
    return not warning['blocks'] and warning['kind'] not in REASONED
