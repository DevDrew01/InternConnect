"""Rule-based drafting of resume bullets from an approved accomplishment report (thesis Chapter 3).

Steps: normalize the text, split it into task statements, turn each statement into a bullet and find the
O*NET skills it names. A bullet only removes or re-forms the intern's own words and nothing is added, so every
bullet can be checked against its source sentence. Statements that are negated, planned or only describe a
feeling are left out. A coordinator approves each bullet before it reaches a resume.
"""
import re
import unicodedata

METHOD = 'rules-v1'
MAX_BULLETS = 8
MAX_BULLET_CHARS = 500
MAX_SKILL_WORDS = 6

QUOTES = str.maketrans({'‘': "'", '’': "'", '“': '"', '”': '"'})
LIST_MARK = re.compile(r'^\s*(?:[-*•‣◦▪–—]+|\(?\d{1,2}[.)](?=\s)|[a-z]\)(?=\s))\s*')
ABBREVIATIONS = ('e.g.', 'i.e.', 'etc.', 'vs.', 'Mr.', 'Mrs.', 'Ms.', 'Dr.', 'Engr.', 'Prof.', 'Atty.')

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
wash welcome write""".split()
IRREGULAR_PAST = {'build': 'built', 'input': 'input', 'lead': 'led', 'make': 'made', 'run': 'ran', 'send': 'sent',
                  'set': 'set', 'shoot': 'shot', 'take': 'took', 'teach': 'taught', 'write': 'wrote'}
DOUBLED = {'control', 'debug', 'format', 'log', 'map', 'plan', 'run', 'scan', 'set', 'submit', 'transfer', 'program'}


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
NEGATED = re.compile(r"\b(?:not|never|unable|cannot|nothing|failed to|no longer|without being able)\b|n't\b", re.I)
PLANNED = re.compile(r"\b(?:will|shall|should|would like|going to|plans? to|planning to|hopes? to|want(?:s|ed)? to|"
                     r"needs? to|have to|has to|tomorrow|next (?:week|day|month))\b|'ll\b", re.I)
COMMENTARY = re.compile(r'^(?:i\b|it\b|this\b|these\b|there\b|overall\b|thank|the experience\b|my experience\b)', re.I)

LEADING_PHRASE = re.compile(
    r'^(?:(?:also|then|and|so|additionally|furthermore|moreover|today|yesterday|(?:this|last) '
    r'(?:week|day|morning|afternoon|month)|(?:on|every) (?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)|'
    r'(?:in|on|during|for) (?:the|this) (?:week|morning|afternoon|day)|(?:during|for|on) (?:my |the )?'
    r'(?:first|second|third|fourth|fifth|last|\d+(?:st|nd|rd|th)) (?:week|day)),?\s+'
    r'|(?:first(?:ly)?|second(?:ly)?|next|lastly|finally|afterwards?|after that),\s+)', re.I)
TEAM_SUBJECT = re.compile(r"^(?:we(?:'ve)?|(?:my |our )?team and i|i and (?:my|our) team|(?:my|our) team)\s+", re.I)
SELF_SUBJECT = re.compile(r"^i(?:'ve)?\s+", re.I)
AUXILIARY = re.compile(r'^(?:was|were|am|have|has|had(?! to\b)|also|then|successfully|personally|finally)\s+', re.I)
DID_IT = re.compile(r'^(?:able to|had to|managed to|got to)\s+(?:(?:also|successfully)\s+)?([a-z]+)\b', re.I)


def normalize(text):
    """Consistent quotes and spacing, no control characters, no empty lines."""
    text = unicodedata.normalize('NFKC', text).translate(QUOTES).replace('\r\n', '\n').replace('\r', '\n')
    text = ''.join(char for char in text if char in '\n\t' or not unicodedata.category(char).startswith('C'))
    lines = (re.sub(r'\s+', ' ', line).strip() for line in text.split('\n'))
    return '\n'.join(line for line in lines if line)


def segment(text):
    """Split a report into sentences and list items, in the order written."""
    statements = []
    for line in normalize(text).split('\n'):
        line = LIST_MARK.sub('', line)
        for short in ABBREVIATIONS:
            line = line.replace(short, short.replace('.', '\x00'))
        for part in re.split(r'(?<=[.!?])\s+(?=["\'(]?[A-Z0-9])|\s*;\s*', line):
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


def draft_bullet(statement):
    """The bullet for one statement, or '' when it does not describe work the intern did."""
    text = statement.strip()
    if text.endswith('?') or NEGATED.search(text) or PLANNED.search(text):
        return ''
    text = _strip_repeatedly(LEADING_PHRASE, text.rstrip(' .!,:'))
    team = bool(TEAM_SUBJECT.match(text))
    text = TEAM_SUBJECT.sub('', text) if team else SELF_SUBJECT.sub('', text)
    text = _strip_repeatedly(AUXILIARY, text)
    done = DID_IT.match(text)
    if done and done.group(1).lower() in PAST:
        text = PAST[done.group(1).lower()] + text[done.end():]
    if COMMENTARY.match(text):
        return ''
    words = re.findall(r"[a-z0-9']+", text.lower())
    opening = words[:6]
    describes_work = any(word in ACTION_WORDS for word in opening) or text.lower().startswith(('responsible for', 'in charge of'))
    if len(words) < 2 or not describes_work:
        return ''
    text = re.sub(r'\s+by me\b', '', text)
    text = re.sub(r'\b(and|then) I (?:also )?', r'\1 ', text)
    text = re.sub(r'\b(?:my|our)\b', 'the', text)
    text = re.sub(r'^(?:My|Our)\b', 'The', text)
    if team:
        text = 'As part of a team, ' + text[:1].lower() + text[1:]
    else:
        text = text[:1].upper() + text[1:]
    return text[:MAX_BULLET_CHARS - 1].rstrip(' .') + '.'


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


def find_skills(statement, index):
    """O*NET skills named in a statement, longest name first, each reported once."""
    exact, folded = index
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


def draft_bullets(report, index=({}, {})):
    """Up to MAX_BULLETS drafts, each with the sentence it came from and the skills that sentence names."""
    bullets, seen = [], set()
    for source in segment(report):
        text = draft_bullet(source)
        if not text or text.casefold() in seen:
            continue
        seen.add(text.casefold())
        bullets.append({'position': len(bullets), 'source': source[:2000], 'bullet': text,
                        'skills': find_skills(source, index)})
        if len(bullets) == MAX_BULLETS:
            break
    return bullets
