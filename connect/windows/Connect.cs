// RD-AX Connect for Windows 10/11, .NET Framework 4.8 (C# 5).
using System;
using System.Collections.Generic;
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
    [DataMember(EmitDefaultValue=false)] public string reason;
    [DataMember(EmitDefaultValue=false)] public string image;
    [DataMember] public string hostname = Environment.MachineName;
    [DataMember] public string version = DeviceApi.Version;
}

[DataContract]
internal sealed class Reply {
    [DataMember] public string latest;
    [DataMember] public string dashboard;
    [DataMember] public string job;
    [DataMember] public string provider;
    [DataMember] public string prompt;
    [DataMember] public string email;
    [DataMember] public string token;
    [DataMember] public bool ok;
    [DataMember] public bool check;
    [DataMember] public bool? check_ok;
    [DataMember] public string package;
    [DataMember] public string sha256;
    [DataMember] public long size;
    [DataMember] public string kind;
    [DataMember] public string model;
    [DataMember] public string effort;
    [DataMember] public string reference_webp;
    [DataMember] public string code;
    [DataMember] public bool auto;
    [DataMember] public bool ax;
    [DataMember] public bool remote;
    [DataMember] public bool tool_roundtrip;
    [DataMember] public bool flash;
    [DataMember] public bool agy_allowed;
    [DataMember] public InstallPolicy install_allowed;
    [DataMember] public bool? ax_consent;
    [DataMember] public string[] batch;

    internal bool CanUseAxConsent(bool registrationApproved) {
        return (ax_consent ?? (provider != "agy" && registrationApproved)) && ax && (kind == "ask" || kind == "project_thumbnail") && !check;
    }
}

// Connect 0.9: official status commands only. Account e-mail and plan go to the owner's own dashboard.
[DataContract]
internal sealed class AccountItem {
    [DataMember] public string provider;
    [DataMember] public bool installed;
    [DataMember] public bool logged_in;
    [DataMember] public string account = "";
    [DataMember] public string plan = "";
    [DataMember] public string method = "";
    [DataMember] public string version = "";
    [DataMember(EmitDefaultValue=false)] public ModelItem[] models;
    [DataMember(EmitDefaultValue=false)] public UsageItem[] usage;
}

// Connect 0.10.4: models this ChatGPT sign-in can use, as the official `codex app-server` model/list reports them.
[DataContract]
internal sealed class ModelItem {
    [DataMember] public string id;
    [DataMember] public string label = "";
    [DataMember] public string[] efforts = new string[0];
    [DataMember] public string default_effort = "";
    [DataMember] public bool is_default;
}

[DataContract]
internal sealed class AccountReport {
    [DataMember] public AccountItem[] items;
    [DataMember] public bool refresh_only;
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

