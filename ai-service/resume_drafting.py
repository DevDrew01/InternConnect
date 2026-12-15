"""Rule-based drafting of resume bullets from an approved accomplishment report (thesis Chapter 3).

Steps: normalize the text, split it into task statements, turn each statement into a bullet and find the
O*NET skills it names. A bullet only removes or re-forms the intern's own words and nothing is added, so every
bullet can be checked against its source sentence. English only. When it is not clear that the intern did the
work, the sentence is not drafted; it is listed as left out, with the reason, so the coordinator can decide
(PLAN.md Phase 16, step 16A). A coordinator approves each bullet before it reaches a resume.
"""
import re
import unicodedata

METHOD = 'rules-v2'
MAX_BULLETS = 8
MAX_BULLET_CHARS = 500
MAX_SKILL_WORDS = 6
MAX_WORDS = 40           # a longer sentence holds several tasks and is left to the coordinator
MAX_STATEMENTS = 300     # sentences read from one report
MAX_SOURCE_CHARS = 2000

# Why a sentence is left out. The coordinator's page turns these into words.
REASONS = ('question', 'language', 'negative', 'planned', 'unfinished', 'mixed', 'opinion', 'passive', 'other person',
           'no task', 'long', 'duplicate', 'limit', 'too many')

QUOTES = str.maketrans({'‘': "'", '’': "'", '“': '"', '”': '"'})
LIST_MARK = re.compile(r'^\s*(?:[-*•‣◦▪–—]+|\(?\d{1,2}[.)](?=\s)|[a-z]\)(?=\s))\s*')
ABBREVIATIONS = re.compile(r'(?<!\w)(?:e\.g\.|i\.e\.|vs\.|Mr\.|Mrs\.|Ms\.|Dr\.|Engr\.|Prof\.|Atty\.|St\.|approx\.|dept\.|[A-Z]\.(?=\s+[A-Z][a-z]))')
# These may also end a sentence, so they only count as abbreviations before a lower-case word.
SOFT_ABBREVIATIONS = re.compile(r'(?<!\w)(?:etc\.|a\.m\.|p\.m\.|Inc\.|Corp\.|Co\.|Ltd\.)(?=\s+[a-z])')

BASE_VERBS = """accomplish add adjust administer advise aid analyze answer apply arrange ask assemble assess assign
assist attend audit automate balance brief build calculate catalog check classify clean close code collaborate
collect compile complete compose compute conduct configure connect consolidate construct contribute control
coordinate correct count create debug deliver demonstrate deploy design develop diagnose digitize direct discuss
document draft edit encode enter evaluate examine explain facilitate file fix follow format generate greet guide
handle help identify implement improve inform input inspect install integrate interview inventory investigate
issue join label lead learn list log maintain make manage map measure merge migrate model modify monitor observe
operate order organize orient outline pack participate perform photocopy plan post practice prepare present print
process produce program promote proofread provide publish purchase receive reconcile record recommend refactor
register release remove repair replace report research resolve respond restock review revise run scan schedule
screen secure send serve set shadow shoot sort store study submit summarize supervise support survey tabulate
take task teach test track train transcribe transfer translate troubleshoot update upload use validate verify
wash welcome write
advertise back bake bill bind blend book bring brew brush budget buy carry carve cater chop cook crimp cut decorate
deposit disburse disinfect dispatch display distribute draw dust encrypt escort establish fold forecast fry garnish
grill hold host initiate invoice iron journalize keep knead laminate launch load market meet mix mop negotiate onboard
optimize patch pay peel plate polish pour price program query reboot recruit refer reformat refresh reserve reset
restore rinse sanitize season seal seat select sell shred simulate sketch slice solder spearhead stamp steam stir
streamline supply sweep swap tag tidy trim troubleshoot tutor unload upsell usher vacuum weigh wipe wire wrap
film find photograph work communicate ensure give""".split()
IRREGULAR_PAST = {'build': 'built', 'input': 'input', 'lead': 'led', 'make': 'made', 'run': 'ran', 'send': 'sent',
                  'set': 'set', 'shoot': 'shot', 'take': 'took', 'teach': 'taught', 'write': 'wrote',
                  'bind': 'bound', 'bring': 'brought', 'buy': 'bought', 'cut': 'cut', 'draw': 'drew', 'find': 'found', 'give': 'gave', 'hold': 'held',
                  'keep': 'kept', 'meet': 'met', 'pay': 'paid', 'reset': 'reset', 'sell': 'sold', 'sweep': 'swept',
                  'troubleshoot': 'troubleshot', 'upsell': 'upsold'}
