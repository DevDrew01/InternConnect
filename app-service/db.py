from contextlib import contextmanager
import os
import random
import re
import time
import mysql.connector


def settings():
    user = os.getenv('IC_DB_USER')
    if not user:
        raise RuntimeError('Set IC_DB_USER and IC_DB_PASSWORD before starting the app API.')
    name = os.getenv('IC_DB_NAME', 'internconnect')
    if not re.fullmatch(r'[a-zA-Z0-9_]+', name):
        raise RuntimeError('IC_DB_NAME must contain only letters, digits and underscores.')
    return dict(host=os.getenv('IC_DB_HOST', '127.0.0.1'), port=int(os.getenv('IC_DB_PORT', '3306')),
                user=user, password=os.getenv('IC_DB_PASSWORD', ''), database=name, connection_timeout=5)


@contextmanager
def database():
    connection = mysql.connector.connect(**settings())
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


# MySQL cancels one of two transactions that lock each other (deadlock, 1213) or that wait too long for a lock (1205).
# Found by the Phase 8 load check: 20 interns timing in at the same moment got 17 cancelled. Such a transaction was
# rolled back completely, so running it again is safe.
RETRY_ERRNOS = {1213, 1205}


def retry_transaction(work, attempts=6):
    """Run work() (which opens its own database() transaction); run it again if MySQL cancelled it for a lock conflict.

    Six tries: with 20 time-ins at the same moment, three tries were once not enough for one intern (2026-12-10).
    The pauses add up to about a second at most."""
    for attempt in range(1, attempts + 1):
        try:
            return work()
        except mysql.connector.Error as error:
            if error.errno not in RETRY_ERRNOS or attempt == attempts:
                raise
            time.sleep(0.03 * attempt + random.random() * 0.08)   # a short, uneven pause so the retries do not collide again
