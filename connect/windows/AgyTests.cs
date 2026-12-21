using System;
using System.IO;
using System.Threading;

internal static class AgyTests {
    static void Require(bool ok, string name) {
        if (!ok) throw new InvalidDataException(name);
        Console.WriteLine("PASS " + name);
    }
    static void Reject<T>(Action f, string name) where T : Exception {
        try { f(); } catch (T) { Require(true, name); return; }
        throw new InvalidDataException(name);
    }
    static string Request(string exe, string text, int timeout) {
        using (var s = new AgySession(exe, "acp", CancellationToken.None, timeout)) {
            s.Initialize();
            Require(s.Login(), "ACP browser login");
            var models = s.Open("gemini-pro");
            Require(models.Length == 1 && models[0].id == "gemini-pro", "Gemini model catalog");
            return s.Prompt(text);
        }
    }
    public static void Main(string[] args) {
        Require(SubscriptionUsage.Window("5h", 0.25, 1800000000).remaining == 0.75, "remaining fraction");
        Require(SubscriptionUsage.Window("weekly", 1.1, null) == null &&
            SubscriptionUsage.Window("unknown", 0.1, null) == null, "reject invalid usage");
        var rate = ClaudeUsage.Parse("{\"type\":\"rate_limit_event\",\"rate_limit_info\":{\"unifiedWindows\":{" +
            "\"five_hour\":{\"utilization\":0.25,\"resetsAt\":1800000000},\"seven_day\":{\"utilization\":0.6}}}}");
        var usage = ClaudeUsage.Windows(rate.rate_limit_info);
        Require(usage.Length == 2 && usage[0].remaining == 0.75 && Math.Abs(usage[1].remaining - 0.4) < 0.001,
            "Claude usage windows");
        ClaudeUsage.Remember("one@example.com", usage);
        Require(ClaudeUsage.For("two@example.com") == null && ClaudeUsage.For("one@example.com").Length == 2,
            "usage account isolation");
        Require(Drivers.Get("unknown") == null && Drivers.Get("agy").Family == "gemini", "known providers");
        Require(!new Reply { ax=true, kind="ask", provider="agy" }.CanUseAxConsent(true), "Gemini approval default");
        Require(AgyDriver.Url("visit https://accounts.google.com/oauth?x=1") != null, "Google sign-in");
        foreach (var bad in new [] { "https://accounts.google.com.evil.test", "http://accounts.google.com",
            "https://accounts.google.com@evil.test", "https://accounts.google.com:8000", "https://evil.test@accounts.google.com" })
            Require(AgyDriver.Url(bad) == null, "reject bad origin");
        var item = new AccountItem();
        AgyDriver.Usage(item, "unexpected argument 'usage'");
        Require(!item.logged_in && item.method == "update_required", "old version");
        AgyDriver.Usage(item, "please sign in");
        Require(!item.logged_in, "not logged in");
        AgyDriver.Usage(item, "{\"status\":\"SUCCESS\",\"command\":{\"data\":{\"groups\":[{\"name\":\"Gemini\"," +
            "\"buckets\":[{\"window\":\"5h\",\"remaining_fraction\":0.1},{\"window\":\"weekly\",\"remaining_fraction\":0.8}," +
            "{\"window\":\"weekly\",\"remaining_fraction\":8}]}]}}}");
        Require(item.logged_in && item.usage.Length == 2 && item.usage[1].remaining == 0.8, "usage windows");
        foreach (var bad in new [] { "../x.c", @"..\x.c", "CON.c", "NUL .h", "a.c:secret.h", "a.pdf.exe",
                "evil.ps1", "file.cmd", "tool.py", "tool.js", "a.bat", "tmp.zip", "_autosave-x.kicad_sch", "~$doc.pptx",
                "app.lnk", "setup.msi", "a.c.", "a.h ", "bad\u202edoc.pdf" })
            Require(!WorkFile.SafeName(bad), "disallowed file type or name");
        foreach (var suffix in "kicad_sch kicad_pcb kicad_pro step stp stl pptx xlsx pdf c h eww ewp".Split(' '))
            Require(WorkFile.SafeName("파일 1 (A)." + suffix), "permitted extension");
        var bytes = new byte[] { 1, 2, 3 };
        var file = new WorkFile { ticket=new string('f', 64), sha256=Updater.Hex(bytes), name="부품.step",
                                  project_id=new string('a', 32), revision=new string('b', 32) };
        string root = Path.Combine(Path.GetTempPath(), "rdax-test-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        try {
            Reject<InvalidDataException>(() => file.Save(root, new byte[] { 2 }), "bad file hash");
            string path = file.Save(root, bytes);
            Require(Updater.Hex(file.Snapshot(path)) == file.sha256, "verified local snapshot");
            Reject<IOException>(() => file.Save(root, bytes), "no overwrite");
            file.project_id = "..";
            Require(!file.Valid(), "invalid project identifier");
        } finally { Directory.Delete(root, true); }
        var claude = ClaudeCatalog.Parse("{\"type\":\"control_response\",\"response\":{\"subtype\":\"success\",\"request_id\":\"rdax-models\"," +
            "\"response\":{\"models\":[{\"value\":\"sonnet\",\"displayName\":\"Sonnet\",\"resolvedModel\":\"claude-sonnet-5-5\",\"supportedEffortLevels\":[\"low\",\"high\",\"bogus\"]}," +
            "{\"value\":\"default\"},{\"value\":\"bad --args\"}]}}}");
        Require(claude.Length == 1 && claude[0].id == "sonnet" && claude[0].label.Contains("claude-sonnet-5-5") &&
            claude[0].efforts.Length == 2, "Claude catalog aliases, resolved IDs and safe effort values");
        if (args.Length > 1 && args[0] == "--claude-catalog") {
            Require(ClaudeCatalog.Read(args[1], CancellationToken.None).Length > 0, "Claude CLI metadata-only handshake");
            return;
        }
        if (args.Length == 0) return;
        string exe = args[0];
        Require(Request(exe, "정상", 8000) == "테스트 응답", "text-only prompt / denied requests / UTF-8");
        Reject<ToolBlocked>(() => Request(exe, "tool", 8000), "tool attempt");
        Reject<AnswerTooLong>(() => Request(exe, "long", 8000), "over 60000");
        Reject<InvalidOperationException>(() => Request(exe, "refusal", 8000), "refusal");
        Reject<TimeoutException>(() => Request(exe, "timeout", 2000), "deadline");
    }
}
