// RD-AX Connect for Windows 10/11, .NET Framework 4.8 (C# 5).
using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using Timer = System.Windows.Forms.Timer;
using System.Threading.Tasks;
using System.Windows.Forms;

[assembly: System.Reflection.AssemblyVersion("__CONNECT_VERSION__.0")]
[assembly: System.Reflection.AssemblyFileVersion("__CONNECT_VERSION__.1")]

[DataContract]
internal sealed class Payload {
    [DataMember(EmitDefaultValue=false)] public string action;
    [DataMember(EmitDefaultValue=false)] public string answer;
    [DataMember] public string hostname = Environment.MachineName;
    [DataMember] public string version = DeviceApi.Version;
}

[DataContract]
internal sealed class Reply {
    [DataMember] public string latest;
    [DataMember] public string dashboard;
    [DataMember] public bool reporting;
    [DataMember] public string job;
    [DataMember] public string provider;
    [DataMember] public string prompt;
    [DataMember] public string email;
    [DataMember] public string token;
    [DataMember] public bool ok;
    [DataMember] public bool check;
    [DataMember] public string package;
    [DataMember] public string sha256;
    [DataMember] public long size;
}

[DataContract]
internal sealed class ProviderReport {
    [DataMember] public string provider;
    [DataMember] public string status;
}

internal sealed class UpdateHttpError : IOException {
    public readonly HttpStatusCode Status;
    public UpdateHttpError(HttpStatusCode status) { Status = status; }
}

internal static class DeviceApi {
    public const string Version = "__CONNECT_VERSION__";
    static readonly HttpClient Client = new HttpClient(new HttpClientHandler {
        AllowAutoRedirect = false, UseCookies = false
    }) { Timeout = TimeSpan.FromSeconds(12), MaxResponseContentBufferSize = 262144 };

    public static string Origin(string value) {
        Uri url;
        if (!Uri.TryCreate(value.Trim(), UriKind.Absolute, out url) ||
            !(url.Scheme == "https" || (url.Scheme == "http" && url.IsLoopback)) ||
            url.UserInfo.Length != 0 || url.PathAndQuery != "/" || url.Fragment.Length != 0)
            throw new ArgumentException("HTTPS 서버 주소를 확인하세요.");
        return url.GetLeftPart(UriPartial.Authority);
    }

    public static async Task<Reply> Post(string origin, string action, string secret, string decision = null, string answer = null, ProviderReport report = null) {
        using (var request = new HttpRequestMessage(HttpMethod.Post, Origin(origin) + "/api/worker/connect/" + action)) {
            request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", secret);
            using (var buf = new MemoryStream()) {
                if (report != null) new DataContractJsonSerializer(typeof(ProviderReport)).WriteObject(buf, report);
                else new DataContractJsonSerializer(typeof(Payload)).WriteObject(buf, new Payload { action=decision, answer=answer });
                request.Content = new ByteArrayContent(buf.ToArray());
                request.Content.Headers.ContentType = new MediaTypeHeaderValue("application/json");
            }
            using (var response = await Client.SendAsync(request)) {
                if (response.StatusCode == HttpStatusCode.Unauthorized) return null;
                if (action == "update" && !response.IsSuccessStatusCode) throw new UpdateHttpError(response.StatusCode);
                response.EnsureSuccessStatusCode();
                using (var stream = await response.Content.ReadAsStreamAsync()) {
                    var result = (Reply)new DataContractJsonSerializer(typeof(Reply)).ReadObject(stream);
                    if (result == null ||
                        ((action == "disconnect" || decision != null || report != null) ? !result.ok : String.IsNullOrEmpty(result.email)) ||
                        (action == "claim" && !Regex.IsMatch(result.token ?? "", @"^rdc_[a-zA-Z0-9_-]{43}$")))
                        throw new InvalidDataException();
                    return result;
                }
            }
        }
    }
}

// Self-update: the company server (HTTPS, device token) is the only source. The package hash and size come
// from a separate manifest call and are checked before anything is replaced. A "source" package is compiled
// on this PC with the .NET Framework compiler, the same way Install.cmd does it, so no unsigned download is run.
// The running EXE is renamed to .old, the new EXE takes its place and must report ready within 30 seconds,
// otherwise the old EXE is put back.
internal static class Updater {
    public const string ReadyEvent = "Local\\RDAXConnectUpdated";
    public const long MaxPackage = 8 * 1024 * 1024;
    static readonly HttpClient Client = new HttpClient(new HttpClientHandler {
        AllowAutoRedirect = false, UseCookies = false
    }) { Timeout = TimeSpan.FromSeconds(90), MaxResponseContentBufferSize = MaxPackage };

    public static string Hex(byte[] data) {
        using (var sha = SHA256.Create()) {
            var builder = new StringBuilder();
            foreach (byte b in sha.ComputeHash(data)) builder.Append(b.ToString("x2"));
            return builder.ToString();
        }
    }

    public static bool Valid(Reply info) {
        Version next;
        return info != null && Version.TryParse(info.latest, out next) && next.Build >= 0 && next.Revision < 0 &&
            (info.package == "source" || info.package == "setup") &&
            Regex.IsMatch(info.sha256 ?? "", "^[a-f0-9]{64}$") && info.size > 0 && info.size <= MaxPackage;
    }

    public static bool Newer(string latest, string installed) {
        Version next;
        Version current;
        return Version.TryParse(latest, out next) && next.Build >= 0 && next.Revision < 0 &&
            Version.TryParse(installed, out current) && next > current;
    }

    public static bool ShouldRunAutomatically(bool enabled, bool idle, bool eligibleVersion,
                                              DateTime now, DateTime nextAttempt) {
        return enabled && idle && eligibleVersion && now >= nextAttempt;
    }

    public static void VerifyPackage(byte[] data, Reply info) {
        if (!Valid(info) || data == null || data.LongLength != info.size || Hex(data) != info.sha256)
            throw new InvalidDataException();
    }

    public static async Task<byte[]> Download(string origin, string token, Reply info) {
        using (var request = new HttpRequestMessage(HttpMethod.Post, DeviceApi.Origin(origin) + "/api/worker/connect/update/file")) {
            request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", token);
            request.Content = new ByteArrayContent(new byte[0]);
            using (var response = await Client.SendAsync(request)) {
                if (!response.IsSuccessStatusCode) throw new UpdateHttpError(response.StatusCode);
                var data = await response.Content.ReadAsByteArrayAsync();
                VerifyPackage(data, info);
                return data;
            }
        }
    }

    static string Compiler() {
        string root = Environment.GetEnvironmentVariable("SystemRoot") ?? @"C:\Windows";
        foreach (var dir in new [] { "Framework64", "Framework" }) {
            string csc = Path.Combine(root, "Microsoft.NET", dir, "v4.0.30319", "csc.exe");
            if (File.Exists(csc)) return csc;
        }
        throw new FileNotFoundException(".NET Framework 4.8 compiler");
    }

