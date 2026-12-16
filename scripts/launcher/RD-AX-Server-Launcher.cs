using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net.Http;
using System.Reflection;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

[assembly: System.Runtime.Versioning.TargetFramework(".NETFramework,Version=v4.8")]
[assembly: AssemblyFileVersion("1.1.0.0")]

internal static class Program
{
    [STAThread]
    private static void Main()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        bool first;
        using (var mutex = new Mutex(true, @"Local\RdAxManualServerLauncher", out first))
        {
            if (!first)
            {
                MessageBox.Show("이미 실행 중입니다.", "RD-AX 서버 실행");
                return;
            }
            Application.Run(new LauncherWindow());
        }
    }
}

internal sealed class LauncherWindow : Form
{
    private readonly Button start = new Button { Text = "최신 서버 배포 및 켜기", AutoSize = true };
    private readonly Button logs = new Button { Text = "로그 폴더", AutoSize = true, Enabled = false };
    private readonly Label message = new Label { AutoSize = false, Dock = DockStyle.Fill };
    private readonly ProgressBar progress = new ProgressBar { Dock = DockStyle.Fill, Visible = false };
    private string logDirectory;

    public LauncherWindow()
    {
        Text = "RD-AX 서버 수동 실행 · v1.1 · 수동 배포";
        Font = new Font("Malgun Gothic", 10f);
        MinimumSize = new Size(430, 245);
        ClientSize = new Size(494, 230);
        StartPosition = FormStartPosition.CenterScreen;
        MaximizeBox = false;

        var layout = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 1, RowCount = 4, Padding = new Padding(18) };
        layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 38));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 13));
        layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 41));
        layout.Controls.Add(new Label {
            Text = "RD-AX 운영 서버", AutoSize = true, Font = new Font(Font, FontStyle.Bold)
        }, 0, 0);
        message.Text = "GitHub 운영 브랜치에 게시된 버전을 확인합니다.\r\n새 버전을 적용하는 동안 서버가 잠시 재시작될 수 있습니다.";
        layout.Controls.Add(message, 0, 1);
        layout.Controls.Add(progress, 0, 2);
        var buttons = new FlowLayoutPanel { Dock = DockStyle.Fill, Padding = new Padding(0, 5, 0, 0) };
        buttons.Controls.Add(start);
        buttons.Controls.Add(logs);
        layout.Controls.Add(buttons, 0, 3);
        Controls.Add(layout);
        Shown += delegate {
            try {
                WindowsHost.DisableLegacy();
                message.Text = "자동 배포 꺼짐 · 운영 폴더 agent_pj-v0.85\r\n버튼을 누르면 검증된 빌드를 적용합니다. 서버가 잠시 재시작될 수 있습니다.";
            } catch (Exception ex) { message.Text = ex.Message; start.Enabled = false; }
        };
        start.Click += RunDeployment;
        logs.Click += delegate {
            try { Process.Start(new ProcessStartInfo(logDirectory) { UseShellExecute = true }); }
            catch (Exception ex) { MessageBox.Show(ex.Message, Text); }
        };
    }

    private async void RunDeployment(object sender, EventArgs args)
    {
        start.Enabled = false;
        progress.Style = ProgressBarStyle.Marquee;
        progress.Visible = true;
        message.Text = "이 PC의 운영 서버 설정을 확인하는 중입니다.";
        var status = new Progress<string>(text => { if (!IsDisposed) message.Text = text; });
        var logPath = new Progress<string>(path => {
            if (IsDisposed) return;
            logDirectory = path;
            logs.Enabled = Directory.Exists(path);
        });
        try
        {
            Health reply = await Task.Run(() => {
                using (var host = new WindowsHost(logPath))
                    return new DeployRunner(host, status).Run();
            });
            if (!IsDisposed)
                message.Text = "서버 실행 확인 완료\r\nPlatform " + reply.DisplayVersion + " · 빌드 " + reply.Build.Substring(0, 7);
        }
        catch (Exception ex)
        {
            if (!IsDisposed)
            {
                message.Text = "실행을 확인하지 못했습니다.\r\n" + ex.Message;
                if (logDirectory != null)
                {
                    logs.Enabled = Directory.Exists(logDirectory);
                    message.Text += "\r\n로그 폴더의 production-deploy.log를 확인하세요.";
                }
            }
        }
        finally
        {
            if (!IsDisposed) { progress.Visible = false; start.Enabled = true; }
        }
    }
}

