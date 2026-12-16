using System;

internal sealed class SimulatedHost : IDeployHost
{
    public static readonly string Target = new string('a', 40);
    public static readonly string Previous = new string('b', 40);
    public int DeployStarts, CoreStarts, DeployError;
    public bool DidInstall, TestServer, KeepOldAfterDeploy;
    public string ActiveBuild;
    public string Published() { return Target; }
    public bool Installed(string revision) { return revision == Target && DidInstall; }
    public Health ReadHealth()
    {
        if (ActiveBuild == null) return null;
        return new Health { Status = "ok", Environment = TestServer ? "test" : "prod", Build = ActiveBuild, Version = "1.7.1" };
    }
    public TaskStatus CoreStatus() { return new TaskStatus { State = ActiveBuild == null ? 3 : 4 }; }
    public void RunDeployTask() { DeployStarts++; if (DeployError != 0) throw new InvalidOperationException("failed"); if (!KeepOldAfterDeploy) { DidInstall = true; ActiveBuild = Target; } }
    public void RunCoreTask() { CoreStarts++; ActiveBuild = Target; }
}
internal class LauncherTests
{
    private static void Check(bool condition, string label)
    {
        if (!condition) throw new Exception(label);
        Console.WriteLine("PASS " + label);
    }
    private static Health Run(SimulatedHost host)
    {
        return new DeployRunner(host, new Progress<string>(), 1, 1).Run();
    }
    private static bool FailsWith(SimulatedHost host, string message)
    {
        try { Run(host); }
        catch (InvalidOperationException ex) { return ex.Message.Contains(message); }
        return false;
    }
    public static void Main()
    {
        string refLine = SimulatedHost.Target + "\trefs/heads/production";
        Check(WindowsHost.ParsePublished(refLine) == SimulatedHost.Target, "parse the production ref using the .NET Framework string overload");
        try
        {
            WindowsHost.ParsePublished(SimulatedHost.Target + "\trefs/heads/main");
            throw new Exception("ref other than production was accepted");
        }
        catch (InvalidOperationException)
        {
            Console.WriteLine("PASS reject a non-production ref");
        }
        var current = new SimulatedHost { DidInstall = true, ActiveBuild = SimulatedHost.Target };
        Check(Run(current).Matches(SimulatedHost.Target) && current.DeployStarts == 0 && current.CoreStarts == 0, "already running: no restart");
        var stopped = new SimulatedHost { DidInstall = true };
        Check(Run(stopped).Matches(SimulatedHost.Target) && stopped.DeployStarts == 0 && stopped.CoreStarts == 1, "installed: start core only");
        var upgrade = new SimulatedHost { ActiveBuild = SimulatedHost.Previous };
        Check(Run(upgrade).Matches(SimulatedHost.Target) && upgrade.DeployStarts == 1 && upgrade.CoreStarts == 0, "upgrade uses manual deploy and verifies health");
        var failed = new SimulatedHost { DeployError = 42 };
        Check(FailsWith(failed, "failed") && failed.CoreStarts == 0, "failed deploy never starts core directly");
        var stale = new SimulatedHost { KeepOldAfterDeploy = true };
        Check(FailsWith(stale, "배포 기록") && stale.CoreStarts == 0, "mismatching on-disk marker cannot report success");
        var testing = new SimulatedHost { TestServer = true, ActiveBuild = SimulatedHost.Target };
        Check(FailsWith(testing, "테스트 서버") && testing.DeployStarts == 0, "prevent touching a test server");
        var mismatch = new SimulatedHost { DidInstall = true, ActiveBuild = SimulatedHost.Previous };
        Check(FailsWith(mismatch, "정상 상태 응답") && mismatch.CoreStarts == 0, "no false success for a different running SHA");
    }
}
