using System;
using System.IO;
using System.Reflection;

internal static class ConnectUpdateTests {
    static void Check(bool condition, string label) {
        if (!condition) throw new InvalidOperationException(label);
        Console.WriteLine("PASS " + label);
    }

    static void ExpectInvalid(Action action, string label) {
        try { action(); }
        catch (InvalidDataException) { Console.WriteLine("PASS " + label); return; }
        throw new InvalidOperationException(label);
    }

    public static void Main(string[] args) {
        Check(Updater.Newer("0.8.1", "0.8.0") && !Updater.Newer("0.8.0", "0.8.0") &&
              !Updater.Newer("0.7.0", "0.8.0") && !Updater.Newer("0.9", "0.8.0"),
              "install only a newer three-part version");
        DateTime now = new DateTime(2026, 12, 14, 0, 0, 0, DateTimeKind.Utc);
        Check(Updater.ShouldRunAutomatically(true, true, true, now, now) &&
              !Updater.ShouldRunAutomatically(false, true, true, now, now) &&
              !Updater.ShouldRunAutomatically(true, false, true, now, now) &&
              !Updater.ShouldRunAutomatically(true, true, false, now, now) &&
              !Updater.ShouldRunAutomatically(true, true, true, now, now.AddMinutes(5)),
              "automatic check respects preference, pending work and retry delay");
        var axJob = new Reply { ax = true, kind = "ask" };
        Check(axJob.CanUseAxConsent(true) && !axJob.CanUseAxConsent(false) &&
              !new Reply { kind = "ask" }.CanUseAxConsent(true) &&
              !new Reply { ax = true, kind = "check", check = true }.CanUseAxConsent(true) &&
              !new Reply { ax = true, kind = "login" }.CanUseAxConsent(true),
              "only AX tasks can use explicit registration consent");
        axJob.ax_consent = true;
        Check(axJob.CanUseAxConsent(false), "dashboard consent authorizes AX");
        axJob.ax_consent = false;
        Check(!axJob.CanUseAxConsent(true), "manual mode overrides legacy consent");
        var data = File.ReadAllBytes(args[0]);
        var version = AssemblyName.GetAssemblyName(args[0]).Version;
        var info = new Reply {
            latest = version.ToString(3), package = "setup", sha256 = Updater.Hex(data), size = data.LongLength
        };
        Check(Updater.Valid(info), "accept deployed manifest");
        Updater.VerifyPackage(data, info);
        byte[] changed = (byte[])data.Clone();
        changed[changed.Length - 1] ^= 1;
        ExpectInvalid(() => Updater.VerifyPackage(changed, info), "reject a corrupt download");
        info.size--;
        ExpectInvalid(() => Updater.VerifyPackage(data, info), "reject a size mismatch");
        info.size++;

        string work = Path.Combine(Path.GetTempPath(), "rdax-connect-test-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(work);
        try {
            foreach (var name in new[] { "device.bin", "server.txt", "cli.txt", "trust-ax.bin", "RD-AX Connect.exe" })
                File.WriteAllText(Path.Combine(work, name), name);
            Check(RegistrationFiles.Reset(work) && !File.Exists(Path.Combine(work, "device.bin")) &&
                !File.Exists(Path.Combine(work, "server.txt")) && !File.Exists(Path.Combine(work, "cli.txt")) &&
                !File.Exists(Path.Combine(work, "trust-ax.bin")) && File.Exists(Path.Combine(work, "RD-AX Connect.exe")), "reset connection files without removing the app");
            if (Environment.OSVersion.Platform == PlatformID.Win32NT) {
                var source = File.ReadAllBytes(args[1]);
                var sourceInfo = new Reply {
                    latest = version.ToString(3), package = "source", sha256 = Updater.Hex(source), size = source.LongLength
                };
                var fromSource = Updater.Prepare(source, sourceInfo, work);
                Check(AssemblyName.GetAssemblyName(fromSource).Version == version && File.Exists(Path.Combine(work, "Connect.ico")),
                      "build a server source package with the Windows C# 5 compiler and icon");
            }
            string staged = Updater.Prepare(data, info, work);
            Check(AssemblyName.GetAssemblyName(staged).Version == version, "verify staged assembly version");
            info.latest = new Version(version.Major, version.Minor, version.Build + 1).ToString();
            ExpectInvalid(() => Updater.Prepare(data, info, work), "reject an unexpected EXE version");
            string target = Path.Combine(work, "installed.exe");
            string backup = target + ".old";
            File.WriteAllText(target, "previous");
            Updater.StageReplacement(staged, target, backup);
            Check(File.ReadAllText(backup) == "previous" && Updater.Hex(File.ReadAllBytes(target)) == info.sha256,
                  "keep the old file when replacing a working binary");
            Updater.RestoreReplacement(target, backup);
            Check(File.ReadAllText(target) == "previous" && !File.Exists(backup), "restore when startup fails");
            try { Updater.StageReplacement(staged, target, backup); }
            catch (FileNotFoundException) {
                Check(File.ReadAllText(target) == "previous" && !File.Exists(backup), "restore if moving a staged file fails");
                return;
            }
            throw new InvalidOperationException("missing staged file was accepted");
        } finally {
            Directory.Delete(work, true);
        }
    }
}