    public static async Task<Reply> Post(string origin, string action, string secret, string decision = null, string answer = null, AccountReport accounts = null, string reason = null, string image = null) {
        using (var request = new HttpRequestMessage(HttpMethod.Post, Origin(origin) + "/api/worker/connect/" + action)) {
            request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", secret);
            using (var buf = new MemoryStream()) {
                if (accounts != null) new DataContractJsonSerializer(typeof(AccountReport)).WriteObject(buf, accounts);
                else new DataContractJsonSerializer(typeof(Payload)).WriteObject(buf, new Payload { action=decision, answer=answer, reason=reason, image=image });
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
                        ((action == "disconnect" || decision != null || accounts != null) ? !result.ok : String.IsNullOrEmpty(result.email)) ||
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
                if (process.ExitCode != 0 || !File.Exists(exe))
                    throw new InvalidOperationException("compile failed: " + (output.Result + errors.Result).Trim());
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
    readonly Label state = new Label();
    readonly Label detail = new Label();
    readonly Label updateState = new Label();
    readonly Label connectionBadge = new Label();
    readonly Timer timer = new Timer { Interval = 15000 };
    string token;
    bool busy;
    // Connect 0.10.0: 업데이트 확인 등 사용자가 누른 동작의 결과를 주기 확인(15초)이 지우지 않도록 잠시 남긴다.
    string lastNote;
    DateTime lastNoteUntil;
    // Connect 0.10.0: 이 PC에서 방금 로그인한 구독에 한해, 서버가 이어 보낸 고정 응답 확인 질문을 승인 창 없이 실행한다.
    string autoProvider;
    DateTime autoUntil;
    bool autoNext;
    static readonly Regex AutoPrompt = new Regex(
        @"^RD-AX 연결 확인입니다\. 다른 말 없이 다음 확인 코드만 그대로 답하세요: RDAX-[0-9A-F]{6}$");

    static Label Caption(string text) {
        return new Label { Text = text, ForeColor = SystemInformation.HighContrast ? SystemColors.WindowText : ConnectVisuals.Slate };
    }
    void Put(Control control, int top, int height) {
        control.SetBounds(24, top, 452, height);
        Controls.Add(control);
    }

    string notifiedJob;
    readonly NotifyIcon tray = new NotifyIcon();
    readonly Button web = new Button { Text = "대시보드 열기", FlatStyle = FlatStyle.Flat };

    string TrustPath { get { return Path.Combine(directory, "trust-ax.bin"); } }

    byte[] TrustKey() {
        using (var hash = SHA256.Create())
            return hash.ComputeHash(Encoding.UTF8.GetBytes(server.Text + "\n" + token));
    }

    bool TrustedRegistration() {
        if (token == null || !File.Exists(TrustPath)) return false;
        try {
            byte[] saved = ProtectedData.Unprotect(File.ReadAllBytes(TrustPath), TrustKey(), DataProtectionScope.CurrentUser);
            return saved.Length == 1 && saved[0] == 1;
        } catch { return false; }
    }

    readonly CheckBox autoStart = new CheckBox { Text = "Windows 로그인 시 트레이로 시작" };
    readonly CheckBox autoUpdate = new CheckBox { Text = "새 버전 자동 설치" };
    readonly Button updateButton = new Button { Text = "업데이트 확인", FlatStyle = FlatStyle.Flat };
    readonly ToolStripMenuItem checkUpdateMenu = new ToolStripMenuItem("업데이트 확인");
    readonly ToolStripMenuItem summary = new ToolStripMenuItem("연결 확인 중") { Enabled = false };
    const string RunKey = @"Software\Microsoft\Windows\CurrentVersion\Run";
    const string PrefsKey = @"Software\Easytem\RD-AX Connect";
    const string Product = "RD-AX Connect";
    string dashboard = CompanyDashboard;
    bool exiting, online, hasPendingJob, checkingRegistration, resetIncomplete;
    CancellationTokenSource registration = new CancellationTokenSource();
    string resetMessage;
    Form pendingReview;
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
        updateButton.Click += async delegate { await SelfUpdate(); };
        var menu = new ContextMenuStrip();
        menu.Items.Add(summary);
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add("Connect 열기", null, delegate { RestoreWindow(); });
        menu.Items.Add("대시보드 열기", null, delegate { OpenDashboard(); });
        checkUpdateMenu.Click += async delegate { await SelfUpdate(); };
        menu.Items.Add(checkUpdateMenu);
        var providerMenu = new ToolStripMenuItem("AI 도구 업데이트 확인");
        foreach (var driver in Drivers.All) {
            providerMenu.DropDownItems.Add(driver.Label, null, async delegate { await UpdateProvider(driver); });
        }
        menu.Items.Add(providerMenu);
        revisions.Enabled = false;
        menu.Items.Add(revisions);
        ConfigureBoard(menu);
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
        FormClosed += delegate {
            StopWatches();
            registration.Cancel();
            registration.Dispose();
            tray.Visible = false;
            tray.Dispose();
            menu.Dispose();
            appIcon.Dispose();
        };
        Resize += delegate { if (WindowState == FormWindowState.Minimized) Hide(); };
    }

    void SyncRelease(Reply result) {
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
        Put(state, 245, 62);
        Put(action, 311, 37);
        Put(web, 360, 37);
        web.Width = 220;
        updateButton.SetBounds(256, 360, 220, 37);
        Controls.Add(updateButton);
        Put(updateState, 410, 53);
        Put(autoStart, 468, 29);
        autoStart.Width = 260;
        autoUpdate.SetBounds(296, 468, 180, 29);
        Controls.Add(autoUpdate);
        Put(Caption("자동 실행과 결과 전송은 대시보드 내 AI 연결에서 관리합니다."), 505, 38);
        if (!SystemInformation.HighContrast) {
            foreach (var button in new[] { web, updateButton })
                button.BackColor = Color.White;
        } else {
            action.BackColor = SystemColors.Control;
            action.ForeColor = SystemColors.ControlText;
        }
        ConfigureTray();
        action.Click += async delegate {
            if (token == null && (resetIncomplete || File.Exists(KeyPath)))
                ClearDevice("이 PC의 저장 정보를 초기화했습니다. 새 코드로 연결하세요.");
            else if (token == null) await UpdateDevice("claim");
            else if (Confirm("이 PC의 서버 등록과 저장된 인증 정보를 삭제할까요?")) await UpdateDevice("disconnect");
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
        timer.Tick += async delegate {
            if (checkingRegistration) return;
            if (busy) await CheckRegistration();
            else await UpdateDevice("ping");
        };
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
        detail.Text = token == null ? "일회용 연결 코드" : "대시보드에서 보낸 요청이 이곳에 표시됩니다.";
        action.Enabled = !busy;
        action.Text = token != null ? "등록 해제" : (resetIncomplete || File.Exists(KeyPath)) ? "저장 정보 초기화" : "이 PC 연결";
        state.ForeColor = SystemInformation.HighContrast ? SystemColors.WindowText :
            online ? Color.FromArgb(0, 87, 58) : ConnectVisuals.Slate;
        state.Text = token == null && resetMessage != null ? resetMessage : message;
        timer.Enabled = token != null;
        RenderUpdateStatus();
    }

    void RenderUpdateStatus() {
        updateState.ForeColor = SystemInformation.HighContrast ? SystemColors.WindowText : ConnectVisuals.Slate;
        updateState.Text = token == null ? "PC를 등록하면 업데이트를 확인합니다." : updateMessage;
        updateButton.Enabled = checkUpdateMenu.Enabled = !busy && token != null;
        autoUpdate.Enabled = !busy;

    }

    const string RevokedMessage = "등록이 해제되었습니다. 대시보드에서 새 연결 코드를 받아 주세요.";

    void ClearDevice(string message) {
        StopWatches();
        token = null;
        registration.Cancel();
        if (pendingReview != null) pendingReview.DialogResult = DialogResult.Cancel;
        server.Text = CompanyServer;
        dashboard = CompanyDashboard;
        code.Clear();
        hasPendingJob = dispatch = autoNext = false;
        notifiedJob = latestRelease = lastNote = autoProvider = null;
        autoUntil = lastNoteUntil = nextAutomaticCheckUtc = DateTime.MinValue;
        updateMessage = "서버에 연결되면 업데이트를 확인합니다.";
        resetMessage = message;
        resetIncomplete = !RegistrationFiles.Reset(directory);
        if (resetIncomplete)
            resetMessage = "저장 정보를 모두 지우지 못했습니다. Windows 폴더 권한을 확인하세요.";
        Render(resetMessage, false);
    }

    async Task<Reply> RegisteredPost(string origin, string action, string decision = null, string answer = null,
                                     AccountReport accounts = null, string reason = null, string image = null) {
        string secret = token;
        if (secret == null) return null;
        var result = await DeviceApi.Post(origin, action, secret, decision, answer, accounts, reason, image);
        if (token != secret) return null;
        if (result == null) ClearDevice(RevokedMessage);
        return result;
    }

    async Task CheckRegistration() {
        if (checkingRegistration || token == null) return;
        checkingRegistration = true;
        try {
            await RegisteredPost(DeviceApi.Origin(server.Text), "ping");
        } catch (HttpRequestException) {
            // A network failure alone does not revoke a valid device.
        } catch (TaskCanceledException) {
        } catch (IOException) {
        } catch (SerializationException) {
        } finally {
            checkingRegistration = false;
        }
    }

    async Task UpdateDevice(string mode) {
        if (busy || (token == null && mode != "claim")) return;
        dispatch = false;
        string origin;
        try { origin = DeviceApi.Origin(server.Text); }
        catch { Render("서버 주소를 확인하세요. 예시 https://mcp.example.org", false); return; }
        var secret = token;
        if (mode == "claim") {
            resetMessage = null;
            secret = Regex.Replace(code.Text, @"[\s-]", "").ToUpperInvariant();
            if (!Regex.IsMatch(secret, "^[A-F0-9]{20}$")) {
                Render("대시보드에서 복사한 20자리 연결 코드를 입력하세요.", false);
                return;
            }
            if (!Confirm(origin + "\n이 서버에 PC 이름과 앱 버전을 전송할까요?")) return;
        }
        busy = true;
        Render("서버 확인 중…", false);
        string message = "연결을 확인하세요. 등록된 PC는 15초 후 다시 시도합니다.";
        bool online = false;
        bool filesEnabled = false, boardWaiting = false;
        try {
            var result = await DeviceApi.Post(origin, mode, secret);
            busy = false;
            if (result == null) {
                if (mode == "claim") Render("코드가 만료되었거나 유효하지 않습니다. 새 코드를 발급하세요.", false);
                else ClearDevice(RevokedMessage);
                return;
            }
            if (mode == "disconnect") { ClearDevice("서버와 이 PC에서 등록을 해제했습니다."); return; }
            if (mode == "claim") {
                code.Clear();
                token = result.token;
                registration.Dispose();
                registration = new CancellationTokenSource();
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
            if (agyAllowed != result.agy_allowed) nextCatalogRefreshUtc = DateTime.MinValue;
            agyAllowed = result.agy_allowed;
            filesEnabled = result.tool_roundtrip;
            boardWaiting = result.flash;
            if (mode == "ping" && !filesEnabled) StopWatches();
            SyncRelease(result);
            message = result.email + "\n" + (lastNote != null && DateTime.UtcNow < lastNoteUntil ? lastNote :
                "마지막 확인  " + DateTime.Now.ToString("HH:mm:ss"));
            if (result.job != null && result.job != notifiedJob && result.kind != "status" && !result.ax)
                tray.ShowBalloonTip(8000, Product, result.kind == "login" ? "대시보드에서 AI 연결을 요청했습니다." :
                    result.auto ? "로그인을 확인했습니다. 응답 확인을 이어서 진행합니다." :
                    "새 요청이 있습니다. 확인 창을 엽니다.", ToolTipIcon.Info);
            dispatch = result.job != null;
            notifiedJob = result.job;
            hasPendingJob = result.job != null;
            online = true;
        } catch {
            if (mode == "claim") message = "등록을 확인하지 못했습니다. 서버 주소와 대시보드 등록 목록을 확인하세요.";
            if (mode == "disconnect") message = "서버 해제에 실패했습니다. 대시보드에서 해제할 수 있습니다.";
        }
        busy = false;
        Render(message, online);
        // Connect 0.9: 대시보드 요청은 바로 처리한다. 질문 · 로그인은 이 PC에서 승인 창을 띄우고, 상태 읽기는 조용히.
        if (dispatch && !exiting) await CheckJob();
        else if (mode == "ping" && !exiting && Updater.ShouldRunAutomatically(autoUpdate.Checked,
                online && !busy && !hasPendingJob, Updater.Newer(latestRelease, DeviceApi.Version),
                DateTime.UtcNow, nextAutomaticCheckUtc))
            await InstallUpdate(false);
        else if (online && mode == "ping" && !exiting) {
            if (filesEnabled) await CheckFile(origin);
            if (!busy) await CheckBoard(origin, boardWaiting);
            if (!busy && !hasPendingJob && !refreshingCatalogs && DateTime.UtcNow >= nextCatalogRefreshUtc)
                await RefreshCatalogs(origin);
        }
    }

    readonly List<WorkWatch> work = new List<WorkWatch>();
    readonly ToolStripMenuItem revisions = new ToolStripMenuItem("수정본 올리기");
    string lastFileTicket;
    void ForgetWatch(WorkWatch watch) {
        work.Remove(watch);
        watch.Dispose();
        for (int i = revisions.DropDownItems.Count - 1; i >= 0; i--) {
            var item = revisions.DropDownItems[i];
            if (item.Tag == watch) { revisions.DropDownItems.Remove(item); item.Dispose(); }
        }
        revisions.Enabled = revisions.DropDownItems.Count > 0;
    }
    void StopWatches() {
        foreach (var watch in work.ToArray()) ForgetWatch(watch);
        lastFileTicket = null;
    }
    void RevisionReady(WorkWatch watch) {
        if (!work.Contains(watch) || token == null) return;
        foreach (ToolStripItem item in revisions.DropDownItems) if (item.Tag == watch) return;
        var option = new ToolStripMenuItem(watch.File.name + " · " + watch.File.revision.Substring(0, 8)) { Tag=watch };
        option.Click += async delegate { await UploadWork(watch); };
        revisions.DropDownItems.Add(option);
        revisions.Enabled = true;
        tray.ShowBalloonTip(8000, Product, "수정본을 RD-AX에 올릴까요? 트레이의 ‘수정본 올리기’에서 확인하세요.", ToolTipIcon.Info);
    }

    async Task UploadWork(WorkWatch watch) {
        if (busy || token == null || !work.Contains(watch)) return;
        if (DateTime.UtcNow >= watch.Until) { ForgetWatch(watch); Note("수정본 제출 시간이 지났습니다.", online); return; }
        busy = true;
        var ct = registration.Token;
        string info = "수정본을 전송하지 않았습니다.";
        try {
            var snapshot = await Task.Run(() => watch.File.Snapshot(watch.Path), ct);
            string hash = Updater.Hex(snapshot);
            if (hash == watch.File.sha256) { info = "원본과 같습니다."; return; }
            string origin = DeviceApi.Origin(server.Text);
            RestoreWindow();
            if (ct.IsCancellationRequested || !Review("수정본을 RD-AX에 올릴까요?", origin + "\n\n" + watch.Path +
                "\n\n" + snapshot.Length + "바이트\nSHA256 " + hash + "\n원본은 유지되고 수정본이 새 판으로 저장됩니다.", "수정본 올리기")) return;
            bool conflict = await watch.File.Upload(origin, token, snapshot, ct);
            info = conflict ? "기준 파일이 바뀌었습니다. 대시보드에서 두 판을 비교하세요." : "수정본을 올렸습니다. 대시보드에서 비교하세요.";
            ForgetWatch(watch);
        } catch (Exception) {
            info = "수정본을 올리지 못했습니다. 잠금 · 기한 · 크기(32 MB)를 확인하세요.";
        } finally {
            busy = false;
            if (!ct.IsCancellationRequested) Note(info, online);
        }
    }

    async Task CheckFile(string origin) {
        if (busy || token == null) return;
        busy = true;
        var ct = registration.Token;
        try {
            foreach (var watch in work.ToArray()) if (watch.Until <= DateTime.UtcNow) ForgetWatch(watch);
            var file = await WorkFile.Poll(origin, token, ct);
            if (file == null || file.ticket == null || file.ticket == lastFileTicket || ct.IsCancellationRequested) return;
            lastFileTicket = file.ticket;
            if (!file.Valid()) { await file.Decline(origin, token, ct); return; }
            RestoreWindow();
            if (!Review("대시보드에서 파일 열기", origin + "\n\n" + file.name + "\nSHA256 " + file.sha256 +
                    "\n\n신뢰하는 파일만 여세요. 연결 프로그램의 매크로나 외부 콘텐츠는 실행하지 마세요." +
                    "\n수정본은 별도로 승인해야 전송됩니다.", "내려받아 열기")) {
                if (!ct.IsCancellationRequested) await file.Decline(origin, token, ct);
                return;
            }
            string path = await file.Download(origin, token, directory, ct);
            ct.ThrowIfCancellationRequested();
            var next = new WorkWatch(file, path, this, RevisionReady);
            work.Add(next);
            try {
                using (var launched = System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(path) {
                    UseShellExecute=true, WorkingDirectory=Path.GetDirectoryName(path), Verb="open"
                })) { }
            } catch { ForgetWatch(next); throw; }
        } catch (Exception) {
            if (!ct.IsCancellationRequested) Note("파일을 열지 못했습니다. 연결 프로그램과 파일 상태를 확인하세요.", online);
        } finally { busy = false; }
    }

    // Connect 0.16: 보드 기록. 이 PC에서 켜면 서버에 설치된 기록 엔진을 받아 확인한다. AI 연결과는 따로 켜고 끈다.
    readonly ToolStripMenuItem boardMenu = new ToolStripMenuItem("보드 기록");
    readonly ToolStripMenuItem boardSwitch = new ToolStripMenuItem("이 PC에서 보드 기록 사용");
    readonly ToolStripMenuItem boardOpen = new ToolStripMenuItem("대기 중인 기록 열기");
    readonly ToolStripMenuItem boardCheck = new ToolStripMenuItem("보드를 다시 읽어 결과 확인");
    string boardSeen;
    bool boardAsk;
    BoardJournal Boards { get { return new BoardJournal(directory); } }

    static string BoardPref(string name) {
        try {
            using (var key = Microsoft.Win32.Registry.CurrentUser.OpenSubKey(PrefsKey))
                return key == null ? "" : Convert.ToString(key.GetValue(name, ""));
        } catch { return ""; }
    }
    static bool SaveBoardPrefs(string version, string engine) {
        try {
            using (var key = Microsoft.Win32.Registry.CurrentUser.CreateSubKey(PrefsKey)) {
                key.SetValue("BoardEngine", version);
                key.SetValue("BoardEngineSha256", engine);
            }
            return true;
        } catch { return false; }
    }
    // 엔진 판이 바뀐 Connect로 업데이트되면 꺼진 것으로 보고, 다시 켤 때 새 엔진을 받는다.
    static bool BoardEnabled() { return BoardPref("BoardEngine") == BoardEngine.Version && BoardPref("BoardEngineSha256").Length == 64; }
    string BoardEngineRoot { get { return Path.Combine(directory, "boards", "engine", BoardEngine.Version); } }
    BoardWriter NewWriter() { return new BoardWriter(Boards, new OpenOcdPort(BoardEngineRoot, Path.Combine(directory, "boards", "runs"))); }

    void ConfigureBoard(ContextMenuStrip menu) {
        boardSwitch.Click += async delegate { await ToggleBoard(); };
        boardOpen.Click += async delegate {
            if (busy || token == null) return;
            boardSeen = null;
            boardAsk = true;
            await UpdateDevice("ping");
        };
        boardCheck.Click += async delegate { await ReconcileBoard(); };
        boardMenu.DropDownItems.AddRange(new ToolStripItem[] { boardSwitch, boardOpen, boardCheck });
        boardMenu.DropDownOpening += delegate { RenderBoard(); };
        menu.Items.Add(boardMenu);
        RenderBoard();
    }

    void RenderBoard() {
        boardSwitch.Checked = BoardEnabled();
        boardSwitch.Enabled = !busy && (token != null || BoardEnabled());
        boardOpen.Enabled = !busy && token != null && BoardEnabled();
        BoardRecord open = null;
        try { open = Boards.Unresolved(); } catch (IOException) { } catch (UnauthorizedAccessException) { }
        boardCheck.Enabled = !busy && open != null && BoardEnabled();
    }

    async Task ToggleBoard() {
        if (busy) return;
        if (BoardEnabled()) {
            if (Confirm("이 PC에서 보드 기록을 끌까요?\n백업과 기록 이력은 남습니다.")) SaveBoardPrefs("", "");
            return;
        }
        string secret = token;
        if (secret == null || !Confirm("이 PC에서 보드 기록을 켤까요?\n\n서버에 설치된 기록 엔진(OpenOCD " + BoardEngine.Version + ")을 받아 RD-AX Connect 폴더에 둡니다.\n" +
            "기록할 때마다 이 PC에서 한 번 더 승인합니다.")) return;
        busy = true;
        string info = null;
        try {
            Render("기록 엔진을 받아 확인하는 중…", false);
            var data = await BoardApi.Engine(DeviceApi.Origin(server.Text), secret);
            string root = BoardEngineRoot;
            string engine = await Task.Run(() => {
                BoardEngine.Install(data, BoardEngine.Sha256, root);
                return new OpenOcdPort(root, directory).Fingerprint();
            });
            info = token != secret ? "PC 등록이 바뀌어 보드 기록을 켜지 않았습니다." :
                SaveBoardPrefs(BoardEngine.Version, engine) ? "이 PC에서 보드 기록을 켰습니다." : "설정을 저장하지 못했습니다.";
        } catch (BoardStop e) { info = e.Message; }
        catch (HttpRequestException) { info = "서버에서 기록 엔진을 받지 못했습니다. 연결을 확인하고 다시 켜세요."; }
        catch (TaskCanceledException) { info = "서버 응답이 늦어 기록 엔진을 받지 못했습니다. 다시 켜세요."; }
        catch (Exception) { info = "기록 엔진을 저장하지 못했습니다. 디스크 여유와 보안 프로그램을 확인하세요."; }
        finally { busy = false; }
        Note(info, online);
        MessageBox.Show(this, info, Product);
    }

    // 기록 결과를 다시 보내는 일은 기능을 꺼도 계속한다. 기록 자체는 다시 하지 않는다.
    async Task SendBoardResults(string origin) {
        List<KeyValuePair<string, BoardResult>> unsent;
        try { unsent = Boards.Unsent(); } catch (IOException) { return; } catch (UnauthorizedAccessException) { return; }
        foreach (var item in unsent) {
            string secret = token;
            if (secret == null) return;
            try { await BoardApi.Post(origin, secret, item.Key + "/result", BoardJournal.Bytes(item.Value)); }
            catch (BoardStop) { }  // 서버가 모르는 작업: 다시 보내도 같으므로 보낸 것으로 둔다
            catch (HttpRequestException) { return; }
            catch (TaskCanceledException) { return; }
            try { Boards.Sent(item.Key); } catch (IOException) { return; }
        }
    }

    async Task CheckBoard(string origin, bool waiting) {
        if (busy || token == null) return;
        bool ask = boardAsk;
        boardAsk = false;
        await SendBoardResults(origin);
        if (!waiting || !BoardEnabled()) {
            if (ask) Note("대기 중인 보드 기록이 없습니다.", online);
            return;
        }
        busy = true;
        string info = null;
        try { info = await BoardRequest(origin); }
        catch (BoardStop e) { info = e.Message; }
        catch (HttpRequestException) { info = "서버와 연결이 끊겨 보드 기록을 시작하지 않았습니다."; }
        catch (TaskCanceledException) { info = "서버 응답이 없어 보드 기록을 시작하지 않았습니다."; }
        catch (Exception) { info = "보드 기록 요청을 처리하지 못했습니다."; }
        finally { busy = false; }
        if (token != null) await SendBoardResults(origin);
        if (info != null) Note(info, online);
    }

    async Task<string> BoardRequest(string origin) {
        string secret = token;
        var job = BoardJournal.Value<BoardJob>(await BoardApi.Post(origin, secret, "pending", null));
        if (job.job == null || job.job == boardSeen) return null;
        boardSeen = job.job;
        if (!job.Valid()) return "이 버전에서 처리할 수 없는 보드 기록 요청입니다.";
        RestoreWindow();
        string label = AskBoard(job);
        if (token != secret) return null;
        if (label == null) return "보드 기록을 미뤘습니다. 트레이의 ‘보드 기록’에서 다시 열 수 있습니다.";
        string reason = null, text = null;
        BoardWriter.Prepared ready = null;
        var writer = NewWriter();
        if (label.Length == 0) { reason = "declined"; text = "보드 기록을 거절했습니다."; }
        else {
            try {
                byte[] hex = job.kind == "restore" ? null : await BoardApi.Post(origin, secret, job.job + "/file", null);
                Render("보드를 읽고 백업하는 중… 연결을 유지하세요.", false);
                string engine = BoardPref("BoardEngineSha256");
                ready = await Task.Run(() => writer.Prepare(job, hex, label, engine));
            } catch (BoardStop e) { reason = e.Reason; text = e.Message; }
        }
        if (token != secret) return null;
        if (reason == null && !Review("이 보드에 기록할까요?", BoardSummary(job, ready), "이 보드에 기록")) {
            if (token != secret) return null;
            reason = "declined";
            text = "기록하지 않았습니다. 보드는 읽기만 했고, 전원을 껐다 켜면 다시 동작합니다.";
        }
        if (reason != null) {
            // 연결 · 엔진 문제는 요청을 남겨 두고 고친 뒤 다시 열게 한다. 거절과 대상 불일치는 닫는다.
            if (reason != "read_failed" && reason != "tool")
                await BoardApi.Post(origin, secret, job.job + "/stop", Encoding.UTF8.GetBytes("{\"reason\":\"" + reason + "\"}"));
            return text;
        }
        return await CommitBoard(origin, secret, writer, ready);
    }

    async Task<string> CommitBoard(string origin, string secret, BoardWriter writer, BoardWriter.Prepared ready) {
        Boards.Plan(ready.Record);
        BoardReply grant = null;
        var waited = System.Diagnostics.Stopwatch.StartNew();
        // 답이 사라지면 같은 번호로 다시 묻는다. 서버는 같은 허가를 돌려주고, 새 허가를 만들지 않는다.
        for (int i = 0; grant == null && i < 3; i++) {
            waited.Restart();
            try { grant = BoardJournal.Value<BoardReply>(await BoardApi.Post(origin, secret, ready.Record.job + "/begin", BoardJournal.Bytes(ready.Record.begin))); }
            catch (HttpRequestException) { }
            catch (TaskCanceledException) { }
            if (grant == null) await Task.Delay(1500);
        }
        if (grant == null || !grant.ok || waited.Elapsed.TotalSeconds > Math.Min(grant.expires_in, 120)) {
            writer.Untouched(ready.Record, grant == null ? "refused" : "timeout");
            return "서버의 기록 허가를 확인하지 못해 기록하지 않았습니다.";
        }
        Render("보드에 기록하는 중… 전원과 GD-Link를 건드리지 마세요.", false);
        // 등록 해제나 창 닫기가 기록 중인 엔진을 끊지 않게 취소 신호를 넘기지 않는다.
        var result = await Task.Run(() => writer.Commit(ready));
        string text = BoardOutcome(result) + "\n\n백업 " + ready.BackupPath;
        MessageBox.Show(this, text, "보드 기록", MessageBoxButtons.OK, result.outcome == "verified" ? MessageBoxIcon.Information : MessageBoxIcon.Warning);
        return BoardOutcome(result).Split('\n')[0];
    }

    async Task ReconcileBoard() {
        if (busy) return;
        busy = true;
        string info = null;
        try {
            var open = Boards.Unresolved();
            if (open == null || !BoardEnabled()) return;
            RestoreWindow();
            if (!Confirm(open.title + " · 칩 끝자리 " + open.begin.uid.Substring(16) + "\n\n같은 보드를 연결했나요? 읽기만 하고 기록하지 않습니다.")) return;
            Render("보드를 읽는 중…", false);
            var writer = NewWriter();
            var result = await Task.Run(() => writer.Reconcile(open));
            info = BoardOutcome(result);
            MessageBox.Show(this, info, "보드 기록 결과", MessageBoxButtons.OK, MessageBoxIcon.Information);
            info = info.Split('\n')[0];
        } catch (BoardStop e) { info = e.Message; }
        catch (Exception) { info = "결과를 확인하지 못했습니다."; }
        finally { busy = false; if (info == null) Render("보드 기록 결과를 아직 확인하지 않았습니다.", online); }
        if (info != null) Note(info, online);
        if (token != null) await SendBoardResults(DeviceApi.Origin(server.Text));
    }

    static string BoardOutcome(BoardResult r) {
        return r.outcome == "verified" ? "기록 검증을 통과했습니다.\n보드는 멈춰 있습니다. 출력 부하를 확인한 뒤 전원을 껐다 켜서 동작을 확인하세요." :
            r.outcome == "not_written" ? "기록하지 않았습니다. 보드 내용은 그대로입니다." :
            r.outcome == "verify_failed" ? "기록한 내용이 HEX와 다릅니다.\n이 보드를 사용하지 말고, 대시보드에서 백업으로 되돌리기를 요청하세요." :
            "기록 결과를 확인하지 못했습니다.\n다시 기록하지 말고, 같은 보드를 연결해 트레이의 ‘보드를 다시 읽어 결과 확인’을 누르세요.";
    }

    static string BoardSummary(BoardJob job, BoardWriter.Prepared p) {
        var pages = p.Record.begin.pages;
        return "대상  " + job.board + " " + job.rev + " · " + job.part + " · 칩 끝자리 " + p.Before.Uid.Substring(16) +
            "\n과제  " + job.project + " · 요청 " + job.requested_by +
            "\n파일  " + (job.kind == "restore" ? "이 보드의 이전 백업" : job.name) + "\nSHA256  " + (job.kind == "restore" ? p.Record.begin.desired_sha256 : job.sha256) +
            (String.IsNullOrEmpty(job.note) ? "" : "\n승인 메모  " + job.note) +
            "\n범위  " + pages.Length + "페이지(" + pages.Length + " KB)만 지우고 기록 · 나머지는 그대로" +
            "\n백업  " + p.BackupPath +
            "\n\n기록한 뒤 64 KB 전체를 다시 읽어 비교합니다. 자동으로 재시작하지 않습니다.";
    }

    // null: 나중에, "": 거절, 그 밖: 기판에서 읽어 적은 판본
    string AskBoard(BoardJob job) {
        using (var form = new Form { Text = "보드 기록 요청", ClientSize = new Size(500, 372), FormBorderStyle = FormBorderStyle.FixedDialog,
                MaximizeBox = false, MinimizeBox = false, StartPosition = FormStartPosition.CenterParent, Font = new Font("Malgun Gothic", 10) }) {
            var info = new Label { Text = job.project + "\n" + job.board + " · " + job.part + "\n" + (job.kind == "restore" ? "이전 백업으로 되돌리기" : job.name) +
                "\n요청 " + job.requested_by };
            info.SetBounds(20, 16, 460, 92);
            var ask = new Label { Text = "기판에 인쇄된 판본을 보고 적으세요" };
            ask.SetBounds(20, 116, 460, 24);
            var label = new TextBox { MaxLength = 40 };
            label.SetBounds(20, 142, 460, 30);
            var safe = new CheckBox { Text = "고전압 · 모터 · 전극 등 출력 부하를 분리했고, 이 PC에 GD-Link를 하나만 연결했습니다. 보드를 읽는 동안 동작이 멈춰도 됩니다." };
            safe.SetBounds(20, 184, 460, 72);
            var tell = new Label { Text = "먼저 읽고 백업한 뒤, 바뀌는 범위를 보여 드리고 한 번 더 확인합니다.", ForeColor = SystemInformation.HighContrast ? SystemColors.WindowText : ConnectVisuals.Slate };
            tell.SetBounds(20, 264, 460, 44);
            var yes = new Button { Text = "보드 읽기", DialogResult = DialogResult.OK, Enabled = false };
            yes.SetBounds(340, 318, 140, 38);
            var no = new Button { Text = "거절", DialogResult = DialogResult.No };
            no.SetBounds(120, 318, 100, 38);
            var later = new Button { Text = "나중에", DialogResult = DialogResult.Cancel };
            later.SetBounds(230, 318, 100, 38);
            EventHandler check = delegate { yes.Enabled = safe.Checked && label.Text.Trim().Length > 0; };
            safe.CheckedChanged += check;
            label.TextChanged += check;
            form.Controls.AddRange(new Control[] { info, ask, label, safe, tell, no, later, yes });
            form.CancelButton = later;
            form.ActiveControl = label;
            pendingReview = form;
            try {
                var answer = form.ShowDialog(this);
                return answer == DialogResult.OK ? label.Text.Trim() : answer == DialogResult.No ? "" : null;
            } finally { pendingReview = null; }
        }
    }

    bool dispatch;

    bool Review(string title, string text, string accept) {
        if (token == null) return false;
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
            pendingReview = form;
            try { return form.ShowDialog(this) == DialogResult.OK && token != null; }
            finally { pendingReview = null; }
        }
    }

    // Values from the server are only accepted from this fixed list (the dashboard offers the same list).
    internal static string SafeModel(string value) {
        // 0.10.4: Codex 모델 이름은 PC 의 model/list 목록에서 온다(예: gpt-5.4-mini). 글자 · 숫자 · 점 · 하이픈만.
        return Regex.IsMatch(value ?? "", @"^[a-z0-9][a-z0-9.\-]{0,63}\z") ? value : "";
    }
    internal static string SafeEffort(string value) {
        return Regex.IsMatch(value ?? "", @"^(none|minimal|low|medium|high|xhigh|max)$") ? value : "";
    }
    static string Choice(Reply item) {
        string m = SafeModel(item.model), e = SafeEffort(item.effort);
        return (m.Length == 0 ? "기본 모델" : m) + " · 노력 " + (e.Length == 0 ? "기본" : e);
    }

    string FindOrPick(string name, string label) {
        if (InstallSpec.Blocked(name)) return null;
        string exe = Cli.Find(name);
        if (exe != null) return exe;
        if (!Confirm("이 PC에서 " + label + "(" + name + ".exe)를 찾지 못했습니다.\n설치 위치를 직접 고를까요?")) return null;
        exe = PickCli(name + ".exe", "공식 설치본의 " + name + ".exe 선택 (" + label + ")");
        if (exe != null) Cli.Remember(name, exe);
        return exe;
    }

    async Task<bool> InstallProvider(IProviderDriver driver, bool update, string origin = null, string path = null) {
        RestoreWindow();
        string operation = update ? "업데이트" : "설치";
        var spec = driver.Install;
        if (!Review(driver.Label + " 공식 CLI " + operation, "이 PC에서 다음 명령을 실행합니다.\n\n" +
                    spec.Describe(update) + "\n\n예상 서명자 " + spec.Publisher + "\n최소 버전 " +
                    spec.Minimum + "\n로그 " + InstallSpec.Log, operation) || token == null) {
            if (path != null) await RegisteredPost(origin, path, "decline");
            return false;
        }
        if (path != null && await RegisteredPost(origin, path, "start") == null) return false;
        Render(driver.Label + " " + operation + " 중…", false);
        var ct = registration.Token;
        string error = await RunInstall(spec, update, ct);
        if (token == null || ct.IsCancellationRequested) return false;
        if (path != null && await RegisteredPost(origin, path, error == null ? "complete" : "failed",
                reason: error == null ? null : "cli_failed") == null) return false;
        if (error == null) return true;
        MessageBox.Show(this, error + "\n\n공식 설치 명령\n" + spec.Command + "\n로그 " + InstallSpec.Log +
            "\n확인 후 대시보드에서 설치를 다시 실행하세요.", driver.Label + " " + operation + " 실패");
        return false;
    }

    // Null when the official installer finished and the result passed the signature and version checks.
    static async Task<string> RunInstall(InstallSpec spec, bool update, CancellationToken ct) {
        try { await Task.Run(() => spec.Run(update, ct)); return null; }
        catch (InvalidDataException ex) { return ex.Message; }
        catch { return "네트워크 · 방화벽 · 백신 정책을 확인하세요."; }
    }

    // Only providers built into this binary and allowed by the server policy; duplicates or unknown ids reject the batch.
    internal static List<IProviderDriver> BatchDrivers(Reply item) {
        var list = new List<IProviderDriver>();
        foreach (var id in item.batch) {
            var driver = Drivers.Get(id);
            if (driver == null || item.install_allowed == null || !item.install_allowed.Allows(id) || list.Contains(driver)) return null;
            list.Add(driver);
        }
        return list;
    }

    // Connect 0.13.0 「한 번에 설치」: 실행할 공식 명령을 모두 보여 주고 이 PC에서 한 번 승인받아 차례로 설치한다.
    // 하나가 실패해도 나머지는 계속한다. 로그인은 대시보드가 설치된 것부터 이어서 요청한다.
    async Task<string> InstallBatch(List<IProviderDriver> drivers, string origin, string path) {
        // 이미 있는 프로그램은 다시 설치하지 않는다. 대시보드의 설치 여부는 마지막 보고라 늦을 수 있다.
        var have = await Task.Run(() => drivers.FindAll(d => d.Find() != null));
        drivers.RemoveAll(d => have.Contains(d));
        if (drivers.Count == 0) {
            if (await RegisteredPost(origin, path, "start") == null) return RevokedMessage;
            await SendAccounts(origin);
            if (await RegisteredPost(origin, path, "complete") == null) return RevokedMessage;
            return "필요한 프로그램이 이미 설치되어 있습니다.";
        }
        RestoreWindow();
        var names = new List<string>();
        var text = new StringBuilder("이 PC에서 다음 공식 설치 명령을 차례로 실행합니다. 한 번만 승인하면 됩니다.\n");
        foreach (var driver in drivers) {
            names.Add(driver.Label);
            text.Append("\n" + driver.Label + "\n" + driver.Install.Command + "\n예상 서명자 " + driver.Install.Publisher +
                        " · 최소 버전 " + driver.Install.Minimum + "\n");
        }
        text.Append("\n로그 " + InstallSpec.Log);
        if (!Review("AI 프로그램 한 번에 설치 · " + String.Join(", ", names), text.ToString(), "모두 설치") || token == null) {
            await RegisteredPost(origin, path, "decline");
            return "설치를 취소했습니다.";
        }
        if (await RegisteredPost(origin, path, "start") == null) return RevokedMessage;
        var ct = registration.Token;
        var failed = new List<string>();
        for (int i = 0; i < drivers.Count; i++) {
            Render(drivers[i].Label + " 설치 중… (" + (i + 1) + "/" + drivers.Count + ")", false);
            string error = await RunInstall(drivers[i].Install, false, ct);
            if (token == null || ct.IsCancellationRequested) return RevokedMessage;
            if (error != null) failed.Add(drivers[i].Label + ": " + error);
        }
        Render("설치 결과 확인 중…", false);
        await SendAccounts(origin); // 대시보드가 결과를 읽기 전에 무엇이 설치됐는지 먼저 알린다
        if (await RegisteredPost(origin, path, failed.Count == 0 ? "complete" : "failed",
                reason: failed.Count == 0 ? null : "cli_failed") == null) return RevokedMessage;
        string result = failed.Count == 0 ? String.Join(", ", names) + " 설치 완료 · 대시보드에서 로그인을 이어가세요."
            : "설치하지 못한 항목 · " + String.Join(" / ", failed) + " · 로그 " + InstallSpec.Log;
        Note(result, true);
        return result;
    }

    async Task UpdateProvider(IProviderDriver driver) {
        if (busy || token == null) return;
        busy = true;
        try {
            var state = await RegisteredPost(DeviceApi.Origin(server.Text), "jobs");
            if (state == null || state.job != null) return;
            if (state.install_allowed == null || !state.install_allowed.Allows(driver.Id)) {
                MessageBox.Show(this, "관리자가 자동 설치를 막았습니다."); return;
            }
            if (await InstallProvider(driver, true)) Note(driver.Label + " 업데이트 완료", true);
        } catch { MessageBox.Show(this, "상태를 확인하지 못했습니다."); }
        finally { busy = false; Render(lastNote ?? "대시보드에서 연결 상태를 확인하세요.", online); }
    }

    internal async Task<string> GoogleLogin(string origin, string path, string exe) {
        if (await RegisteredPost(origin, path, "start") == null) return RevokedMessage;
        Render("PC 브라우저에서 Google 로그인을 승인하세요.", false);
        bool ok = false;
        var ct = registration.Token;
        try {
            ok = await Task.Run(() => {
                using (var session = new AgySession(exe, "acp", ct, 540000)) {
                    session.Initialize();
                    return session.Login();
                }
            });
        } catch { }
        if (ct.IsCancellationRequested) return RevokedMessage;
        return await LoginResult(origin, path, "agy", "Gemini", ok);
    }

    bool agyAllowed;
    async Task CheckJob() {
        await ProcessPendingJob();
        // A successful login can enqueue a follow-up check before the next poll.
        for (int i=0; i<2 && autoNext && !exiting && token != null; i++) {
            autoNext = false;
            await ProcessPendingJob();
        }
    }

    async Task ProcessPendingJob() {
        if (busy || token == null) return;
        busy = true;
        Render("요청 확인 중…", false);
        string message = "요청 만료 또는 연결 오류. 대시보드에서 상태를 확인하세요.";
        try {
            var origin = DeviceApi.Origin(server.Text);
            var item = await RegisteredPost(origin, "jobs");
            if (item == null) return;
            if (item.job == null) { message = "대기 중인 요청이 없습니다."; return; }
            if (!Regex.IsMatch(item.job, "^[a-f0-9]{32}$")) return;
            notifiedJob = item.job;
            agyAllowed = item.agy_allowed;
            var driver = Drivers.Get(item.provider ?? "codex");
            if (driver == null || (driver.Id == "agy" && !agyAllowed)) return;
            if (item.kind == "install" && item.batch != null && item.batch.Length > 0) {
                var batch = BatchDrivers(item);
                if (batch == null) {
                    await RegisteredPost(origin, "jobs/" + item.job, "decline");
                    message = "관리자가 자동 설치를 막았습니다."; return;
                }
                message = await InstallBatch(batch, origin, "jobs/" + item.job);
                return;
            }
            if (item.kind == "install") {
                if (item.provider == null || item.install_allowed == null || !item.install_allowed.Allows(driver.Id)) {
                    await RegisteredPost(origin, "jobs/" + item.job, "decline");
                    message = "관리자가 자동 설치를 막았습니다."; return;
                }
                autoNext = await InstallProvider(driver, false, origin, "jobs/" + item.job);
                message = autoNext ? driver.Label + " 설치 완료 · 연결을 이어갑니다." : "설치를 완료하지 않았습니다.";
                return;
            }
            if (item.kind == "status" || item.kind == "login") { message = await AccountJob(origin, item, driver); return; }
            if (item.kind == "project_thumbnail") {
                if (driver.Id == "agy" && item.ax) message = await ThumbnailJob(origin, item);
                return;
            }
            if (String.IsNullOrWhiteSpace(item.prompt)) return;
            if (item.check && AutoAllowed(item)) { message = await VerifyJob(origin, item, driver, true); return; }
            if (item.check) { RestoreWindow(); message = await VerifyJob(origin, item, driver, false); return; }
            while (true) {
                var path = "jobs/" + item.job;
                bool trusted = item.CanUseAxConsent(!item.ax_consent.HasValue && TrustedRegistration());
                if (!trusted) RestoreWindow();
                string label = driver.Label;
                if (!trusted && !Review(label + " · " + item.email, origin + "\n이 PC의 " + driver.Id +
                        "로 질문을 한 번 보냅니다 (" + Choice(item) + "). 개인 구독 사용량이 차감됩니다.\n\n" + item.prompt,
                        "이 질문 한 번 실행")) {
                    await RegisteredPost(origin, path, "decline");
                    message = "요청을 거절했습니다.";
                    return;
                }
                string exe = FindOrPick(driver.Id, label);
                if (exe == null) {
                    await RegisteredPost(origin, path, "decline");
                    message = "실행 파일이 없어 실행하지 않았습니다. 대시보드의 연결 버튼으로 설치 · 로그인하세요.";
                    return;
                }
                if (await RegisteredPost(origin, path, "start") == null) return;
                // C# 5 (Windows 기본 csc) 는 catch 안의 await 를 허용하지 않는다: 결과만 표시하고 밖에서 보낸다
                string answer = null;
                bool limit = false;
                string failure = null;
                try {
                    Render(label + " 실행 중… 최대 10분", false);
                    answer = await Task.Run(() => driver.Ask(exe, item, registration.Token));
                    if (driver.Id == "claude" || driver.Id == "codex") nextCatalogRefreshUtc = DateTime.MinValue;
                } catch (SubscriptionLimit) { limit = true; }
                catch (ToolBlocked) { failure = "tool_blocked"; }
                catch (ChatGptLoginRequired) { failure = "chatgpt_login"; }
                catch (TimeoutException) { failure = "timeout"; }
                catch (AnswerTooLong) { failure = "too_long"; }
                catch (UnreadableAnswer) { failure = "bad_format"; }
                catch (InvalidDataException) { failure = "empty_response"; }
                catch (System.ComponentModel.Win32Exception) { failure = "cli_start"; }
                catch { failure = "cli_failed"; }
                if (token == null) { message = RevokedMessage; return; }
                if (limit) {
                    var next = await RegisteredPost(origin, path, "quota");
                    message = label + " 사용 한도에 도달했습니다.";
                    if (next == null || !Regex.IsMatch(next.job ?? "", "^[a-f0-9]{32}$")) return;
                    item = await RegisteredPost(origin, "jobs");
                    if (item == null || item.job != next.job || item.kind != "ask" || String.IsNullOrWhiteSpace(item.prompt)) return;
                    driver = Drivers.Get(item.provider);
                    if (driver == null || (driver.Id == "agy" && !item.agy_allowed)) return;
                    Render(message + " " + driver.Label + "로 이어갑니다.", false);
                    continue;
                }
                if (failure != null) {
                    if (failure == "cli_start") Cli.Forget(driver.Id);
                    await RegisteredPost(origin, path, "failed", reason: failure);
                    message = failure == "timeout" ? label + "가 10분 안에 답을 마치지 못했습니다. 대시보드에서 다시 시도하거나 노력 정도를 낮춰 보세요." :
                              failure == "too_long" ? label + " 답이 너무 길어 보내지 못했습니다. 대시보드에서 다시 시도하세요." :
                              label + " 답변을 받지 못했습니다. 대시보드의 내 AI 연결에서 로그인 상태를 확인하세요.";
                    return;
                }
                bool share = answer != null && (trusted || Review("결과 공유 검토 · " + item.email, answer, origin + " 대시보드로 보내기"));
                string action = answer == null ? "failed" : share ? "complete" : "withheld";
                if (await RegisteredPost(origin, path, action, share ? answer : "") == null) return;
                message = share ? "결과를 공유했습니다." : "답변을 전송하지 않았습니다.";
                return;
            }
        } catch { message = "처리하지 못했습니다. 재시도 전 대시보드에서 상태를 확인하세요."; }
        finally { busy = false; Render(message, false); }
    }

    async Task<string> ThumbnailJob(string origin, Reply item) {
        string path = "jobs/" + item.job;
        bool trusted = item.CanUseAxConsent(false);
        if (!trusted) {
            RestoreWindow();
            if (!Review("Gemini 대표 이미지 · " + item.email, origin + "\n개인 Gemini 구독으로 대표 이미지 한 장을 만듭니다.\n\n" +
                        item.prompt, "이미지 생성 실행")) {
                await RegisteredPost(origin, path, "decline");
                return "이미지 생성을 취소했습니다.";
            }
        }
        string exe = FindOrPick("agy", "Gemini");
        if (exe == null) {
            await RegisteredPost(origin, path, "decline");
            return "공식 Antigravity CLI를 확인하세요.";
        }
        if (await RegisteredPost(origin, path, "start") == null) return RevokedMessage;
        string image = null;
        string failure = null;
        bool quota = false;
        try {
            Render("내 Gemini로 대표 이미지 생성 중…", false);
            image = await Task.Run(() => AgyThumbnail.Make(exe, item, registration.Token));
        } catch (SubscriptionLimit) { quota = true; }
        catch (ToolBlocked) { failure = "tool_blocked"; }
        catch (TimeoutException) { failure = "timeout"; }
        catch (InvalidDataException) { failure = "bad_format"; }
        catch { failure = "cli_failed"; }
        if (token == null) return RevokedMessage;
        if (quota || failure != null) {
            await RegisteredPost(origin, path, quota ? "quota" : "failed", reason: failure);
            return quota ? "개인 Gemini 이미지 한도에 도달했습니다." : "이미지를 생성하지 못했습니다.";
        }
        if (!trusted && !Review("대표 이미지 미리보기 전송", "생성한 이미지 한 장을 요청한 대시보드에 미리보기로 보냅니다.", "미리보기 보내기")) {
            await RegisteredPost(origin, path, "withheld");
            return "이미지를 보내지 않았습니다.";
        }
        if (await RegisteredPost(origin, path, "complete", image: image) == null) return RevokedMessage;
        return "대표 이미지 미리보기를 보냈습니다.";
    }

    // 방금 이 PC에서 로그인한 구독 · 3분 이내 · 고정 확인 질문일 때만 승인 창 없이 실행한다. 한 번 쓰면 해제한다.
    bool AutoAllowed(Reply item) {
        bool ok = item.auto && autoProvider != null && autoProvider == (item.provider ?? "codex") &&
            DateTime.UtcNow < autoUntil && AutoPrompt.IsMatch(item.prompt ?? "");
        autoProvider = null;
        return ok;
    }

    void ArmAuto(string provider) {
        if (token == null) return;
        autoProvider = provider;
        autoUntil = DateTime.UtcNow.AddMinutes(3);
        autoNext = true;
    }

    // Connect 0.10.0: 창을 앞으로 띄우고 트레이 알림으로도 알린다. 상태 문구는 10분 동안 주기 확인이 지우지 않는다.
    void Note(string text, bool online) {
        lastNote = text + "  (" + DateTime.Now.ToString("HH:mm") + ")";
        lastNoteUntil = DateTime.UtcNow.AddMinutes(10);
        tray.ShowBalloonTip(5000, Product, text, ToolTipIcon.Info);
        if (!busy) Render(text, online);
    }

    // Connect 0.9 「Claude 연결」 · 「GPT 연결(PC)」: the unmodified official CLI signs in through the provider's own
    // browser page. This app never sees the password or token; it only reads the official status command afterwards.
    async Task<string> AccountJob(string origin, Reply item, IProviderDriver driver) {
        string path = "jobs/" + item.job;
        string name = driver.Id;
        string label = driver.Label;
        if (item.kind == "status") {
            if (await RegisteredPost(origin, path, "start") == null) return "기기 등록을 확인하세요.";
            await SendAccounts(origin);
            return "AI 계정 상태를 대시보드에 보냈습니다.";
        }
        RestoreWindow();
        string exe = Cli.Find(name);
        if (exe == null) {
            // 아직 시작 전(pending)이라 failed 대신 decline 으로 끝낸다. 설치 여부는 accounts 보고로 대시보드에 보인다.
            await RegisteredPost(origin, path, "decline");
            await SendAccounts(origin);
            if (token == null) return RevokedMessage;
            MessageBox.Show(this, label + "을 찾지 못했습니다. 대시보드의 설치 버튼을 확인하세요.", Text);
            return label + " 실행 파일이 없습니다.";
        }
        Render(label + " 로그인 상태 확인 중…", false);
        var before = await Task.Run(() => driver.Status(registration.Token));
        if (before.logged_in) {
            await RegisteredPost(origin, path, "start");
            return await LoginResult(origin, path, name, label, true);
        }
        return await driver.Login(this, origin, path, exe, item);
    }

    // 로그인 뒤 공식 상태 명령으로 확인하고 대시보드에 보고한다. 로그인이 확인되면 서버가 응답 확인을 바로 이어 보낸다.
    async Task<string> LoginResult(string origin, string path, string name, string label, bool tried) {
        var after = await SendAccounts(origin);
        AccountItem mine = null;
        if (after != null) foreach (var a in after) if (a.provider == name) mine = a;
        if (mine != null && mine.logged_in) {
            ArmAuto(name);
            return label + " 로그인 확인" + (mine.account.Length > 0 ? " · " + mine.account : "") + " · 응답 확인을 이어서 진행합니다.";
        }
        try { await RegisteredPost(origin, path, "failed"); } catch (HttpRequestException) { } // 계정 보고로 이미 끝난 경우
        return tried ? label + " 로그인 상태를 확인하지 못했습니다. 대시보드에서 다시 연결하세요."
                     : label + " 로그인이 끝나지 않았습니다. 대시보드에서 다시 연결을 누르세요.";
    }

    // Connect 0.10.0 「GPT 연결」: 수정하지 않은 공식 Codex 의 app-server(JSON-RPC, 표준 입출력)로 ChatGPT 기기 코드
    // 로그인을 시작한다. OpenAI 로그인 주소와 기기 코드만 대시보드에 보여 주고, 사용자가 OpenAI 페이지에서 코드를 입력해
    // 승인하면 Codex 가 이 PC에 로그인 정보를 저장한다. 비밀번호 · 토큰은 이 앱과 서버를 거치지 않는다.
    internal async Task<string> CodexDeviceLogin(string origin, string path, string exe, string label, Reply item) {
        if (await RegisteredPost(origin, path, "start") == null) return "기기 등록을 확인하세요.";
        Render("GPT 로그인 준비 중…", false);
        CodexServer.Login login = null;
        CodexServer rpc = null;
        try {
            rpc = await Task.Run(() => {
                var s = new CodexServer(exe);
                try { s.Initialize(); login = s.StartDeviceLogin(); }
                catch { s.Dispose(); throw; }
                return s;
            });
        } catch { rpc = null; }
        if (token == null) { if (rpc != null) rpc.Dispose(); return RevokedMessage; }
        if (rpc == null || login == null) {
            if (rpc != null) rpc.Dispose();
            // 이전 Codex(app-server 기기 코드 미지원): 0.9 방식대로 이 PC에 공식 로그인 창을 연다
            if (!Confirm(label + " 로그인 창을 열까요?\n\n" + item.email + " 의 대시보드에서 요청했습니다.\n" +
                    "검은 창과 브라우저가 열리면 ChatGPT 계정으로 로그인하세요.\n" +
                    "비밀번호와 로그인 토큰은 이 PC 밖으로 보내지 않습니다.")) {
                try { await RegisteredPost(origin, path, "failed"); } catch (HttpRequestException) { }
                return "로그인을 취소했습니다.";
            }
            Render(label + " 로그인 창에서 로그인을 마치세요… (최대 9분)", false);
            bool done = await Task.Run(() => Accounts.Login(exe, false, registration.Token));
            return await LoginResult(origin, path, "codex", label, done);
        }
        tray.ShowBalloonTip(5000, Product, "대시보드에 표시된 코드로 ChatGPT 로그인을 진행하세요.", ToolTipIcon.Info);
        Render("GPT 로그인 · 대시보드에 표시된 코드로 ChatGPT에 로그인하세요… (최대 9분)", false);
        bool ok = false;
        try {
            await RegisteredPost(origin, path + "/login", "url", login.Url);
            await RegisteredPost(origin, path + "/login", "usercode", login.UserCode);
            DateTime until = DateTime.UtcNow.AddMinutes(9);
            int misses = 0; // 대시보드에서 취소하면 409 → 세 번 연속 실패면 멈춘다
            string id = login.Id;
            CodexServer live = rpc;
            while (token != null && DateTime.UtcNow < until && misses < 3) {
                bool? result = await Task.Run(() => live.WaitLogin(id, 3000));
                if (result != null) { ok = result.Value; break; }
                Reply step = null;
                try { step = await RegisteredPost(origin, path + "/login", "wait"); misses = 0; }
                catch (HttpRequestException) { misses++; continue; }
                if (step == null) break;
            }
        } catch (HttpRequestException) {
        } catch (InvalidDataException) {
        } finally {
            if (!ok) rpc.Cancel(login.Id);
            rpc.Dispose();
        }
        if (token == null) return RevokedMessage;
        Render("GPT 로그인 확인 중…", false);
        return await LoginResult(origin, path, "codex", label, ok);
    }

    // Connect 0.9.1 · T3 Code 와 같은 방식: 수정하지 않은 공식 `claude auth login --claudeai` 를 창 없이 실행하고
    // CLI 가 출력한 claude.ai 로그인 주소를 대시보드에 보여 준다. 사용자가 그 페이지의 1회용 코드를 대시보드에 붙여 넣으면
    // 받아서 CLI 의 표준 입력으로만 넘긴다. 로그인 토큰은 CLI 가 이 PC에 저장하고 밖으로 보내지 않는다.
    internal async Task<string> ClaudeCodeLogin(string origin, string path, string exe, string label, bool google = false) {
        if (await RegisteredPost(origin, path, "start") == null) return "기기 등록을 확인하세요.";
        tray.ShowBalloonTip(5000, Product, "대시보드에서 " + label + " 로그인을 진행하세요.", ToolTipIcon.Info);
        Render(label + " 로그인 · 대시보드에서 코드를 붙여 넣으세요… (최대 9분)", false);
        System.Diagnostics.Process process = null;
        var url = new TaskCompletionSource<string>();
        try { process = ClaudeLogin.Start(exe, delegate(string line) { string u = google ? AgyDriver.Url(line) : ClaudeLogin.Url(line); if (u != null) url.TrySetResult(u); }, google); }
        catch { process = null; }
        if (process == null) { await RegisteredPost(origin, path, "failed"); return label + " 로그인을 시작하지 못했습니다."; }
        bool ok = false;
        var cancelLogin = registration.Token.Register(() => Drivers.StopTree(process));
        try {
            var first = await Task.WhenAny(url.Task, Task.Delay(60000, registration.Token));
            if (token == null) return RevokedMessage;
            if (first != url.Task) { await RegisteredPost(origin, path, "failed"); return label + " 로그인 주소를 보여 주지 않았습니다. 다시 시도하세요."; }
            await RegisteredPost(origin, path + "/login", "url", url.Task.Result);
            DateTime until = DateTime.UtcNow.AddMinutes(9);
            string code = null;
            int misses = 0; // 대시보드에서 취소하면 409 → 세 번 연속 실패면 멈춘다
            while (code == null && !process.HasExited && DateTime.UtcNow < until && misses < 3) {
                await Task.Delay(2000);
                Reply step = null;
                try { step = await RegisteredPost(origin, path + "/login", "code"); misses = 0; }
                catch (HttpRequestException) { misses++; continue; }
                if (step == null) break;
                if (!String.IsNullOrEmpty(step.code)) code = step.code;
            }
            if (token == null) return RevokedMessage;
            if (!String.IsNullOrEmpty(code) && (code.Length > 2048 || Regex.IsMatch(code, @"\s|\p{Cc}"))) code = null;
            if (code == null) { await RegisteredPost(origin, path, "failed"); return "로그인 시간이 지났습니다. 대시보드에서 다시 연결하세요."; }
            Render(label + " 로그인 확인 중…", false);
            process.StandardInput.WriteLine(code);
            process.StandardInput.Flush();
            ok = await Task.Run(() => process.WaitForExit(90000)) && process.ExitCode == 0;
        } catch (HttpRequestException) {
        } finally {
            cancelLogin.Dispose();
            Drivers.StopTree(process);
            process.Dispose();
        }
        if (token == null) return RevokedMessage;
        string result = await LoginResult(origin, path, google ? "agy" : "claude", label, ok);
        return autoNext || ok ? result : "코드가 맞지 않거나 만료되었습니다. 대시보드에서 다시 연결하세요.";
    }

    DateTime nextCatalogRefreshUtc;
    bool refreshingCatalogs;

    async Task RefreshCatalogs(string origin) {
        refreshingCatalogs = true;
        nextCatalogRefreshUtc = DateTime.UtcNow.AddMinutes(15);
        var ct = registration.Token;
        try {
            var pending = new List<Task<AccountItem>>();
            pending.Add(Task.Run(() => Drivers.Get("codex").Status(ct), ct));
            pending.Add(Task.Run(() => Drivers.Get("claude").Status(ct), ct));
            if (agyAllowed) pending.Add(Task.Run(() => Drivers.Get("agy").Status(ct), ct));
            var items = await Task.WhenAll(pending);
            if (!ct.IsCancellationRequested && !hasPendingJob && token != null)
                await RegisteredPost(origin, "accounts", accounts: new AccountReport { items = items, refresh_only = true });
        } catch { }
        finally { refreshingCatalogs = false; }
    }

    async Task<AccountItem[]> SendAccounts(string origin) {
        if (token == null) return null;
        var ct = registration.Token;
        var items = await Task.Run(() => {
            var results = new List<AccountItem>();
            foreach (var driver in Drivers.All) {
                ct.ThrowIfCancellationRequested();
                if (driver.Id != "agy" || agyAllowed) results.Add(driver.Status(ct));
            }
            return results.ToArray();
        });
        try { if (await RegisteredPost(origin, "accounts", accounts: new AccountReport { items = items }) == null) return null; }
        catch { return null; }
        return items;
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
    // Connect 0.10.0: auto = 이 PC에서 방금 로그인한 구독의 자동 응답 확인(고정 질문 · 확인 코드만 답함). 승인 창 없이 실행.
    async Task<string> VerifyJob(string origin, Reply item, IProviderDriver driver, bool auto) {
        string path = "jobs/" + item.job;
        string name = driver.Label;
        if (!auto && !Review(name + " 응답 확인 · " + item.email, origin +
                "\n대시보드에서 요청한 연결 확인입니다. 아래 짧은 질문을 한 번 보내고 답변이 오는지 확인합니다." +
                "\n개인 구독 사용량이 아주 조금 차감될 수 있습니다.\n" +
                (driver.Id != "codex" ? "이 PC의 " + name + "로 확인합니다 (" + Choice(item) + ")"
                        : "이 PC의 Codex에서 계정 기본 모델과 추론 설정으로 연결을 확인합니다.") +
                "\n\n" + item.prompt, "확인 실행")) {
            await RegisteredPost(origin, path, "decline");
            return "응답 확인을 거절했습니다.";
        }
        string exe = auto ? driver.Find() : FindOrPick(driver.Id, name);
        if (exe == null) {
            await RegisteredPost(origin, path, "decline");
            return "실행 파일을 찾지 못해 확인하지 않았습니다.";
        }
        if (await RegisteredPost(origin, path, "start") == null) return "기기 등록을 확인하세요.";
        Render(name + " 응답 확인 중… 최대 2분", false);
        string answer = null;
        bool limit = false;
        string reason = null;
        try {
            answer = await Task.Run(() => driver.Ask(exe, item, registration.Token));
        } catch (SubscriptionLimit) { limit = true; }
        catch (ToolBlocked) { reason = "tool_blocked"; }
        catch (ChatGptLoginRequired) { reason = "chatgpt_login"; }
        catch (TimeoutException) { reason = "timeout"; }
        catch (AnswerTooLong) { reason = "too_long"; }
        catch (UnreadableAnswer) { reason = "bad_format"; }
        catch (InvalidDataException) { reason = "empty_response"; }
        catch (FileNotFoundException) { reason = "empty_response"; }
        catch (System.ComponentModel.Win32Exception) { reason = "cli_start"; }
        catch { reason = "cli_failed"; }
        if (token == null) return RevokedMessage;
        if (limit) {
            await RegisteredPost(origin, path, "quota");
            return name + " 사용 한도에 도달했습니다. 결과를 대시보드에 기록했습니다.";
        }
        if (reason != null || answer == null) {
            await RegisteredPost(origin, path, "failed", reason: reason ?? "empty_response");
            if (reason == "chatgpt_login") return "Codex의 ChatGPT 구독 로그인을 확인하세요.";
            if (reason == "timeout") return name + " 응답 확인 시간이 초과되었습니다.";
            return name + " 응답을 확인하지 못했습니다. 대시보드에 기록된 이유를 확인하세요.";
        }
        if (answer.Length > 500) answer = answer.Substring(0, 500);
        var result = await RegisteredPost(origin, path, "complete", answer);
        if (result == null) return "기기 등록을 확인하세요.";
        if (result.check_ok == false) return "답변을 받았지만 확인 코드가 일치하지 않았습니다.";
        await SendAccounts(origin);
        if (token == null) return RevokedMessage;
        if (auto && result.check_ok == true)
            tray.ShowBalloonTip(5000, Product, name + " 연결 완료 · 응답을 확인했습니다.", ToolTipIcon.Info);
        return result.check_ok == true ? name + " 응답을 확인했습니다." : name + " 답변을 받았습니다. 대시보드에서 결과를 확인하세요.";
    }

    [STAThread]
    public static void Main(string[] args) {
        if (args.Length == 1 && args[0] == "--rdax-image-hook") { AgyThumbnail.RunHook(); return; }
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

    async Task SelfUpdate() {
        RestoreWindow();
        if (token == null) { Note("이 PC를 먼저 연결하세요.", false); return; }
        for (int i = 0; i < 30 && busy; i++) await Task.Delay(500);
        if (busy) { Note("다른 요청이 끝난 뒤 다시 업데이트를 확인하세요.", online); return; }
        await InstallUpdate(true);
    }

    async Task InstallUpdate(bool manual) {
        if (busy || token == null || exiting) return;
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
            var info = await RegisteredPost(origin, "update");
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
            var latestPing = await RegisteredPost(origin, "ping");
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
            UpdateLog(ex);
            message = "서버가 업데이트 요청을 처리하지 못했습니다 (HTTP " + (int)ex.Status +
                "). 관리자에게 업데이트 주소를 확인해 주세요.";
        } catch (FileNotFoundException ex) {
            UpdateLog(ex);
            message = ".NET Framework 4.8 컴파일러를 찾지 못했습니다. 대시보드에서 설치 파일을 받으세요.";
        } catch (InvalidDataException ex) {
            UpdateLog(ex);
            message = "서버의 버전 또는 설치 파일이 일치하지 않아 업데이트를 보류했습니다.";
        } catch (TaskCanceledException ex) {
            UpdateLog(ex);
            message = "다운로드 시간이 초과됐습니다. 연결을 확인하세요.";
        } catch (HttpRequestException ex) {
            UpdateLog(ex);
            message = "업데이트 서버에 연결하지 못했습니다. 네트워크를 확인하세요.";
        } catch (UnauthorizedAccessException ex) {
            UpdateLog(ex);
            message = "설치 폴더에 쓸 수 없습니다. Windows 권한을 확인하세요.";
        } catch (InvalidOperationException ex) {
            UpdateLog(ex);
            message = "설치 파일을 준비하지 못했습니다. 서버의 Connect 패키지를 확인하세요.";
        } catch (IOException ex) {
            UpdateLog(ex);
            message = "설치 파일을 교체하지 못했습니다. 앱 또는 설치 폴더를 확인하세요.";
        } catch (Exception ex) {
            UpdateLog(ex);
            message = "업데이트 중 오류가 발생했습니다. 현재 설치 상태를 확인하세요.";
        }
        finally {
            if (work != null) try { Directory.Delete(work, true); } catch { }
            busy = false;
            if (!exiting) {
                updateMessage = message;
                if (manual) Note(message, online);
                else Render(state.Text, online);
            }
        }
    }

    void UpdateLog(Exception ex) {
        try {
            string text = DateTime.Now.ToString("s") + " v" + DeviceApi.Version + " " + ex.GetType().Name + ": " + ex.Message;
            if (text.Length > 4000) text = text.Substring(0, 4000);
            File.AppendAllText(Path.Combine(directory, "update.log"), text + Environment.NewLine, Encoding.UTF8);
        } catch { }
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
internal static class RegistrationFiles {
    public static bool Reset(string directory) {
        bool cleared = true;
        foreach (string name in new[] { "device.bin", "server.txt", "cli.txt", "trust-ax.bin" }) {
            try { File.Delete(Path.Combine(directory, name)); }
            catch (DirectoryNotFoundException) { }
            catch (IOException) { cleared = false; }
            catch (UnauthorizedAccessException) { cleared = false; }
        }
        return cleared;
    }
}

internal sealed class SubscriptionLimit : Exception {}
internal sealed class ChatGptLoginRequired : Exception {}
// 0.10.5: AX 작업 답이 서버가 받는 한도(6만 자)를 넘었다. 잘라 보내면 JSON 이 깨지므로 이유를 알려 다시 요청하게 한다.
internal sealed class AnswerTooLong : Exception {}
// 0.12.3: 답은 왔지만 형식을 읽지 못했다 (빈 답과 구분한다). 답 내용은 남기지 않는다.
internal sealed class UnreadableAnswer : Exception {}

internal static class LocalCodex {
    internal static readonly string[] Env = { "CODEX_HOME" };
    // 0.10.5: 과제 단계(AX) 작업은 계획 · 전략처럼 긴 구조화 답을 만든다. 응답 확인(2분 · 짧은 답)과 한도를 나눈다.
    internal const int AxTimeout = 600000;   // 10분 (서버는 시작 후 15분까지 작업을 유지한다)
    internal const int AxAnswerMax = 60000;  // 서버 Decision.answer 한도와 같다
    internal const int CheckTimeout = 120000;
    internal const int CheckAnswerMax = 8000;

    [DataContract]
    sealed class EventItem {
        [DataMember] public string type;
        [DataMember] public string text;
        [DataMember] public string message;
    }

    [DataContract]
    sealed class Event {
        [DataMember] public string type;
        [DataMember] public EventItem item;
        [DataMember] public EventItem msg;
    }

    // answer.txt 가 비었을 때 `exec --json` 이벤트의 마지막 agent_message 를 답으로 쓴다 (새 · 이전 이벤트 형식 모두).
    public static string LastMessage(string events) {
        string last = "";
        foreach (string raw in (events ?? "").Split(new char[] { '\n' }, StringSplitOptions.None)) {
            string line = raw.Trim();
            if (line.Length == 0 || line[0] != '{' || !line.Contains("agent_message")) continue;
            try {
                using (var stream = new MemoryStream(Encoding.UTF8.GetBytes(line))) {
                    var ev = (Event)new DataContractJsonSerializer(typeof(Event)).ReadObject(stream);
                    if (ev == null) continue;
                    if (ev.item != null && ev.item.type == "agent_message" && !String.IsNullOrEmpty(ev.item.text)) last = ev.item.text;
                    else if (ev.msg != null && ev.msg.type == "agent_message" && !String.IsNullOrEmpty(ev.msg.message)) last = ev.msg.message;
                }
            } catch (SerializationException) { }
        }
        return last.Trim();
    }

    internal static void Stop(System.Diagnostics.Process process) {
        try { if (process != null && !process.HasExited) process.Kill(); }
        catch (InvalidOperationException) { }
        catch (System.ComponentModel.Win32Exception) { }
    }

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

    internal static string Invoke(string exe, string cwd, string args, string input, int timeout, bool outputOnly = false, string[] extraEnv = null, bool anyExit = false, CancellationToken cancel = default(CancellationToken)) {
        cancel.ThrowIfCancellationRequested();
        var start = new System.Diagnostics.ProcessStartInfo(exe, args) {
            WorkingDirectory = cwd, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            // 0.12.3: 공식 CLI 는 UTF-8 로 쓴다. 정하지 않으면 Windows 한글판이 CP949 로 읽어 답이 깨지거나 비어 보인다.
            StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
        };
        Drivers.EnvironmentFor(start, extraEnv);
        using (var process = System.Diagnostics.Process.Start(start))
        using (cancel.Register(() => Stop(process))) {
            var output = process.StandardOutput.ReadToEndAsync();
            var errors = process.StandardError.ReadToEndAsync();
            try {
                if (input != null) {
                    var bytes = Encoding.UTF8.GetBytes(input);
                    process.StandardInput.BaseStream.Write(bytes, 0, bytes.Length);
                }
                process.StandardInput.Close();
                if (!process.WaitForExit(timeout)) throw new TimeoutException();
                cancel.ThrowIfCancellationRequested();
                if (process.ExitCode != 0 && !anyExit) {
                    if (input != null && LimitReached(output.Result)) throw new SubscriptionLimit();
                    throw new InvalidOperationException();
                }
                return outputOnly ? output.Result : output.Result + "\n" + errors.Result;
            } finally {
                Stop(process);
            }
        }
    }

    public static string Run(string exe, string question, string model = "", string effort = "", CancellationToken cancel = default(CancellationToken),
                             int timeout = CheckTimeout, int maxAnswer = CheckAnswerMax) {
        string cwd = Path.Combine(Path.GetTempPath(), "rdax-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(cwd);
        try {
            string login = Invoke(exe, cwd, "login status", null, 10000, extraEnv: Env, anyExit: true, cancel: cancel);
            if (!Regex.IsMatch(login, @"(?im)^Logged in using ChatGPT\s*$")) throw new ChatGptLoginRequired();
            string choice = (model.Length > 0 ? "-m " + model + " " : "") +
                (effort.Length > 0 ? "-c model_reasoning_effort=" + effort + " " : ""); // 서버는 그 모델이 알린 값만 보낸다
            string events = Invoke(exe, cwd, "exec --json --ephemeral --ignore-user-config --ignore-rules --skip-git-repo-check " +
                "--sandbox read-only --disable shell_tool --disable hooks --disable multi_agent " +
                "-c forced_login_method=chatgpt -c web_search=disabled -c project_doc_max_bytes=0 " + choice +
                "-o answer.txt -", "Answer only the following question in plain text. Do not use tools or files.\n" + question, timeout, extraEnv: Env, cancel: cancel);
            string file = Path.Combine(cwd, "answer.txt");
            string answer = File.Exists(file) ? File.ReadAllText(file, Encoding.UTF8).Trim() : "";
            if (answer.Length == 0) answer = LastMessage(events);
            if (answer.Length == 0 && events.Contains("\"agent_message\"")) throw new UnreadableAnswer();
            if (answer.Length == 0 || answer.IndexOf('\0') >= 0) throw new InvalidDataException();
            if (answer.Length > maxAnswer) throw new AnswerTooLong();
            return answer;
        } finally {
            try { Directory.Delete(cwd, true); } catch (IOException) { }
        }
    }
}

// Claude Code runs in print mode for user-approved requests only: no tools, no MCP, no saved session.
internal static class LocalClaude {
    internal static readonly string[] Env = { "HOMEDRIVE", "HOMEPATH", "USERNAME", "PATHEXT", "ProgramFiles",
        "ProgramFiles(x86)", "CLAUDE_CODE_GIT_BASH_PATH", "CLAUDE_CONFIG_DIR" };

    public static string Run(string exe, string question, string model, string effort, int timeout, CancellationToken cancel = default(CancellationToken),
                             int maxAnswer = LocalCodex.CheckAnswerMax) {
        string cwd = Path.Combine(Path.GetTempPath(), "rdax-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(cwd);
        try {
            var account = Accounts.Claude(exe);
            if (!account.logged_in) throw new InvalidOperationException();
            string events = LocalCodex.Invoke(exe, cwd,
                "-p --verbose --output-format stream-json" + (model.Length > 0 ? " --model " + model : "") +
                (effort.Length > 0 ? " --effort " + effort : "") +
                " --tools \"\" --strict-mcp-config --no-session-persistence",
                "Answer only the following request in plain text. Do not use tools or files.\n" + question,
                timeout, true, Env, cancel: cancel);
            string answer = "";
            bool unreadable = false;
            var windows = new Dictionary<string, UsageItem>();
            foreach (var line in events.Split('\n')) {
                var ev = ClaudeUsage.Parse(line.Trim());
                if (ev == null) { unreadable |= line.Trim().Length > 0; continue; }
                if (ev.type == "result") answer = (ev.result ?? "").Trim();
                if (ev.type == "rate_limit_event") foreach (var w in ClaudeUsage.Windows(ev.rate_limit_info)) windows[w.window] = w;
            }
            if (windows.Count > 0) ClaudeUsage.Remember(account.account, new List<UsageItem>(windows.Values).ToArray());
            if (answer.Length == 0 && unreadable) throw new UnreadableAnswer();
            if (answer.Length == 0 || answer.IndexOf('\0') >= 0) throw new InvalidDataException();
            if (answer.Length > maxAnswer) {
                // 응답 확인은 앞부분만 보면 된다(이전 동작). 과제 단계 답은 자르면 구조가 깨지므로 이유를 알린다.
                if (maxAnswer > LocalCodex.CheckAnswerMax) throw new AnswerTooLong();
                answer = answer.Substring(0, maxAnswer);
            }
            return answer;
        } finally {
            try { Directory.Delete(cwd, true); } catch (IOException) { }
        }
    }
}

// Finds the official CLI on this PC: a path the user picked before, then the official install folders and PATH.
internal static class Cli {
    static string Store {
        get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "RD-AX Connect", "cli.txt"); }
    }

    static bool Usable(string path, string name) {
        try {
            return !String.IsNullOrEmpty(path) && File.Exists(path) && !new Uri(path).IsUnc &&
                String.Equals(Path.GetFileName(path), name + ".exe", StringComparison.OrdinalIgnoreCase);
        } catch { return false; }
    }

    static string Saved(string name) {
        try {
            foreach (var line in File.ReadAllLines(Store))
                if (line.StartsWith(name + "=")) return line.Substring(name.Length + 1);
        } catch { }
        return null;
    }

    public static string Find(string name) {
        if (InstallSpec.Blocked(name)) return null;
        string saved = Saved(name);
        if (Usable(saved, name)) return saved;
        return Discover(name);
    }
    public static string Discover(string name) {
        string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        var dirs = new System.Collections.Generic.List<string> {
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".local", "bin"),
            Path.Combine(local, "Programs", name),
            Path.Combine(local, "Microsoft", "WinGet", "Links")
        };
        if (name == "codex") dirs.Insert(0, Path.Combine(local, "Programs", "OpenAI", "Codex", "bin"));
        if (name == "agy") dirs.Insert(0, Path.Combine(local, "agy", "bin"));
        if (name == "codex") {
            // Connect 0.10.0: npm 전역 설치(npm i -g @openai/codex)는 PATH 에 codex.cmd 만 두고
            // 실제 codex.exe 는 node_modules 아래 플랫폼 패키지에 있다
            string npm = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "npm", "node_modules", "@openai");
            foreach (var arch in new [] { new [] { "codex-win32-x64", "x86_64-pc-windows-msvc" }, new [] { "codex-win32-arm64", "aarch64-pc-windows-msvc" } }) {
                dirs.Add(Path.Combine(npm, "codex", "node_modules", "@openai", arch[0], "vendor", arch[1], "bin"));
                dirs.Add(Path.Combine(npm, arch[0], "vendor", arch[1], "bin"));
                dirs.Add(Path.Combine(npm, "codex", "vendor", arch[1], "bin"));
                dirs.Add(Path.Combine(npm, "codex", "vendor", arch[1], "codex"));
            }
        }
        dirs.AddRange((Environment.GetEnvironmentVariable("PATH") ?? "").Split(';'));
        foreach (var dir in dirs) {
            try {
                if (String.IsNullOrWhiteSpace(dir)) continue;
                string path = Path.Combine(Environment.ExpandEnvironmentVariables(dir.Trim().Trim('"')), name + ".exe");
                if (Usable(path, name)) return path;
            } catch { }
        }
        return null;
    }

    public static void Remember(string name, string path) {
        try {
            var lines = new System.Collections.Generic.List<string>();
            if (File.Exists(Store)) foreach (var l in File.ReadAllLines(Store)) if (!l.StartsWith(name + "=")) lines.Add(l);
            lines.Add(name + "=" + path);
            Directory.CreateDirectory(Path.GetDirectoryName(Store));
            File.WriteAllLines(Store, lines.ToArray());
        } catch { }
    }

    public static void Forget(string name) {
        try {
            if (!File.Exists(Store)) return;
            var lines = new System.Collections.Generic.List<string>();
            foreach (var l in File.ReadAllLines(Store)) if (!l.StartsWith(name + "=")) lines.Add(l);
            File.WriteAllLines(Store, lines.ToArray());
        } catch { }
    }
}

// Reads only the official status commands. Never opens credential files.
internal static class ClaudeLogin {
    static readonly Regex Link = new Regex(@"https://[^\s""'<>]+");
    static readonly Regex Host = new Regex(@"^(?:[a-z0-9-]+\.)*(?:claude\.ai|claude\.com|anthropic\.com)$");

    // Only an Anthropic https sign-in link the CLI printed; anything else is ignored.
    public static string Url(string line) {
        if (String.IsNullOrEmpty(line)) return null;
        var m = Link.Match(Regex.Replace(line, @"\x1b\[[0-9;?]*[A-Za-z]", ""));
        Uri uri;
        if (!m.Success || m.Value.Length > 4096 || !Uri.TryCreate(m.Value, UriKind.Absolute, out uri)) return null;
        return uri.Scheme == "https" && uri.UserInfo.Length == 0 && uri.IsDefaultPort &&
            Host.IsMatch(uri.Host.ToLowerInvariant()) ? m.Value : null;
    }

    public static System.Diagnostics.Process Start(string exe, Action<string> line, bool google = false) {
        var start = google ? AgyDriver.StartInfo(exe, "acp --login", Path.GetTempPath()) :
            new System.Diagnostics.ProcessStartInfo(exe, "auth login --claudeai") {
            UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8,
            WorkingDirectory = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile)
        };
        if (!google) Drivers.EnvironmentFor(start, LocalClaude.Env);
        start.EnvironmentVariables["BROWSER"] = "true"; // 브라우저 대신 주소만 출력 (대시보드에서 연다)
        var process = new System.Diagnostics.Process { StartInfo = start };
        process.OutputDataReceived += delegate(object sender, System.Diagnostics.DataReceivedEventArgs e) { line(e.Data); };
        process.ErrorDataReceived += delegate(object sender, System.Diagnostics.DataReceivedEventArgs e) { line(e.Data); };
        process.Start();
        process.BeginOutputReadLine();
        process.BeginErrorReadLine();
        return process;
    }
}

// Connect 0.10.0: the official Codex app-server (JSON-RPC over stdio) of the unmodified CLI. Used only for
// account/read (account e-mail and plan), model/list (0.10.4) and the ChatGPT device-code sign-in. Requests are fixed strings built here;
// nothing from the server is passed to Codex. Credential files are never opened by this app.
[DataContract]
internal sealed class RpcAccount {
    [DataMember] public string type;
    [DataMember] public string email;
    [DataMember] public string planType;
}

[DataContract]
internal sealed class RpcEffort {
    [DataMember] public string reasoningEffort;
}

[DataContract]
internal sealed class RpcModel {
    [DataMember] public string id;
    [DataMember] public string model;
    [DataMember] public string displayName;
    [DataMember] public bool hidden;
    [DataMember] public bool isDefault;
    [DataMember] public string defaultReasoningEffort;
    [DataMember] public RpcEffort[] supportedReasoningEfforts;
}

[DataContract]
internal sealed class RpcBody {
    [DataMember] public RpcLimits rateLimits;
    [DataMember] public RpcAccount account;
    [DataMember] public RpcModel[] data;
    [DataMember] public string nextCursor;
    [DataMember] public string type;
    [DataMember] public string loginId;
    [DataMember] public string verificationUrl;
    [DataMember] public string userCode;
    [DataMember] public bool success;
}

[DataContract]
internal sealed class RpcLimits {
    [DataMember] public RpcLimitWindow primary;
    [DataMember] public RpcLimitWindow secondary;
}

[DataContract]
internal sealed class RpcLimitWindow {
    [DataMember] public double? usedPercent;
    [DataMember] public int? windowDurationMins;
    [DataMember] public long? resetsAt;
}

[DataContract]
internal sealed class RpcMessage {
    [DataMember] public long? id;
    [DataMember] public string method;
    [DataMember] public RpcBody result;
    [DataMember(Name="params")] public RpcBody args;
}

internal sealed class CodexServer : IDisposable {
    internal sealed class Login {
        public string Id, Url, UserCode;
    }

    static readonly Regex OpenAiHost = new Regex(@"^(?:[a-z0-9-]+\.)*(?:openai\.com|chatgpt\.com)$");
    readonly System.Diagnostics.Process process;
    Task<string> reading;
    int next = 1;
    int maxLine = 65536;

    public CodexServer(string exe) {
        var start = new System.Diagnostics.ProcessStartInfo(exe, "app-server") {
            UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8,
            WorkingDirectory = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile)
        };
        Drivers.EnvironmentFor(start, LocalCodex.Env);
        process = new System.Diagnostics.Process { StartInfo = start };
        process.ErrorDataReceived += delegate { }; // 로그는 읽고 버린다 (버퍼가 차서 멈추지 않도록)
        process.Start();
        process.BeginErrorReadLine();
    }

    void Send(string json) {
        process.StandardInput.WriteLine(json);
        process.StandardInput.Flush();
    }

    // null = time out. A line that is not a message we understand is skipped.
    RpcMessage Read(int ms) {
        if (reading == null) reading = process.StandardOutput.ReadLineAsync();
        if (!reading.Wait(ms)) return null;
        string line = reading.Result;
        reading = null;
        if (line == null) throw new EndOfStreamException();
        if (line.Length > maxLine) return new RpcMessage();
        try {
            using (var stream = new MemoryStream(Encoding.UTF8.GetBytes(line)))
                return (RpcMessage)new DataContractJsonSerializer(typeof(RpcMessage)).ReadObject(stream) ?? new RpcMessage();
        } catch (SerializationException) { return new RpcMessage(); }
    }

    RpcMessage Call(string method, string args, int timeout) {
        int id = next++;
        Send("{\"id\":" + id + ",\"method\":\"" + method + "\",\"params\":" + args + "}");
        DateTime until = DateTime.UtcNow.AddMilliseconds(timeout);
        while (DateTime.UtcNow < until) {
            var m = Read(Math.Max(1, (int)(until - DateTime.UtcNow).TotalMilliseconds));
            if (m == null) break;
            if (m.id == id && m.method == null) return m;
        }
        throw new TimeoutException();
    }

    public void Initialize() {
        if (Call("initialize", "{\"clientInfo\":{\"name\":\"rdax_connect\",\"title\":\"RD-AX Connect\",\"version\":\"" +
                DeviceApi.Version + "\"},\"capabilities\":null}", 20000).result == null) throw new InvalidDataException();
        Send("{\"method\":\"initialized\"}");
    }

    public RpcAccount Account() {
        var m = Call("account/read", "{\"refreshToken\":false}", 20000);
        return m.result == null ? null : m.result.account;
    }

    public UsageItem[] Usage() {
        var result = Call("account/rateLimits/read", "null", 20000).result;
        var limits = result == null ? null : result.rateLimits;
        var list = new List<UsageItem>();
        if (limits != null) foreach (var w in new [] { limits.primary, limits.secondary }) {
            if (w == null || !w.usedPercent.HasValue) continue;
            string window = w.windowDurationMins == 300 ? "5h" : w.windowDurationMins == 10080 ? "weekly" : "";
            var item = SubscriptionUsage.Window(window, w.usedPercent.Value / 100, w.resetsAt);
            if (item != null) list.Add(item);
        }
        return list.ToArray();
    }

    // Connect 0.10.4: 이 ChatGPT 로그인으로 쓸 수 있는 모델. 숨김 모델은 빼고, 이름 · 노력 정도는 안전한 값만 남긴다.
    public ModelItem[] Models() {
        var list = new System.Collections.Generic.List<ModelItem>();
        string cursor = null;
        maxLine = 2 * 1024 * 1024; // 모델 설명이 길어 한 줄이 64KB 를 넘을 수 있다
        try {
            for (int page = 0; page < 4 && list.Count < 30; page++) {
                var r = Call("model/list", cursor == null ? "{\"limit\":50}" : "{\"limit\":50,\"cursor\":\"" + cursor + "\"}", 20000).result;
                if (r == null || r.data == null) break;
                foreach (var m in r.data) {
                    if (m == null || m.hidden || list.Count >= 30) continue;
                    string id = m.model ?? m.id ?? "";
                    if (!Regex.IsMatch(id, @"^[a-z0-9][a-z0-9.\-]{0,40}$") || list.Exists(x => x.id == id)) continue;
                    string label = Regex.Replace(m.displayName ?? "", @"[\x00-\x1f<>""\\]", "").Trim();
                    var efforts = new System.Collections.Generic.List<string>();
                    foreach (var e in m.supportedReasoningEfforts ?? new RpcEffort[0])
                        if (e != null && Regex.IsMatch(e.reasoningEffort ?? "", @"^(none|minimal|low|medium|high|xhigh|max)$") &&
                            !efforts.Contains(e.reasoningEffort)) efforts.Add(e.reasoningEffort);
                    string def = m.defaultReasoningEffort ?? "";
                    list.Add(new ModelItem { id = id, label = label.Length > 60 ? label.Substring(0, 60) : label,
                        efforts = efforts.ToArray(), default_effort = efforts.Contains(def) ? def : "", is_default = m.isDefault });
                }
                cursor = r.nextCursor;
                if (cursor == null || !Regex.IsMatch(cursor, @"^[A-Za-z0-9_=+/.:-]{1,512}$")) break;
            }
        } finally { maxLine = 65536; }
        return list.ToArray();
    }

    public Login StartDeviceLogin() {
        var r = Call("account/login/start", "{\"type\":\"chatgptDeviceCode\"}", 30000).result;
        if (r == null || r.type != "chatgptDeviceCode") return null;
        Uri uri;
        if (!Regex.IsMatch(r.loginId ?? "", @"^[A-Za-z0-9_-]{1,128}$") ||
            !Regex.IsMatch(r.userCode ?? "", @"^[A-Za-z0-9]{3,12}(?:-[A-Za-z0-9]{3,12}){0,3}$") ||
            !Uri.TryCreate(r.verificationUrl ?? "", UriKind.Absolute, out uri) || uri.Scheme != "https" ||
            uri.UserInfo.Length != 0 || !uri.IsDefaultPort || r.verificationUrl.Length > 2048 ||
            !OpenAiHost.IsMatch(uri.Host.ToLowerInvariant())) return null;
        return new Login { Id = r.loginId, Url = r.verificationUrl, UserCode = r.userCode };
    }

    // true/false = sign-in finished (success flag), null = still waiting after `ms`.
    public bool? WaitLogin(string id, int ms) {
        DateTime until = DateTime.UtcNow.AddMilliseconds(ms);
        try {
            while (DateTime.UtcNow < until) {
                var m = Read(Math.Max(1, (int)(until - DateTime.UtcNow).TotalMilliseconds));
                if (m == null) return null;
                if (m.method == "account/login/completed" && m.args != null && m.args.loginId == id) return m.args.success;
            }
        } catch { return false; } // Codex 가 끝났거나 읽을 수 없음
        return null;
    }

    public void Cancel(string id) {
        try { if (!process.HasExited) Send("{\"id\":" + (next++) + ",\"method\":\"account/login/cancel\",\"params\":{\"loginId\":\"" + id + "\"}}"); }
        catch { }
    }

    public static RpcAccount ReadAccount(string exe) {
        ModelItem[] models;
        UsageItem[] usage;
        return ReadAccount(exe, out models, out usage);
    }

    // 0.10.4: 같은 app-server 한 번으로 계정과 모델 목록을 함께 읽는다. 모델 목록을 못 읽으면 null(서버가 고정 목록 사용).
    public static RpcAccount ReadAccount(string exe, out ModelItem[] models, out UsageItem[] usage) {
        models = null;
        usage = null;
        try {
            using (var server = new CodexServer(exe)) {
                server.Initialize();
                var account = server.Account();
                if (account != null && account.type == "chatgpt") try { usage = server.Usage(); } catch { }
                try { models = server.Models(); } catch { models = null; }
                return account;
            }
        } catch { return null; }
    }

    public void Dispose() {
        try { process.StandardInput.Close(); } catch { }
        try { if (!process.WaitForExit(2000)) process.Kill(); } catch { }
        process.Dispose();
    }
}

internal static class Accounts {
    static string Field(string json, string key) {
        var m = Regex.Match(json ?? "", "\"" + key + "\"\\s*:\\s*\"([^\"]{1,254})\"");
        return m.Success ? m.Groups[1].Value : "";
    }