    // Returns the path of a ready EXE inside work, already checked for the expected version.
    public static string Prepare(byte[] data, Reply info, string work) {
        VerifyPackage(data, info);
        string exe = Path.Combine(work, "RD-AX Connect.exe");
        if (info.package == "setup") {
            if (data.Length < 2 || data[0] != 'M' || data[1] != 'Z') throw new InvalidDataException();
            File.WriteAllBytes(exe, data);
        } else {
            string source = Path.Combine(work, "Connect.cs");
            string iconFile = Path.Combine(work, "Connect.ico");
            File.WriteAllBytes(source, data);
            using (var icon = ConnectVisuals.MakeIcon())
            using (var stream = File.Create(iconFile))
                icon.Save(stream);
            var start = new System.Diagnostics.ProcessStartInfo(Compiler(),
                "/nologo /langversion:5 /codepage:65001 /target:winexe /optimize+ \"/out:" + exe + "\" " +
                "\"/win32icon:" + iconFile + "\" /r:System.Windows.Forms.dll /r:System.Drawing.dll /r:System.Net.Http.dll " +
                "/r:System.Runtime.Serialization.dll /r:System.Security.dll \"" + source + "\"") {
                WorkingDirectory = work, UseShellExecute = false, CreateNoWindow = true,
                RedirectStandardOutput = true, RedirectStandardError = true
            };
            using (var process = System.Diagnostics.Process.Start(start)) {
                var output = process.StandardOutput.ReadToEndAsync();
                var errors = process.StandardError.ReadToEndAsync();
                if (!process.WaitForExit(120000)) { try { process.Kill(); } catch { } throw new TimeoutException(); }
                Task.WaitAll(output, errors);
                if (process.ExitCode != 0 || !File.Exists(exe)) throw new InvalidOperationException();
            }
        }
        var built = System.Reflection.AssemblyName.GetAssemblyName(exe).Version;
        var expected = new Version(info.latest);
        if (built.Major != expected.Major || built.Minor != expected.Minor || built.Build != expected.Build)
            throw new InvalidDataException();
        return exe;
    }

    public static void StageReplacement(string staged, string target, string backup) {
        if (File.Exists(backup)) Retry(delegate { File.Delete(backup); });
        File.Move(target, backup);
        try { File.Move(staged, target); }
        catch {
            Retry(delegate { File.Move(backup, target); });
            throw;
        }
    }

    public static void RestoreReplacement(string target, string backup) {
        Retry(delegate { if (File.Exists(target)) File.Delete(target); });
        Retry(delegate { File.Move(backup, target); });
    }

    public static void Retry(Action step) {
        for (int i = 0; ; i++) {
            try { step(); return; }
            catch (IOException) { if (i >= 9) throw; Thread.Sleep(500); }
            catch (UnauthorizedAccessException) { if (i >= 9) throw; Thread.Sleep(500); }
        }
    }
}

internal static class ConnectVisuals {
    public static readonly Color Ink = Color.FromArgb(18, 34, 54);
    public static readonly Color Blue = Color.FromArgb(24, 83, 165);
    public static readonly Color Slate = Color.FromArgb(69, 90, 115);
    public static readonly Color Paper = Color.FromArgb(246, 249, 253);

    [DllImport("user32.dll")]
    static extern bool DestroyIcon(IntPtr handle);

    public static void DrawMark(Graphics g, Rectangle area) {
        var graphicsState = g.Save();
        g.TranslateTransform(area.Left, area.Top);
        g.ScaleTransform(area.Width / 32f, area.Height / 32f);
        g.SmoothingMode = SmoothingMode.AntiAlias;
        using (var tile = new SolidBrush(Ink))
        using (var blue = new SolidBrush(Color.FromArgb(120, 196, 255)))
        using (var link = new Pen(Color.White, 3.25f))
        using (var shape = new GraphicsPath()) {
            shape.AddArc(1, 1, 12, 12, 180, 90);
            shape.AddArc(19, 1, 12, 12, 270, 90);
            shape.AddArc(19, 19, 12, 12, 0, 90);
            shape.AddArc(1, 19, 12, 12, 90, 90);
            shape.CloseFigure();
            g.FillPath(tile, shape);
            g.DrawLine(link, 10, 21, 22, 11);
            g.FillEllipse(Brushes.White, 6, 17, 8, 8);
            g.FillEllipse(blue, 18, 7, 8, 8);
        }
        g.Restore(graphicsState);
    }

    public static Icon MakeIcon() {
        using (var bitmap = new Bitmap(32, 32)) {
            using (var g = Graphics.FromImage(bitmap)) DrawMark(g, new Rectangle(0, 0, 32, 32));
            IntPtr handle = bitmap.GetHicon();
            try {
                using (var icon = Icon.FromHandle(handle)) return (Icon)icon.Clone();
            } finally { DestroyIcon(handle); }
        }
    }
}