[DataContract]
internal sealed class Health
{
    [DataMember(Name = "status")] public string Status;
    [DataMember(Name = "env")] public string Environment;
    [DataMember(Name = "build")] public string Build;
    [DataMember(Name = "version")] public string Version;
    [DataMember(Name = "platform_version")] public string PlatformVersion;

    public string DisplayVersion { get { return PlatformVersion ?? Version ?? "미확인"; } }

    public bool Matches(string revision)
    {
        return Status == "ok" && Environment == "prod" && Build == revision;
    }
}

internal sealed class TaskStatus
{
    public int State;
    public bool Busy { get { return State == 2 || State == 4; } }
}

internal interface IDeployHost
{
    string Published();
    bool Installed(string revision);
    Health ReadHealth();
    TaskStatus CoreStatus();
    void RunDeployTask();
    void RunCoreTask();
}

internal sealed class DeployRunner
{
    private readonly IDeployHost host;
    private readonly IProgress<string> progress;
    private readonly TimeSpan startTimeout;
    private readonly int pollMs;

    public DeployRunner(IDeployHost host, IProgress<string> progress, int pollMs = 1500,
                        int startSeconds = 160)
    {
        this.host = host;
        this.progress = progress;
        this.pollMs = pollMs;
        startTimeout = TimeSpan.FromSeconds(startSeconds);
    }

    public Health Run()
    {
        string target = host.Published();
        Health health = ReadProductionHealth();
        if (health != null && health.Matches(target)) return health;

        if (!host.Installed(target))
        {
            progress.Report("운영 빌드 " + target.Substring(0, 7) + " 배포 중\r\n운영 폴더에서 백업, 업데이트 및 재시작을 진행합니다.");
            host.RunDeployTask();
            target = host.Published();
            if (!host.Installed(target))
                throw new InvalidOperationException("GitHub 운영 빌드와 서버의 배포 기록이 일치하지 않습니다.");
        }

        health = ReadProductionHealth();
        if (health != null && health.Matches(target)) return health;
        // A responsive older instance or a concurrent deploy must not be replaced manually.
        if (health == null && !host.CoreStatus().Busy)
        {
            progress.Report("최신 운영 빌드가 설치돼 있습니다. 서버를 시작하는 중입니다.");
            host.RunCoreTask();
        }
        progress.Report("운영 서버의 상태 응답을 확인하는 중입니다.");
        var timer = Stopwatch.StartNew();
        do
        {
            health = ReadProductionHealth();
            if (health != null && health.Matches(target)) return health;
            Thread.Sleep(pollMs);
        }
        while (timer.Elapsed < startTimeout);
        throw new InvalidOperationException("최신 빌드의 정상 상태 응답을 받지 못했습니다.");
    }

    private Health ReadProductionHealth()
    {
        Health health = host.ReadHealth();
        if (health != null && health.Environment != "prod")
            throw new InvalidOperationException("운영 포트에 테스트 서버 또는 다른 서비스가 응답 중입니다.");
        return health;
    }

}

internal sealed class WindowsHost : IDeployHost, IDisposable
{
    private const string DeployTask = "RD-AX-Production-Deploy";
    private const string CoreTask = "RD-AX-Core-24H";
    private readonly object tasks;
    private readonly string root;
    private readonly HttpClient http;
    private readonly Uri healthUrl;
    private static readonly Regex Revision = new Regex(@"\A[a-f0-9]{40}\z", RegexOptions.CultureInvariant);