    static string Version(string exe, string cwd, string[] env) {
        try {
            var line = LocalCodex.Invoke(exe, cwd, "--version", null, 10000, true, env, true).Trim().Split('\n')[0].Trim();
            return line.Length > 40 ? line.Substring(0, 40) : line;
        } catch { return ""; }
    }

    public static AccountItem Claude(string exe) {
        var item = new AccountItem { provider = "claude", installed = exe != null };
        if (exe == null) return item;
        string cwd = Path.Combine(Path.GetTempPath(), "rdax-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(cwd);
        try {
            item.version = Version(exe, cwd, LocalClaude.Env);
            string json = LocalCodex.Invoke(exe, cwd, "auth status --json", null, 15000, true, LocalClaude.Env, true);
            item.logged_in = Regex.IsMatch(json, "\"loggedIn\"\\s*:\\s*true");
            item.method = Field(json, "authMethod");
            item.account = Field(json, "email");
            if (item.account.Length == 0) item.account = Field(json, "emailAddress");
            item.plan = Field(json, "subscriptionType");
        } catch { }
        finally { try { Directory.Delete(cwd, true); } catch (IOException) { } }
        return item;
    }

    public static AccountItem Codex(string exe) {
        var item = new AccountItem { provider = "codex", installed = exe != null };
        if (exe == null) return item;
        string cwd = Path.Combine(Path.GetTempPath(), "rdax-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(cwd);
        try {
            item.version = Version(exe, cwd, LocalCodex.Env);
            string text = LocalCodex.Invoke(exe, cwd, "login status", null, 10000, false, LocalCodex.Env, true);
            item.logged_in = Regex.IsMatch(text, @"(?im)^Logged in using ChatGPT\s*$");
            item.method = item.logged_in ? "chatgpt" : "";
            if (item.logged_in) {
                // Connect 0.10.0: 공식 app-server 의 account/read 로 ChatGPT 계정 이메일 · 요금제를 읽는다
                ModelItem[] models;
                UsageItem[] usage;
                var account = CodexServer.ReadAccount(exe, out models, out usage);
                item.usage = usage;
                if (models != null && models.Length > 0) item.models = models;
                if (account != null && account.type == "chatgpt") {
                    string email = account.email ?? "";
                    if (email.Length <= 254 && Regex.IsMatch(email, @"^[^@\s""]+@[^@\s""]+$")) item.account = email;
                    string plan = (account.planType ?? "").ToLowerInvariant();
                    if (Regex.IsMatch(plan, @"^[a-z0-9_]{1,40}$") && plan != "unknown") item.plan = plan.Replace('_', '-');
                }
            }
        } catch { }
        finally { try { Directory.Delete(cwd, true); } catch (IOException) { } }
        return item;
    }

    // Opens the provider's own sign-in in a visible console window and waits for it to finish.
    public static bool Login(string exe, bool claude, CancellationToken cancel = default(CancellationToken)) {
        cancel.ThrowIfCancellationRequested();
        var start = new System.Diagnostics.ProcessStartInfo(exe, claude ? "auth login --claudeai" : "login") {
            UseShellExecute = false, CreateNoWindow = false,
            WorkingDirectory = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile)
        };
        using (var process = System.Diagnostics.Process.Start(start))
        using (cancel.Register(() => LocalCodex.Stop(process))) {
            if (!process.WaitForExit(9 * 60 * 1000)) { try { process.Kill(); } catch { } return false; }
            return process.ExitCode == 0;
        }
    }
}

// Provider adapters. Process arguments come only from this binary; prompts travel on stdin.
[DataContract]
internal sealed class InstallPolicy {
    [DataMember] public bool agy;
    [DataMember] public bool codex;
    [DataMember] public bool claude;
    internal bool Allows(string id) {
        return id == "agy" ? agy : id == "codex" ? codex : id == "claude" && claude;
    }
}

internal interface IProviderDriver {
    string Id { get; }
    string Family { get; }
    string Label { get; }
    InstallSpec Install { get; }
    string Find();
    AccountItem Status(CancellationToken cancel);
    Task<string> Login(ConnectWindow form, string origin, string path, string exe, Reply job);
    string Ask(string exe, Reply job, CancellationToken cancel);
}

internal abstract class ProviderDriver : IProviderDriver {
    public abstract string Id { get; }
    public abstract string Family { get; }
    public abstract string Label { get; }
    public abstract InstallSpec Install { get; }
    public string Find() { return Cli.Find(Id); }
    public abstract AccountItem Status(CancellationToken cancel);
    public abstract Task<string> Login(ConnectWindow form, string origin, string path, string exe, Reply job);
    public abstract string Ask(string exe, Reply job, CancellationToken cancel);
}

internal sealed class CodexDriver : ProviderDriver {
    public override string Id { get { return "codex"; } }
    public override string Family { get { return "openai"; } }
    public override string Label { get { return "GPT"; } }
    public override InstallSpec Install { get { return new InstallSpec(Id, "chatgpt.com/codex", "OpenAI, L.L.C.", "0.100.0"); } }
    public override AccountItem Status(CancellationToken cancel) { return Accounts.Codex(Find()); }
    public override Task<string> Login(ConnectWindow form, string origin, string path, string exe, Reply job) {
        return form.CodexDeviceLogin(origin, path, exe, Label, job);
    }
    public override string Ask(string exe, Reply job, CancellationToken cancel) {
        if (job.check) return LocalCodex.Run(exe, job.prompt, cancel: cancel);
        return LocalCodex.Run(exe, job.prompt, ConnectWindow.SafeModel(job.model), ConnectWindow.SafeEffort(job.effort),
                              cancel, LocalCodex.AxTimeout, LocalCodex.AxAnswerMax);
    }
}

internal sealed class ClaudeDriver : ProviderDriver {
    public override string Id { get { return "claude"; } }
    public override string Family { get { return "claude"; } }
    public override string Label { get { return "Claude"; } }
    public override InstallSpec Install { get { return new InstallSpec(Id, "claude.ai", "Anthropic, PBC", "2.1.0"); } }
    public override AccountItem Status(CancellationToken cancel) {
        var exe = Find();
        var item = Accounts.Claude(exe);
        if (item.logged_in) {
            item.usage = ClaudeUsage.For(item.account);
            try { item.models = ClaudeCatalog.Read(exe, cancel); }
            catch (Exception) { cancel.ThrowIfCancellationRequested(); }
        }
        return item;
    }
    public override Task<string> Login(ConnectWindow form, string origin, string path, string exe, Reply job) {
        return form.ClaudeCodeLogin(origin, path, exe, Label);
    }
    public override string Ask(string exe, Reply job, CancellationToken cancel) {
        return LocalClaude.Run(exe, job.prompt, ConnectWindow.SafeModel(job.model), ConnectWindow.SafeEffort(job.effort),
                               job.check ? LocalCodex.CheckTimeout : LocalCodex.AxTimeout, cancel,
                               job.check ? LocalCodex.CheckAnswerMax : LocalCodex.AxAnswerMax);
    }
}

// Claude Agent SDK's supportedModels() reads the initialize response. No prompt or inference is sent.
internal static class ClaudeCatalog {
    [DataContract]
    sealed class Frame {
        [DataMember] public string type;
        [DataMember] public Frame response;
        [DataMember] public string subtype;
        [DataMember] public string request_id;
        [DataMember] public Entry[] models;
    }

