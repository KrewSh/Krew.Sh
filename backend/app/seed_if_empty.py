from sqlalchemy import select
from app.db import session
from app.models import Tenant
from app.seed import DEMO_PASSWORD, seed

with session() as s:
    if s.scalar(select(Tenant).limit(1)) is None:
        seed(s)
        print(f"Seeded demo data. Password for demo users: {DEMO_PASSWORD}")
