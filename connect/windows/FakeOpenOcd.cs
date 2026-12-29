// Stands in for bin\openocd.exe in BoardTests. It runs the few commands Connect writes into job.cfg against a 64 KiB file.
// It proves the order, the guards and the failure handling. It says nothing about a real GD-Link or a real chip.
using System;
using System.IO;
using System.Text.RegularExpressions;
using System.Threading;

internal static class FakeOpenOcd {
    static string board;
    static string Read(string name) { string p = Path.Combine(board, name); return File.Exists(p) ? File.ReadAllText(p).Trim() : ""; }
    static bool Same(byte[] flash, string file) {
        var want = File.ReadAllBytes(file);
        for (int i = 0; i < want.Length; i++) if (flash[i] != want[i]) return false;
        return want.Length == flash.Length;
    }
    static int Fail(string why) { Console.WriteLine("RDAX_ERROR " + why); return 1; }

    public static int Main(string[] args) {
        string exe = System.Reflection.Assembly.GetExecutingAssembly().Location;
        board = Path.Combine(Path.GetDirectoryName(Path.GetDirectoryName(Path.GetDirectoryName(exe))), "board");
        string fault = Read("fault.txt"), uid = Read("uid.txt"), store = Path.Combine(board, "flash.bin");
        string script = File.ReadAllText(args[args.Length - 1]);
        File.AppendAllText(Path.Combine(board, "runs.log"), "run\n");
        if (fault == "absent") { Console.Error.WriteLine("Error: unable to find a matching CMSIS-DAP device"); return Fail("init"); }
        Console.WriteLine("RDAX_ID 17040410 410FC241 00080040 " + uid);
        if (fault == "other-chip") return Fail("RDAX_IDENTITY");
        var guard = Regex.Match(script, @"\$r_uid ne \{([0-9A-F]{24})\}");
        if (guard.Success && guard.Groups[1].Value != uid) return Fail("RDAX_IDENTITY");
        var flash = File.ReadAllBytes(store);
        int written = 0;
        bool bad = false, writing = false;
        foreach (var raw in script.Split('\n')) {
            string line = raw.Trim().Replace("\\\\", "\\");
            var file = Regex.Match(line, "\"([^\"]+)\"");
            if (line == "echo RDAX_WRITE_STARTS") { writing = true; Console.WriteLine("RDAX_WRITE_STARTS"); }
            else if (line.StartsWith("verify_image ")) { if (!Same(flash, file.Groups[1].Value)) return Fail("compare"); }
            else if (line.StartsWith("set r_bad ")) bad = !Same(flash, file.Groups[1].Value);
            else if (line.StartsWith("flash write_image erase ")) {
                if (!writing) return Fail("order");
                if (fault == "hang") Thread.Sleep(60000);
                if (fault == "unplug" && written == 2) return 1;
                int at = (int)(Convert.ToInt64(Regex.Match(line, "0x([0-9A-F]{8})").Groups[1].Value, 16) - 0x08000000);
                var page = File.ReadAllBytes(file.Groups[1].Value);
                Buffer.BlockCopy(page, 0, flash, at, page.Length);
                if (fault == "bad-cell") flash[at + 5] ^= 1;
                File.WriteAllBytes(store, flash);
                File.AppendAllText(Path.Combine(board, "writes.log"), (at / 1024) + "\n");
                written++;
            } else if (line.StartsWith("set r_f ")) File.WriteAllText(file.Groups[1].Value, uid);
            else if (line.StartsWith("dump_image ")) File.WriteAllBytes(file.Groups[1].Value, flash);
        }
        if (bad) return Fail("RDAX_VERIFY");
        if (fault == "noisy" && writing) Console.Error.WriteLine("Error: something else");
        Console.WriteLine("RDAX_JOB_OK");
        return 0;
    }
}