internal sealed class ConnectWindow : Form {
    readonly string directory = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "RD-AX Connect");
    string KeyPath { get { return Path.Combine(directory, "device.bin"); } }
    const string CompanyServer = "https://mcp.ziaco.dev";
    const string CompanyDashboard = "https://rd-ax.ziaco.dev";
    readonly TextBox server = new TextBox { Text = CompanyServer };
    readonly TextBox code = new TextBox { MaxLength = 32, UseSystemPasswordChar = true };
    readonly Button action = new Button { FlatStyle = FlatStyle.Flat, BackColor = Color.FromArgb(22,82,159), ForeColor = Color.White };
    readonly Button reportProvider = new Button { Text = "AI 상태 확인 및 공유", FlatStyle = FlatStyle.Flat };
    readonly Button checkJob = new Button { Text = "AI 요청 확인", FlatStyle = FlatStyle.Flat };
    readonly Button forget = new Button { Text = "이 PC에서만 삭제", FlatStyle = FlatStyle.Flat };
    readonly Label state = new Label();
    readonly Label detail = new Label();
    readonly Label updateState = new Label();
    readonly Label connectionBadge = new Label();
    readonly Timer timer = new Timer { Interval = 30000 };
    string token;
    bool busy;

    static Label Caption(string text) {
        return new Label { Text = text, ForeColor = SystemInformation.HighContrast ? SystemColors.WindowText : ConnectVisuals.Slate };
    }
    void Put(Control control, int top, int height) {
        control.SetBounds(24, top, 452, height);
        Controls.Add(control);
    }

    string notifiedJob;
    string trustedCodex, trustedClaude;
    readonly NotifyIcon tray = new NotifyIcon();
    readonly Button web = new Button { Text = "대시보드 열기", FlatStyle = FlatStyle.Flat };
    readonly CheckBox autoStart = new CheckBox { Text = "Windows 로그인 시 트레이로 시작" };
    readonly CheckBox autoUpdate = new CheckBox { Text = "새 버전 자동 설치" };
    readonly Button updateButton = new Button { Text = "업데이트 확인", FlatStyle = FlatStyle.Flat };
    readonly ToolStripMenuItem checkUpdateMenu = new ToolStripMenuItem("업데이트 확인");
    readonly ToolStripMenuItem summary = new ToolStripMenuItem("연결 확인 중") { Enabled = false };
    const string RunKey = @"Software\Microsoft\Windows\CurrentVersion\Run";
    const string PrefsKey = @"Software\Easytem\RD-AX Connect";
    const string Product = "RD-AX Connect";
    string dashboard = CompanyDashboard;
    bool exiting, reporting, online, hasPendingJob;
    string latestRelease;
    string updateMessage = "서버에 연결되면 업데이트를 확인합니다.";
    DateTime nextAutomaticCheckUtc = DateTime.MinValue;
    readonly bool updated;
    readonly string updateReadyEvent;
    Icon appIcon;

    static bool StartupEnabled() {
        try {
            using (var key = Microsoft.Win32.Registry.CurrentUser.OpenSubKey(RunKey))
                return key != null && key.GetValue(Product) != null;
        } catch { return false; }
    }

    void SaveStartup(object sender, EventArgs e) {
        try {
            using (var key = Microsoft.Win32.Registry.CurrentUser.CreateSubKey(RunKey)) {
                if (autoStart.Checked) key.SetValue(Product, "\"" + Application.ExecutablePath + "\" --tray");
                else key.DeleteValue(Product, false);
            }
        } catch {
            autoStart.Checked = StartupEnabled();
            MessageBox.Show("시작 설정을 저장하지 못했습니다. 회사 PC 정책을 확인하세요.");
        }
    }

    static bool AutomaticUpdatesEnabled() {
        try {
            using (var key = Microsoft.Win32.Registry.CurrentUser.OpenSubKey(PrefsKey))
                return key == null || Convert.ToInt32(key.GetValue("AutoUpdate", 1)) != 0;
        } catch { return true; }
    }

    void SaveAutomaticUpdates(object sender, EventArgs e) {
        try {
            using (var key = Microsoft.Win32.Registry.CurrentUser.CreateSubKey(PrefsKey))
                key.SetValue("AutoUpdate", autoUpdate.Checked ? 1 : 0, Microsoft.Win32.RegistryValueKind.DWord);
        } catch {
            autoUpdate.Checked = AutomaticUpdatesEnabled();
            updateMessage = "자동 업데이트 설정을 저장할 수 없습니다.";
            RenderUpdateStatus();
            return;
        }
        nextAutomaticCheckUtc = DateTime.MinValue;
        updateMessage = autoUpdate.Checked ? "새 버전이 게시되면 자동으로 설치합니다." : "자동 설치를 일시 중지했습니다.";
        RenderUpdateStatus();
    }

    void RestoreWindow() {
        Show();
        WindowState = FormWindowState.Normal;
        Activate();
    }

    void OpenDashboard() {
        if (String.IsNullOrEmpty(dashboard)) {
            MessageBox.Show("등록 후 서버의 PUBLIC_URL 설정을 확인하세요.");
            return;
        }
        try {
            string url = DeviceApi.Origin(dashboard) + "/#models";
            if (Confirm(url + "\n기본 브라우저에서 내 AI 연결을 열까요?"))
                System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(url) { UseShellExecute = true });
        } catch { MessageBox.Show("대시보드 주소와 기본 브라우저를 확인하세요."); }
    }

    void ConfigureTray() {
        autoStart.Checked = StartupEnabled();
        autoStart.Click += SaveStartup;
        autoUpdate.Checked = AutomaticUpdatesEnabled();
        autoUpdate.Click += SaveAutomaticUpdates;
        web.Click += delegate { OpenDashboard(); };
        updateButton.Click += async delegate { await SelfUpdate(true); };
        var menu = new ContextMenuStrip();
        menu.Items.Add(summary);
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add("Connect 열기", null, delegate { RestoreWindow(); });
        menu.Items.Add("대시보드 열기", null, delegate { OpenDashboard(); });
        checkUpdateMenu.Click += async delegate { await SelfUpdate(true); };
        menu.Items.Add(checkUpdateMenu);
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add("종료", null, delegate {
            if (busy) { RestoreWindow(); return; }
            exiting = true;
            Close();
        });
        tray.ContextMenuStrip = menu;
        tray.Icon = appIcon;
        tray.Text = Product;
        tray.MouseClick += delegate(object sender, MouseEventArgs e) {
            if (e.Button == MouseButtons.Left) RestoreWindow();
        };
        tray.BalloonTipClicked += delegate { RestoreWindow(); };
        tray.Visible = true;
        FormClosed += delegate { tray.Visible = false; tray.Dispose(); menu.Dispose(); appIcon.Dispose(); };
        Resize += delegate { if (WindowState == FormWindowState.Minimized) Hide(); };
    }

    void SyncRelease(Reply result) {
        reporting = result.reporting;
        dashboard = String.IsNullOrEmpty(result.dashboard) && DeviceApi.Origin(server.Text) == CompanyServer
            ? CompanyDashboard : result.dashboard;
        if (latestRelease != result.latest) {
            latestRelease = result.latest;
            nextAutomaticCheckUtc = DateTime.MinValue;
            updateMessage = Updater.Newer(latestRelease, DeviceApi.Version)
                ? "v" + latestRelease + " 업데이트가 있습니다."
                : "최신 버전입니다 · v" + DeviceApi.Version;
        }
    }

    static void Install(string target) {
        if (MessageBox.Show("현재 사용자에게 RD-AX Connect " + DeviceApi.Version +
                "을 설치하고 시작 메뉴에 추가할까요?\n" + target, Product,
                MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return;
        string temp = target + "." + Guid.NewGuid().ToString("N");
        try {
            Directory.CreateDirectory(Path.GetDirectoryName(target));
            if (File.Exists(target) && System.Reflection.AssemblyName.GetAssemblyName(target).Version >
                System.Reflection.Assembly.GetExecutingAssembly().GetName().Version) {
                MessageBox.Show("이미 더 높은 버전이 설치되어 있습니다."); return;
            }
            File.Copy(Application.ExecutablePath, temp);
            if (File.Exists(target)) File.Replace(temp, target, null);
            else File.Move(temp, target);
            try {
                var shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
                string lnk = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), Product + ".lnk");
                var link = shell.GetType().InvokeMember("CreateShortcut", System.Reflection.BindingFlags.InvokeMethod,
                    null, shell, new object[] { lnk });
                link.GetType().InvokeMember("TargetPath", System.Reflection.BindingFlags.SetProperty, null, link, new object[] { target });
                link.GetType().InvokeMember("Save", System.Reflection.BindingFlags.InvokeMethod, null, link, null);
            } catch { MessageBox.Show("시작 메뉴 바로가기를 만들지 못했습니다. 설치 경로에서 실행하세요.\n" + target); }
            System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(target) {
                UseShellExecute = false, WorkingDirectory = Path.GetDirectoryName(target) });
        } catch { MessageBox.Show("설치 실패. 트레이에서 기존 앱을 종료하고 설치 폴더 권한을 확인하세요."); }
        finally { try { File.Delete(temp); } catch (IOException) { } }
    }

    public ConnectWindow(bool startHidden, bool justUpdated, string readyEvent) {
        updated = justUpdated;
        updateReadyEvent = readyEvent;
        Text = "RD-AX Connect   v" + DeviceApi.Version;
        Font = new Font("Malgun Gothic", 10);
        BackColor = SystemInformation.HighContrast ? SystemColors.Window : ConnectVisuals.Paper;
        ForeColor = SystemInformation.HighContrast ? SystemColors.WindowText : ConnectVisuals.Ink;
        AutoScaleMode = AutoScaleMode.Dpi;
        ClientSize = new Size(500, 548);
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        appIcon = ConnectVisuals.MakeIcon();
        Icon = appIcon;
        var mark = new Panel { Bounds = new Rectangle(24, 22, 42, 42), TabStop = false };
        mark.Paint += delegate(object sender, PaintEventArgs e) { ConnectVisuals.DrawMark(e.Graphics, mark.ClientRectangle); };
        Controls.Add(mark);
        var title = new Label { Text = Product, Font = new Font(Font.FontFamily, 17, FontStyle.Bold) };
        title.SetBounds(78, 18, 230, 35);
        Controls.Add(title);
        var machine = Caption(Environment.MachineName + " · v" + DeviceApi.Version);
        machine.AutoEllipsis = true;
        machine.SetBounds(80, 55, 255, 25);
        Controls.Add(machine);
        connectionBadge.TextAlign = ContentAlignment.MiddleCenter;
        connectionBadge.Font = new Font(Font, FontStyle.Bold);
        connectionBadge.SetBounds(352, 27, 124, 31);
        Controls.Add(connectionBadge);

        Put(Caption("연결 서버"), 96, 24);
        Put(server, 123, 30);
        Put(detail, 163, 24);
        Put(code, 194, 30);
        Put(checkJob, 194, 38);
        checkJob.Width = 220;
        reportProvider.SetBounds(256, 194, 220, 38);
        Controls.Add(reportProvider);
        Put(state, 245, 62);
        Put(action, 311, 37);
        action.Width = 220;
        forget.SetBounds(256, 311, 220, 37);
        Controls.Add(forget);
        Put(web, 360, 37);
        web.Width = 220;
        updateButton.SetBounds(256, 360, 220, 37);
        Controls.Add(updateButton);
        Put(updateState, 410, 53);
        Put(autoStart, 468, 29);
        autoStart.Width = 260;
        autoUpdate.SetBounds(296, 468, 180, 29);
        Controls.Add(autoUpdate);
        Put(Caption("창을 닫아도 트레이에서 계속 실행됩니다."), 510, 25);
        if (!SystemInformation.HighContrast) {
            checkJob.BackColor = ConnectVisuals.Blue;
            checkJob.ForeColor = Color.White;
            foreach (var button in new[] { reportProvider, forget, web, updateButton })
                button.BackColor = Color.White;
        } else {
            action.BackColor = SystemColors.Control;
            action.ForeColor = SystemColors.ControlText;
        }
        reportProvider.Click += async delegate { await ReportProvider(); };
        checkJob.Click += async delegate { await CheckJob(); };
        Put(action, 223, 40);
        Put(state, 277, 51);
        Put(forget, 329, 32);
        ConfigureTray();
        action.Click += async delegate {
            if (token == null) await UpdateDevice("claim");
            else if (Confirm("이 PC의 서버 등록과 저장된 인증 정보를 삭제할까요?")) await UpdateDevice("disconnect");
        };
        forget.Click += delegate {
            if (Confirm("서버 등록은 유지됩니다. 대시보드에서도 해제하세요.\n이 PC의 인증 정보만 삭제할까요?"))
                ClearDevice("이 PC에서 삭제했습니다. 대시보드 등록도 확인하세요.");
        };
        Shown += async delegate {
            try {
                var path = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "server.txt");
                if (File.Exists(path)) server.Text = DeviceApi.Origin(File.ReadAllText(path));
                if (server.Text != CompanyServer) dashboard = null;
                if (File.Exists(KeyPath)) {
                    var saved = Encoding.UTF8.GetString(ProtectedData.Unprotect(File.ReadAllBytes(KeyPath), null,
                        DataProtectionScope.CurrentUser)).Split(new char[] { '\n' }, StringSplitOptions.None);
                    if (saved.Length != 2 || !Regex.IsMatch(saved[1], @"^rdc_[a-zA-Z0-9_-]{43}$"))
                        throw new InvalidDataException();
                    server.Text = DeviceApi.Origin(saved[0]);
                    dashboard = server.Text == CompanyServer ? CompanyDashboard : null;
                    token = saved[1];
                }
                Render("대시보드의 내 AI 연결에서 발급한 코드를 입력하세요.", false);
                if (token == null) code.Focus();
                if (token != null) {
                    if (startHidden) Hide();
                    if (updated) FinishUpdate();
                    await UpdateDevice("ping");
                }

            } catch {
                Render("저장 정보를 읽을 수 없습니다. 삭제 후 다시 등록하세요.", false);
            }
        };
        timer.Tick += async delegate { await UpdateDevice("ping"); };
        FormClosing += delegate(object sender, FormClosingEventArgs e) {
            if (!exiting && e.CloseReason == CloseReason.UserClosing) {
                e.Cancel = true;
                if (!busy) Hide();
            }
        };
    }

    bool Confirm(string text) {
        return MessageBox.Show(this, text, Text, MessageBoxButtons.YesNo, MessageBoxIcon.Question,
            MessageBoxDefaultButton.Button2) == DialogResult.Yes;
    }

    void Render(string message, bool online) {
        this.online = online;
        server.ReadOnly = busy || token != null;
        code.Enabled = !busy;
        code.Visible = token == null;
        checkJob.Visible = token != null;
        checkJob.Enabled = !busy;
        reportProvider.Visible = token != null;
        reportProvider.Enabled = !busy && reporting;
        reportProvider.Text = reporting ? "AI 상태 확인 및 공유" : "상태 공유 꺼짐";
        web.Enabled = !busy && !String.IsNullOrEmpty(dashboard);
        web.Text = token == null ? "대시보드에서 코드 받기" : "대시보드 열기";
        connectionBadge.Text = token == null ? "미등록" : online ? "온라인" : "연결 확인 중";
        if (!SystemInformation.HighContrast) {
            connectionBadge.BackColor = online ? Color.FromArgb(222, 246, 236) : Color.FromArgb(230, 237, 246);
            connectionBadge.ForeColor = online ? Color.FromArgb(0, 87, 58) : ConnectVisuals.Ink;
            action.BackColor = token == null ? ConnectVisuals.Blue : Color.White;
            action.ForeColor = token == null ? Color.White : ConnectVisuals.Ink;
        }
        summary.Text = "v" + DeviceApi.Version + " · " + (token == null ? "미등록" : busy ? "처리 중" : online ? "연결됨" : "확인 중");
        tray.Text = Product + " " + summary.Text;
        detail.Text = token == null ? "일회용 연결 코드" : "등록된 PC  ·  " + (online ? "온라인" : "연결 확인 중");
        action.Enabled = !busy;
        action.Text = token == null ? "이 PC 연결" : "등록 해제";
        forget.Visible = File.Exists(KeyPath);
        forget.Enabled = !busy;
        state.ForeColor = SystemInformation.HighContrast ? SystemColors.WindowText :
            online ? Color.FromArgb(0, 87, 58) : ConnectVisuals.Slate;
        state.Text = message;
        timer.Enabled = !busy && token != null;
        RenderUpdateStatus();
    }

    void RenderUpdateStatus() {
        updateState.ForeColor = SystemInformation.HighContrast ? SystemColors.WindowText : ConnectVisuals.Slate;
        updateState.Text = token == null ? "PC를 등록하면 업데이트를 확인합니다." : updateMessage;
        updateButton.Enabled = checkUpdateMenu.Enabled = !busy && token != null;
        autoUpdate.Enabled = !busy;
    }

    void ClearDevice(string message) {
        token = null;
        dashboard = CompanyDashboard;
        reporting = false;
        hasPendingJob = false;
        latestRelease = null;
        nextAutomaticCheckUtc = DateTime.MinValue;
        try { File.Delete(KeyPath); }
        catch { message = "저장 파일을 삭제할 수 없습니다. 폴더 권한을 확인하세요."; }
        Render(message, false);
    }

    async Task UpdateDevice(string mode) {
        if (busy || (token == null && mode != "claim")) return;
        string origin;
        try { origin = DeviceApi.Origin(server.Text); }
        catch { Render("서버 주소를 확인하세요. 예시 https://mcp.example.org", false); return; }
        var secret = token;
        if (mode == "claim") {
            secret = Regex.Replace(code.Text, @"[\s-]", "").ToUpperInvariant();
            if (!Regex.IsMatch(secret, "^[A-F0-9]{20}$")) {
                Render("대시보드에서 복사한 20자리 연결 코드를 입력하세요.", false);
                return;
            }
            if (!Confirm(origin + "\n이 서버에 PC 이름과 앱 버전을 전송할까요?")) return;
        }
        busy = true;
        Render("서버 확인 중…", false);
        string message = "연결을 확인하세요. 등록된 PC는 30초 후 다시 시도합니다.";
        bool online = false;
        try {
            var result = await DeviceApi.Post(origin, mode, secret);
            busy = false;
            if (result == null) {
                if (mode == "claim") Render("코드가 만료되었거나 유효하지 않습니다. 새 코드를 발급하세요.", false);
                else ClearDevice("계정 승인 또는 기기 등록을 확인하세요. 승인 후 새 코드로 다시 등록하세요.");
                return;
            }
            if (mode == "disconnect") { ClearDevice("서버와 이 PC에서 등록을 해제했습니다."); return; }
            if (mode == "claim") {
                code.Clear();
                token = result.token;
                try {
                    Directory.CreateDirectory(directory);
                    File.WriteAllBytes(KeyPath, ProtectedData.Protect(Encoding.UTF8.GetBytes(origin + "\n" + token),
                        null, DataProtectionScope.CurrentUser));
                } catch {
                    token = null;
                    Render("저장 실패. 대시보드에서 이 PC를 해제한 뒤 다시 시도하세요.", false);
                    return;
                }
            }
            SyncRelease(result);
            message = result.email + "\n마지막 확인  " + DateTime.Now.ToString("HH:mm:ss");
            if (result.job != null && result.job != notifiedJob)
                tray.ShowBalloonTip(8000, Product, "새 요청이 있습니다. AI 요청 확인을 누르세요.", ToolTipIcon.Info);
            notifiedJob = result.job;
            if (mode == "ping") hasPendingJob = result.job != null;
            online = true;
        } catch {
            if (mode == "claim") message = "등록을 확인하지 못했습니다. 서버 주소와 대시보드 등록 목록을 확인하세요.";
            if (mode == "disconnect") message = "서버 해제에 실패했습니다. 대시보드에서 해제할 수 있습니다.";
        }
        busy = false;
        Render(message, online);
        if (mode == "ping" && Updater.ShouldRunAutomatically(autoUpdate.Checked,
                online && !busy && !hasPendingJob, Updater.Newer(latestRelease, DeviceApi.Version),
                DateTime.UtcNow, nextAutomaticCheckUtc))
            await SelfUpdate(false);
    }

    static bool Review(string title, string text, string accept) {
        using (var form = new Form { Text = title, Width = 600, Height = 460,
                StartPosition = FormStartPosition.CenterParent, Font = new Font("Malgun Gothic", 10) }) {
            var no = new Button { Dock = DockStyle.Bottom, Height = 42, Text = "거절", DialogResult = DialogResult.Cancel };
            var yes = new Button { Dock = DockStyle.Bottom, Height = 42, Text = accept, DialogResult = DialogResult.OK };
            var preview = new TextBox { Multiline = true, ReadOnly = true, ScrollBars = ScrollBars.Vertical,
                Dock = DockStyle.Fill, Text = text.Replace("\r\n","\n").Replace("\n","\r\n") };
            form.Controls.Add(preview);
            form.Controls.Add(yes);
            form.Controls.Add(no);
            form.CancelButton = no;
            form.ActiveControl = no;
            return form.ShowDialog() == DialogResult.OK;
        }
    }

    async Task ReportProvider() {
        if (busy || token == null) return;
        busy = true;
        Render("공식 CLI를 선택하세요.", false);
        string message = "상태를 공유하지 않았습니다.";
        try {
            using (var picker = new OpenFileDialog {
                Title = "공식 설치본 선택 · Codex, Claude Code, Gemini CLI, Antigravity",
                Filter = "AI CLI|codex.exe;claude.exe;gemini.exe;agy.exe;codex.cmd;claude.cmd;gemini.cmd;agy.cmd"
            }) {
                if (picker.ShowDialog() != DialogResult.OK) return;
                string exe = picker.FileName;
                string name = Path.GetFileName(exe).ToLowerInvariant();
                if (!Regex.IsMatch(name, @"^(codex|claude|gemini|agy)\.(exe|cmd)$") || new Uri(exe).IsUnc) return;
                string provider = Path.GetFileNameWithoutExtension(name);
                string status = "installed";
                if (name == "codex.exe" || name == "claude.exe") {
                    if (!Confirm(exe + "\n공식 설치본인지 확인하세요. 이 프로그램으로 로그인 상태를 확인할까요?")) return;
                    Render("로그인 상태 확인 중…", false);
                    status = await Task.Run(() => LocalCodex.CheckLogin(exe));
                }
                string label = status == "authenticated" ? "인증 확인" :
                    status == "installed" ? "설치 확인 · 로그인 미확인" : "설치 확인 · 인증 확인 실패";
                string origin = DeviceApi.Origin(server.Text);
                if (!Confirm(origin + "\n" + provider + " · " + label +
                    "\n관리자에게 이 기기의 도구 이름과 상태를 공유할까요? 경로와 명령 출력은 전송하지 않습니다.")) return;
                var result = await DeviceApi.Post(origin, "report", token, report: new ProviderReport {
                    provider = provider, status = status
                });
                message = result == null ? "기기 등록을 확인하세요." : provider + " · " + label + " 공유 완료";
            }
        } catch { message = "상태 전송 실패. 서버 버전과 연결을 확인하세요."; }
        finally { busy = false; Render(message, false); }
    }

    static string ClaudeWeb(string prompt) {
        Clipboard.SetText(prompt);
        System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo("https://claude.ai/new") {
            UseShellExecute = true
        });
        using (var form = new Form { Text = "Claude에서 질문을 붙여 넣고 전송한 뒤 아래에 답변을 붙여 넣으세요.",
                Width = 680, Height = 460, StartPosition = FormStartPosition.CenterScreen }) {
            var answer = new TextBox { Multiline = true, ScrollBars = ScrollBars.Vertical,
                MaxLength = 8000, Dock = DockStyle.Fill };
            var cancel = new Button { Text = "취소", Dock = DockStyle.Bottom, Height = 40, DialogResult = DialogResult.Cancel };
            var next = new Button { Text = "공유 전 검토 · 5분 이내", Dock = DockStyle.Bottom, Height = 40,
                DialogResult = DialogResult.OK, Enabled = false };
            answer.TextChanged += delegate { next.Enabled = !String.IsNullOrWhiteSpace(answer.Text); };
            form.Controls.Add(answer);
            form.Controls.Add(next);
            form.Controls.Add(cancel);
            form.CancelButton = cancel;
            return form.ShowDialog() == DialogResult.OK ? answer.Text.Trim() : null;
        }
    }

    async Task CheckJob() {
        if (busy || token == null) return;
        busy = true;
        Render("요청 확인 중…", false);
        string message = "요청 만료 또는 연결 오류. 대시보드에서 상태를 확인하세요.";
        try {
            var origin = DeviceApi.Origin(server.Text);
            var item = await DeviceApi.Post(origin, "jobs", token);
            if (item == null) return;
            if (item.job == null) { message = "대기 중인 요청이 없습니다."; return; }
            if (!Regex.IsMatch(item.job, "^[a-f0-9]{32}$") || String.IsNullOrWhiteSpace(item.prompt)) return;
            bool claude = item.provider == "claude";
            if (!claude && item.provider != null && item.provider != "codex") return;
            if (item.check) { message = await VerifyJob(origin, item, claude); return; }
            while (true) {
                var path = "jobs/" + item.job;
                var notice = claude ? "질문을 클립보드에 복사하고 Claude 웹을 엽니다. 직접 붙여 넣고 전송하세요."
                                    : "ChatGPT로 질문을 보냅니다. 구독 사용량이 차감될 수 있습니다.";
                if (!Review((claude ? "Claude 웹" : "GPT") + " · " + item.email, origin + "\n" + notice + "\n\n" + item.prompt,
                        claude ? "질문 복사 및 Claude 열기" : "이 질문 한 번 실행")) {
                    await DeviceApi.Post(origin, path, token, "decline");
                    message = "요청을 거절했습니다.";
                    return;
                }
                if (!claude && !File.Exists(trustedCodex)) {
                    using (var picker = new OpenFileDialog { Title = "공식 설치본의 codex.exe 선택", Filter = "Codex|codex.exe" }) {
                        if (picker.ShowDialog() != DialogResult.OK) { message = "실행하지 않았습니다. 다시 확인할 수 있습니다."; return; }
                        if (!String.Equals(Path.GetFileName(picker.FileName), "codex.exe", StringComparison.OrdinalIgnoreCase)
                                || new Uri(picker.FileName).IsUnc) return;
                        trustedCodex = picker.FileName;
                    }
                }
                if (await DeviceApi.Post(origin, path, token, "start") == null) return;
                string answer = null;
                bool quota = false;
                bool failed = false;
                try {
                    Render(claude ? "Claude 웹 답변 대기 중" : "GPT 실행 중… 최대 2분", false);
                    answer = claude ? ClaudeWeb(item.prompt) : await Task.Run(() => LocalCodex.Run(trustedCodex, item.prompt));
                } catch (SubscriptionLimit) {
                    quota = true;
                } catch {
                    failed = true;
                }
                if (quota) {
                    var next = await DeviceApi.Post(origin, path, token, "quota");
                    message = "GPT 사용 한도에 도달했습니다.";
                    if (next == null || !Regex.IsMatch(next.job ?? "", "^[a-f0-9]{32}$")) return;
                    item.job = next.job;
                    claude = true;
                    Render(message, false);
                    continue;
                }
                if (failed) {
                    trustedCodex = null;
                    await DeviceApi.Post(origin, path, token, "failed");
                    message = claude ? "클립보드와 기본 브라우저를 확인하세요." : "GPT 로그인과 CLI 버전을 확인하세요.";
                    return;
                }
                bool share = answer != null && Review("결과 공유 검토 · " + item.email, answer, origin + " 대시보드로 보내기");
                string action = answer == null ? "failed" : share ? "complete" : "withheld";
                if (await DeviceApi.Post(origin, path, token, action, share ? answer : "") == null) return;
                message = share ? "결과를 공유했습니다." : "답변을 전송하지 않았습니다.";
                return;
            }
        } catch { message = "처리하지 못했습니다. 재시도 전 대시보드에서 상태를 확인하세요."; }
        finally { busy = false; Render(message, false); }
    }

    static string PickCli(string name, string title) {
        using (var picker = new OpenFileDialog { Title = title, Filter = name + "|" + name }) {
            if (picker.ShowDialog() != DialogResult.OK) return null;
            if (!String.Equals(Path.GetFileName(picker.FileName), name, StringComparison.OrdinalIgnoreCase)
                    || new Uri(picker.FileName).IsUnc) return null;
            return picker.FileName;
        }
    }

    // Response check requested from the dashboard: one short fixed question, run only after approval here.
    // The answer is only the check code, so it is sent back without a second review.
    async Task<string> VerifyJob(string origin, Reply item, bool claude) {
        string path = "jobs/" + item.job;
        string name = claude ? "Claude" : "GPT";
        if (!Review(name + " 응답 확인 · " + item.email, origin +
                "\n대시보드에서 요청한 연결 확인입니다. 아래 짧은 질문을 한 번 보내고 답변이 오는지 확인합니다." +
                "\n개인 구독 사용량이 아주 조금 차감될 수 있습니다.\n" +
                (claude ? "이 PC의 Claude Code(claude.exe)로 확인합니다." : "이 PC의 Codex(codex.exe)로 확인합니다.") +
                "\n\n" + item.prompt, "확인 실행")) {
            await DeviceApi.Post(origin, path, token, "decline");
            return "응답 확인을 거절했습니다.";
        }
        if (claude && !File.Exists(trustedClaude)) trustedClaude = PickCli("claude.exe", "공식 설치본의 claude.exe 선택 (Claude Code)");
        if (!claude && !File.Exists(trustedCodex)) trustedCodex = PickCli("codex.exe", "공식 설치본의 codex.exe 선택");
        if ((claude ? trustedClaude : trustedCodex) == null) {
            await DeviceApi.Post(origin, path, token, "decline");
            return "실행 파일을 선택하지 않아 확인하지 않았습니다.";
        }
        if (await DeviceApi.Post(origin, path, token, "start") == null) return "기기 등록을 확인하세요.";
        Render(name + " 응답 확인 중… 최대 2분", false);
        string answer = null;
        string failure = null;
        try {
            answer = claude ? await Task.Run(() => LocalClaude.Run(trustedClaude, item.prompt))
                            : await Task.Run(() => LocalCodex.Run(trustedCodex, item.prompt));
        } catch (SubscriptionLimit) {
            failure = "quota";
        } catch {
            failure = "failed";
        }
        if (failure == "quota") {
            await DeviceApi.Post(origin, path, token, "quota");
            return "GPT 사용 한도에 도달했습니다. 결과를 대시보드에 기록했습니다.";
        }
        if (failure == "failed") {
            if (claude) trustedClaude = null; else trustedCodex = null;
            await DeviceApi.Post(origin, path, token, "failed");
            return name + " 답변을 받지 못했습니다. 로그인 상태를 확인하세요.";
        }
        if (answer.Length > 500) answer = answer.Substring(0, 500);
        if (await DeviceApi.Post(origin, path, token, "complete", answer) == null) return "기기 등록을 확인하세요.";
        return name + " 답변을 받았습니다. 대시보드에서 결과를 확인하세요.";
    }

    [STAThread]
    public static void Main(string[] args) {
        ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        string target = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            Product, Product + ".exe");
        if (!String.Equals(target, Application.ExecutablePath, StringComparison.OrdinalIgnoreCase)) {
            Install(target);
            return;
        }
        bool justUpdated = Array.IndexOf(args, "--updated") >= 0;
        string readyEvent = Updater.ReadyEvent;
        int readyArg = Array.IndexOf(args, "--ready-event");
        if (justUpdated && readyArg >= 0 && readyArg + 1 < args.Length &&
                Regex.IsMatch(args[readyArg + 1], @"\A[a-f0-9]{32}\z"))
            readyEvent += "-" + args[readyArg + 1];
        bool created;
        instance = new Mutex(true, "Local\\RDAXConnect", out created);
        if (!created && justUpdated) {
            // The previous version releases the lock right before starting this one.
            try { created = instance.WaitOne(20000); } catch (AbandonedMutexException) { created = true; }
        }
        owned = created;
        try {
            if (created) Application.Run(new ConnectWindow(Array.IndexOf(args, "--tray") >= 0, justUpdated, readyEvent));
            else if (!justUpdated) MessageBox.Show("이미 실행 중입니다. 트레이 아이콘을 클릭하세요.", "RD-AX Connect");
        } finally {
            if (owned) try { instance.ReleaseMutex(); } catch (ApplicationException) { }
            instance.Dispose();
        }
    }

    static Mutex instance;
    static bool owned;

    void FinishUpdate() {
        EventWaitHandle ready;
        if (EventWaitHandle.TryOpenExisting(updateReadyEvent, out ready)) using (ready) ready.Set();
        updateMessage = "v" + DeviceApi.Version + " 업데이트가 완료됐습니다.";
        tray.ShowBalloonTip(6000, Product, "v" + DeviceApi.Version + "으로 업데이트했습니다.", ToolTipIcon.Info);
        Task.Delay(20000).ContinueWith(delegate {
            try { File.Delete(Application.ExecutablePath + ".old"); } catch { }
        });
    }

    async Task SelfUpdate(bool manual) {
        if (manual) RestoreWindow();
        if (busy || token == null) return;
        if (hasPendingJob) {
            updateMessage = "대기 중인 AI 요청이 끝나면 업데이트를 확인합니다.";
            RenderUpdateStatus();
            return;
        }
        busy = true;
        updateMessage = "서버의 최신 버전을 확인하는 중입니다…";
        Render(state.Text, online);
        string message = "업데이트를 완료하지 못했습니다.";
        nextAutomaticCheckUtc = DateTime.UtcNow.AddMinutes(5);
        string work = null;
        try {
            string origin = DeviceApi.Origin(server.Text);
            var info = await DeviceApi.Post(origin, "update", token);
            if (info == null) { message = "업데이트 권한을 확인할 수 없습니다. 대시보드에서 PC 등록을 확인하세요."; return; }
            if (!Updater.Valid(info)) throw new InvalidDataException();
            if (!Updater.Newer(info.latest, DeviceApi.Version)) {
                latestRelease = info.latest;
                message = "최신 버전입니다 · v" + DeviceApi.Version;
                return;
            }
            updateMessage = "v" + info.latest + " 내려받는 중…";
            RenderUpdateStatus();
            var data = await Updater.Download(origin, token, info);
            work = Path.Combine(directory, "update-" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(work);
            updateMessage = "v" + info.latest + " 설치 준비 중…";
            RenderUpdateStatus();
            string built = await Task.Run(() => Updater.Prepare(data, info, work));
            // Requests may have arrived while the package was being downloaded or compiled.
            var latestPing = await DeviceApi.Post(origin, "ping", token);
            if (latestPing == null) { message = "PC 등록이 확인되지 않아 설치를 보류했습니다."; return; }
            hasPendingJob = latestPing.job != null;
            if (hasPendingJob) {
                if (latestPing.job != notifiedJob)
                    tray.ShowBalloonTip(6000, Product, "AI 요청이 도착했습니다.", ToolTipIcon.Info);
                notifiedJob = latestPing.job;
                nextAutomaticCheckUtc = DateTime.MinValue;
                message = "AI 요청이 끝나면 새 버전을 설치합니다.";
                return;
            }
            if (latestPing.latest != info.latest) {
                message = "서버 버전이 변경됐습니다. 다음 확인에서 다시 시도합니다.";
                nextAutomaticCheckUtc = DateTime.MinValue;
                return;
            }
            updateMessage = "v" + info.latest + " 시작 중…";
            RenderUpdateStatus();
            if (await Swap(built)) return;
            message = "새 버전이 시작되지 않아 v" + DeviceApi.Version + "으로 되돌렸습니다. 관리자에게 알려 주세요.";
        } catch (UpdateHttpError ex) {
            message = "서버가 업데이트 요청을 처리하지 못했습니다 (HTTP " + (int)ex.Status +
                "). 관리자에게 업데이트 주소를 확인해 주세요.";
        } catch (FileNotFoundException) {
            message = ".NET Framework 4.8 컴파일러를 찾지 못했습니다. 대시보드에서 설치 파일을 받으세요.";
        } catch (InvalidDataException) {
            message = "서버의 버전 또는 설치 파일이 일치하지 않아 업데이트를 보류했습니다.";
        } catch (TaskCanceledException) {
            message = "다운로드 시간이 초과됐습니다. 연결을 확인하세요.";
        } catch (HttpRequestException) {
            message = "업데이트 서버에 연결하지 못했습니다. 네트워크를 확인하세요.";
        } catch (UnauthorizedAccessException) {
            message = "설치 폴더에 쓸 수 없습니다. Windows 권한을 확인하세요.";
        } catch (InvalidOperationException) {
            message = "설치 파일을 준비하지 못했습니다. 서버의 Connect 패키지를 확인하세요.";
        } catch (IOException) {
            message = "설치 파일을 교체하지 못했습니다. 앱 또는 설치 폴더를 확인하세요.";
        } catch (Exception) {
            message = "업데이트 중 오류가 발생했습니다. 현재 설치 상태를 확인하세요.";
        }
        finally {
            if (work != null) try { Directory.Delete(work, true); } catch { }
            busy = false;
            if (!exiting) {
                updateMessage = message;
                Render(state.Text, online);
            }
        }
    }

    // Replace the running EXE and hand over to the new one; restore the old EXE when the new one fails.
    async Task<bool> Swap(string built) {
        string target = Application.ExecutablePath;
        string backup = target + ".old";
        System.Diagnostics.Process child = null;
        bool started = false;
        string eventId = Guid.NewGuid().ToString("N");
        using (var ready = new EventWaitHandle(false, EventResetMode.ManualReset, Updater.ReadyEvent + "-" + eventId)) {
            Updater.StageReplacement(built, target, backup);
            if (owned) { instance.ReleaseMutex(); owned = false; }
            try {
                child = System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(target, "--tray --updated" + " --ready-event " + eventId) {
                    UseShellExecute = false, WorkingDirectory = Path.GetDirectoryName(target) });
                started = await Task.Run(() => ready.WaitOne(30000));
            } catch { started = false; }
        }
        if (started) {
            if (child != null) child.Dispose();
            exiting = true;
            tray.Visible = false;
            Close();
            return true;
        }
        if (child != null) {
            using (child) {
                if (!child.HasExited) {
                    child.Kill();
                    if (!await Task.Run(() => child.WaitForExit(5000)))
                        throw new IOException("The updated process did not exit.");
                }
            }
        }
        try { owned = instance.WaitOne(5000); } catch (AbandonedMutexException) { owned = true; }
        if (!owned) throw new IOException("Another Connect process is running.");
        await Task.Run(() => Updater.RestoreReplacement(target, backup));
        return false;
    }
}