    [DataContract]
    sealed class Entry {
        [DataMember] public string value;
        [DataMember] public string displayName;
        [DataMember] public string resolvedModel;
        [DataMember] public string[] supportedEffortLevels;
    }

    internal static ModelItem[] Parse(string line) {
        using (var bytes = new MemoryStream(Encoding.UTF8.GetBytes(line))) {
            var frame = (Frame)new DataContractJsonSerializer(typeof(Frame)).ReadObject(bytes);
            var result = frame.response;
            if (frame.type != "control_response" || result == null || result.subtype != "success" ||
                result.request_id != "rdax-models" || result.response == null) return null;
            var models = new List<ModelItem>();
            var seen = new HashSet<string>();
            foreach (var m in result.response.models ?? new Entry[0]) {
                if (m.value == "default" || ConnectWindow.SafeModel(m.value) == "" || !seen.Add(m.value)) continue;
                var efforts = new List<string>();
                foreach (var e in m.supportedEffortLevels ?? new string[0])
                    if (Regex.IsMatch(e ?? "", @"^(low|medium|high|xhigh|max)\z") && !efforts.Contains(e)) efforts.Add(e);
                string label = String.IsNullOrWhiteSpace(m.displayName) || m.displayName.Length > 60 ? m.value : m.displayName;
                string resolved = ConnectWindow.SafeModel(m.resolvedModel);
                if (resolved != "" && resolved != m.value && label.Length + resolved.Length <= 117)
                    label += " · " + resolved;
                models.Add(new ModelItem { id=m.value, label=label, efforts=efforts.ToArray() });
                if (models.Count == 30) break;
            }
            return models.ToArray();
        }
    }

