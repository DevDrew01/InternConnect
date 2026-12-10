"""Personal identifiers never reach the embedding model (thesis Chapter 3, Privacy; PLAN.md D15, row 46).

Applied to every skill and every piece of resume text before it is encoded, whatever page sent it: email addresses,
web addresses and long digit runs (phone numbers, student and ID numbers of 7 digits or more) are removed. The
service cannot know a person's name, so the pages also remove the person's own name, email addresses and student
number before sending (assets/js/core/ai-matching.js, withoutOwnDetails). Nothing removed is stored or logged.
"""
import re

EMAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
URL = re.compile(r'(?:https?://|www\.)\S+', re.I)
DIGIT_RUN = re.compile(r'\+?\d[\d\s().-]*\d')   # "0917 123 4567", "+63 917-123-4567", "2020-123456"
MIN_ID_DIGITS = 7                                # "ISO 27001", "Office 365", "Windows 10" stay


def _digits(match):
    return ' ' if len(re.sub(r'\D', '', match.group())) >= MIN_ID_DIGITS else match.group()


def remove_identifiers(text) -> str:
    """The text with emails, web addresses and long digit runs removed and spaces tidied."""
    value = EMAIL.sub(' ', str(text or ''))
    value = URL.sub(' ', value)
    value = DIGIT_RUN.sub(_digits, value)
    return re.sub(r'\s+', ' ', value).strip(' ,;:-')


def clean_skills(skills) -> list[str]:
    """Each skill without identifiers; a skill that was only an identifier is dropped. Order kept, duplicates removed."""
    return list(dict.fromkeys(skill for skill in (remove_identifiers(item) for item in skills or []) if skill))
