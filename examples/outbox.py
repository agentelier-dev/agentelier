# ABOUTME: Queues a draft for sending after a ten-second Undo window.
# ABOUTME: A single SQL update lets either Undo or a worker take the pending draft.


def setup(db):
    db.execute("""
        CREATE TABLE outbox (
            draft_id INTEGER PRIMARY KEY,
            send_at INTEGER NOT NULL,
            status TEXT NOT NULL
        )
    """)


def schedule(db, draft_id, now):
    with db:
        db.execute("INSERT INTO outbox VALUES (?, ?, 'pending')", (draft_id, now + 10))


def undo(db, draft_id, now):
    with db:
        result = db.execute(
            """
            UPDATE outbox SET status = 'cancelled'
            WHERE draft_id = ? AND status = 'pending' AND send_at > ?
            """,
            (draft_id, now),
        )
    return result.rowcount == 1


def claim(db, draft_id, now):
    with db:
        result = db.execute(
            """
            UPDATE outbox SET status = 'sending'
            WHERE draft_id = ? AND status = 'pending' AND send_at < ?
            """,
            (draft_id, now),
        )
    return result.rowcount == 1