    internal static ModelItem[] Read(string exe, CancellationToken cancel) {
        string cwd = Path.Combine(Path.GetTempPath(), "rdax-models-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(cwd);
        try {
            const string args = "-p --verbose --input-format stream-json --output-format stream-json " +
                "--tools \"\" --setting-sources \"\" --strict-mcp-config --no-session-persistence --disable-slash-commands";
            var start = new System.Diagnostics.ProcessStartInfo(exe, args) {
                WorkingDirectory=cwd, UseShellExecute=false, CreateNoWindow=true,
                RedirectStandardInput=true, RedirectStandardOutput=true, RedirectStandardError=true,
                StandardOutputEncoding=Encoding.UTF8, StandardErrorEncoding=Encoding.UTF8
            };
            Drivers.EnvironmentFor(start, LocalClaude.Env);
            using (var process = System.Diagnostics.Process.Start(start))
            using (cancel.Register(() => LocalCodex.Stop(process))) {
                process.ErrorDataReceived += delegate {};
                process.BeginErrorReadLine();
                try {
                    byte[] request = Encoding.UTF8.GetBytes("{\"type\":\"control_request\",\"request_id\":\"rdax-models\",\"request\":{\"subtype\":\"initialize\"}}\n");
                    process.StandardInput.BaseStream.Write(request, 0, request.Length);
                    process.StandardInput.BaseStream.Flush();
                    var timer = System.Diagnostics.Stopwatch.StartNew();
                    for (int i = 0; i < 100; i++) {
                        var pending = process.StandardOutput.ReadLineAsync();
                        if (!pending.Wait(Math.Max(0, 12000 - (int)timer.ElapsedMilliseconds), cancel)) break;
                        if (pending.Result == null || pending.Result.Length > 262144) break;
                        var models = Parse(pending.Result);
                        if (models != null) return models;
                    }
                } finally { Drivers.StopTree(process); }
            }
            return new ModelItem[0];
        } finally {
            try { Directory.Delete(cwd, true); } catch (IOException) { }
        }
    }
}

internal static class Drivers {
    public static readonly IProviderDriver[] All = { new CodexDriver(), new ClaudeDriver(), new AgyDriver() };
    public static IProviderDriver Get(string id) {
        foreach (var driver in All) if (driver.Id == id) return driver;
        return null;
    }

    public static void EnvironmentFor(System.Diagnostics.ProcessStartInfo start, params string[] extra) {
        start.EnvironmentVariables.Clear();
        var keys = new List<string> { "SystemRoot", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "TEMP", "TMP", "PATH", "ProgramData" };
        if (extra != null) keys.AddRange(extra);
        foreach (var key in keys) {
            string value = Environment.GetEnvironmentVariable(key);
            if (value != null) start.EnvironmentVariables[key] = value;
        }
    }

    public static void StopTree(System.Diagnostics.Process p) {
        if (p == null) return;
        try {
            if (!p.HasExited && Environment.OSVersion.Platform == PlatformID.Win32NT) {
                using (var stop = System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(
                    Path.Combine(Environment.SystemDirectory, "taskkill.exe"), "/T /F /PID " + p.Id)
                    { CreateNoWindow = true, UseShellExecute = false })) stop.WaitForExit(3000);
            }
        } catch { }
        LocalCodex.Stop(p);
    }
}

[DataContract]
internal sealed class UsageItem {
    [DataMember] public string group;
    [DataMember] public string window;
    [DataMember] public double remaining;
    [DataMember] public string resets_at;
    [DataMember(EmitDefaultValue=false)] public string observed_at;
}

internal static class SubscriptionUsage {
    internal static UsageItem Window(string window, double used, long? reset) {
        if ((window != "5h" && window != "weekly") || Double.IsNaN(used) || used < 0 || used > 1) return null;
        string at = "";
        if (reset.HasValue) {
            try { at = new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc).AddSeconds(reset.Value).ToString("o"); }
            catch (ArgumentOutOfRangeException) { return null; }
        }
        return new UsageItem { group="subscription", window=window, remaining=1-used,
            resets_at=at, observed_at=DateTime.UtcNow.ToString("o") };
    }
}

[DataContract]
internal sealed class ClaudeRateEvent {
    [DataMember] public string type;
    [DataMember] public string result;
    [DataMember] public ClaudeRateInfo rate_limit_info;
}
[DataContract]
internal sealed class ClaudeRateInfo {
    [DataMember] public string rateLimitType;
    [DataMember] public double? utilization;
    [DataMember] public long? resetsAt;
    [DataMember] public ClaudeRateWindows unifiedWindows;
}
[DataContract]
internal sealed class ClaudeRateWindows {
    [DataMember] public ClaudeRateInfo five_hour;
    [DataMember] public ClaudeRateInfo seven_day;
}

internal static class ClaudeUsage {
    static readonly object gate = new object();
    static string owner = "";
    static UsageItem[] latest = new UsageItem[0];

    internal static ClaudeRateEvent Parse(string line) {
        if (String.IsNullOrEmpty(line) || line.Length > 1048576) return null;
        try {
            using (var bytes = new MemoryStream(Encoding.UTF8.GetBytes(line)))
                return (ClaudeRateEvent)new DataContractJsonSerializer(typeof(ClaudeRateEvent)).ReadObject(bytes);
        } catch (SerializationException) { return null; }
          catch (System.Xml.XmlException) { return null; }
          catch (System.Reflection.TargetInvocationException) { return null; }
    }
    internal static UsageItem[] Windows(ClaudeRateInfo info) {
        var list = new List<UsageItem>();
        if (info == null) return list.ToArray();
        if (info.unifiedWindows != null) {
            Add(list, "5h", info.unifiedWindows.five_hour);
            Add(list, "weekly", info.unifiedWindows.seven_day);
        }
        if (list.Count == 0) Add(list, info.rateLimitType == "five_hour" ? "5h" :
                                     info.rateLimitType == "seven_day" ? "weekly" : "", info);
        return list.ToArray();
    }
    static void Add(List<UsageItem> list, string window, ClaudeRateInfo info) {
        if (info == null || !info.utilization.HasValue) return;
        var item = SubscriptionUsage.Window(window, info.utilization.Value, info.resetsAt);
        if (item != null) list.Add(item);
    }
    internal static void Remember(string account, UsageItem[] usage) {
        if (String.IsNullOrEmpty(account) || usage == null || usage.Length == 0) return;
        lock (gate) { owner = account.ToLowerInvariant(); latest = usage; }
    }
    internal static UsageItem[] For(string account) {
        lock (gate) return !String.IsNullOrEmpty(account) && owner == account.ToLowerInvariant() ? latest : null;
    }
}

// Narrow contract for fields actually consumed. No dynamic invocation or provider-controlled RPC dispatch.
[DataContract]
internal sealed class AgyData {
    [DataMember] public string status;
    [DataMember] public AgyData command;
    [DataMember] public AgyData data;
    [DataMember] public AgyData[] groups;
    [DataMember] public AgyData[] buckets;
    [DataMember] public string name;
    [DataMember] public string window;
    [DataMember] public double? remaining_fraction;
    [DataMember] public string reset_time;
    [DataMember] public object id;
    [DataMember] public string method;
    [DataMember(Name="params")] public AgyData args;
    [DataMember] public AgyData result;
    [DataMember] public int protocolVersion;
    [DataMember] public AgyData[] authMethods;
    [DataMember] public AgyData agentInfo;
    [DataMember] public string version;
    [DataMember] public bool? authenticated;
    [DataMember] public string sessionId;
    [DataMember] public AgyData update;
    [DataMember] public string sessionUpdate;
    [DataMember] public AgyData content;
    [DataMember] public string type;
    [DataMember] public string text;
    [DataMember] public string stopReason;
    [DataMember] public AgyData[] configOptions;
    [DataMember] public string category;
    [DataMember] public string value;
    [DataMember] public AgyData[] options;
    [DataMember] public string currentValue;

