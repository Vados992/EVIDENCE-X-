"""One-time migration of legacy plaintext sources. Requires EVIDENCE_X_EVIDENCE_KEY.

BACK UP the database securely and stop API/worker before running. No automatic key rotation.
"""
import os
from sqlalchemy import text
from app.db import make_engine
from app.security_v3 import fernet, MAGIC


def convert():
    key=fernet()
    if not key:raise SystemExit('Missing EVIDENCE_X_EVIDENCE_KEY')
    engine=make_engine()
    converted=0
    with engine.begin() as conn:
        if engine.dialect.name=='postgresql':
            conn.execute(text('SELECT pg_advisory_xact_lock(9054179022)'))
        for item in conn.execute(text('SELECT id,payload FROM sources')).mappings():
            if not bytes(item['payload']).startswith(MAGIC):
                conn.execute(text('UPDATE sources SET payload=:payload WHERE id=:id'),
                             {'id':item['id'],'payload':MAGIC+key.encrypt(bytes(item['payload']))})
                converted+=1
    print(f'Legacy source rows converted: {converted}')

if __name__=='__main__':convert()
