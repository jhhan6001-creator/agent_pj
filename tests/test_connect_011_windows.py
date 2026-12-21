"""Run the shipped C# ACP adapter against an unprivileged fake provider, no API keys."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

WINDOWS = Path(__file__).resolve().parents[1] / "connect/windows"

FAKE_ACP = r'''
import os,sys,json,time
assert sys.argv[1:] == ['acp']
assert 'SLACK_BOT_TOKEN' not in os.environ and 'OPENAI_API_KEY' not in os.environ
assert os.path.basename(os.environ['GEMINI_HOME']) == 'agy'
assert not os.listdir('.')
def send(**kwargs):
    print(json.dumps(dict(jsonrpc='2.0', **kwargs)), flush=True)
def recv():
    return json.loads(input())
def update(kind, text=''):
    send(method='session/update',params=dict(sessionId='s',update=dict(sessionUpdate=kind,content=dict(type='text',text=text))))
while True:
    msg = recv()
    method, params = msg['method'], msg['params']
    result = {}
    if method == 'initialize':
        assert params['protocolVersion'] == 1 and not params['clientCapabilities']['terminal']
        assert not any(params['clientCapabilities']['fs'].values())
        result = dict(protocolVersion=1,authMethods=[dict(id='oauth-google')])
    elif method == 'authenticate':
        assert params['methodId'] == 'oauth-google'
    elif method == 'auth/status':
        result = dict(authenticated=True)
    elif method == 'session/new':
        assert params['mcpServers'] == [] and os.path.samefile(params['cwd'], '.')
        result = dict(sessionId='s',configOptions=[dict(id='model',options=[dict(name='Available',options=[dict(value='gemini-pro',name='Gemini Pro')]),dict(value='claude')])])
    elif method == 'session/set_config_option':
        assert params['configId'] == 'model' and params['value'] == 'gemini-pro'
    elif method == 'session/prompt':
        for call in ('fs/read_text_file', 'fs/write_text_file', 'terminal/create', 'elicitation/open', 'unknown'):
            send(method=call, id='req1',params={})
            response = recv()
            assert response['id'] == 'req1' and response['error']['code'] == -32601
        send(method='session/request_permission', id=7,params={})
        assert recv()['result']['outcome']['outcome'] == 'cancelled'
        text = params['prompt'][0]['text']
        if text == 'tool':
            update('tool_call')
            assert recv()['method'] == 'session/cancel'
        elif text == 'long':
            update('agent_message_chunk','x'*60001)
        elif text == 'timeout':
            time.sleep(20)
        elif text == '정상':
            update('agent_message_chunk','테스트 ')
            update('agent_thought_chunk','hidden')
            update('agent_message_chunk','응답')
        else:
            assert text == 'refusal'
        result = dict(stopReason='refusal' if text == 'refusal' else 'end_turn')
    else:
        raise RuntimeError(method)
    send(id=msg['id'], result=result)
'''


@pytest.mark.skipif(os.name != 'posix', reason='fake executable uses a POSIX shebang')
def test_acp_round_trip(tmp_path):
    mcs, mono = shutil.which('mcs'), shutil.which('mono')
    if not (mcs and mono):
        pytest.skip('Mono C#5 compiler and runtime required')
    src = tmp_path / 'Connect.cs'
    src.write_text((WINDOWS / src.name).read_text(encoding='utf8').replace('__CONNECT_VERSION__', '0.12.0'), encoding='utf8')
    fake = tmp_path / 'agy'
    fake.write_text('#!' + sys.executable + '\n' + FAKE_ACP, encoding='utf8')
    fake.chmod(0o700)
    binary = tmp_path / 'tests.exe'
    subprocess.run([mcs, '-langversion:5', '-warnaserror', '-main:AgyTests', '-out:' + str(binary),
                    '-r:System.Windows.Forms', '-r:System.Drawing', '-r:System.Net.Http',
                    '-r:System.Runtime.Serialization', '-r:System.Security', str(src),
                    str(WINDOWS / 'AgyTests.cs')], check=True, timeout=60)
    subprocess.run([mono, str(binary), str(fake)], check=True, timeout=40,
                   env={**os.environ, 'HOME': str(tmp_path), 'OPENAI_API_KEY': 'discard', 'SLACK_BOT_TOKEN': 'discard'})