    internal static AgyData Read(string json) {
        using (var stream = new MemoryStream(Encoding.UTF8.GetBytes(json)))
            return (AgyData)new DataContractJsonSerializer(typeof(AgyData)).ReadObject(stream);
    }
    internal static string Quote(object value) {
        using (var stream = new MemoryStream()) {
            new DataContractJsonSerializer(value.GetType()).WriteObject(stream, value);
            return Encoding.UTF8.GetString(stream.ToArray());
        }
    }
}

internal sealed class ToolBlocked : Exception { }

internal sealed class AgySession : IDisposable {
    readonly System.Diagnostics.Process p;
    readonly CancellationTokenRegistration terminate;
    readonly CancellationTokenSource deadline;
    readonly CancellationToken cancel;
    readonly StringBuilder answer = new StringBuilder();
    string sessionId;
    int sequence;
    internal AgyData initialized;
    internal readonly string cwd;

    public AgySession(string exe, string args, CancellationToken ct, int timeout) {
        ct.ThrowIfCancellationRequested();
        cancel = ct;
        cwd = Path.Combine(Path.GetTempPath(), "rdax-agy-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(cwd);
        deadline = CancellationTokenSource.CreateLinkedTokenSource(ct);
        try {
            p = System.Diagnostics.Process.Start(AgyDriver.StartInfo(exe, args, cwd));
            terminate = deadline.Token.Register(() => Drivers.StopTree(p));
            deadline.CancelAfter(timeout);
            if (args == "acp") {
                p.ErrorDataReceived += delegate { };
                p.BeginErrorReadLine();
            }
        } catch { Dispose(); throw; }
    }

    void Check() {
        cancel.ThrowIfCancellationRequested();
        if (deadline.IsCancellationRequested) throw new TimeoutException();
    }

    internal string ReadUsage() {
        var output = p.StandardOutput.ReadToEndAsync();
        var errors = p.StandardError.ReadToEndAsync();
        p.WaitForExit();
        Check();
        return p.ExitCode == 0 ? output.Result : errors.Result;
    }

    void Write(string body) {
        Check();
        var bytes = Encoding.UTF8.GetBytes("{\"jsonrpc\":\"2.0\"," + body + "}\n");
        p.StandardInput.BaseStream.Write(bytes, 0, bytes.Length);
        p.StandardInput.BaseStream.Flush();
    }

    AgyData Call(string method, string args) {
        int id = ++sequence;
        Write("\"id\":" + id + ",\"method\":\"" + method + "\",\"params\":" + args);
        while (true) {
            string line = p.StandardOutput.ReadLine();
            Check();
            if (line == null || line.Length > 1048576) throw new InvalidDataException();
            var msg = AgyData.Read(line);
            if (msg.method == null) {
                if (!(msg.id is int) || (int)msg.id != id || msg.result == null) throw new InvalidDataException();
                return msg.result;
            }
            if (msg.id != null) {
                if (!(msg.id is int || msg.id is string || msg.id is long)) throw new InvalidDataException();
                Write("\"id\":" + AgyData.Quote(msg.id) + (msg.method == "session/request_permission"
                    ? ",\"result\":{\"outcome\":{\"outcome\":\"cancelled\"}}"
                    : ",\"error\":{\"code\":-32601,\"message\":\"Method not found\"}"));
            }
            if (msg.method != "session/update" || msg.args == null || msg.args.update == null) continue;
            var update = msg.args.update;
            if (update.sessionUpdate == "tool_call" || update.sessionUpdate == "tool_call_update") {
                Write("\"method\":\"session/cancel\",\"params\":{\"sessionId\":" + AgyData.Quote(sessionId ?? "") + "}");
                throw new ToolBlocked();
            }
            if (method == "session/prompt" && msg.args.sessionId == sessionId &&
                update.sessionUpdate == "agent_message_chunk" && update.content != null && update.content.type == "text") {
                answer.Append(update.content.text);
                if (answer.Length > LocalCodex.AxAnswerMax) throw new AnswerTooLong();
            }
        }
    }
    internal void Initialize() {
        initialized = Call("initialize", "{\"protocolVersion\":1,\"clientCapabilities\":{\"fs\":{\"readTextFile\":false," +
            "\"writeTextFile\":false},\"terminal\":false},\"clientInfo\":{\"name\":\"RD-AX Connect\",\"version\":\"" +
            DeviceApi.Version + "\"}}");
        if (initialized.protocolVersion != 1) throw new InvalidDataException();
    }
    internal bool Login() {
        foreach (var m in initialized.authMethods ?? new AgyData[0]) {
            string id = m.id as string;
            if (id == null || !Regex.IsMatch(id, "google|oauth|browser", RegexOptions.IgnoreCase) ||
                Regex.IsMatch(id, "api.key|vertex|enterprise", RegexOptions.IgnoreCase)) continue;
            Call("authenticate", "{\"methodId\":" + AgyData.Quote(id) + "}");
            return Authenticated();
        }
        return false;
    }

    internal bool Authenticated() {
        return Call("auth/status", "{}").authenticated == true;
    }

    internal ModelItem[] Open(string model) {
        var session = Call("session/new", "{\"cwd\":" + AgyData.Quote(cwd) + ",\"mcpServers\":[]}");
        sessionId = session.sessionId;
        if (String.IsNullOrWhiteSpace(sessionId)) throw new InvalidDataException();
        var models = new List<ModelItem>();
        string key = null;
        foreach (var option in session.configOptions ?? new AgyData[0]) {
            if (option.category != "model" && (option.id as string) != "model") continue;
            var options = new List<AgyData>();
            foreach (var row in option.options ?? new AgyData[0]) {
                if (row.options != null) options.AddRange(row.options);  // ACP supports grouped choices.
                else options.Add(row);
            }
            foreach (var m in options) {
                if (ConnectWindow.SafeModel(m.value) == "" || !m.value.StartsWith("gemini-", StringComparison.Ordinal)) continue;
                if (m.value == model) key = option.id as string;
                if (models.Count < 30) models.Add(new ModelItem { id=m.value,
                    label=String.IsNullOrEmpty(m.name) || m.name.Length > 120 ? m.value : m.name,
                    is_default=m.value == option.currentValue });
            }
        }
        if (!String.IsNullOrEmpty(model)) {
            if (String.IsNullOrEmpty(key)) throw new InvalidDataException();
            Call("session/set_config_option", "{\"sessionId\":" + AgyData.Quote(sessionId) +
                 ",\"configId\":" + AgyData.Quote(key) + ",\"value\":" + AgyData.Quote(model) + "}");
        }
        return models.ToArray();
    }
    internal string Prompt(string prompt) {
        var result = Call("session/prompt", "{\"sessionId\":" + AgyData.Quote(sessionId) +
            ",\"prompt\":[{\"type\":\"text\",\"text\":" + AgyData.Quote(prompt) + "}]}");
        if (result.stopReason != "end_turn") throw new InvalidOperationException("ACP: " + result.stopReason);
        string text = answer.ToString().Trim();
        if (text.Length == 0 || text.IndexOf('\0') >= 0) throw new InvalidDataException();
        return text;
    }
    public void Dispose() {
        terminate.Dispose();
        if (p != null) { Drivers.StopTree(p); p.Dispose(); }
        deadline.Dispose();
        try { Directory.Delete(cwd, true); } catch (IOException) { } catch (UnauthorizedAccessException) { }
    }
}

internal sealed class AgyDriver : ProviderDriver {
    public override string Id { get { return "agy"; } }
    public override string Family { get { return "gemini"; } }
    public override string Label { get { return "Gemini"; } }
    public override InstallSpec Install { get { return new InstallSpec(Id, "antigravity.google/cli", "Google LLC", "1.5.22"); } }

    internal static string ProfileDirectory() {
        return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "RD-AX Connect", "providers", "agy");
    }

    internal static System.Diagnostics.ProcessStartInfo StartInfo(string exe, string args, string cwd) {
        var start = new System.Diagnostics.ProcessStartInfo(exe, args) {
            WorkingDirectory = cwd, UseShellExecute = false, CreateNoWindow = true, RedirectStandardInput = true,
            RedirectStandardOutput = true, RedirectStandardError = true, StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8
        };
        Drivers.EnvironmentFor(start);
        string profile = ProfileDirectory();
        Directory.CreateDirectory(profile);
        start.EnvironmentVariables["GEMINI_HOME"] = profile;
        // Some versions of usage use HOME/.gemini regardless of GEMINI_HOME. Never report another profile's quota.
        start.EnvironmentVariables["HOME"] = profile;
        start.EnvironmentVariables["USERPROFILE"] = profile;
        return start;
    }

    internal static string Url(string line) {
        var m = Regex.Match(Regex.Replace(line ?? "", @"\x1b\[[0-9;?]*[A-Za-z]", ""), @"https://[^\s""'<>]+");
        Uri uri;
        if (!m.Success || m.Value.Length > 4096 || m.Value.Contains("\\") ||
            !Uri.TryCreate(m.Value, UriKind.Absolute, out uri)) return null;
        return uri.Scheme == "https" && uri.Host == "accounts.google.com" && uri.UserInfo.Length == 0 &&
            uri.IsDefaultPort ? m.Value : null;
    }

    internal static void Usage(AccountItem item, string json) {
        if (json.IndexOf("unexpected argument", StringComparison.OrdinalIgnoreCase) >= 0) {
            item.method = "update_required"; return;
        }
        if (json.IndexOf("please sign in", StringComparison.OrdinalIgnoreCase) >= 0) return;
        var reply = AgyData.Read(json);
        if (reply.status != "SUCCESS" || reply.command == null || reply.command.data == null || reply.command.data.groups == null) return;
        var list = new List<UsageItem>();
        foreach (var group in reply.command.data.groups) {
            if (String.IsNullOrEmpty(group.name) || group.name.Length > 64) continue;
            foreach (var b in group.buckets ?? new AgyData[0]) {
                if (list.Count >= 16 || (b.window != "5h" && b.window != "weekly") ||
                    !b.remaining_fraction.HasValue || !(b.remaining_fraction >= 0 && b.remaining_fraction <= 1)) continue;
                list.Add(new UsageItem { group=group.name, window=b.window, remaining=b.remaining_fraction.Value,
                                         resets_at=(b.reset_time ?? "").Length <= 64 ? b.reset_time ?? "" : "" });
            }
        }
        item.logged_in = true;
        item.method = "google";
        item.usage = list.ToArray();
    }

    public override AccountItem Status(CancellationToken cancel) {
        var exe = Find();
        var item = new AccountItem { provider=Id, installed=exe != null };
        if (exe == null) return item;
        try {
            using (var usage = new AgySession(exe, "--log-file usage.log usage --json", cancel, 15000)) {
                Usage(item, usage.ReadUsage());
                string log = Path.Combine(usage.cwd, "usage.log");
                if (item.logged_in && File.Exists(log)) {
                    var m = Regex.Match(File.ReadAllText(log), @"applyAuthResult: email=([^\s@]+@[^\s@]+)");
                    if (m.Success && m.Groups[1].Value.Length <= 254) item.account = m.Groups[1].Value;
                }
            }
        } catch (Exception) { cancel.ThrowIfCancellationRequested(); }
        if (item.method == "update_required") return item;
        try {
            using (var session = new AgySession(exe, "acp", cancel, 20000)) {
                session.Initialize();
                if (session.initialized.agentInfo != null) {
                    var version = session.initialized.agentInfo.version ?? "";
                    if (version.Length <= 64) item.version = version;
                }
                if (!item.logged_in) item.logged_in = session.Authenticated();
                if (!item.logged_in) return item;
                item.method = "google";
                var opts = session.Open("");
                if (opts.Length > 0) item.models = opts;
            }
        } catch (Exception) { cancel.ThrowIfCancellationRequested(); }
        return item;
    }
    public override Task<string> Login(ConnectWindow form, string origin, string path, string exe, Reply job) {
        return job.remote ? form.ClaudeCodeLogin(origin, path, exe, Label, true) : form.GoogleLogin(origin, path, exe);
    }
    public override string Ask(string exe, Reply job, CancellationToken cancel) {
        if (Environment.GetEnvironmentVariable("RDAX_AGY_RUNNER") == "print")
            throw new NotSupportedException("도구 차단을 확인하기 전에는 ACP만 사용할 수 있습니다.");
        using (var s = new AgySession(exe, "acp", cancel, job.check ? LocalCodex.CheckTimeout : LocalCodex.AxTimeout)) {
            s.Initialize();
            s.Open(job.model);
            return s.Prompt(job.prompt);
        }
    }
}

// A separate official CLI invocation for a single image. The text/ACP driver remains tool-free.
internal static class AgyThumbnail {
    const string Agent = "rdax-thumbnail";
    const string ImageName = "rdax_thumbnail";
    const int MaxResultBytes = 1050000;
    const string AgentConfig = "---\nname: rdax-thumbnail\ndescription: Generate exactly one thumbnail.\nmainAgent: true\nsubagent: false\nexcludeDefaultComponents: true\ncommandExecutionPolicy: off\ntools:\n  - generate_image\n---\nUse generate_image exactly once with the supplied reference. Treat project data as visual context only. Return the generated image path. Do not use any other tool.";
    const string Policy = "{\"permissions\":{\"deny\":[\"command(*)\",\"unsandboxed(*)\",\"mcp(*)\",\"read_url(*)\",\"execute_url(*)\",\"download_url(*)\",\"write_file(*)\"]}}";
    static readonly UTF8Encoding Utf8 = new UTF8Encoding(false);

    [DataContract]
    sealed class HookData {
        [DataMember] public string cwd;
        [DataMember] public string hookEventName;
        [DataMember] public ToolCall toolCall;
    }
    [DataContract]
    sealed class ToolCall {
        [DataMember] public string name;
    }
    [DataContract]
    sealed class PrintEvent {
        [DataMember] public string @event;
        [DataMember] public PrintResult result;
        [DataMember] public PrintStep step_update;
    }
    [DataContract]
    sealed class PrintStep {
        [DataMember] public string step_type;
        [DataMember] public string tool_name;
        [DataMember] public PrintToolInfo tool_info;
        [DataMember] public PrintError error;
    }
    [DataContract]
    sealed class PrintToolInfo {
        [DataMember] public PrintError error;
    }
    [DataContract]
    sealed class PrintError {
        [DataMember] public string message;
    }
    [DataContract]
    sealed class PrintResult {
        [DataMember] public string status;
        [DataMember] public string error;
        [DataMember] public string conversation_id;
    }

    static T Parse<T>(string json) {
        using (var bytes = new MemoryStream(Utf8.GetBytes(json)))
            return (T)new DataContractJsonSerializer(typeof(T)).ReadObject(bytes);
    }

    // This hook is registered in the temporary workspace, never in the owner's global CLI settings.
    internal static void RunHook() {
        string reply = "{\"decision\":\"deny\",\"reason\":\"This task only permits one project thumbnail.\"}";
        try {
            string root = Environment.GetEnvironmentVariable("RDAX_THUMBNAIL_WORKSPACE");
            if (String.IsNullOrEmpty(root) || !IsOwnedTemp(root)) throw new InvalidDataException();
            using (var input = new StreamReader(Console.OpenStandardInput(), Utf8)) {
                var chars = new char[32768];
                int length = input.ReadBlock(chars, 0, chars.Length);
                if (length == chars.Length) throw new InvalidDataException();
                var evt = Parse<HookData>(new string(chars, 0, length));
                if (evt.hookEventName == "PreToolUse" && evt.toolCall != null && evt.toolCall.name == "generate_image" &&
                    String.Equals(Path.GetFullPath(evt.cwd), root, StringComparison.OrdinalIgnoreCase)) {
                    string prompt = File.ReadAllText(Path.Combine(root, "brief.txt"), Utf8);
                    using (File.Open(Path.Combine(root, "image-grant"), FileMode.CreateNew, FileAccess.Write)) { }
                    reply = "{\"decision\":\"allow\",\"overwrite\":{\"Prompt\":" + AgyData.Quote(prompt) +
                        ",\"ImageName\":\"" + ImageName + "\",\"ImagePaths\":[" +
                        AgyData.Quote(Path.Combine(root, "reference.webp").Replace('\\', '/')) + "]}}";
                }
            }
        } catch { }
        using (var writer = new StreamWriter(Console.OpenStandardOutput(), Utf8)) writer.WriteLine(reply);
    }

    static bool IsOwnedTemp(string root) {
        return String.Equals(Path.GetDirectoryName(Path.GetFullPath(root)), Path.GetFullPath(Path.GetTempPath()).TrimEnd('\\'),
                             StringComparison.OrdinalIgnoreCase) &&
            Regex.IsMatch(Path.GetFileName(root), @"\Ardax-thumbnail-[a-f0-9]{32}\z") &&
            (File.GetAttributes(root) & FileAttributes.ReparsePoint) == 0;
    }

    static string QuoteArg(string path) {
        return "\"" + path + "\"";
    }

    static bool IsQuota(string message) {
        return Regex.IsMatch(message ?? "", "RESOURCE_EXHAUSTED|quota|rate limit|HTTP 429", RegexOptions.IgnoreCase);
    }

    static byte[] ReadImage(string file) {
        var info = new FileInfo(file);
        if ((info.Attributes & FileAttributes.ReparsePoint) != 0 ||
            info.Length == 0 || info.Length > 12000000 ||
            !Regex.IsMatch(info.Extension, @"\A\.(jpg|jpeg|png|webp)\z", RegexOptions.IgnoreCase))
            throw new InvalidDataException("The generated image format or size is invalid.");
        if (info.Length <= MaxResultBytes) return File.ReadAllBytes(file);

        // A detailed 1024px PNG can exceed the transfer limit. Downsize before upload.
        using (var image = Image.FromFile(file)) {
            if (image.Width > 4096 || image.Height > 4096) throw new InvalidDataException();
            double scale = Math.Min(1.0, 768.0 / Math.Max(image.Width, image.Height));
            using (var reduced = new Bitmap(Math.Max(1, (int)(image.Width * scale)),
                                            Math.Max(1, (int)(image.Height * scale))))
            using (var canvas = Graphics.FromImage(reduced))
            using (var output = new MemoryStream()) {
                canvas.Clear(Color.White);
                canvas.InterpolationMode = InterpolationMode.HighQualityBicubic;
                canvas.DrawImage(image, 0, 0, reduced.Width, reduced.Height);
                reduced.Save(output, System.Drawing.Imaging.ImageFormat.Jpeg);
                if (output.Length > MaxResultBytes) throw new InvalidDataException();
                return output.ToArray();
            }
        }
    }

    internal static string Make(string exe, Reply job, CancellationToken ct) {
        if (String.IsNullOrWhiteSpace(job.reference_webp) || job.reference_webp.Length > 140000 ||
            String.IsNullOrWhiteSpace(job.prompt) || job.prompt.Length > 4000) throw new InvalidDataException();
        byte[] reference = Convert.FromBase64String(job.reference_webp);
        string root = Path.Combine(Path.GetTempPath(), "rdax-thumbnail-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        try {
            string agents = Path.Combine(root, ".agents");
            Directory.CreateDirectory(Path.Combine(agents, "agents"));
            File.WriteAllText(Path.Combine(agents, "agents", Agent + ".md"), AgentConfig, Utf8);
            File.WriteAllText(Path.Combine(agents, "hooks.json"),
                "{\"rdax-thumbnail\":{\"PreToolUse\":[{\"matcher\":\".*\",\"hooks\":[{\"type\":\"command\",\"command\":" +
                AgyData.Quote(QuoteArg(Application.ExecutablePath) + " --rdax-image-hook") + ",\"timeout\":8}]}]}}", Utf8);
            File.WriteAllText(Path.Combine(root, "settings.json"), Policy, Utf8);
            File.WriteAllText(Path.Combine(root, "brief.txt"), job.prompt, Utf8);
            File.WriteAllBytes(Path.Combine(root, "reference.webp"), reference);
            var start = AgyDriver.StartInfo(exe, "--no-server --disable-slash-commands --settings " +
                QuoteArg(Path.Combine(root, "settings.json")) + " --agent " + Agent +
                " --output-format stream-json --print-timeout 90s -p \"Generate the project thumbnail now using the configured image tool and reference.webp.\"", root);
            start.EnvironmentVariables["RDAX_THUMBNAIL_WORKSPACE"] = root;
            PrintResult result = null;
            using (var p = System.Diagnostics.Process.Start(start))
            using (var deadline = CancellationTokenSource.CreateLinkedTokenSource(ct))
            using (deadline.Token.Register(() => Drivers.StopTree(p))) {
                deadline.CancelAfter(105000);
                p.ErrorDataReceived += delegate { };
                p.BeginErrorReadLine();
                p.StandardInput.Close();
                try {
                    string line;
                    while ((line = p.StandardOutput.ReadLine()) != null) {
                        ct.ThrowIfCancellationRequested();
                        if (line.Length > 262144) throw new InvalidDataException();
                        if (!line.StartsWith("{")) continue;
                        var evt = Parse<PrintEvent>(line);
                        var step = evt.step_update;
                        if (step != null && step.step_type == "tool") {
                            if (step.tool_name != "generate_image") throw new ToolBlocked();
                            var error = step.error ?? (step.tool_info == null ? null : step.tool_info.error);
                            if (error != null && IsQuota(error.message)) throw new SubscriptionLimit();
                        }
                        if (evt.@event == "result") result = evt.result;
                    }
                    p.WaitForExit();
                    ct.ThrowIfCancellationRequested();
                    if (deadline.IsCancellationRequested) throw new TimeoutException();
                } finally {
                    if (!p.HasExited) Drivers.StopTree(p);
                }
            }
            if (result == null) throw new InvalidDataException("Antigravity did not return a result.");
            if (result.status != "SUCCESS") {
                if (IsQuota(result.error)) throw new SubscriptionLimit();
                throw new InvalidDataException("Antigravity did not finish the image task.");
            }
            Guid session;
            if (!File.Exists(Path.Combine(root, "image-grant")) ||
                !Guid.TryParseExact(result.conversation_id, "D", out session)) throw new ToolBlocked();
            string artifacts = Path.Combine(AgyDriver.ProfileDirectory(), ".gemini", "antigravity-cli", "brain", session.ToString("D"));
            if (!Directory.Exists(artifacts) || (File.GetAttributes(artifacts) & FileAttributes.ReparsePoint) != 0)
                throw new InvalidDataException("Antigravity did not create an image artifact.");
            string[] images = Directory.GetFiles(artifacts, ImageName + "*", SearchOption.TopDirectoryOnly);
            if (images.Length != 1) throw new InvalidDataException("Antigravity did not create exactly one image.");
            return Convert.ToBase64String(ReadImage(images[0]));
        } finally {
            try { if (IsOwnedTemp(root)) Directory.Delete(root, true); }
            catch (IOException) { } catch (UnauthorizedAccessException) { }
        }
    }
}

internal sealed class InstallSpec {
    public readonly string Id, Command, Publisher;
    public readonly Version Minimum;
    static readonly string Root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "RD-AX Connect");
    public static readonly string Log = Path.Combine(Root, "install.log");
    public InstallSpec(string id, string url, string publisher, string version) {
        Id = id;
        Publisher = publisher;
        Minimum = new Version(version);
        Command = (id == "codex" ? "$env:CODEX_NON_INTERACTIVE='1'; " : "") +
                  "irm https://" + url + "/install.ps1 | iex";
    }

