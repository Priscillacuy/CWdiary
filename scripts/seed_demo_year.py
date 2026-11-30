"""Create an explicitly fictional diary/ledger test account, atomically and idempotently.

Admin CLI only; credentials arrive via stdin or environment, never in source/logs.
Refuses to overwrite a pre-existing account that was not created by this seed.
"""
import argparse
from collections import Counter
from datetime import date, timedelta
import hashlib
import json
import os
from pathlib import Path
import random
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from account_features import username_key
from cloud_database import Connection
from werkzeug.security import generate_password_hash, check_password_hash

VERSION = 'fictional-year-v1'
START = date(2026, 1, 1)

def money(cents):
    return f'{cents / 100:.2f}'

def generate_dataset(end):
    if not START <= end <= date(2026, 12, 31):
        raise ValueError('End date must be in 2026')
    rng = random.Random(20261130)
    ledger, entries = [], []
    food = ['番茄鸡蛋面', '香菇鸡肉饭', '青菜牛肉面', '家常豆腐套餐', '清汤馄饨', '杂蔬盖饭', '土豆炖鸡饭', '冬瓜肉丸汤配米饭', '菌菇鸡蛋汤面', '青椒肉丝饭', '蒸鱼配时蔬', '西兰花鸡胸肉饭', '南瓜粥配小菜', '菠菜猪肝汤面', '玉米排骨饭', '鲜虾蔬菜面']
    morning = ['把积攒的待办按轻重缓急排了顺序', '先做完一件需要专注的事情，再处理零碎事项', '整理了资料，给接下来的安排留了余地', '把昨天没收尾的小事补齐，心里轻松了一些', '认真核对了最近的计划，没有再把事情堆到晚上', '给自己安排了两段专注时间，中间起来活动肩颈', '处理了一些日常事务，顺手整理了桌面', '把想做的事情分成小步骤，完成一项就划掉一项']
    evenings = ['晚饭后在附近散步，回家听了一会儿轻音乐', '回家把房间简单收拾了一遍，再读了几页书', '晚上留了半小时给自己，做了舒缓拉伸', '把手机放远一点，给家人打电话聊了聊近况', '洗好第二天要穿的衣服，提前准备了早餐', '泡了一杯温水，记下今天值得感谢的小事', '没有额外给自己加任务，早点收拾准备休息', '和朋友聊了最近的小事，心情慢慢放松下来']
    weekend = [('公园散步', '在附近的公园慢慢走了一圈，坐下来看看树和来往的人', 0), ('图书馆阅读', '去图书馆坐了一会儿，翻了几页感兴趣的书，借阅没有花钱', 0), ('整理房间', '给衣柜和书桌做了整理，把暂时不用的东西收好', 0), ('朋友小聚', '和朋友约着吃饭，聊聊近况，没有安排太满', 1), ('做一顿家常饭', '在家试着搭配一顿家常饭，把前两天买的蔬菜用掉', 0), ('看一场电影', '选了一场轻松的电影，给自己留一点娱乐时间', 2)]
    feelings = {'平静': '今天没有特别大的起伏，能按自己的节奏过完一天就很好。', '开心': '一些小事推进得顺利，平常的一天也有值得高兴的地方。', '松弛': '今天愿意慢一点，给自己留出休息时间，身体和心情都舒展了一些。', '疲惫': '事情做下来有些累，今晚不再勉强自己，早点休息比硬撑更合适。', '焦虑': '有几件事情还没完全想清楚，先把能做的小步骤写下来，剩下的明天再看。', '低落': '今天精神有点提不起来，还是按时吃了饭，也允许自己暂时安静一些。'}
    day = START
    while day <= end:
        rows = []
        def add(category, amount, note, kind='expense'):
            rows.append(dict(kind=kind, amount_cents=amount, category=category, note='【测试数据】'+note, entry_date=day.isoformat(), currency='CNY'))
        weekday = day.weekday() < 5
        season = 0 if day.month in (1,2,12) else 1 if day.month in (3,4,5) else 2 if day.month in (6,7,8) else 3
        season_copy = ['这段时间天气偏冷，出门多加了一层衣服。', '最近适合多看看绿意，忙的时候也提醒自己起来走动。', '这段时间天气偏热，白天多喝水，把散步留到傍晚。', '最近早晚比之前凉一些，出门时留意温差。'][season]
        dish = food[rng.randrange(len(food))]
        if weekday:
            title = morning[rng.randrange(len(morning))]
            activity = '今天'+title+'。午餐选了'+dish+'，吃完稍微休息再继续安排。'
            add('餐饮', rng.choice([1800,2200,2400,2600,2800,3000,3200]), '午餐：'+dish)
            commute = rng.choice([600,800,1000,1200])
            add('交通', commute, '公交或地铁出行，两程合计')
            if rng.random() < .36:
                add('餐饮', rng.choice([1200,1600,1800,2200]), '晚餐：简餐或汤面')
        else:
            topic, text, extra = weekend[rng.randrange(len(weekend))]
            title = topic
            activity = '今天没有把安排排得很满，'+text+'。午餐吃了'+dish+'。'
            add('餐饮', rng.choice([1800,2400,2800,3500]), '午餐：'+dish)
            if extra == 1:
                add('餐饮', rng.choice([5500,6800,7800,8800]), '朋友聚餐，个人分摊费用')
                add('交通', rng.choice([600,800,1000]), '聚餐往返公共交通')
            elif extra == 2:
                add('娱乐', rng.choice([3500,3900,4500]), '电影票一张')
                add('交通', 800, '电影院往返公共交通')
        if day.weekday() == 5:
            add('采购', rng.randrange(13800,22901,100), '一周的蔬菜、水果、鸡蛋和主食补充')
        if rng.random() < .22:
            add('零食', rng.choice([650,800,1050,1200,1500]), '酸奶、坚果或水果加餐')
        if day.day == 5:
            add('住房', 240000, '当月房租')
        if day.day == 8:
            add('生活缴费', [11600,12300,11900,10800,11200,14500,18600,19200,15100,12200,11800,12600][day.month-1], '上月水电燃气费')
        if day.day == 10:
            add('工资', 1050000, '当月工资到账，税后金额', 'income')
        if day.day == 15:
            add('通讯', 5900, '当月手机套餐')
        if day.day == 20:
            add('日用品', rng.choice([3900,4800,5900,6800]), '洗护用品、纸巾等家庭消耗品')
        if day.day == 25 and day.month in (2,5,8,11):
            add('网购', rng.choice([8900,11900,13900,15900]), '换季基础衣物，按需要购买')
        expense = sum(r['amount_cents'] for r in rows if r['kind']=='expense')
        income = sum(r['amount_cents'] for r in rows if r['kind']=='income')
        ordinary = ', '.join(r['category']+' '+money(r['amount_cents'])+' 元' for r in rows if r['kind']=='expense')
        mood = rng.choices(['平静','开心','松弛','疲惫','焦虑','低落'], [36,22,18,14,6,4])[0]
        if not weekday and mood == '疲惫':
            mood = '松弛'
        fixed = []
        if day.day == 5: fixed.append('今天把当月房租付了，属于计划内的固定支出。')
        if income: fixed.append('工资到账 '+money(income)+' 元，先预留房租和生活费，再考虑其他安排。')
        if day.weekday() == 5: fixed.append('周末补齐了接下来几天的食材，避免临时点太多外卖。')
        if any(r['category']=='网购' for r in rows): fixed.append('这次只买了需要补充的基础衣物，没有因为折扣多凑单。')
        content = '【虚构测试日记，用于功能演示】\n'+activity+season_copy+'\n\n'+''.join(fixed)+evenings[rng.randrange(len(evenings))]+'。'+feelings[mood]+'\n\n今天记下的消费：'+ordinary+'。当日支出共 '+money(expense)+' 元。'+('当日收入 '+money(income)+' 元。' if income else '今天没有新增收入。')
        entries.append(dict(title=f'{day.month}月{day.day}日｜'+title, content=content, mood=mood, tags=json.dumps(['测试数据','日常' if weekday else '周末'],ensure_ascii=False), entry_date=day.isoformat(), created_at=day.isoformat()+' 21:10:00', updated_at=day.isoformat()+' 21:10:00'))
        ledger.extend(rows)
        day += timedelta(days=1)
    return entries, ledger


