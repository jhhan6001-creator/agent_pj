// Connect 0.13.0: 묶음 설치가 이 프로그램에 내장된 공급자와 서버 허용 범위 안에서만 만들어지는지 확인한다.
using System;

internal static class InstallTests {
    static Reply Job(params string[] ids) {
        return new Reply { kind = "install", batch = ids, install_allowed = new InstallPolicy { codex = true, claude = true, agy = false } };
    }
    static void Check(string name, bool ok) {
        if (!ok) throw new Exception(name);
        Console.WriteLine("PASS " + name);
    }
    static int Main() {
        var both = ConnectWindow.BatchDrivers(Job("claude", "codex"));
        Check("order", both != null && both.Count == 2 && both[0].Id == "claude" && both[1].Id == "codex");
        Check("unknown", ConnectWindow.BatchDrivers(Job("codex", "shell")) == null);
        Check("denied", ConnectWindow.BatchDrivers(Job("codex", "agy")) == null);
        Check("duplicate", ConnectWindow.BatchDrivers(Job("codex", "codex")) == null);
        var open = Job("codex");
        open.install_allowed = null;
        Check("no policy", ConnectWindow.BatchDrivers(open) == null);
        return 0;
    }
}
