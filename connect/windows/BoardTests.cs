// Board writing without a board: the real writer and journal against FakeOpenOcd. args[0]: the compiled FakeOpenOcd.exe
using System;
using System.IO;
using System.Text;

internal static class BoardTests {
    const string Uid = "0123456789ABCDEF01234567", Other = "FFFF456789ABCDEF01234567";
    static string root, engine, board;
    static int number;

    static void Require(bool ok, string name) {
        if (!ok) throw new InvalidOperationException(name);
        Console.WriteLine("PASS " + name);
    }
    static void Stops(string reason, Action step, string name) {
        try { step(); }
        catch (BoardStop e) { Require(e.Reason == reason, name + " (" + e.Reason + ")"); return; }
        throw new InvalidOperationException(name);
    }
    static int Lines(string name) { string p = Path.Combine(board, name); return File.Exists(p) ? File.ReadAllLines(p).Length : 0; }
    static void Fault(string value) { File.WriteAllText(Path.Combine(board, "fault.txt"), value); }
    static byte[] Flash() { return File.ReadAllBytes(Path.Combine(board, "flash.bin")); }

    static string Record(int address, int kind, byte[] data) {
        var line = new StringBuilder(":" + data.Length.ToString("X2") + (address & 0xFFFF).ToString("X4") + kind.ToString("X2"));
        int sum = data.Length + (address >> 8 & 0xFF) + (address & 0xFF) + kind;
        foreach (byte b in data) { line.Append(b.ToString("X2")); sum += b; }
        return line.Append((-sum & 0xFF).ToString("X2")).Append("\r\n").ToString();
    }
    // 3000 bytes: pages 0, 1 and most of page 2
    static byte[] Hex(byte seed) {
        var body = new byte[3000];
        for (int i = 0; i < body.Length; i++) body[i] = (byte)(i * 7 + seed);
        new byte[] { 0x00, 0x10, 0x00, 0x20, 0x09, 0x01, 0x00, 0x08 }.CopyTo(body, 0);
        var text = new StringBuilder(Record(0, 4, new byte[] { 0x08, 0x00 }));
        for (int i = 0; i < body.Length; i += 16) {
            var part = new byte[Math.Min(16, body.Length - i)];
            Buffer.BlockCopy(body, i, part, 0, part.Length);
            text.Append(Record(i, 0, part));
        }
        return Encoding.ASCII.GetBytes(text.Append(":00000001FF\r\n").ToString());
    }
    static BoardJob Job(byte[] hex) {
        return new BoardJob { job = (++number).ToString("x32"), kind = "write", project = "합성 과제", board = "시험판", rev = "REV 1.0",
            part = "GD32F310C8T6", requested_by = "kim@example.com", name = "a.hex", sha256 = Updater.Hex(hex), keep = new BoardKeep[0] };
    }
    static BoardJournal journal;
    static OpenOcdPort port;
    static BoardWriter writer;
    static string approved;
    static void NewBoard(string name) {
        string home = Path.Combine(root, name);
        engine = Path.Combine(home, "engine [1] $x");
        board = Path.Combine(home, "board");
        Directory.CreateDirectory(board);
        Directory.CreateDirectory(Path.Combine(engine, "bin"));
        Directory.CreateDirectory(Path.Combine(engine, "openocd", "scripts", "target"));
        File.Copy(fake, Path.Combine(engine, "bin", "openocd.exe"));
        File.WriteAllText(Path.Combine(engine, "openocd", "scripts", "target", "stm32f1x.cfg"), "# synthetic");
        File.WriteAllText(Path.Combine(board, "uid.txt"), Uid);
        Fault("");
        var old = new byte[0x10000];
        for (int i = 0; i < old.Length; i++) old[i] = (byte)(i < 0xD400 ? 0xFF : 0x5A);
        File.WriteAllBytes(Path.Combine(board, "flash.bin"), old);
        journal = new BoardJournal(Path.Combine(home, "app"));
        port = new OpenOcdPort(engine, Path.Combine(home, "app", "boards", "runs"));
        writer = new BoardWriter(journal, port);
        approved = port.Fingerprint();
    }
    static string fake;

