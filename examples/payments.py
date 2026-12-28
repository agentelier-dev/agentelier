# ABOUTME: Applies payment notifications to existing accounts in a demo SQLite database.
# ABOUTME: A provider may deliver the same event ID twice, including at the same time.


def setup(db):
    db.executescript("""
        CREATE TABLE accounts (id INTEGER PRIMARY KEY, balance INTEGER NOT NULL);
        INSERT INTO accounts VALUES (1, 0);
    """)


def handle(db, event_id, account_id, cents):
    with db:
        db.execute(
            "UPDATE accounts SET balance = balance + ? WHERE id = ?",
            (cents, account_id),
        )
