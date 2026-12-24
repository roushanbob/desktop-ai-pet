import pytest
from src import automation as a
from src.pet_queue import Queue,PORT
from types import SimpleNamespace
import json
import urllib.request

@pytest.mark.parametrize('phrase,expected',[
 ('mouse right 100',('relative','right 100')), ('mouse left side le jao',('relative','left 100')),
 ('mouse move 300 400',('pointer','move 300 400')),('mouse drag to 900 600',('pointer','drag 900 600')),
 ('scroll down',('pointer','scroll -3')), ('neeche scroll karo',('pointer','scroll -3')),
 ('mouse double click karo',('pointer','double click')),('click button Save',('button','save')),
 ('Chotu, ruk jao',('stop','')),('keyboard type Hello!',('type','Hello!')),
 ('ctrl+c',('key','copy')), ('ctrl v',('key','paste')),('enter dabao',('key','enter')),
 ('select all',('key','select_all')),('next message Test my code',('queue','Test my code')),
 ('jab chat khatam ho to ye send kar dena fix bugs',('queue','fix bugs')),
 ('how to click',None), ('click and delete everything',None),('screenshot lo',None),
 ('/queue one || two',('queue','one || two'))])
def test_parse(phrase,expected):
    assert a.parse(phrase)==expected


def test_pointer():
    assert a.point('right 100',(0,20))==(100,20)
    assert a.point('drag -200 80',(0,20))==(-200,80)


@pytest.mark.parametrize('site',['https://chatgpt.com/c/abcd','https://gemini.google.com/app/abc'])
def test_queue(site):
    q=Queue()
    req=dict(url=site,id='session',token=q.token)
    call=lambda op,**kw:q.request(dict(req,op=op,**kw))
    assert 'error' in call('pair',url='https://evil.example/c/abcd')
    assert 'error' in call('pair',token='invalid')
    assert call('pair')['count']==0
    q.add(q.bound,['first','second'])
    assert 'error' in call('claim',id='other')
    assert 'error' in call('claim',url=site+'2')
    first=call('claim')
    assert first['text']=='first'
    assert 'text' not in call('claim')
    assert call('ack',ticket='wrong')['count']==2
    assert call('ack',ticket=first['ticket'])['count']==1
    second=call('claim')
    assert second['text']=='second'
    assert call('ack',ticket=second['ticket'])['count']==0
    q.reset()
    assert 'error' in call('claim')


def test_bridge():
    q=Queue()
    q.start(port=0)
    try:
        data=dict(token=q.token,url='https://chatgpt.com/c/test',id='1',op='pair')
        def post():
            request=urllib.request.Request('http://127.0.0.1:%d/pet'%q.server.server_port,json.dumps(data).encode(),headers={'X-Pet':'3'})
            client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
            return json.loads(client.open(request,timeout=3).read())
        assert post()['count']==0
        q.add(q.bound,['hello'])
        data['op']='claim'
        assert post()['text']=='hello'
    finally:
        q.close()


def test_mock_inputs(monkeypatch):
    import win32gui, win32api
    from src import pc_control,pc_targets,dictation_ui,pc_plus
    owner=SimpleNamespace(_settings=SimpleNamespace(blocked_apps=''),_pc_confirm=lambda *_:True,
        _pc_allowed=lambda:True,_automation_epoch=0)
    monkeypatch.setattr(pc_control,'_list_user_windows',lambda:[(5,'Test','notepad.exe',False)])
    monkeypatch.setattr(pc_targets,'activate',lambda w:True)
    monkeypatch.setattr(dictation_ui,'modifiers',lambda:False)
    monkeypatch.setattr(win32gui,'GetForegroundWindow',lambda:5)
    monkeypatch.setattr(win32gui,'WindowFromPoint',lambda pt:5)
    cursor=[(30,40)]
    monkeypatch.setattr(win32api,'GetCursorPos',lambda:cursor[-1])
    monkeypatch.setattr(win32api,'SetCursorPos',cursor.append)
    monkeypatch.setattr(win32api,'GetAsyncKeyState',lambda n:0)
    clicks=[]
    monkeypatch.setattr(win32api,'mouse_event',lambda *args:clicks.append(args[0]))
    monkeypatch.setattr(pc_targets,'key_action',lambda w,cmd,r:(True,cmd.target))
    monkeypatch.setattr(pc_plus,'buttons',lambda w,label:(True,label))
    for phrase in ['mouse right 100','mouse double click','drag to 500 300','scroll up']:
        a.perform(owner,*a.parse(phrase),False)
    assert cursor[-1]==(500,300) and len(clicks)==7
    assert a.perform(owner,*a.parse('enter dabao'),False)=='enter'
    assert a.perform(owner,*a.parse('click button Save'),True)=='save'
    owner._pc_confirm=lambda *_:False
    assert a.perform(owner,*a.parse('click'),True)=='Cancelled.'
    assert len(clicks)==7

def test_voice_and_chat_queue():
    from src.main import DesktopPetApp
    q=Queue()
    token=q.token
    req=dict(token=token,url='https://chatgpt.com/c/test',id='tab')
    q.request(dict(req,op='pair'))
    notes=[]
    owner=SimpleNamespace(_pet_queue=q,_automation_epoch=0,_pc_allowed=lambda:True,
        _pc_confirm=lambda *_:True,_locked=False,_live_text_shown=True,
        _voice_typing=SimpleNamespace(is_active=lambda:False),
        _chat=SimpleNamespace(append_system_note=notes.append,append_user_message=notes.append),
        _pet=SimpleNamespace(show_bubble=lambda *_:None),
        _live_uttr_buf='Chotu, jab chatgpt ka kam khatam ho jaye to ye send kar dena test again')
    DesktopPetApp._finish_pc_text(owner)
    DesktopPetApp._on_chat_send(owner,'/queue second || third',False)
    assert q.items==['test again','second','third']
    owner._pc_confirm=lambda *_:False
    DesktopPetApp._on_chat_send(owner,'/queue fourth',False)
    assert len(q.items)==3
    owner._live_uttr_buf='Chotu ruk jao'
    DesktopPetApp._finish_pc_text(owner)
    assert not q.items and not q.bound and token!=q.token


def test_timeout_and_limit():
    q=Queue()
    req=dict(token=q.token,url='https://gemini.google.com/app/abc',id='tab')
    q.request(dict(req,op='pair'))
    with pytest.raises(ValueError):
        q.add(q.bound,['a']*11)
    q.add(q.bound,['a'])
    q.seen-=50
    assert 'error' in q.request(dict(req,op='claim'))
    assert not q.items and not q.bound