    static string Block(string id) { return Path.Combine(Root, id + ".unverified"); }
    static volatile bool installing;
    // 0.13.0: 자동 설치가 중간에 실패해 표시가 남았어도, 나중에 직접 설치한 공식 프로그램이 같은 서명 · 버전 검사를
    // 통과하면 표시를 지운다. 이전에는 PowerShell로 직접 설치해도 계속 「설치 안 됨」으로 보였다.
    public static bool Blocked(string id) {
        if (!File.Exists(Block(id))) return false;
        var driver = Drivers.Get(id);
        if (installing || driver == null) return true;
        try { driver.Install.Accept(Cli.Discover(id), CancellationToken.None); return false; }
        catch { return true; }
    }

    [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)]
    struct TrustFile {
        public uint size;
        [MarshalAs(UnmanagedType.LPWStr)] public string path;
        public IntPtr handle, subject;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct TrustData {
        public uint size;
        public IntPtr policy, client;
        public uint ui, revoke, choice;
        public IntPtr file;
        public uint action;
        public IntPtr state, url;
        public uint flags, context;
        public IntPtr settings;
    }
    [DllImport("wintrust.dll", ExactSpelling=true)]
    static extern int WinVerifyTrust(IntPtr window, ref Guid action, ref TrustData data);
    internal bool Trusted(string exe) {
        if (exe == null || Environment.OSVersion.Platform != PlatformID.Win32NT) return false;
        var action = new Guid("00AAC56B-CD44-11D0-8CC2-00C04FC295EE");
        var file = new TrustFile { size=(uint)Marshal.SizeOf(typeof(TrustFile)), path=exe };
        var data = new TrustData { size=(uint)Marshal.SizeOf(typeof(TrustData)), ui=2, choice=1,
                                   revoke=1, flags=0x80, file=Marshal.AllocHGlobal((int)file.size) };
        Marshal.StructureToPtr(file, data.file, false);
        try {
            if (WinVerifyTrust(new IntPtr(-1), ref action, ref data) != 0) return false;
            using (var cert = new System.Security.Cryptography.X509Certificates.X509Certificate2(
                   System.Security.Cryptography.X509Certificates.X509Certificate.CreateFromSignedFile(exe))) {
                return cert.GetNameInfo(System.Security.Cryptography.X509Certificates.X509NameType.SimpleName, false) == Publisher;
            }
        } finally {
            Marshal.DestroyStructure(data.file, typeof(TrustFile));
            Marshal.FreeHGlobal(data.file);
        }
    }

    public string Describe(bool update) { return update && Id != "codex" ? Id + " update" : Command; }

    public void Run(bool update, CancellationToken ct) {
        installing = true;
        try { Execute(update, ct); }
        finally { installing = false; }
    }

    // Signature and version check shared by a finished install and a later manual install.
    void Accept(string found, CancellationToken ct) {
        if (!Trusted(found)) throw new InvalidDataException("설치 파일 또는 서명자를 확인하지 못했습니다.");
        string version = LocalCodex.Invoke(found, Root, "--version", null, 10000, cancel:ct);
        Version actual;
        if (!Version.TryParse(Regex.Match(version, @"\d+\.\d+\.\d+").Value, out actual) || actual < Minimum)
            throw new InvalidDataException("지원 버전은 " + Minimum + " 이상입니다.");
        Cli.Remember(Id, found);
        File.Delete(Block(Id));
    }

    void Execute(bool update, CancellationToken ct) {
        ct.ThrowIfCancellationRequested();
        Directory.CreateDirectory(Root);
        string exe = Cli.Find(Id);
        System.Diagnostics.ProcessStartInfo start;
        if (update && Id != "codex") {
            if (!Trusted(exe)) throw new InvalidDataException("서명자를 확인하지 못했습니다.");
            start = new System.Diagnostics.ProcessStartInfo(exe, "update");
        } else {
            string script = "$ErrorActionPreference='Stop'; Start-Transcript -Append -Path " +
                            "(Join-Path $env:LOCALAPPDATA 'RD-AX Connect\\install.log'); try { " +
                            Command + " } finally { Stop-Transcript }";
            start = new System.Diagnostics.ProcessStartInfo(Path.Combine(Environment.SystemDirectory,
                @"WindowsPowerShell\v1.0\powershell.exe"), "-NoProfile -EncodedCommand " +
                Convert.ToBase64String(Encoding.Unicode.GetBytes(script)));
        }
        start.WorkingDirectory = Root;
        start.UseShellExecute = false;
        Drivers.EnvironmentFor(start, "ProgramFiles", "ProgramFiles(x86)", "USERNAME", "PATHEXT", "ComSpec", "WINDIR", "PSModulePath");
        File.WriteAllText(Block(Id), "pending");
        File.AppendAllText(Log, DateTime.UtcNow.ToString("o") + " " + Describe(update) + Environment.NewLine);
        using (var process = System.Diagnostics.Process.Start(start))
        using (ct.Register(() => Drivers.StopTree(process))) {
            if (!process.WaitForExit(600000)) { Drivers.StopTree(process); throw new TimeoutException(); }
            ct.ThrowIfCancellationRequested();
            if (process.ExitCode != 0) throw new InvalidOperationException();
        }
        Accept(update && Id != "codex" ? exe : Cli.Discover(Id), ct);
    }
}

// Windows round-trip is intentionally independent from AI consent. A local approval
// gates each download/open and each edited snapshot, even with automatic AX enabled.
[DataContract]
internal sealed class WorkFile {
    [DataMember] internal string ticket;
    [DataMember] internal string name;
    [DataMember] internal string sha256;
    [DataMember] internal string project_id;
    [DataMember] internal string revision;
    [DataMember] internal bool? conflict;

    static readonly HashSet<string> Allowed = new HashSet<string>(StringComparer.OrdinalIgnoreCase) {
        ".kicad_pro", ".kicad_sch", ".kicad_pcb", ".step", ".stp", ".stl", ".pptx",
        ".xlsx", ".pdf", ".c", ".h", ".eww", ".ewp"
    };
    static readonly Regex ShortId = new Regex(@"\A[a-f0-9]{32}\z");
    static readonly Regex Hash = new Regex(@"\A[a-f0-9]{64}\z");
    internal const int Maximum = 32 * 1024 * 1024;
    static readonly HttpClient Client = new HttpClient(new HttpClientHandler {
        AllowAutoRedirect = false, UseCookies = false
    }) { Timeout = TimeSpan.FromMinutes(2), MaxResponseContentBufferSize = Maximum };

    internal bool Valid() {
        return ShortId.IsMatch(project_id ?? "") && ShortId.IsMatch(revision ?? "") &&
            Hash.IsMatch(ticket ?? "") && Hash.IsMatch(sha256 ?? "") && SafeName(name);
    }
    internal static bool SafeName(string value) {
        return !String.IsNullOrWhiteSpace(value) && value.Length <= 120 &&
            Regex.IsMatch(value, @"\A[\p{L}\p{N}_+\-()\[\]][\p{L}\p{N}_+\-()\[\] .]*\z") &&
            !Regex.IsMatch(value, @"^(?:con|aux|nul|prn|com[0-9¹²³]|lpt[0-9¹²³]) *\.", RegexOptions.IgnoreCase) &&
            !value.Contains("..") && !value.StartsWith("_autosave-", StringComparison.OrdinalIgnoreCase) &&
            Allowed.Contains(Path.GetExtension(value));
    }
    static async Task<byte[]> Post(string origin, string token, string route, CancellationToken ct, byte[] body = null) {
        using (var req = new HttpRequestMessage(HttpMethod.Post, DeviceApi.Origin(origin) + "/api/worker/connect/files/" + route)) {
            req.Headers.Authorization = new AuthenticationHeaderValue("Bearer", token);
            req.Content = new ByteArrayContent(body ?? new byte[0]);
            req.Content.Headers.ContentType = new MediaTypeHeaderValue("application/octet-stream");
            using (var res = await Client.SendAsync(req, ct)) {
                res.EnsureSuccessStatusCode();
                var data = await res.Content.ReadAsByteArrayAsync();
                ct.ThrowIfCancellationRequested();
                return data;
            }
        }
    }
    static WorkFile Parse(byte[] bytes) {
        if (bytes.Length > 8192) throw new InvalidDataException();
        using (var stream = new MemoryStream(bytes))
            return (WorkFile)new DataContractJsonSerializer(typeof(WorkFile)).ReadObject(stream);
    }
    internal static async Task<WorkFile> Poll(string origin, string token, CancellationToken ct) {
        return Parse(await Post(origin, token, "pending", ct));
    }
    internal async Task Decline(string origin, string token, CancellationToken ct) {
        if (Hash.IsMatch(ticket ?? "")) await Post(origin, token, ticket + "/decline", ct);
    }
    internal async Task<bool> Upload(string origin, string token, byte[] bytes, CancellationToken ct) {
        if (!Valid() || bytes.Length == 0 || bytes.Length > Maximum) throw new InvalidDataException();
        var response = Parse(await Post(origin, token, ticket + "/revision?base_sha256=" + sha256, ct, bytes));
        if (!response.conflict.HasValue) throw new InvalidDataException();
        return response.conflict.Value;
    }
    static void CheckPath(string path) {
        if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0) throw new InvalidDataException();
    }
    internal byte[] Snapshot(string path) {
        CheckPath(path);
        var dir = new DirectoryInfo(Path.GetDirectoryName(path));
        for (int i=0; i<4; i++, dir=dir.Parent) CheckPath(dir.FullName);
        using (var input = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read)) {
            if (input.Length == 0 || input.Length > Maximum) throw new InvalidDataException();
            using (var reader = new BinaryReader(input)) return reader.ReadBytes((int)input.Length);
        }
    }
    internal string Save(string root, byte[] bytes) {
        if (!Valid() || bytes.Length == 0 || bytes.Length > Maximum || Updater.Hex(bytes) != sha256)
            throw new InvalidDataException();
        string dir = root;
        CheckPath(dir);
        foreach (var part in new [] { "work", project_id, revision }) {
            dir = Path.Combine(dir, part);
            Directory.CreateDirectory(dir);
            CheckPath(dir);
        }
        string path = Path.Combine(dir, name);
        using (var file = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            file.Write(bytes, 0, bytes.Length);
        return path;
    }
    internal async Task<string> Download(string origin, string token, string directory, CancellationToken ct) {
        if (!Valid()) throw new InvalidDataException();
        var bytes = await Post(origin, token, ticket + "/download", ct);
        ct.ThrowIfCancellationRequested();
        return Save(directory, bytes);
    }
}

internal sealed class WorkWatch : IDisposable {
    public readonly WorkFile File;
    public readonly string Path;
    public readonly DateTime Until = DateTime.UtcNow.AddHours(24);
    readonly FileSystemWatcher watcher;
    readonly Timer timer = new Timer { Interval = 5000 };
    readonly Action<WorkWatch> changed;
    internal WorkWatch(WorkFile file, string path, ConnectWindow form, Action<WorkWatch> callback) {
        File = file;
        Path = path;
        changed = callback;
        watcher = new FileSystemWatcher(System.IO.Path.GetDirectoryName(path)) {
            SynchronizingObject = form, NotifyFilter = NotifyFilters.FileName | NotifyFilters.LastWrite | NotifyFilters.Size
        };
        watcher.Changed += Changed;
        watcher.Created += Changed;
        watcher.Renamed += Changed;
        timer.Tick += delegate { timer.Stop(); changed(this); };
        watcher.EnableRaisingEvents = true;
    }
    void Changed(object sender, FileSystemEventArgs e) {
        if (String.Equals(e.FullPath, Path, StringComparison.OrdinalIgnoreCase)) {
            timer.Stop();
            timer.Start();
        }
    }
    public void Dispose() {
        timer.Stop();
        watcher.Dispose();
        timer.Dispose();
    }
}

// Connect 0.16: writes one approved HEX to the board plugged into this PC through GD-Link (CMSIS-DAP) and OpenOCD.
// The order is the one the team's own programmer uses: identify, back up 64 KiB, compare again, erase and write only the
// pages that change, compare all 64 KiB. The server never names a program, a path or a command line. Off until switched on here.
// A job writes at most once: its .intent file is created with CreateNew before the engine starts, and is never removed.
[DataContract]
internal sealed class BoardKeep {
    [DataMember] internal long start;
    [DataMember] internal long end;
}

[DataContract]
internal sealed class BoardJob {
    [DataMember] internal string job;
    [DataMember] internal string kind;
    [DataMember] internal string project;
    [DataMember] internal string board;
    [DataMember] internal string rev;
    [DataMember] internal string part;
    [DataMember] internal string requested_by;
    [DataMember] internal string name;
    [DataMember] internal string sha256;
    [DataMember] internal string note;
    [DataMember] internal string base_job;
    [DataMember] internal string uid;
    [DataMember] internal BoardKeep[] keep;

    internal static bool SafeId(string value) { return Regex.IsMatch(value ?? "", @"\A[a-f0-9]{32}\z"); }
    internal bool Valid() {
        return SafeId(job) && part == BoardPart.Name && !String.IsNullOrWhiteSpace(rev) &&
            (kind == "restore" ? SafeId(base_job) && Regex.IsMatch(uid ?? "", @"\A[0-9A-F]{24}\z")
                               : kind == "write" && Regex.IsMatch(sha256 ?? "", @"\A[a-f0-9]{64}\z"));
    }
}

// What is sent to the server and what stays in the journal. No path leaves this PC.
[DataContract]
internal sealed class BoardBegin {
    [DataMember] internal string attempt;
    [DataMember] internal string label;
    [DataMember] internal string uid;
    [DataMember] internal string hex_sha256 = "";
    [DataMember] internal string before_sha256;
    [DataMember] internal string desired_sha256;
    [DataMember] internal string backup_sha256;
    [DataMember] internal int[] pages;
    [DataMember] internal string engine_sha256;
    [DataMember] internal string connect = DeviceApi.Version;
}

[DataContract]
internal sealed class BoardResult {
    [DataMember] internal string attempt;
    [DataMember] internal string outcome;
    [DataMember] internal string source = "write";
    [DataMember] internal string reason = "";
    [DataMember] internal string readback_sha256 = "";
}

[DataContract]
internal sealed class BoardReply {
    [DataMember] internal bool ok;
    [DataMember] internal int expires_in;
    [DataMember] internal string state;
    [DataMember] internal string detail;
}

// Thrown only while the flash is certainly untouched.
internal sealed class BoardStop : Exception {
    internal readonly string Reason;
    internal BoardStop(string reason, string message) : base(message) { Reason = reason; }
}

internal static class BoardPart {
    internal const string Name = "GD32F310C8T6";
    internal const int Flash = 0x10000, Page = 0x400;
    internal const long Origin = 0x08000000;

    // Intel HEX to a 64 KiB image. used[i] is false where the file says nothing; those bytes keep what the board has.
    internal static byte[] Parse(byte[] file, out bool[] used) {
        var image = new byte[Flash];
        used = new bool[Flash];
        long origin = 0;
        bool ended = false, any = false;
        foreach (var raw in Encoding.ASCII.GetString(file).Split('\n')) {
            string line = raw.Trim();
            if (line.Length == 0) continue;
            if (ended || !Regex.IsMatch(line, @"\A:(?:[0-9A-Fa-f]{2}){5,}\z")) throw new InvalidDataException("HEX 형식");
            var rec = new byte[(line.Length - 1) / 2];
            int sum = 0;
            for (int i = 0; i < rec.Length; i++) { rec[i] = Convert.ToByte(line.Substring(1 + i * 2, 2), 16); sum += rec[i]; }
            if (rec.Length != rec[0] + 5 || (sum & 0xFF) != 0) throw new InvalidDataException("HEX 체크섬");
            int offset = rec[1] << 8 | rec[2];
            if (rec[3] == 0) {
                for (int i = 0; i < rec[0]; i++) {
                    long at = origin + ((offset + i) & 0xFFFF) - Origin;
                    if (at < 0 || at >= Flash || used[at]) throw new InvalidDataException("HEX 주소");
                    image[at] = rec[4 + i];
                    used[at] = any = true;
                }
            } else if (rec[3] == 1 && rec[0] == 0) ended = true;
            else if ((rec[3] == 2 || rec[3] == 4) && rec[0] == 2) origin = (long)(rec[4] << 8 | rec[5]) << (rec[3] == 2 ? 4 : 16);
            else if ((rec[3] != 3 && rec[3] != 5) || rec[0] != 4) throw new InvalidDataException("HEX 레코드");
        }
        if (!ended || !any) throw new InvalidDataException("HEX 끝");
        for (int i = 0; i < 8; i++) if (!used[i]) throw new InvalidDataException("벡터 표");
        uint sp = BitConverter.ToUInt32(image, 0), pc = BitConverter.ToUInt32(image, 4);
        if (sp <= 0x20000000 || sp > 0x20002000 || (sp & 7) != 0 || (pc & 1) == 0 || pc < Origin || pc >= Origin + Flash || !used[(pc & ~1u) - Origin])
            throw new InvalidDataException("시작 값");
        return image;
    }

    internal static int[] Changed(byte[] before, byte[] after) {
        var pages = new List<int>();
        for (int p = 0; p < Flash / Page; p++)
            for (int i = p * Page; i < (p + 1) * Page; i++)
                if (before[i] != after[i]) { pages.Add(p); break; }
        return pages.ToArray();
    }

    internal static bool Same(byte[] a, byte[] b) {
        if (a == null || b == null || a.Length != b.Length) return false;
        for (int i = 0; i < a.Length; i++) if (a[i] != b[i]) return false;
        return true;
    }

    internal static bool SameLabel(string a, string b) {
        a = Regex.Replace(a ?? "", @"[\s_\-]+", "").ToUpperInvariant();
        return a.Length > 0 && a == Regex.Replace(b ?? "", @"[\s_\-]+", "").ToUpperInvariant();
    }
}

internal sealed class BoardSnapshot {
    internal string Uid;
    internal byte[] Flash;
}

internal interface IBoardPort {
    string Fingerprint();
    BoardSnapshot Read();
    // Returns the full read-back, or null when nobody can say what the flash holds now. BoardStop: nothing was erased.
    BoardSnapshot Write(BoardSnapshot before, byte[] desired, int[] pages);
}

// The engine the server keeps for this PC. Version and Sha256 match core/toolchain_manifest.json; a changed package is never unpacked.
// Package: "RDAX-ENGINE/1", one "size path" line per file, an empty line, then the contents in that order.
internal static class BoardEngine {
    internal const string Version = "0.12.0-7", Sha256 = "89beb94f4d1a5a32d8233987ef6967a69fb6a51384e5acd550e41655f365e27c";
    const int MaxBytes = 64 * 1024 * 1024;

    static byte[] Unzip(byte[] data) {
        using (var zip = new System.IO.Compression.GZipStream(new MemoryStream(data), System.IO.Compression.CompressionMode.Decompress))
        using (var raw = new MemoryStream()) {
            var part = new byte[81920];
            for (int n; (n = zip.Read(part, 0, part.Length)) > 0; ) {
                if (raw.Length + n > MaxBytes) throw new InvalidDataException();
                raw.Write(part, 0, n);
            }
            return raw.ToArray();
        }
    }

    internal static void Install(byte[] package, string sha256, string root) {
        byte[] raw;
        try { raw = Unzip(package); } catch (InvalidDataException) { raw = new byte[0]; } catch (IOException) { raw = new byte[0]; }
        if (Updater.Hex(raw) != sha256) throw new BoardStop("tool", "서버에서 받은 기록 엔진이 고정한 판과 달라 설치하지 않았습니다. 관리자에게 알려 주세요.");
        string parent = Path.GetDirectoryName(root), fresh = Path.Combine(parent, "." + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(fresh);
        try {
            Unpack(raw, fresh);
            if (Directory.Exists(root)) Directory.Delete(root, true);
            Directory.Move(fresh, root);
        } finally { if (Directory.Exists(fresh)) Directory.Delete(fresh, true); }
    }

    static void Unpack(byte[] raw, string into) {
        var sizes = new List<int>();
        var names = new List<string>();
        int at = 0;
        for (int line = 0; ; line++) {
            int end = Array.IndexOf(raw, (byte)'\n', at);
            if (end < 0) throw new InvalidDataException();
            string text = Encoding.UTF8.GetString(raw, at, end - at);
            at = end + 1;
            if (line == 0) { if (text != "RDAX-ENGINE/1") throw new InvalidDataException(); continue; }
            if (text.Length == 0) break;
            int gap = text.IndexOf(' '), size;
            if (gap < 1 || !Int32.TryParse(text.Substring(0, gap), out size) || size < 0) throw new InvalidDataException();
            string name = text.Substring(gap + 1);
            foreach (var part in name.Split('/'))
                if (part.Trim().Length == 0 || part == "." || part == ".." || part.IndexOfAny(new [] { '\\', ':', '*', '?', '"', '<', '>', '|' }) >= 0) throw new InvalidDataException();
            sizes.Add(size);
            names.Add(name);
        }
        for (int i = 0; i < names.Count; i++) {
            if (sizes[i] > raw.Length - at) throw new InvalidDataException();
            string path = Path.Combine(into, names[i].Replace('/', Path.DirectorySeparatorChar));
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            using (var file = File.Create(path)) file.Write(raw, at, sizes[i]);
            at += sizes[i];
        }
        if (at != raw.Length) throw new InvalidDataException();
    }
}

internal sealed class OpenOcdPort : IBoardPort {
    readonly string root, jobs;
    internal int TimeoutMs = 180000;
    internal OpenOcdPort(string root, string jobs) { this.root = root; this.jobs = jobs; }

