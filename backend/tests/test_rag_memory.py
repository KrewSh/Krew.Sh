from datetime import datetime, timedelta, timezone
from app.core import memory, rag


def test_retrieval_filters_before_ranking(db, users):
    titles = lambda u, q: {r["document"] for r in rag.search(db, u, q, k=10)}
    assert "Supplier contacts (internal)" not in titles(users["alice"], "supplier flour account margins")
    assert "Supplier contacts (internal)" in titles(users["staff"], "supplier flour account margins")
    assert "Alice's catering notes" not in titles(users["bob"], "book club rolls")
    assert "Other bakery price list" not in titles(users["alice"], "nut rolls price walnuts")


def test_memory_scope_expiry_and_withdrawal(db, users):
    alice = users["alice"]
    mems = memory.recall(db, alice)
    assert all(m.user_id == alice.id for m in mems) and len(mems) == 3
    mems[0].status = "withdrawn"
    mems[1].expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    assert len(memory.recall(db, alice)) == 1
    bob_mem = memory.recall(db, users["bob"])[0]
    assert memory.get_owned(db, alice, bob_mem.id) is None
