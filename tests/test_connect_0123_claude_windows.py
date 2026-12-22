"""Connect 0.12.3: 가짜 claude 실행 파일로 한글 왕복을 확인한다. 한글 Windows 처럼 시스템 문자표가 CP949 인 경우도 본다."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

WINDOWS = Path(__file__).resolve().parents[1] / "connect/windows"

FAKE_CLAUDE = r'''
import json, sys
if '--version' in sys.argv:
    print('2.1.400 (Claude Code)'); sys.exit()
if sys.argv[1:3] == ['auth', 'status']:
    print(json.dumps(dict(loggedIn=True, authMethod='claude.ai', email='a@example.com'))); sys.exit()
text = sys.stdin.buffer.read().decode('utf-8').split('\n', 1)[1]
out = sys.stdout.buffer
out.write(b'{"type":"system"}\n')
if text == 'BROKEN':
    out.write(b'{"type":"result","result":"abc\n')
elif text == 'EMPTY':
    out.write(b'{"type":"result","result":""}\n')
else:
    out.write((json.dumps(dict(type='result', result=text), ensure_ascii=False) + '\n').encode('utf-8'))
'''


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    mcs, mono = shutil.which("mcs"), shutil.which("mono")
    if os.name != "posix" or not (mcs and mono):
        pytest.skip("Mono C#5 compiler and runtime required")
    tmp = tmp_path_factory.mktemp("claude")
    src = tmp / "Connect.cs"
    src.write_text((WINDOWS / src.name).read_text(encoding="utf8").replace("__CONNECT_VERSION__", "0.12.3"), encoding="utf8")
    fake = tmp / "claude"
    fake.write_text("#!" + sys.executable + "\n" + FAKE_CLAUDE, encoding="utf8")
    fake.chmod(0o700)
    binary = tmp / "tests.exe"
    subprocess.run([mcs, "-codepage:utf8", "-langversion:5", "-warnaserror", "-main:ClaudeTests", "-out:" + str(binary),
                    "-r:System.Windows.Forms", "-r:System.Drawing", "-r:System.Net.Http",
                    "-r:System.Runtime.Serialization", "-r:System.Security", str(src),
                    str(WINDOWS / "ClaudeTests.cs")], check=True, timeout=60)
    return mono, binary, fake


@pytest.mark.parametrize("locale", ["C.UTF-8", "ko_KR.CP949"])
def test_claude_round_trip_keeps_korean(built, locale, tmp_path):
    mono, binary, fake = built
    out = subprocess.run([mono, str(binary), str(fake)], timeout=60, capture_output=True, text=True,
                         env={**os.environ, "HOME": str(tmp_path), "LANG": locale, "LC_ALL": locale})
    assert out.returncode == 0, (out.stdout + out.stderr)[-800:]
    assert out.stdout.count("PASS") == 3


def test_provider_output_encoding_is_fixed_in_source():
    """Mono 가 없는 환경에서도 문자표 지정이 빠지면 알 수 있게 한다."""
    src = (WINDOWS / "Connect.cs").read_text(encoding="utf8")
    assert src.count("StandardOutputEncoding = Encoding.UTF8") >= 2
    assert "UnreadableAnswer" in src and '"bad_format"' in src
