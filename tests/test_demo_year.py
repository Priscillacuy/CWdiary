from datetime import date,timedelta
import sqlite3
import pytest
from werkzeug.security import check_password_hash
from scripts.seed_demo_year import generate_dataset,seed,money
from test_app import app


def test_daily_diaries_match_daily_expenses():
    entries,ledger=generate_dataset(date(2026,11,30))
    assert len(entries)==334
    assert [e['entry_date'] for e in entries]==[(date(2026,1,1)+timedelta(days=i)).isoformat() for i in range(334)]
    for entry in entries:
        rows=[r for r in ledger if r['entry_date']==entry['entry_date']]
        assert rows and all(r['amount_cents']>0 and r['currency']=='CNY' for r in rows)
        expense=sum(r['amount_cents'] for r in rows if r['kind']=='expense')
        assert expense>0 and '当日支出共 '+money(expense)+' 元' in entry['content']
        assert '虚构测试日记' in entry['content']
    salaries=[r for r in ledger if r['category']=='工资']
    assert len(salaries)==11 and all(r['entry_date'].endswith('-10') and r['amount_cents']==1050000 for r in salaries)


def test_seed_is_private_idempotent_and_does_not_overwrite_existing(app):
    db=sqlite3.connect(app.config['DATABASE'])
    first=seed(db,'year_demo','test-password123',date(2026,11,30))
    assert first['entries']==334 and first['ledger']>=334
    second=seed(db,'year_demo','test-password123',date(2026,11,30))
    assert second['already_seeded'] and first['entries']==second['entries']
    account=db.execute('SELECT password_hash,language,currency FROM users WHERE id=?',(first['user_id'],)).fetchone()
    assert check_password_hash(account[0],'test-password123') and account[1:]==('zh','CNY')
    with pytest.raises(ValueError):seed(db,'year_demo','other-password',date(2026,11,30))
    db.execute("INSERT INTO users(username,username_key,nickname,password_hash) VALUES('existing','existing','Original','hash')");db.commit()
    with pytest.raises(ValueError):seed(db,'existing','test-password123',date(2026,11,30))
    assert db.execute("SELECT nickname FROM users WHERE username='existing'").fetchone()[0]=='Original'
    db.close()


def test_failed_seed_rolls_back_all_account_data(app,monkeypatch):
    import scripts.seed_demo_year as module
    entries,ledger=generate_dataset(date(2026,1,1));ledger[0]['amount_cents']=-1
    monkeypatch.setattr(module,'generate_dataset',lambda end:(entries,ledger))
    db=sqlite3.connect(app.config['DATABASE'])
    with pytest.raises(sqlite3.IntegrityError):seed(db,'broken_demo','test-password123',date(2026,1,1))
    assert db.execute("SELECT COUNT(*) FROM users WHERE username='broken_demo'").fetchone()[0]==0
    assert db.execute('SELECT COUNT(*) FROM entries').fetchone()[0]==0
    db.close()