    public WindowsHost(IProgress<string> logPath)
    {
        dynamic scheduler = Activator.CreateInstance(Type.GetTypeFromProgID("Schedule.Service", true));
        scheduler.Connect();
        tasks = scheduler.GetFolder(@"\");
        root = WorkingDirectory(CoreTask, "start_rd_ax_24h.bat");
        if (!String.Equals(Path.GetFileName(root), "agent_pj-v0.85", StringComparison.OrdinalIgnoreCase)
            || !Directory.Exists(Path.Combine(root, ".git"))
            || (File.GetAttributes(root) & FileAttributes.ReparsePoint) != 0)
            throw new InvalidOperationException("RD-AX-Core-24H의 운영 폴더가 agent_pj-v0.85인지 확인하세요.");
        DisableLegacy();
        logPath.Report(Path.Combine(root, "logs"));
        var python = Path.Combine(root, @".venv\Scripts\python.exe");
        if (!File.Exists(python) || !File.Exists(Path.Combine(root, ".env")))
            throw new InvalidOperationException("운영 폴더에 .venv 또는 .env가 없습니다.");
        var settings = RunCommand(python, "-c \"from core.config import load_settings; s=load_settings(); print(s.dashboard_port if not s.mock_llm and s.db_path.name=='blackboard.db' else 0)\"");
        int port;
        if (!Int32.TryParse(settings, out port) || port < 1 || port > 65535)
            throw new InvalidOperationException("운영 서버의 포트와 데이터베이스 설정을 확인하세요.");
        healthUrl = new Uri("http://127.0.0.1:" + port + "/health");
        http = new HttpClient(new HttpClientHandler { UseProxy = false, AllowAutoRedirect = false }) {
            Timeout = TimeSpan.FromSeconds(4), MaxResponseContentBufferSize = 32768
        };
    }

    private dynamic GetTask(string name)
    {
        try { return ((dynamic)tasks).GetTask(name); }
        catch (System.Runtime.InteropServices.COMException)
        {
            throw new InvalidOperationException(name + " 예약 작업에 접근할 수 없습니다.");
        }
    }

    private string WorkingDirectory(string name, string expected)
    {
        dynamic task = GetTask(name);
        if (!task.Enabled || (int)task.Definition.Actions.Count != 1)
            throw new InvalidOperationException(name + " 예약 작업이 활성 상태인지 확인하세요.");
        dynamic action = task.Definition.Actions.Item(1);
        string directory = action.WorkingDirectory;
        string arguments = action.Arguments;
        if (String.IsNullOrWhiteSpace(directory) || String.IsNullOrEmpty(arguments) ||
            arguments.IndexOf(expected, StringComparison.OrdinalIgnoreCase) < 0)
            throw new InvalidOperationException(name + "의 RD-AX 실행 경로를 확인하세요.");
        string path = Path.GetFullPath(Environment.ExpandEnvironmentVariables(directory)).TrimEnd('\\', '/');
        if (!File.Exists(Path.Combine(path, "scripts", expected)))
            throw new InvalidOperationException(name + "의 스크립트 파일을 찾지 못했습니다.");
        return path;
    }

    private string RunCommand(string executable, string arguments)
    {
        var info = new ProcessStartInfo(executable, arguments) {
            WorkingDirectory = root, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardOutput = true, RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
        };
        info.EnvironmentVariables["GIT_TERMINAL_PROMPT"] = "0";
        info.EnvironmentVariables["PYTHONUTF8"] = "1";
        using (var process = Process.Start(info))
        {
            var stdout = process.StandardOutput.ReadToEndAsync();
            var stderr = process.StandardError.ReadToEndAsync();
            if (!process.WaitForExit(35000))
            {
                try { process.Kill(); } catch (InvalidOperationException) {}
                throw new InvalidOperationException(Path.GetFileName(executable) + " 응답이 지연됐습니다.");
            }
            Task.WaitAll(new Task[] { stdout, stderr }, 1000);
            if (process.ExitCode != 0 || !stdout.IsCompleted)
                throw new InvalidOperationException(Path.GetFileName(executable) + " 명령이 실패했습니다. Git 연결과 예약 작업 권한을 확인하세요.");
            return stdout.Result.Trim();
        }
    }

    public string Published()
    {
        string origin = RunCommand("git.exe", "remote get-url origin");
        string repo = "github.com/jhhan6001-creator/agent_pj";
        if (origin != "https://" + repo && origin != "https://" + repo + ".git" &&
            origin != "ssh://git@" + repo + ".git" && origin != "git@github.com:jhhan6001-creator/agent_pj.git")
            throw new InvalidOperationException("운영 폴더의 Git 원격 저장소를 확인하세요.");
        return ParsePublished(RunCommand("git.exe", "ls-remote --exit-code origin refs/heads/production"));
    }

    internal static string ParsePublished(string line)
    {
        string[] parts = line.Split(new char[] { '\t' }, StringSplitOptions.None);
        if (parts.Length != 2 || !Revision.IsMatch(parts[0]) || parts[1] != "refs/heads/production")
            throw new InvalidOperationException("GitHub에서 검증된 운영 빌드를 찾지 못했습니다.");
        return parts[0];
    }

    public bool Installed(string revision)
    {
        string marker = Path.Combine(root, "logs", "production-commit");
        return File.Exists(marker) && File.ReadAllText(marker).Trim() == revision &&
               RunCommand("git.exe", "rev-parse HEAD") == revision;
    }

    public Health ReadHealth()
    {
        try
        {
            byte[] payload = http.GetByteArrayAsync(healthUrl).GetAwaiter().GetResult();
            using (var stream = new MemoryStream(payload, false))
                return (Health)new DataContractJsonSerializer(typeof(Health)).ReadObject(stream);
        }
        catch (HttpRequestException) { return null; }
        catch (TaskCanceledException) { return null; }
        catch (SerializationException)
        {
            throw new InvalidOperationException("설정된 포트에서 RD-AX 상태 응답을 읽을 수 없습니다.");
        }
    }

    private TaskStatus GetStatus(string name)
    {
        dynamic task = GetTask(name);
        return new TaskStatus { State = (int)task.State };
    }

    public static void DisableLegacy()
    {
        dynamic scheduler = Activator.CreateInstance(Type.GetTypeFromProgID("Schedule.Service", true));
        scheduler.Connect();
        dynamic task;
        try { task = scheduler.GetFolder(@"\").GetTask(DeployTask); }
        catch (System.Runtime.InteropServices.COMException ex)
        {
            if (ex.ErrorCode == unchecked((int)0x80070002)) return;
            throw;
        }
        if (task.Enabled) task.Enabled = false;
        if (task.Enabled) throw new InvalidOperationException("자동 배포 중지 실패. 작업 권한을 확인하세요.");
        if ((int)task.State == 4 || (int)task.State == 2)
            throw new InvalidOperationException("기존 배포가 끝난 뒤 다시 열어 주세요.");
    }

    public TaskStatus CoreStatus() { return GetStatus(CoreTask); }

    public void RunDeployTask()
    {
        // Use the embedded preflight even when the installed checkout predates the fix.
        var info = new ProcessStartInfo(Path.Combine(root, @".venv\Scripts\python.exe"),
            "-X utf8 -c \"import sys;sys.path.insert(0,'scripts');__file__='scripts/deploy_production.py';exec(sys.stdin.buffer.read())\" --manual") {
            WorkingDirectory = root, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardError = true, RedirectStandardOutput = true,
            StandardErrorEncoding = Encoding.UTF8
        };
        using (var script = Assembly.GetExecutingAssembly().GetManifestResourceStream("deploy.py"))
        using (var process = Process.Start(info))
        {
            var error = process.StandardError.ReadToEndAsync();
            var output = process.StandardOutput.ReadToEndAsync();
            script.CopyTo(process.StandardInput.BaseStream);
            process.StandardInput.Close();
            process.WaitForExit();
            Task.WaitAll(error, output);
            if (process.ExitCode != 0) {
                string[] lines = error.Result.Trim().Split(new char[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries);
                throw new InvalidOperationException(lines.Length == 0 ? "배포 실패" : lines[lines.Length - 1]);
            }
        }
    }
    public void RunCoreTask() { RunCommand(Path.Combine(Environment.SystemDirectory, "schtasks.exe"), "/Run /TN " + CoreTask); }
    public void Dispose() { http.Dispose(); }
}