// Only the locally selected native CLI is launched. No shell, remote arguments or API fallback.
internal sealed class SubscriptionLimit : Exception {}

internal static class LocalCodex {
    [DataContract]
    sealed class Failure {
        [DataMember] public string type;
        [DataMember] public Failure error;
        [DataMember] public string message;
    }

    public static bool LimitReached(string events) {
        foreach (string line in events.Split(new char[] { '\n' }, StringSplitOptions.None)) {
            if (!line.Contains("turn.failed")) continue;
            try {
                using (var stream = new MemoryStream(Encoding.UTF8.GetBytes(line))) {
                    var ev = (Failure)new DataContractJsonSerializer(typeof(Failure)).ReadObject(stream);
                    if (ev != null && ev.type == "turn.failed" && ev.error != null &&
                        Regex.IsMatch(ev.error.message ?? "", @"^(?:You['’]ve hit your usage limit\b|Usage limit reached\b|usage_limit_reached\b)", RegexOptions.IgnoreCase))
                        return true;
                }
            } catch (SerializationException) { }
        }
        return false;
    }

    internal static string Invoke(string exe, string cwd, string args, string input, int timeout, bool outputOnly = false, string[] extraEnv = null) {
        var start = new System.Diagnostics.ProcessStartInfo(exe, args) {
            WorkingDirectory = cwd, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true
        };
        start.EnvironmentVariables.Clear();
        foreach (var key in new [] { "SystemRoot", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "TEMP", "TMP", "PATH", "ProgramData" }) {
            string value = Environment.GetEnvironmentVariable(key);
            if (value != null) start.EnvironmentVariables[key] = value;
        }
        foreach (var key in extraEnv ?? new string[0]) {
            string value = Environment.GetEnvironmentVariable(key);
            if (value != null) start.EnvironmentVariables[key] = value;
        }
        using (var process = System.Diagnostics.Process.Start(start)) {
            var output = process.StandardOutput.ReadToEndAsync();
            var errors = process.StandardError.ReadToEndAsync();
            try {
                if (input != null) {
                    var bytes = Encoding.UTF8.GetBytes(input);
                    process.StandardInput.BaseStream.Write(bytes, 0, bytes.Length);
                }
                process.StandardInput.Close();
                if (!process.WaitForExit(timeout)) throw new TimeoutException();
                if (process.ExitCode != 0) {
                    if (input != null && LimitReached(output.Result)) throw new SubscriptionLimit();
                    throw new InvalidOperationException();
                }
                return outputOnly ? output.Result : output.Result + "\n" + errors.Result;
            } finally {
                if (!process.HasExited) process.Kill();
            }
        }
    }

