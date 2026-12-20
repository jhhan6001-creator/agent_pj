"""Bounded local execution. Never accept a shell command or a working directory from the model."""
import os
from pathlib import Path
import subprocess
import threading


def run(argv, cwd, timeout=60, extra=None, allowed=(0,), limit=4_000_000):
    cwd = Path(cwd).resolve()
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "PATH", "SYSTEMROOT", "WINDIR", "PROGRAMFILES", "TEMP", "TMP", "LANG", "LC_ALL",
        "VIRTUAL_ENV", "PYTHONPATH", "LD_LIBRARY_PATH", "PATHEXT"}}
    env.update(HOME=str(cwd), USERPROFILE=str(cwd), XDG_CONFIG_HOME=str(cwd / ".config"),
               XDG_CACHE_HOME=str(cwd / ".cache"), MPLCONFIGDIR=str(cwd / ".mpl"), LC_ALL="C")
    env.update(extra or {})
    with subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, shell=False) as proc:
        chunks = bytearray()

        def consume():
            while data := proc.stdout.read(8192):
                chunks.extend(data)
                if len(chunks) > limit:
                    proc.kill()
                    break
        reader = threading.Thread(target=consume, daemon=True)
        reader.start()
        try:
            code = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            proc.kill()
            proc.wait()
            raise ValueError(f"{Path(argv[0]).name} 시간 제한 초과") from exc
        finally:
            reader.join(timeout=2)
        if len(chunks) > limit or reader.is_alive():
            raise ValueError("도구 출력 한도 초과")
        if code not in allowed:
            raise ValueError(f"{Path(argv[0]).name} 종료 코드 {code}")
        return chunks.decode("utf-8", errors="replace")