DOUBLED = {'control', 'debug', 'format', 'log', 'map', 'plan', 'run', 'scan', 'set', 'submit', 'transfer', 'program', 'chop', 'mop', 'refer', 'reformat',
           'stir', 'swap', 'tag', 'trim', 'wrap'}


def _past(verb):
    if verb in IRREGULAR_PAST:
        return IRREGULAR_PAST[verb]
    if verb.endswith('e'):
        return verb + 'd'
    if len(verb) > 1 and verb.endswith('y') and verb[-2] not in 'aeiou':
        return verb[:-1] + 'ied'
    return verb + (verb[-1] if verb in DOUBLED else '') + 'ed'


def _gerund(verb):
    if verb.endswith('e') and not verb.endswith('ee'):
        return verb[:-1] + 'ing'
    return verb + (verb[-1] if verb in DOUBLED or verb == 'input' else '') + 'ing'


PAST = {verb: _past(verb) for verb in BASE_VERBS}
ACTION_WORDS = frozenset(PAST.values()) | frozenset(_gerund(verb) for verb in BASE_VERBS)

# Anything that says the work did not happen, or has not happened yet, is never turned into an accomplishment.
NEGATED = re.compile(r"\b(?:not|never|unable|cannot|nothing|nobody|neither|nor|none|hardly|barely|unsuccessfully|zero|failed to|"
                     r"without being able|without success)\b|\bno\b(?!\.)|n't\b", re.I)
PLANNED = re.compile(r"\b(?:will|shall|should|would like|going to|plans? to|planning to|hopes? to|want(?:s|ed)? to|"
                     r"needs? to|have to|has to|tomorrow|next (?:week|day|month))\b|'ll\b", re.I)
UNFINISHED = re.compile(r'\b(?:tried|attempt(?:ed|ing)?|partially|partly|halfway|(?:almost|nearly)(?! (?:\d|all|every|a (?:hundred|dozen)))|'
                        r'(?:start(?:ed)?|began|begun) (?:to|with|on|\w+ing)|supposed to|in progress|(?:could|would|should|might|may) have|'
                        r'if (?:i|we))\b', re.I)
MIXED = re.compile(r'\b(?:but|however|although|though)\b', re.I)
# Common Filipino words, as written in lower case. One is enough: a mixed sentence is left to the coordinator.
OTHER_LANGUAGE = re.compile(r'\b(?:ako|ko|akin|aking|mga|ang|ng|nang|sa|yung|kami|namin|natin|naman|kasi|dahil|din|rin|siya|niya|nila|[Hh]indi|[Nn]ag-[a-z]+)\b')
COMMENTARY = re.compile(r'^(?:i\b|it\b|this\b|these\b|there\b|overall\b|thank|the experience\b|my experience\b)', re.I)

LEADING_PHRASE = re.compile(
    r'^(?:(?:also|then|and|so|additionally|furthermore|moreover|today|yesterday|(?:this|last) '
    r'(?:week|day|morning|afternoon|month)|(?:on|every) (?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)|'
    r'(?:in|on|during|for) (?:the|this) (?:week|morning|afternoon|day)|(?:during|for|on) (?:my |the )?'
    r'(?:first|second|third|fourth|fifth|last|\d+(?:st|nd|rd|th)) (?:week|day)),?\s+'
    r'|(?:first(?:ly)?|second(?:ly)?|next|lastly|finally|afterwards?|after that),\s+)', re.I)
TEAM_SUBJECT = re.compile(r"^(?:(?:together,? )?we(?:'ve)?|(?:my |our )?team and i|i and (?:my|our) team|(?:my|our) team)\s+", re.I)
SELF_SUBJECT = re.compile(r"^i(?:'ve)?\s+", re.I)
AUXILIARY = re.compile(r'^(?:was|were|am|have|has|had(?! to\b)|also|then|successfully|personally|finally)\s+', re.I)
PEOPLE = (r'(?:supervisors?|managers?|boss(?:es)?|chefs?|cooks?|waiters?|waitress(?:es)?|staff|officers?|accountants?|engineers?|'
          r'technicians?|developers?|programmers?|trainers?|mentors?|coordinators?|owners?|heads?|leads?|leaders?|seniors?|'
          r'co-?workers?|colleagues?|officemates?|classmates?|co-?interns?|interns?|teammates?|partners?|cashiers?|clerks?|'
          r'assistants?|employees?|personnel|team|guests?|customers?|clients?|teachers?|professors?|one|else)')
