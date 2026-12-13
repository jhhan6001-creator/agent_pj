// RD-AX Connect for Windows 10/11, .NET Framework 4.8 (C# 5).
using System;
using System.Drawing;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows.Forms;

[assembly: System.Reflection.AssemblyVersion("__CONNECT_VERSION__.0")]

[DataContract]
internal sealed class Payload {
    [DataMember] public string hostname = Environment.MachineName;
    [DataMember] public string version = DeviceApi.Version;
}

[DataContract]
internal sealed class Reply {
    [DataMember] public string email;
    [DataMember] public string token;
    [DataMember] public bool ok;
}

internal static class DeviceApi {
    public const string Version = "__CONNECT_VERSION__";
    static readonly HttpClient Client = new HttpClient(new HttpClientHandler {
        AllowAutoRedirect = false, UseCookies = false
    }) { Timeout = TimeSpan.FromSeconds(12), MaxResponseContentBufferSize = 8192 };

    public static string Origin(string value) {
        Uri url;
        if (!Uri.TryCreate(value.Trim(), UriKind.Absolute, out url) ||
            !(url.Scheme == "https" || (url.Scheme == "http" && url.IsLoopback)) ||
            url.UserInfo.Length != 0 || url.PathAndQuery != "/" || url.Fragment.Length != 0)
            throw new ArgumentException("HTTPS 서버 주소를 확인하세요.");
        return url.GetLeftPart(UriPartial.Authority);
    }

    public static async Task<Reply> Post(string origin, string action, string secret) {
        using (var request = new HttpRequestMessage(HttpMethod.Post, Origin(origin) + "/api/worker/connect/" + action)) {
            request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", secret);
            using (var buf = new MemoryStream()) {
                new DataContractJsonSerializer(typeof(Payload)).WriteObject(buf, new Payload());
                request.Content = new ByteArrayContent(buf.ToArray());
                request.Content.Headers.ContentType = new MediaTypeHeaderValue("application/json");
            }
            using (var response = await Client.SendAsync(request)) {
                if (response.StatusCode == HttpStatusCode.Unauthorized) return null;
                response.EnsureSuccessStatusCode();
                using (var stream = await response.Content.ReadAsStreamAsync()) {
                    var result = (Reply)new DataContractJsonSerializer(typeof(Reply)).ReadObject(stream);
                    if (result == null ||
                        (action == "disconnect" ? !result.ok : String.IsNullOrEmpty(result.email)) ||
                        (action == "claim" && !Regex.IsMatch(result.token ?? "", @"^rdc_[a-zA-Z0-9_-]{43}$")))
                        throw new InvalidDataException();
                    return result;
                }
            }
        }
    }
}

internal sealed class ConnectWindow : Form {
    readonly string directory = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "RD-AX Connect");
    string KeyPath { get { return Path.Combine(directory, "device.bin"); } }
    readonly TextBox server = new TextBox();
    readonly TextBox code = new TextBox { MaxLength = 32, UseSystemPasswordChar = true };
    readonly Button action = new Button { FlatStyle = FlatStyle.Flat, BackColor = Color.FromArgb(22,82,159), ForeColor = Color.White };
    readonly Button forget = new Button { Text = "이 PC에서만 삭제", FlatStyle = FlatStyle.Flat };
    readonly Label state = new Label();
    readonly Label detail = new Label();
    readonly Timer timer = new Timer { Interval = 30000 };
    string token;
    bool busy;

    static Label Caption(string text) {
        return new Label { Text = text, ForeColor = Color.FromArgb(51,65,85) };
    }
    void Put(Control control, int top, int height) {
        control.SetBounds(26, top, 438, height);
        Controls.Add(control);
    }

    public ConnectWindow() {
        Text = "RD-AX Connect   v" + DeviceApi.Version;
        Font = new Font("Malgun Gothic", 10);
        BackColor = Color.White;
        AutoScaleMode = AutoScaleMode.Dpi;
        ClientSize = new Size(490, 422);
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        Put(new Label {Text = "RD-AX Connect", Font = new Font(Font, FontStyle.Bold)}, 20, 25);
        Put(Caption("이 PC  ·  " + Environment.MachineName), 50, 25);
        Put(Caption("연결 서버"), 87, 22);
        Put(server, 112, 30);
        Put(detail, 155, 25);
        Put(code, 183, 30);
        Put(action, 223, 40);
        Put(state, 277, 51);
        Put(forget, 329, 32);
        Put(Caption("앱을 닫으면 상태 전송이 멈춥니다. 등록은 유지됩니다."), 378, 36);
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
                if (File.Exists(path)) server.Text = File.ReadAllText(path).Trim();
                if (File.Exists(KeyPath)) {
                    var saved = Encoding.UTF8.GetString(ProtectedData.Unprotect(File.ReadAllBytes(KeyPath), null,
                        DataProtectionScope.CurrentUser)).Split('\n');
                    server.Text = DeviceApi.Origin(saved[0]);
                    token = saved[1];
                }
                Render("대시보드의 내 AI 연결에서 발급한 코드를 입력하세요.", false);
                if (token != null) await UpdateDevice("ping");
            } catch {
                Render("저장 정보를 읽을 수 없습니다. 삭제 후 다시 등록하세요.", false);
            }
        };
        timer.Tick += async delegate { await UpdateDevice("ping"); };
        FormClosing += delegate(object sender, FormClosingEventArgs e) {
            if (busy && e.CloseReason == CloseReason.UserClosing) e.Cancel = true;
        };
    }

    bool Confirm(string text) {
        return MessageBox.Show(this, text, Text, MessageBoxButtons.YesNo, MessageBoxIcon.Question,
            MessageBoxDefaultButton.Button2) == DialogResult.Yes;
    }

    void Render(string message, bool online) {
        server.ReadOnly = busy || token != null;
        code.Enabled = !busy;
        code.Visible = token == null;
        detail.Text = token == null ? "일회용 연결 코드" : "등록된 PC  ·  " + (online ? "온라인" : "연결 확인 중");
        action.Enabled = !busy;
        action.Text = token == null ? "이 PC 연결" : "등록 해제";
        forget.Visible = File.Exists(KeyPath);
        forget.Enabled = !busy;
        state.ForeColor = online ? Color.DarkGreen : Color.FromArgb(85,94,110);
        state.Text = message;
        timer.Enabled = !busy && token != null;
    }

    void ClearDevice(string message) {
        token = null;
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
                else ClearDevice("등록이 해제되었거나 만료되었습니다. 다시 등록하세요.");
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
            message = result.email + "\n마지막 확인  " + DateTime.Now.ToString("HH:mm:ss");
            online = true;
        } catch {
            if (mode == "claim") message = "등록을 확인하지 못했습니다. 서버 주소와 대시보드 등록 목록을 확인하세요.";
            if (mode == "disconnect") message = "서버 해제에 실패했습니다. 대시보드에서 해제할 수 있습니다.";
        }
        busy = false;
        Render(message, online);
    }

    [STAThread]
    public static void Main() {
        ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        bool created;
        using (var mutex = new System.Threading.Mutex(true, "Local\\RDAXConnect", out created)) {
            if (created) Application.Run(new ConnectWindow());
            else MessageBox.Show("이미 실행 중입니다.", "RD-AX Connect");
        }
    }
}