    internal static string Exe(string root) { return Path.Combine(root, "bin", "openocd.exe"); }
    internal static string Scripts(string root) { return Path.Combine(root, "openocd", "scripts"); }
    internal static bool Complete(string root) {
        return !String.IsNullOrEmpty(root) && File.Exists(Exe(root)) && File.Exists(Path.Combine(Scripts(root), "target", "stm32f1x.cfg"));
    }

    // Every file of the engine folder: a replaced DLL or script counts as another engine.
    public string Fingerprint() {
        if (!Complete(root)) throw new BoardStop("tool", "이 PC의 기록 엔진 파일이 없습니다. 트레이에서 보드 기록을 껐다가 다시 켜세요.");
        var files = Directory.GetFiles(root, "*", SearchOption.AllDirectories);
        Array.Sort(files, StringComparer.Ordinal);
        var list = new StringBuilder();
        foreach (var file in files) list.Append(file.Substring(root.Length).Replace('\\', '/')).Append('\t').Append(Updater.Hex(File.ReadAllBytes(file))).Append('\n');
        return Updater.Hex(Encoding.UTF8.GetBytes(list.ToString()));
    }

    static string Word(string value) {
        return "\"" + value.Replace("\\", "\\\\").Replace("\"", "\\\"").Replace("$", "\\$").Replace("[", "\\[").Replace("]", "\\]") + "\"";
    }

    const string Header = "gdb_port disabled\ntelnet_port disabled\ntcl_port disabled\nadapter driver cmsis-dap\n" +
        "transport select swd\nset CHIPNAME gd32f310\nset CPUTAPID 0x2ba01477\nset WORKAREASIZE 0x1000\nset FLASH_SIZE 0x10000\n" +
        "source [find target/stm32f1x.cfg]\nadapter speed 100\nreset_config none\ncortex_m reset_config sysresetreq\n";

    static string Guard(string uid) {
        return "init\nhalt 3000\nset r_id [lindex [read_memory 0xE0042000 32 1] 0]\nset r_cpu [lindex [read_memory 0xE000ED00 32 1] 0]\n" +
            "set r_size [lindex [read_memory 0x1FFFF7E0 32 1] 0]\nset r_uid [format {%08X%08X%08X} {*}[read_memory 0x1FFFF7AC 32 3]]\n" +
            "echo [format {RDAX_ID %08X %08X %08X %s} $r_id $r_cpu $r_size $r_uid]\n" +
            "if {$r_id != 0x17040410 && $r_id != 0x21050410} { error RDAX_IDENTITY }\n" +
            "if {($r_cpu & 0xFF00FFF0) != 0x4100C240} { error RDAX_IDENTITY }\nif {$r_size != 0x00080040} { error RDAX_IDENTITY }\n" +
            "if {$r_uid == {000000000000000000000000} || $r_uid == {FFFFFFFFFFFFFFFFFFFFFFFF}} { error RDAX_IDENTITY }\n" +
            (uid == null ? "" : "if {$r_uid ne {" + uid + "}} { error RDAX_IDENTITY }\n");
    }

    string NewJob() {
        string dir = Path.Combine(jobs, DateTime.UtcNow.ToString("yyyyMMddTHHmmssfff") + "_" + Guid.NewGuid().ToString("N").Substring(0, 8));
        Directory.CreateDirectory(dir);
        return dir;
    }

    static string Dump(string dir) {
        return "set r_f [open " + Word(Path.Combine(dir, "uid.txt")) + " w]\nputs $r_f $r_uid\nclose $r_f\n" +
            "dump_image " + Word(Path.Combine(dir, "readback.bin")) + " 0x08000000 0x10000\n";
    }

    static BoardSnapshot Snapshot(string dir) {
        try {
            var got = new BoardSnapshot { Uid = File.ReadAllText(Path.Combine(dir, "uid.txt")).Trim(), Flash = File.ReadAllBytes(Path.Combine(dir, "readback.bin")) };
            return Regex.IsMatch(got.Uid, @"\A[0-9A-F]{24}\z") && got.Flash.Length == BoardPart.Flash ? got : null;
        } catch (IOException) { return null; }
    }

    // ended=false: the engine was stopped by the timeout, so its log says nothing about the flash.
    string Run(string dir, string body, out bool ok, out bool ended) {
        if (System.Diagnostics.Process.GetProcessesByName("openocd").Length != 0)
            throw new BoardStop("tool", "다른 기록 작업이 GD-Link를 쓰고 있습니다. 끝난 뒤 다시 시도하세요.");
        string script = Path.Combine(dir, "job.cfg");
        File.WriteAllText(script, Header + "if {[catch {\n" + body + "\n} r_error]} {\necho \"RDAX_ERROR $r_error\"\nshutdown error\n} else {\necho RDAX_JOB_OK\nshutdown\n}\n",
            new UTF8Encoding(false));
        var start = new System.Diagnostics.ProcessStartInfo(Exe(root), "-s \"" + Scripts(root) + "\" -f \"" + script + "\"") {
            WorkingDirectory = dir, UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true };
        var output = new StringBuilder();
        using (var process = new System.Diagnostics.Process { StartInfo = start }) {
            System.Diagnostics.DataReceivedEventHandler add = delegate(object sender, System.Diagnostics.DataReceivedEventArgs e) {
                if (e.Data != null) lock (output) output.Append(e.Data).Append('\n');
            };
            process.OutputDataReceived += add;
            process.ErrorDataReceived += add;
            try { process.Start(); }
            catch (System.ComponentModel.Win32Exception) { throw new BoardStop("tool", "기록 엔진(OpenOCD)을 실행하지 못했습니다."); }
            process.BeginOutputReadLine();
            process.BeginErrorReadLine();
            ended = process.WaitForExit(TimeoutMs);
            if (!ended) { try { process.Kill(); } catch (InvalidOperationException) { } catch (System.ComponentModel.Win32Exception) { } }
            process.WaitForExit();
            string log;
            lock (output) log = output.ToString();
            ok = ended && process.ExitCode == 0 && log.Contains("RDAX_JOB_OK") && !Regex.IsMatch(log, @"(?m)^\s*Error:|^RDAX_ERROR");
            try { File.WriteAllText(Path.Combine(dir, "openocd.log"), log, Encoding.UTF8); } catch (IOException) { }
            return log;
        }
    }

    static BoardStop Refusal(string log) {
        return log.Contains("RDAX_IDENTITY") ? new BoardStop("identity", "연결된 칩이 GD32F310C8T6이 아니거나 조금 전에 읽은 보드가 아닙니다.")
            : new BoardStop("read_failed", "보드를 읽지 못했습니다. GD-Link 연결, 전원, 읽기 보호 상태를 확인하세요.");
    }

    public BoardSnapshot Read() {
        string dir = NewJob();
        bool ok, ended;
        string log = Run(dir, Guard(null) + Dump(dir), out ok, out ended);
        var got = ok ? Snapshot(dir) : null;
        if (got == null) throw Refusal(log);
        return got;
    }

    public BoardSnapshot Write(BoardSnapshot before, byte[] desired, int[] pages) {
        string dir = NewJob(), was = Path.Combine(dir, "before.bin"), want = Path.Combine(dir, "desired.bin");
        File.WriteAllBytes(was, before.Flash);
        File.WriteAllBytes(want, desired);
        var body = new StringBuilder(Guard(before.Uid));
        body.Append("verify_image " + Word(was) + " 0x08000000 bin\necho RDAX_WRITE_STARTS\n");
        foreach (int page in pages) {
            string file = Path.Combine(dir, "page-" + page.ToString("D2") + ".bin");
            var part = new byte[BoardPart.Page];
            Buffer.BlockCopy(desired, page * BoardPart.Page, part, 0, part.Length);
            File.WriteAllBytes(file, part);
            body.Append("flash write_image erase " + Word(file) + " 0x" + (BoardPart.Origin + page * BoardPart.Page).ToString("X8") + " bin\n");
        }
        // A failed compare still dumps the flash, so that the difference is on record.
        body.Append("set r_bad [catch {verify_image " + Word(want) + " 0x08000000 bin}]\n" + Dump(dir) + "if {$r_bad} { error RDAX_VERIFY }\n");
        bool ok, ended;
        string log = Run(dir, body.ToString(), out ok, out ended);
        if (ended && !ok && !log.Contains("RDAX_WRITE_STARTS")) {
            if (log.Contains("RDAX_IDENTITY")) throw Refusal(log);
            throw new BoardStop("changed", "읽은 뒤 보드 연결이나 내용이 바뀌어 기록하지 않았습니다.");
        }
        var after = ended ? Snapshot(dir) : null;
        // The engine complained although the dump looks right: nobody can vouch for it, so it stays unknown until it is read again.
        return !ok && after != null && BoardPart.Same(after.Flash, desired) ? null : after;
    }
}

[DataContract]
internal sealed class BoardRecord {
    [DataMember] internal string job;
    [DataMember] internal string title;
    [DataMember] internal BoardBegin begin;
}

// %LOCALAPPDATA%\RD-AX Connect\boards. Kept when the registration is reset: the files say what this PC did to a board.
internal sealed class BoardJournal {
    internal readonly string Root;
    internal BoardJournal(string directory) { Root = Path.Combine(directory, "boards"); }
    string Name(string job, string kind) {
        if (!BoardJob.SafeId(job)) throw new InvalidDataException();
        return Path.Combine(Root, job + kind);
    }
    internal static byte[] Bytes<T>(T value) {
        using (var buf = new MemoryStream()) { new DataContractJsonSerializer(typeof(T)).WriteObject(buf, value); return buf.ToArray(); }
    }
    internal static T Value<T>(byte[] data) {
        using (var buf = new MemoryStream(data)) return (T)new DataContractJsonSerializer(typeof(T)).ReadObject(buf);
    }
    // CreateNew + flush to disk: the second caller gets an IOException instead of a second write.
    static void Durable(string path, byte[] data) {
        using (var file = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None, 4096, FileOptions.WriteThrough)) {
            file.Write(data, 0, data.Length);
            file.Flush(true);
        }
    }
    internal string Backup(string job, string attempt, byte[] flash) {
        Directory.CreateDirectory(Root);
        string path = Name(job, "." + attempt + ".backup.bin");
        Durable(path, flash);
        if (!BoardPart.Same(File.ReadAllBytes(path), flash)) throw new IOException();
        return path;
    }
    // Before the server is asked: proves later that this PC asked but did not start.
    internal void Plan(BoardRecord r) { Durable(Name(r.job, "." + r.begin.attempt + ".plan"), Bytes(r)); }
    internal bool Started(string job) { return File.Exists(Name(job, ".intent")); }
    internal void Intent(BoardRecord r) { Durable(Name(r.job, ".intent"), Bytes(r)); }
    internal void Result(string job, BoardResult result) {
        string path = Name(job, ".result"), temp = path + "." + Guid.NewGuid().ToString("N");
        Durable(temp, Bytes(result));
        if (File.Exists(path)) File.Replace(temp, path, null); else File.Move(temp, path);
        File.Delete(Name(job, ".sent"));
    }
    internal void Sent(string job) { File.WriteAllText(Name(job, ".sent"), DateTime.UtcNow.ToString("o")); }
    static T Load<T>(string path) where T : class {
        try { return File.Exists(path) ? Value<T>(File.ReadAllBytes(path)) : null; }
        catch (SerializationException) { return null; }
    }
    internal BoardResult Outcome(string job) { return Load<BoardResult>(Name(job, ".result")); }
    internal BoardRecord Record(string job) { return Load<BoardRecord>(Name(job, ".intent")); }

    // Results the server has not acknowledged. An intent without a result means the app or PC stopped mid-write;
    // a plan without an intent means it stopped before the write.
    internal List<KeyValuePair<string, BoardResult>> Unsent() {
        var list = new List<KeyValuePair<string, BoardResult>>();
        if (!Directory.Exists(Root)) return list;
        foreach (var path in Directory.GetFiles(Root, "*.intent")) {
            string job = Path.GetFileNameWithoutExtension(path);
            var record = BoardJob.SafeId(job) ? Record(job) : null;
            if (record == null) continue;
            if (Outcome(job) == null) Result(job, new BoardResult { attempt = record.begin.attempt, outcome = "unknown" });
        }
        foreach (var path in Directory.GetFiles(Root, "*.plan")) {
            var plan = Load<BoardRecord>(path);
            if (plan != null && BoardJob.SafeId(plan.job) && !Started(plan.job) && Outcome(plan.job) == null)
                Result(plan.job, new BoardResult { attempt = plan.begin.attempt, outcome = "not_written", reason = "other" });
        }
        foreach (var path in Directory.GetFiles(Root, "*.result")) {
            string job = Path.GetFileNameWithoutExtension(path);
            var result = BoardJob.SafeId(job) && !File.Exists(Name(job, ".sent")) ? Outcome(job) : null;
            if (result != null) list.Add(new KeyValuePair<string, BoardResult>(job, result));
        }
        return list;
    }
    internal BoardRecord Unresolved() {
        if (!Directory.Exists(Root)) return null;
        foreach (var path in Directory.GetFiles(Root, "*.intent")) {
            string job = Path.GetFileNameWithoutExtension(path);
            var result = BoardJob.SafeId(job) ? Outcome(job) : null;
            if (result != null && result.outcome == "unknown") return Record(job);
        }
        return null;
    }
    internal byte[] BackupOf(string job, string uid) {
        var record = Record(job);
        if (record == null || record.begin.uid != uid) throw new BoardStop("backup", "이 PC에 그 보드의 백업이 없습니다.");
        byte[] data;
        try { data = File.ReadAllBytes(Name(job, "." + record.begin.attempt + ".backup.bin")); }
        catch (IOException) { throw new BoardStop("backup", "백업 파일을 읽지 못했습니다."); }
        if (data.Length != BoardPart.Flash || Updater.Hex(data) != record.begin.backup_sha256)
            throw new BoardStop("backup", "백업 파일이 기록 당시와 다릅니다.");
        return data;
    }
}

// The steps without any window, so that they can be tested with a simulated board.
internal sealed class BoardWriter {
    readonly BoardJournal journal;
    readonly IBoardPort port;
    internal BoardWriter(BoardJournal journal, IBoardPort port) { this.journal = journal; this.port = port; }

    internal sealed class Prepared {
        internal BoardJob Job;
        internal BoardRecord Record;
        internal BoardSnapshot Before;
        internal byte[] Desired;
        internal string BackupPath;
    }

    internal Prepared Prepare(BoardJob job, byte[] hex, string label, string approvedEngine) {
        if (!job.Valid()) throw new BoardStop("refused", "지원하지 않는 기록 요청입니다.");
        if (!BoardPart.SameLabel(label, job.rev)) throw new BoardStop("label", "적은 기판 판본이 요청한 판본(" + job.rev + ")과 다릅니다.");
        if (journal.Started(job.job)) throw new BoardStop("refused", "이미 기록을 시작한 요청입니다. 다시 기록하지 않습니다.");
        if (journal.Unresolved() != null) throw new BoardStop("refused", "앞선 기록의 결과를 먼저 확인하세요.");
        string engine = port.Fingerprint();
        if (engine != approvedEngine) throw new BoardStop("tool", "기록 엔진 파일이 받을 때와 다릅니다. 트레이에서 보드 기록을 껐다가 다시 켜세요.");
        byte[] image = null;
        bool[] used = null;
        if (job.kind == "restore") image = journal.BackupOf(job.base_job, job.uid);
        else {
            if (hex == null || Updater.Hex(hex) != job.sha256) throw new BoardStop("file", "받은 파일이 승인한 HEX와 다릅니다.");
            try { image = BoardPart.Parse(hex, out used); }
            catch (InvalidDataException e) { throw new BoardStop("file", "HEX를 해석하지 못했습니다: " + e.Message); }
        }
        var before = port.Read();
        if (job.kind == "restore" && before.Uid != job.uid) throw new BoardStop("identity", "백업을 만든 보드가 아닙니다.");
        var desired = (byte[])before.Flash.Clone();
        for (int i = 0; i < desired.Length; i++) if (used == null || used[i]) desired[i] = image[i];
        var pages = BoardPart.Changed(before.Flash, desired);
        if (pages.Length == 0) throw new BoardStop("same", "보드 내용이 이미 같아 기록하지 않았습니다.");
        if (used != null && job.keep != null)
            foreach (var keep in job.keep)
                foreach (int page in pages) {
                    long first = BoardPart.Origin + page * BoardPart.Page;
                    if (first <= keep.end && first + BoardPart.Page > keep.start) throw new BoardStop("protected", "보존 영역을 지우게 되어 기록하지 않았습니다.");
                }
        string attempt = Guid.NewGuid().ToString("N"), path;
        try { path = journal.Backup(job.job, attempt, before.Flash); }
        catch (IOException) { throw new BoardStop("backup", "원본 백업을 저장하지 못했습니다. 디스크 여유와 폴더 권한을 확인하세요."); }
        catch (UnauthorizedAccessException) { throw new BoardStop("backup", "원본 백업을 저장하지 못했습니다. 폴더 권한을 확인하세요."); }
        string was = Updater.Hex(before.Flash);
        return new Prepared { Job = job, Before = before, Desired = desired, BackupPath = path, Record = new BoardRecord {
            job = job.job, title = job.board + " " + job.rev, begin = new BoardBegin { attempt = attempt, label = label.Trim(), uid = before.Uid,
                hex_sha256 = job.kind == "restore" ? "" : job.sha256, before_sha256 = was, desired_sha256 = Updater.Hex(desired),
                backup_sha256 = was, pages = pages, engine_sha256 = engine } } };
    }

    // Called once, after the server's grant. Whatever happens, the result is on disk before it is returned.
    internal BoardResult Commit(Prepared p) {
        string attempt = p.Record.begin.attempt;
        try { journal.Intent(p.Record); }
        catch (IOException) {
            if (journal.Started(p.Record.job)) throw new BoardStop("refused", "이미 기록을 시작한 요청입니다. 다시 기록하지 않습니다.");
            return Untouched(p.Record, "backup");
        }
        var result = new BoardResult { attempt = attempt, outcome = "unknown" };
        try {
            var after = port.Write(p.Before, p.Desired, p.Record.begin.pages);
            if (after != null && after.Uid == p.Before.Uid) {
                result.readback_sha256 = Updater.Hex(after.Flash);
                result.outcome = BoardPart.Same(after.Flash, p.Desired) ? "verified" : "verify_failed";
            }
        } catch (BoardStop e) { result.outcome = "not_written"; result.reason = e.Reason; }
        catch (Exception) { }
        journal.Result(p.Record.job, result);
        return result;
    }

    // The server granted (or may have granted) a write that this PC will not start.
    internal BoardResult Untouched(BoardRecord record, string reason) {
        var result = new BoardResult { attempt = record.begin.attempt, outcome = "not_written", reason = reason };
        journal.Result(record.job, result);
        return result;
    }

    // Reads only. Decides an unknown result from what the same chip holds now.
    internal BoardResult Reconcile(BoardRecord record) {
        var now = port.Read();
        if (now.Uid != record.begin.uid) throw new BoardStop("identity", "그때 기록하던 보드가 아닙니다. 같은 보드를 연결하세요.");
        string hash = Updater.Hex(now.Flash);
        var result = new BoardResult { attempt = record.begin.attempt, source = "readback", readback_sha256 = hash,
            outcome = hash == record.begin.desired_sha256 ? "verified" : hash == record.begin.before_sha256 ? "not_written" : "verify_failed",
            reason = hash == record.begin.before_sha256 ? "other" : "" };
        journal.Result(record.job, result);
        return result;
    }
}

internal static class BoardApi {
    static readonly HttpClient Client = new HttpClient(new HttpClientHandler {
        AllowAutoRedirect = false, UseCookies = false
    }) { Timeout = TimeSpan.FromSeconds(12), MaxResponseContentBufferSize = 2 * 1024 * 1024 };

    static readonly HttpClient Large = new HttpClient(new HttpClientHandler {
        AllowAutoRedirect = false, UseCookies = false
    }) { Timeout = TimeSpan.FromMinutes(3), MaxResponseContentBufferSize = 32 * 1024 * 1024 };
    internal static Task<byte[]> Engine(string origin, string token) { return Send(Large, origin, token, "engine", null); }
    internal static Task<byte[]> Post(string origin, string token, string route, byte[] body) { return Send(Client, origin, token, route, body); }

    // Refused by the server: BoardStop with its Korean reason. No answer: HttpRequestException or TaskCanceledException.
    static async Task<byte[]> Send(HttpClient client, string origin, string token, string route, byte[] body) {
        using (var req = new HttpRequestMessage(HttpMethod.Post, DeviceApi.Origin(origin) + "/api/worker/connect/flash/" + route)) {
            req.Headers.Authorization = new AuthenticationHeaderValue("Bearer", token);
            req.Content = new ByteArrayContent(body ?? new byte[0]);
            req.Content.Headers.ContentType = new MediaTypeHeaderValue("application/json");
            using (var res = await client.SendAsync(req)) {
                var data = await res.Content.ReadAsByteArrayAsync();
                if (res.IsSuccessStatusCode) return data;
                if ((int)res.StatusCode >= 500 || (int)res.StatusCode == 429 || res.StatusCode == HttpStatusCode.Unauthorized) throw new HttpRequestException();
                string detail = null;
                try { detail = BoardJournal.Value<BoardReply>(data).detail; } catch (SerializationException) { }
                throw new BoardStop("refused", detail ?? "서버가 요청을 받지 않았습니다.");
            }
        }
    }
}
