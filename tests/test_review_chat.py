import json
import sqlite3
from unittest.mock import Mock

import requests
import review_chat
from review_chat import reply_language
from app import create_app
from test_app import auth, entry


def setup(tmp_path, monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'test-private-key')
    app = create_app({'TESTING': True, 'SECRET_KEY': 'chat-test', 'DATABASE': str(tmp_path/'chat.sqlite3'),
                      'TURSO_DATABASE_URL': '', 'TURSO_AUTH_TOKEN': ''})
    client = app.test_client(); headers = auth(client)
    eid = entry(client, headers, content='日记原文不应被发送 private-diary-original').json['entry']['id']
    db = sqlite3.connect(app.config['DATABASE'])
    for title in ['这次复盘', '另一次复盘']:
        db.execute('INSERT INTO analyses(user_id,entry_id,fingerprint,result,profile_key) VALUES(?,?,?,?,?)',
                   (1, eid, title, json.dumps({'summary': title, 'activity_plan': []}), 'neutral:zh'))
    db.commit(); db.close()
    return app, client, headers


def send(client, headers, message='今天有点累，能陪我聊聊吗？', rid='test-turn-0001', analysis=1):
    return client.post(f'/api/analyses/{analysis}/chat', headers=headers,
                       json={'message': message, 'request_id': rid})


def test_followup_context_idempotency_and_restart_persistence(tmp_path, monkeypatch):
    app, client, headers = setup(tmp_path, monkeypatch)
    provider = Mock(return_value=Mock(status_code=200, json=lambda: {'choices': [{'message': {'content': '可以呀，先慢慢坐一会儿。'}}]}))
    monkeypatch.setattr(review_chat.requests, 'post', provider)
    assert client.get('/api/analyses/1/chat').json['messages'] == []
    first = send(client, headers); assert first.status_code == 200
    assert [m['role'] for m in first.json['messages']] == ['user', 'assistant']
    assert send(client, headers).json == first.json
    assert provider.call_count == 1
    monkeypatch.setenv('DASHSCOPE_API_KEY', 'mock-qwen')
    assert client.post('/api/analyses/1/chat', headers=headers, json={
        'message': '谢谢你，我想聊一下明天的安排。', 'request_id': 'test-turn-0002', 'provider': 'qwen',
    }).status_code == 200
    payload = provider.call_args.kwargs['json']; serialized = json.dumps(payload, ensure_ascii=False)
    assert payload['model'] == 'qwen3.8-flash' and payload['enable_thinking'] is False
    assert '这次复盘' in serialized and '另一次复盘' not in serialized
    assert 'private-diary-original' not in serialized
    assert [m['role'] for m in payload['messages']][-3:] == ['user', 'assistant', 'user']
    restarted = create_app(app.config).test_client()
    token = restarted.get('/api/session').json['csrf']
    restarted.post('/api/login', headers={'X-CSRF-Token': token}, json={'username': 'alice', 'password': 'password123'})
    assert len(restarted.get('/api/analyses/1/chat').json['messages']) == 4
    assert restarted.get('/api/analyses/2/chat').json['messages'] == []


def test_chat_access_validation_and_failure_retry(tmp_path, monkeypatch):
    app, client, headers = setup(tmp_path, monkeypatch)
    stranger = app.test_client(); other = auth(stranger, 'bob')
    assert stranger.get('/api/analyses/1/chat').status_code == 404
    assert send(stranger, other).status_code == 404
    assert send(client, {}).status_code == 403
    assert send(client, headers, message=' ').status_code == 400
    assert send(client, headers, message='a'*2001).status_code == 400
    provider = Mock(side_effect=requests.Timeout)
    monkeypatch.setattr(review_chat.requests, 'post', provider)
    assert send(client, headers).status_code == 502
    assert client.get('/api/analyses/1/chat').json['messages'] == []
    provider.side_effect = None
    provider.return_value = Mock(status_code=200, json=lambda: {'choices': [{'message': {'content': '<img onerror=alert(1)> 也会作为文字显示'}}]})
    assert send(client, headers).status_code == 200
    assert send(client, headers, message='重复编号不同内容').status_code == 409
    assert send(client, headers, rid='another-turn-002').status_code == 200
    assert client.patch('/api/profile', headers=headers, json={'language': 'en'}).status_code == 200
    assert client.get('/api/analyses/1/chat').status_code == 409