    static byte[] Package(string text) {
        using (var into = new MemoryStream()) {
            using (var zip = new System.IO.Compression.GZipStream(into, System.IO.Compression.CompressionMode.Compress, true)) {
                var raw = Encoding.UTF8.GetBytes(text);
                zip.Write(raw, 0, raw.Length);
            }
            return into.ToArray();
        }
    }
    static string Sha(string text) { return Updater.Hex(Encoding.UTF8.GetBytes(text)); }
    static void EnginePackage(string[] args) {
        string home = Path.Combine(root, "engine"), at = Path.Combine(home, "1");
        const string good = "RDAX-ENGINE/1\n3 bin/openocd.exe\n0 empty\n2 openocd/scripts/target/stm32f1x.cfg\n\nabcok";
        BoardEngine.Install(Package(good), Sha(good), at);
        Require(OpenOcdPort.Complete(at) && File.ReadAllText(OpenOcdPort.Exe(at)) == "abc" && File.ReadAllBytes(Path.Combine(at, "empty")).Length == 0, "engine package unpacks");
        File.WriteAllText(Path.Combine(at, "extra"), "x");
        BoardEngine.Install(Package(good), Sha(good), at);
        Require(!File.Exists(Path.Combine(at, "extra")), "installing again replaces the whole folder");
        Stops("tool", delegate { BoardEngine.Install(Package(good + "!"), Sha(good), at); }, "changed engine package");
        Stops("tool", delegate { BoardEngine.Install(new byte[] { 1, 2, 3 }, Sha(good), at); }, "not a package");
        foreach (var bad in new [] { "RDAX-ENGINE/1\n1 ../out\n\na", "RDAX-ENGINE/1\n1 C:/out\n\na", "RDAX-ENGINE/1\n1 /out\n\na", "RDAX-ENGINE/1\n1 a\\..\\out\n\na",
                "RDAX-ENGINE/1\n9 a\n\na", "RDAX-ENGINE/1\n1 a\n\nab", "RDAX-ENGINE/1\n-1 a\n\n", "other\n\n", "RDAX-ENGINE/1" }) {
            bool refused = false;
            try { BoardEngine.Install(Package(bad), Sha(bad), at); } catch (InvalidDataException) { refused = true; }
            Require(refused, "malformed package " + bad.Split('\n')[1 % bad.Split('\n').Length]);
        }
        Require(File.ReadAllText(OpenOcdPort.Exe(at)) == "abc" && Directory.GetFileSystemEntries(home).Length == 1, "a refused package leaves the old engine and no rest");
        if (args.Length < 3) return;  // args[1]: a package written by the server, args[2]: its SHA256
        BoardEngine.Install(File.ReadAllBytes(args[1]), args[2], at);
        Require(OpenOcdPort.Complete(at), "the server's package opens");
    }