# "was taught", "got assigned", "have been asked": something was done to the intern.
PASSIVE_SELF = re.compile(r"^(?:(?:have|has|had)\s+)?(?:(?:was|were|am|are|is|got|been|being)\s+)+(?:(?:[a-z]+ly|also|then|first)\s+)*([a-z]+)", re.I)
PARTICIPLES = frozenset('given shown sent chosen told made put'.split())
BARE_PASSIVE = re.compile(r'^(?:(?:trained|taught|assigned|tasked|oriented|briefed|instructed|asked|told|introduced|exposed|informed|given|'
                          r'shown|sent|selected|chosen|invited|allowed|required)\s+(?:by|to|on|in|how|about|as|with)'
                          r'|(?:assisted|supervised|guided|helped|evaluated|interviewed|scheduled|coached|mentored)\s+by)\b', re.I)
BY_PERSON = re.compile(r'\bby\s+(?:(?:my|our|the|a|an)\s+(?:[\w-]+\s+){0,3}' + PEOPLE + r'|(?:him|her|them|others?|someone))\b', re.I)
BY_ME = re.compile(r'\b(?:was|were|is|are|been)\s+(?:[a-z]+ly\s+)?([a-z]+)\s+(?:[^,;]*\s)?by me$', re.I)
JOIN = r'(?:\b(?:and|then|while|when|as|after|before|because|since|so|which|that)\s+|,\s*)(?:then\s+)?'
OTHER_CLAUSE = re.compile(JOIN + r'(?:(?:(?:my|our|the|a|an|another|one)\s+(?:[\w-]+\s+){0,2})?' + PEOPLE
                          + r'|he|she|they|someone|somebody|others)\s+(?:(?:[a-z]+ly|also|then)\s+)?([a-z]+)\b', re.I)
NAMED_CLAUSE = re.compile(JOIN + r'(?:(?:Sir|Maam|Mr\.|Ms\.|Mrs\.|Engr\.|Dr\.)\s+)?[A-Z][a-z]+\s+([a-z]+)\b')
# "Planned to update", "made to clean", "asked my classmate to finish": the intern did not do the work that is named.
NOT_DONE_BY_INTERN = re.compile(r'^(?:(?:planned|set|scheduled|made|prepared) to|made me|(?:asked|told|requested|instructed|paid|helped me)\b.*\bto)\s', re.I)
WHO_DID = re.compile(r'\bwho\s+(?:(?:[a-z]+ly|also|then)\s+)?([a-z]+)\b', re.I)
OTHER_PAST = frozenset('did redid rewrote redrew rebuilt had went came got began saw said told spoke'.split())
WATCHED = re.compile(r'\bwhile (?:i|we) (?:only |just )?(?:watched|observed|waited|looked on)\b', re.I)
DID_IT = re.compile(r'^(?:able to|had to|managed to|got to)\s+(?:(?:also|successfully)\s+)?([a-z]+)\b', re.I)


def normalize(text):
    """Consistent quotes and spacing, no control characters, no empty lines."""
    text = unicodedata.normalize('NFKC', text).translate(QUOTES).replace('\r\n', '\n').replace('\r', '\n')
    text = ''.join(char for char in text if char in '\n\t' or not unicodedata.category(char).startswith('C'))
    lines = (re.sub(r'\s+', ' ', line).strip() for line in text.split('\n'))
    return '\n'.join(line for line in lines if line)


def segment(text):
    """Split a report into sentences and list items, in the order written. Sentences may start in lower case."""
    hide = lambda match: match.group().replace('.', '\x00')
    statements = []
    for line in normalize(text).split('\n'):
        line = SOFT_ABBREVIATIONS.sub(hide, ABBREVIATIONS.sub(hide, LIST_MARK.sub('', line)))
        for part in re.split(r'(?<=[.!?])\s+(?=["\'(]?[A-Za-z0-9])|\s*;\s*', line):
            part = part.replace('\x00', '.').strip()
            if part:
                statements.append(part)
    return statements


