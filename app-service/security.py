import hashlib
import hmac
import secrets
import unicodedata


def _digest(text, salt):
    return hashlib.pbkdf2_hmac('sha256', text.encode(), salt.encode(), 600000).hex()


def normalized(password):
    """The same typed password reaches the server as different bytes from different keyboards ("é" as one character or as
    "e" plus an accent, full-width letters). NFKC makes them one, so the password works on every device."""
    return unicodedata.normalize('NFKC', password)


def hash_password(password):
    salt = secrets.token_hex(16)
    return '$'.join(('pbkdf2_sha256', salt, _digest(normalized(password), salt)))


def verify_password(password, encoded):
    _, salt, expected = encoded.split('$')
    # Hashes made before normalisation was added used the text as typed; plain ASCII passwords are the same either way.
    ok = hmac.compare_digest(_digest(normalized(password), salt), expected)
    if not ok and normalized(password) != password:
        ok = hmac.compare_digest(_digest(password, salt), expected)
    return ok


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()