    public static void Main(string[] args) {
        fake = args[0];
        root = Path.Combine(Path.GetTempPath(), "rdax board " + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        try { Parsing(); EnginePackage(args); Normal(); Refusals(); Failures(); Interrupted(); Restore(); }
        finally { Directory.Delete(root, true); }
        Console.WriteLine("BOARD TESTS OK");
    }

    static void Parsing() {
        bool[] used;
        var hex = Hex(1);
        var image = BoardPart.Parse(hex, out used);
        Require(used[2999] && !used[3000] && image[100] == 701 % 256, "parse addresses and gaps");
        string text = Encoding.ASCII.GetString(hex);
        foreach (var bad in new[] { text.Replace(":00000001FF", ""), text.Replace("FF\r\n", "FE\r\n"), text + text, text.Replace("0000040800F2", "000004080AE8"), ":00000001FF" })
            try { BoardPart.Parse(Encoding.ASCII.GetBytes(bad), out used); throw new InvalidOperationException("accepted a broken HEX"); }
            catch (InvalidDataException) { }
        Require(true, "reject truncated, damaged, doubled, out-of-range and empty HEX");
        Require(BoardPart.SameLabel("Rev 1.0", "REV_1.0") && !BoardPart.SameLabel("Rev 1.1", "REV 1.0") && !BoardPart.SameLabel("", ""), "printed revision");
    }

    static void Normal() {
        NewBoard("normal");
        var before = Flash();
        var hex = Hex(1);
        var ready = writer.Prepare(Job(hex), hex, "rev1.0", approved);
        Require(Lines("writes.log") == 0 && BoardPart.Same(Flash(), before), "preparing only reads");
        Require(BoardPart.Same(File.ReadAllBytes(ready.BackupPath), before), "backup is on disk before the approval");
        Require(ready.Record.begin.pages.Length == 3 && ready.Record.begin.uid == Uid, "plan names the chip and three pages");
        var result = writer.Commit(ready);
        var after = Flash();
        Require(result.outcome == "verified" && result.readback_sha256 == Updater.Hex(after) && result.readback_sha256 == ready.Record.begin.desired_sha256, "verified by the full read-back");
        Require(Lines("writes.log") == 3 && after[3000] == before[3000] && after[0xD400] == 0x5A && after[0xFFFF] == 0x5A, "only the three pages change");
        Stops("refused", delegate { writer.Commit(ready); }, "the same approval never writes twice");
        Stops("refused", delegate { writer.Prepare(ready.Job, hex, "REV1.0", approved); }, "a finished request never opens again");
        Require(Lines("writes.log") == 3, "still one write");
        var again = Job(hex);
        Stops("same", delegate { writer.Prepare(again, hex, "REV1.0", approved); }, "identical contents are not rewritten");
        var unsent = journal.Unsent();
        Require(unsent.Count == 1 && unsent[0].Value.outcome == "verified", "result waits for the server");
        journal.Sent(unsent[0].Key);
        Require(journal.Unsent().Count == 0, "acknowledged once");
    }

    static void Refusals() {
        NewBoard("refusals");
        var hex = Hex(2);
        Stops("label", delegate { writer.Prepare(Job(hex), hex, "REV 1.1", approved); }, "other printed revision");
        Stops("file", delegate { writer.Prepare(Job(hex), Hex(3), "REV 1.0", approved); }, "file is not the approved one");
        Require(Lines("runs.log") == 0, "neither touches the board");
        var keep = Job(hex);
        keep.keep = new[] { new BoardKeep { start = 0x08000BFF, end = 0x08000BFF } };
        Stops("protected", delegate { writer.Prepare(keep, hex, "REV 1.0", approved); }, "erase unit reaches a kept address");
        Fault("other-chip");
        Stops("identity", delegate { writer.Prepare(Job(hex), hex, "REV 1.0", approved); }, "other chip");
        Fault("absent");
        Stops("read_failed", delegate { writer.Prepare(Job(hex), hex, "REV 1.0", approved); }, "no GD-Link");
        Fault("");
        File.WriteAllText(Path.Combine(engine, "openocd", "scripts", "target", "stm32f1x.cfg"), "# changed");
        Stops("tool", delegate { writer.Prepare(Job(hex), hex, "REV 1.0", approved); }, "engine files changed after approval");
        Require(Lines("writes.log") == 0, "no refusal writes");
        // The board or its contents change between the read and the approval
        approved = port.Fingerprint();
        var ready = writer.Prepare(Job(hex), hex, "REV 1.0", approved);
        File.WriteAllText(Path.Combine(board, "uid.txt"), Other);
        var result = writer.Commit(ready);
        Require(result.outcome == "not_written" && result.reason == "identity", "board swapped before the write");
        File.WriteAllText(Path.Combine(board, "uid.txt"), Uid);
        ready = writer.Prepare(Job(hex), hex, "REV 1.0", approved);
        var flash = Flash();
        flash[0xD400] = 1;
        File.WriteAllBytes(Path.Combine(board, "flash.bin"), flash);
        result = writer.Commit(ready);
        Require(result.outcome == "not_written" && result.reason == "changed" && Lines("writes.log") == 0, "contents changed before the write");
    }

    static void Failures() {
        NewBoard("failures");
        var hex = Hex(4);
        var ready = writer.Prepare(Job(hex), hex, "REV 1.0", approved);
        Fault("bad-cell");
        Require(writer.Commit(ready).outcome == "verify_failed", "a wrong byte is a failed verification");
        NewBoard("noisy");
        ready = writer.Prepare(Job(hex), hex, "REV 1.0", approved);
        Fault("noisy");
        Require(writer.Commit(ready).outcome == "unknown", "an engine error is never called verified");
        NewBoard("hang");
        ready = writer.Prepare(Job(hex), hex, "REV 1.0", approved);
        Fault("hang");
        port.TimeoutMs = 3000;
        Require(writer.Commit(ready).outcome == "unknown", "timeout during the write is unknown");
    }

    static void Interrupted() {
        NewBoard("interrupted");
        var hex = Hex(5);
        var ready = writer.Prepare(Job(hex), hex, "REV 1.0", approved);
        Fault("unplug");
        Require(writer.Commit(ready).outcome == "unknown" && Lines("writes.log") == 2, "unplugged mid-write is unknown");
        Fault("");
        var fresh = new BoardWriter(new BoardJournal(Path.GetDirectoryName(journal.Root)), port);  // the app restarts
        Stops("refused", delegate { fresh.Prepare(Job(hex), hex, "REV 1.0", approved); }, "no new write while a result is unknown");
        Require(Lines("writes.log") == 2, "nothing is sent again");
        var open = journal.Unresolved();
        File.WriteAllText(Path.Combine(board, "uid.txt"), Other);
        Stops("identity", delegate { fresh.Reconcile(open); }, "another board cannot settle it");
        File.WriteAllText(Path.Combine(board, "uid.txt"), Uid);
        var settled = fresh.Reconcile(open);
        Require(settled.outcome == "verify_failed" && settled.source == "readback" && journal.Unresolved() == null, "half-written board reads as failed");
        Require(Lines("writes.log") == 2, "settling only reads");

        NewBoard("crash");
        ready = writer.Prepare(Job(hex), hex, "REV 1.0", approved);
        journal.Plan(ready.Record);
        var unsent = journal.Unsent();
        Require(unsent.Count == 1 && unsent[0].Value.outcome == "not_written", "stopped between grant and start: not written");
        NewBoard("crash2");
        ready = writer.Prepare(Job(hex), hex, "REV 1.0", approved);
        journal.Intent(ready.Record);  // power lost right after the intent
        unsent = journal.Unsent();
        Require(unsent.Count == 1 && unsent[0].Value.outcome == "unknown", "stopped after the intent: unknown");
        Stops("refused", delegate { writer.Commit(ready); }, "the intent blocks a second start");
        Require(writer.Reconcile(journal.Unresolved()).outcome == "not_written" && Lines("writes.log") == 0, "old contents settle it as not written");
        NewBoard("finished");
        ready = writer.Prepare(Job(hex), hex, "REV 1.0", approved);
        Require(writer.Commit(ready).outcome == "verified", "written");
        File.Delete(Path.Combine(journal.Root, ready.Job.job + ".result"));  // result lost before it reached the disk
        Require(journal.Unsent()[0].Value.outcome == "unknown" && writer.Reconcile(journal.Unresolved()).outcome == "verified" && Lines("writes.log") == 3,
            "a lost result is settled by reading, not by writing");
    }

    static void Restore() {
        NewBoard("restore");
        var before = Flash();
        var hex = Hex(6);
        var first = writer.Prepare(Job(hex), hex, "REV 1.0", approved);
        writer.Commit(first);
        var back = Job(hex);
        back.kind = "restore";
        back.base_job = first.Job.job;
        back.uid = Uid;
        back.sha256 = "";
        File.WriteAllText(Path.Combine(board, "uid.txt"), Other);
        Stops("identity", delegate { writer.Prepare(back, null, "REV 1.0", approved); }, "backup of another board");
        File.WriteAllText(Path.Combine(board, "uid.txt"), Uid);
        var ready = writer.Prepare(back, null, "REV 1.0", approved);
        Require(writer.Commit(ready).outcome == "verified" && BoardPart.Same(Flash(), before), "restore brings back all 64 KiB");
        File.WriteAllText(first.BackupPath, "damaged");
        back.job = (++number).ToString("x32");
        Stops("backup", delegate { writer.Prepare(back, null, "REV 1.0", approved); }, "damaged backup is refused");
    }
}