def _strip_repeatedly(pattern, text):
    while True:
        shorter = pattern.sub('', text, count=1)
        if shorter == text:
            return text
        text = shorter


def _other_person_acts(text):
    """Does a later part of the sentence say that someone else did something?"""
    if WATCHED.search(text) or NOT_DONE_BY_INTERN.match(text):
        return True
    done = [match.group(1).lower() for pattern in (OTHER_CLAUSE, NAMED_CLAUSE, WHO_DID) for match in pattern.finditer(text)]
    return any(word in ACTION_WORDS or word in OTHER_PAST or word.endswith('ed') for word in done)


def assess(statement):
    """(bullet, '') for work the intern did, or ('', reason) when it is left to the coordinator. When unsure, leave it out."""
    text = statement.strip()
    if len(text) >= MAX_BULLET_CHARS:   # also keeps the patterns below quick
        return '', 'long'
    for pattern, reason in ((re.compile(r'\?["\')]*$'), 'question'), (OTHER_LANGUAGE, 'language'), (NEGATED, 'negative'),
                            (PLANNED, 'planned'), (UNFINISHED, 'unfinished'), (MIXED, 'mixed')):
        if pattern.search(text):
            return '', reason
    text = _strip_repeatedly(LEADING_PHRASE, text.rstrip(' .!,:'))
    team = bool(TEAM_SUBJECT.match(text))
    self_named = team or bool(SELF_SUBJECT.match(text))
    text = TEAM_SUBJECT.sub('', text) if team else SELF_SUBJECT.sub('', text)
    passive = PASSIVE_SELF.match(text)
    if passive:
        word = passive.group(1).lower()
        if word in PARTICIPLES or (word in ACTION_WORDS and not word.endswith('ing')) or word.endswith('ed'):
            return '', 'passive'
    text = _strip_repeatedly(AUXILIARY, text)
    done = DID_IT.match(text)
    if done and done.group(1).lower() in PAST:
        text = PAST[done.group(1).lower()] + text[done.end():]
    if COMMENTARY.match(text):
        return '', 'opinion'
    if BARE_PASSIVE.match(text) or BY_PERSON.search(text):
        return '', 'passive'
    words = re.findall(r"[a-z0-9']+", text.lower())
    if len(words) < 2:
        return '', 'no task'
    by_me = BY_ME.search(text)
    first = next((word for word in words if not (word.endswith('ly') and word not in ACTION_WORDS)), '')
    does_work = (first in ACTION_WORDS or text.lower().startswith(('responsible for', 'in charge of'))
                 or bool(by_me and by_me.group(1).lower() in ACTION_WORDS))
    if not does_work:
        # Work is named, yet the sentence starts with something other than what the intern did.
        return '', 'other person' if not self_named and any(word in ACTION_WORDS for word in words[:8]) else 'no task'
    if _other_person_acts(text):
        return '', 'other person'
    text = re.sub(r'\s+by me\b', '', text)
    text = re.sub(r'\b(and|then) I (?:also )?', r'\1 ', text)
    text = re.sub(r'\b(?:my|our)\b', 'the', text)
    text = re.sub(r'^(?:My|Our)\b', 'The', text)
    if team:
        text = 'As part of a team, ' + text[:1].lower() + text[1:]
    else:
        text = text[:1].upper() + text[1:]
    if len(words) > MAX_WORDS or len(text) >= MAX_BULLET_CHARS or words.count('then') > 1:
        return '', 'long'
    return text.rstrip(' .') + '.', ''


def draft_bullet(statement):
    """The bullet for one statement, or '' when it is left out."""
    return assess(statement)[0]


# Skill names people actually type, mapped to the O*NET spelling. Used only when the O*NET term is loaded.
EXACT_CASE_ALIASES = {'Excel': 'Microsoft Excel', 'MS Excel': 'Microsoft Excel', 'PowerPoint': 'Microsoft PowerPoint',
                      'MS Word': 'Microsoft Word', 'MS Office': 'Microsoft Office software',
                      'Microsoft Office': 'Microsoft Office software'}
ANY_CASE_ALIASES = {'html': 'Hypertext markup language HTML', 'css': 'Cascading style sheets CSS',
                    'sql': 'Structured query language SQL', 'photoshop': 'Adobe Photoshop',
                    'quickbooks': 'Intuit QuickBooks'}