def seed(connection, username, password, end):
    if len(password) < 8:
        raise ValueError('A password of at least 8 characters is required')
    entries, ledger = generate_dataset(end)
    hashed = generate_password_hash(password, method='pbkdf2:sha256:1000000')
    connection.execute('CREATE TABLE IF NOT EXISTS demo_seed_runs(username_key TEXT PRIMARY KEY,user_id INTEGER NOT NULL,version TEXT NOT NULL,end_date TEXT NOT NULL,entry_count INTEGER NOT NULL,ledger_count INTEGER NOT NULL)')
    connection.commit()
    old = connection.execute('SELECT id,password_hash FROM users WHERE username_key=?',(username_key(username),)).fetchone()
    run = connection.execute('SELECT user_id,version,end_date FROM demo_seed_runs WHERE username_key=?',(username_key(username),)).fetchone()
    if old:
        if not run or run[0]!=old[0] or run[1]!=VERSION or run[2]!=end.isoformat() or not check_password_hash(old[1],password):
            raise ValueError('Username already exists; refusing to overwrite that account or its data')
        uid=old[0]
        return dict(user_id=uid,username=username,already_seeded=True,entries=connection.execute('SELECT COUNT(*) FROM entries WHERE user_id=?',(uid,)).fetchone()[0],ledger=connection.execute('SELECT COUNT(*) FROM ledger WHERE user_id=?',(uid,)).fetchone()[0])
    if run: raise ValueError('Seed metadata conflicts with account state')
    def batch(statements):
        if hasattr(connection,'execute_batch'):
            connection.execute_batch(statements)
        else:
            for sql,args in statements:connection.execute(sql,args)
    try:
        uid=connection.execute('INSERT INTO users(username,username_key,nickname,password_hash,language,currency,avatar) VALUES(?,?,?,?,?,?,?)',(username,username_key(username),'测试用户（虚构数据）',hashed,'zh','CNY','cat')).lastrowid
        pending=[('INSERT INTO password_history(user_id,password_hash) VALUES(?,?)',(uid,hashed))]
        for e in entries:
            pending.append(('INSERT INTO entries(user_id,title,content,mood,tags,entry_date,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)',(uid,)+tuple(e[k] for k in ('title','content','mood','tags','entry_date','created_at','updated_at'))))
        for r in ledger:
            pending.append(('INSERT INTO ledger(user_id,kind,amount_cents,category,note,entry_date,currency) VALUES(?,?,?,?,?,?,?)',(uid,)+tuple(r[k] for k in ('kind','amount_cents','category','note','entry_date','currency'))))
        for start in range(0,len(pending),200):batch(pending[start:start+200])
        connection.execute('INSERT INTO demo_seed_runs VALUES(?,?,?,?,?,?)',(username_key(username),uid,VERSION,end.isoformat(),len(entries),len(ledger)))
        assert connection.execute('SELECT COUNT(DISTINCT entry_date) FROM entries WHERE user_id=?',(uid,)).fetchone()[0]==len(entries)
        assert connection.execute("SELECT COUNT(DISTINCT entry_date) FROM ledger WHERE user_id=? AND kind='expense'",(uid,)).fetchone()[0]==len(entries)
        connection.commit()
    except Exception:
        connection.rollback();raise
    return dict(user_id=uid,username=username,already_seeded=False,start_date=START.isoformat(),end_date=end.isoformat(),entries=len(entries),ledger=len(ledger),income_cents=sum(r['amount_cents'] for r in ledger if r['kind']=='income'),expense_cents=sum(r['amount_cents'] for r in ledger if r['kind']=='expense'))


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--credentials-stdin',action='store_true');parser.add_argument('--dry-run',action='store_true');parser.add_argument('--end',default=date.today().isoformat());args=parser.parse_args()
    end=date.fromisoformat(args.end)
    if args.dry_run:
        e,l=generate_dataset(end);print(json.dumps(dict(start=START.isoformat(),end=end.isoformat(),entries=len(e),ledger=len(l),income_cents=sum(r['amount_cents'] for r in l if r['kind']=='income'),expense_cents=sum(r['amount_cents'] for r in l if r['kind']=='expense')),ensure_ascii=False));return
    config=json.load(sys.stdin) if args.credentials_stdin else dict(url=os.environ['TURSO_DATABASE_URL'],token=os.environ['TURSO_AUTH_TOKEN'],username=os.environ['DEMO_USERNAME'],password=os.environ['DEMO_PASSWORD'])
    connection=Connection(config['url'],config['token'])
    try:print(json.dumps(seed(connection,config['username'],config['password'],end),ensure_ascii=False))
    finally:connection.close()

if __name__=='__main__':main()