def test_pending_turn_blocks_concurrent_messages_and_expires(tmp_path, monkeypatch):
    app, client, headers = setup(tmp_path, monkeypatch)
    db = sqlite3.connect(app.config['DATABASE'])
    db.execute('INSERT INTO review_chat_turns(analysis_id,user_id,request_id,prompt,expires_at) VALUES(1,1,?,?,?)', ('pending-0001', 'hello', 9999999999))
    db.commit()
    assert send(client, headers).status_code == 409
    db.execute('UPDATE review_chat_turns SET expires_at=0'); db.commit()
    monkeypatch.setattr(review_chat.requests, 'post', Mock(return_value=Mock(status_code=200,json=lambda:{'choices':[{'message':{'content':'你好呀'}}]})))
    assert send(client, headers).status_code == 200
    assert db.execute("SELECT count(*) FROM review_chat_turns WHERE status='pending'").fetchone()[0] == 0
    db.close()


def test_chat_schema_works_through_turso_transport(tmp_path, monkeypatch):
    from test_cloud_deployment import SQLiteTransport
    import cloud_database
    monkeypatch.setattr(cloud_database.requests, 'Session', lambda: SQLiteTransport(tmp_path/'remote.sqlite3'))
    app = create_app({'TESTING': True,'SECRET_KEY':'chat-cloud','DATABASE':str(tmp_path/'cache.sqlite3'),
                      'TURSO_DATABASE_URL':'libsql://test.turso.io','TURSO_AUTH_TOKEN':'test-token'})
    c = app.test_client(); h = auth(c)
    db = sqlite3.connect(tmp_path/'remote.sqlite3')
    db.execute("INSERT INTO analyses(user_id,fingerprint,result,profile_key) VALUES(1,'test','{}','neutral:zh')"); db.commit(); db.close()
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'test-key')
    monkeypatch.setattr(review_chat.requests, 'post', Mock(return_value=Mock(status_code=200,json=lambda:{'choices':[{'message':{'content':'慢慢来。'}}]})))
    assert send(c, h).status_code == 200
    assert len(c.get('/api/analyses/1/chat').json['messages']) == 2


def test_latest_message_language_overrides_profile_and_history(tmp_path, monkeypatch):
    assert reply_language("I'm sick now and really tired", 'zh') == 'en'
    assert reply_language('今日好攰，唔知點算好', 'en') == 'zh-HK'
    assert reply_language('我今天想早点休息', 'zh-HK') == 'zh'
    assert reply_language('我現在覺得有點累', 'zh') == 'zh-TW'
    assert reply_language('嗯嗯', 'zh-HK') == 'zh-HK'
    assert reply_language('請用繁體中文回覆', 'en') == 'zh-TW'
    assert reply_language('Please reply in Simplified Chinese.', 'en') == 'zh'
    app, c, h = setup(tmp_path, monkeypatch)
    provider = Mock(return_value=Mock(status_code=200, json=lambda: {'choices': [{'message': {'content': 'Take your time.'}}]}))
    monkeypatch.setattr(review_chat.requests, 'post', provider)
    assert send(c,h,message="I'm just testing. I want to take a break.").status_code == 200
    assert 'written English' in provider.call_args.kwargs['json']['messages'][0]['content']
    assert send(c,h,message='我想用粵語傾吓計',rid='cantonese-0002').status_code == 200
    assert '繁體中文書面語' in provider.call_args.kwargs['json']['messages'][0]['content']