# One-word names are matched as O*NET spells them; these are also unambiguous in lower case.
LOWER_CASE_NAMES = frozenset('canva docker figma git github javascript linux mysql php postgresql postman '
                             'programming python troubleshooting wordpress'.split())
# One-word names that are ordinary English words and would be matched by mistake.
AMBIGUOUS = frozenset({'Access', 'Act', 'C', 'Go', 'R', 'Teams', 'Word'})


def build_skill_index(terms):
    """(case-sensitive names, case-insensitive names), each mapping what is typed to the O*NET term."""
    exact, folded, known = {}, {}, set()
    for term in terms:
        term = term.strip()
        known.add(term)
        if ' ' in term:
            folded.setdefault(term.casefold(), term)
        elif term not in AMBIGUOUS:
            exact.setdefault(term, term)
            if term.casefold() in LOWER_CASE_NAMES:
                folded.setdefault(term.casefold(), term)
    for typed, term in EXACT_CASE_ALIASES.items():
        if term in known:
            exact.setdefault(typed, term)
            if ' ' in typed:
                folded.setdefault(typed.casefold(), term)
    for typed, term in ANY_CASE_ALIASES.items():
        if term in known:
            folded.setdefault(typed, term)
    return exact, folded


DENIED = re.compile(r"\b(?:without|instead of|rather than|in place of|other than|not|never|no)\b|n't\b", re.I)


def find_skills(statement, index):
    """O*NET skills named in a statement, longest name first, each reported once. Skills it says were not used are ignored."""
    exact, folded = index
    denied = DENIED.search(statement)
    if denied:
        # "Instead of Excel, used MySQL": the denial ends at the comma. Anywhere else it runs to the end of the sentence.
        end = statement.find(',') if denied.start() == 0 and ',' in statement else len(statement)
        statement = statement[:denied.start()] + statement[end:]
    tokens = [token.rstrip('.-/&') for token in re.findall(r'[A-Za-z0-9][A-Za-z0-9+#./&-]*', statement)]
    found, position = [], 0
    while position < len(tokens):
        for size in range(min(MAX_SKILL_WORDS, len(tokens) - position), 0, -1):
            phrase = ' '.join(tokens[position:position + size])
            term = exact.get(phrase) or folded.get(phrase.casefold())
            if term:
                if term not in found:
                    found.append(term)
                position += size
                break
        else:
            position += 1
    return found


def new_skills(text, report, index):
    """O*NET skills an edited bullet names that its report does not say were used. The report may spell them in any case."""
    in_report = set()
    for sentence in segment(report):
        for version in (sentence, sentence.upper(), re.sub(r"\b[a-z]", lambda match: match.group().upper(), sentence)):
            in_report.update(find_skills(version, index))
    found = []
    for sentence in segment(text):
        found.extend(skill for skill in find_skills(sentence, index) if skill not in in_report and skill not in found)
    return found


def review_report(report, index=({}, {})):
    """Every sentence of a report: up to MAX_BULLETS drafts, and the rest with the reason it was left out."""
    bullets, skipped, seen = [], [], set()
    statements = segment(report)
    for position, source in enumerate(statements[:MAX_STATEMENTS]):
        text, reason = assess(source)
        if not reason and text.casefold() in seen:
            reason = 'duplicate'
        elif not reason and len(bullets) == MAX_BULLETS:
            reason = 'limit'
        skills, kept = find_skills(source, index), source[:MAX_SOURCE_CHARS]
        if reason:
            skipped.append({'position': position, 'source': kept, 'reason': reason, 'skills': skills})
        else:
            seen.add(text.casefold())
            bullets.append({'position': len(bullets), 'source': kept, 'bullet': text, 'skills': skills})
    if len(statements) > MAX_STATEMENTS:
        skipped.append({'position': MAX_STATEMENTS, 'source': f'{len(statements) - MAX_STATEMENTS} more sentences were not read.',
                        'reason': 'too many', 'skills': []})
    return {'bullets': bullets, 'skipped': skipped}


def draft_bullets(report, index=({}, {})):
    """Only the drafts of review_report, each with the sentence it came from and the skills that sentence names."""
    return review_report(report, index)['bullets']