    public static string CheckLogin(string exe) {
        string cwd = Path.Combine(Path.GetTempPath(), "rdax-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(cwd);
        try {
            string name = Path.GetFileName(exe).ToLowerInvariant();
            if (name == "claude.exe") {
                Invoke(exe, cwd, "auth status", null, 10000);
                return "authenticated";
            }
            if (name == "codex.exe" && Regex.IsMatch(Invoke(exe, cwd, "login status", null, 10000),
                    @"(?im)^Logged in using ChatGPT\s*$")) return "authenticated";
            return "unknown";
        } catch { return "unknown"; }
        finally { try { Directory.Delete(cwd, true); } catch (IOException) { } }
    }

    public static string Run(string exe, string question) {
        string cwd = Path.Combine(Path.GetTempPath(), "rdax-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(cwd);
        try {
            string login = Invoke(exe, cwd, "login status", null, 10000);
            if (!Regex.IsMatch(login, @"(?im)^Logged in using ChatGPT\s*$")) throw new InvalidOperationException();
            Invoke(exe, cwd, "exec --json --ephemeral --ignore-user-config --ignore-rules --skip-git-repo-check " +
                "--sandbox read-only --disable shell_tool --disable hooks --disable multi_agent " +
                "-c forced_login_method=chatgpt -c web_search=disabled -c project_doc_max_bytes=0 " +
                "-o answer.txt -", "Answer only the following question in plain text. Do not use tools or files.\n" + question, 120000);
            string answer = File.ReadAllText(Path.Combine(cwd, "answer.txt"), Encoding.UTF8).Trim();
            if (answer.Length == 0 || answer.Length > 8000 || answer.IndexOf('\0') >= 0) throw new InvalidDataException();
            return answer;
        } finally {
            try { Directory.Delete(cwd, true); } catch (IOException) { }
        }
    }
}

// Claude Code is used only for the user-approved response check: print mode, no tools, no MCP, no saved session.
internal static class LocalClaude {
    public static string Run(string exe, string question) {
        string cwd = Path.Combine(Path.GetTempPath(), "rdax-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(cwd);
        try {
            LocalCodex.Invoke(exe, cwd, "auth status", null, 10000);
            string answer = LocalCodex.Invoke(exe, cwd,
                "-p --output-format text --model haiku --tools \"\" --strict-mcp-config --no-session-persistence",
                question, 120000, true, new [] { "HOMEDRIVE", "HOMEPATH", "USERNAME", "PATHEXT", "ProgramFiles",
                    "ProgramFiles(x86)", "CLAUDE_CODE_GIT_BASH_PATH" }).Trim();
            if (answer.Length == 0 || answer.IndexOf('\0') >= 0) throw new InvalidDataException();
            return answer;
        } finally {
            try { Directory.Delete(cwd, true); } catch (IOException) { }
        }
    }
}
