using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

static class Launcher
{
    static readonly object LogLock = new object();

    static void WriteLogFile(string path, string entry)
    {
        var dir = Path.GetDirectoryName(path);
        if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
        if (File.Exists(path) && new FileInfo(path).Length > 524288)
        {
            var utf8 = new UTF8Encoding(false);
            byte[] buf;
            using (var fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
            {
                var take = (int)Math.Min(262144, fs.Length);
                fs.Seek(-take, SeekOrigin.End);
                buf = new byte[take];
                var read = fs.Read(buf, 0, take);
                if (read < take) Array.Resize(ref buf, read);
            }
            var text = utf8.GetString(buf);
            var nl = text.IndexOf('\n');
            if (nl >= 0 && nl + 1 < text.Length) text = text.Substring(nl + 1);
            File.WriteAllText(path, text, utf8);
        }
        File.AppendAllText(path, entry, new UTF8Encoding(false));
    }

    public static string LogError(string baseDir, string msg)
    {
        var entry = "[" + DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + "] [launcher] " + msg + Environment.NewLine;
        var local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        if (string.IsNullOrEmpty(local)) local = Path.GetTempPath();
        var paths = new[] {
            Path.Combine(baseDir, "log", "error.txt"),
            Path.Combine(local, "AgyQuota", "log", "error.txt")
        };
        lock (LogLock)
        {
            foreach (var p in paths)
            {
                try
                {
                    WriteLogFile(p, entry);
                    return p;
                }
                catch { }
            }
        }
        return null;
    }
    [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
    static extern int SetCurrentProcessExplicitAppUserModelID(string appID);

    [DllImport("user32.dll")]
    static extern IntPtr SetProcessDpiAwarenessContext(IntPtr dpiContext);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool SetDllDirectory(string lpPathName);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool DeleteFile(string lpFileName);
    static string FindPython()
    {
        var path = Environment.GetEnvironmentVariable("PATH") ?? "";
        var dirs = path.Split(new[] { ';' }, StringSplitOptions.RemoveEmptyEntries);
        foreach (var exe in new[] { "pythonw.exe", "python.exe" })
        {
            foreach (var d in dirs)
            {
                try
                {
                    var dir = d.Trim().Trim('"');
                    if (dir.IndexOf("\\Microsoft\\WindowsApps", StringComparison.OrdinalIgnoreCase) >= 0) continue;
                    var p = Path.Combine(dir, exe);
                    if (File.Exists(p) && new FileInfo(p).Length > 0) return p;
                }
                catch { }
            }
        }
        try
        {
            var localPy = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "Python");
            if (Directory.Exists(localPy))
            {
                var pyDirs = Directory.GetDirectories(localPy, "Python3*");
                Array.Sort(pyDirs, StringComparer.OrdinalIgnoreCase);
                Array.Reverse(pyDirs);
                foreach (var exe in new[] { "pythonw.exe", "python.exe" })
                {
                    foreach (var d in pyDirs)
                    {
                        var p = Path.Combine(d, exe);
                        if (File.Exists(p) && new FileInfo(p).Length > 0) return p;
                    }
                }
            }
        }
        catch { }
        try
        {
            var pyLauncher = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), "py.exe");
            if (File.Exists(pyLauncher) && new FileInfo(pyLauncher).Length > 0) return pyLauncher;
        }
        catch { }
        return null;
    }

    static string Quote(string s)
    {
        return "\"" + s.Replace("\"", "\\\"") + "\"";
    }

    [STAThread]
    static int Main(string[] args)
    {
        var baseDir = AppDomain.CurrentDomain.BaseDirectory;
        AppDomain.CurrentDomain.UnhandledException += delegate(object sender, UnhandledExceptionEventArgs e)
        {
            LogError(baseDir, "UnhandledException: " + e.ExceptionObject);
        };
        Application.ThreadException += delegate(object sender, ThreadExceptionEventArgs e)
        {
            LogError(baseDir, "ThreadException: " + e.Exception);
        };
        if (args.Length >= 2 && args[0] == "--view")
        {
            try
            {
                try { SetCurrentProcessExplicitAppUserModelID("AgyQuota.App"); } catch { }
                try { SetProcessDpiAwarenessContext((IntPtr)(-4)); } catch { }
                var wv2Dir = Path.Combine(baseDir, "app", "webview2");
                try { SetDllDirectory(wv2Dir); } catch { }
                AppDomain.CurrentDomain.AssemblyResolve += delegate(object sender, ResolveEventArgs e)
                {
                    var name = new AssemblyName(e.Name).Name + ".dll";
                    var path = Path.Combine(wv2Dir, name);
                    if (!File.Exists(path)) return null;
                    DeleteFile(path + ":Zone.Identifier");
                    try
                    {
                        return Assembly.LoadFrom(path);
                    }
                    catch (FileLoadException)
                    {
                        return Assembly.Load(File.ReadAllBytes(path));
                    }
                    catch (NotSupportedException)
                    {
                        return Assembly.Load(File.ReadAllBytes(path));
                    }
                };
                return WebViewHost.Run(args[1], baseDir);
            }
            catch (Exception ex)
            {
                var logPath = LogError(baseDir, "WebView2 view error: " + ex);
                MessageBox.Show("Không thể mở cửa sổ WebView2:\n" + ex.Message + (logPath != null ? "\n\nChi tiết: " + logPath : ""), "Agy Quota", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 1;
            }
        }
        var script = Path.Combine(baseDir, "app", "agyquota.py");
        if (!File.Exists(script))
        {
            var logPath = LogError(baseDir, "Không tìm thấy file: " + script);
            MessageBox.Show("Không tìm thấy file app\\agyquota.py." + (logPath != null ? "\n\nChi tiết: " + logPath : ""), "Agy Quota", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        var py = FindPython();
        if (py == null)
        {
            var logPath = LogError(baseDir, "Không tìm thấy Python trong PATH (đã bỏ qua WindowsApps stub).");
            MessageBox.Show("Không tìm thấy Python. Vui lòng cài đặt Python 3.10+ và chọn \"Add Python to PATH\"." + (logPath != null ? "\n\nChi tiết: " + logPath : ""), "Agy Quota", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        var cmdArgs = Quote(script);
        foreach (var a in args)
        {
            cmdArgs += " " + Quote(a);
        }
        try
        {
            var psi = new ProcessStartInfo(py, cmdArgs)
            {
                WorkingDirectory = baseDir,
                UseShellExecute = false,
                CreateNoWindow = true,
                WindowStyle = ProcessWindowStyle.Hidden
            };
            var proc = Process.Start(psi);
            if (proc != null && proc.WaitForExit(1200) && proc.ExitCode != 0)
            {
                var logPath = LogError(baseDir, "Python thoát sớm (exit=" + proc.ExitCode + ", exe=" + py + ")");
                MessageBox.Show("Agy Quota không thể khởi động (mã lỗi " + proc.ExitCode + ").\nVui lòng kiểm tra file log" + (logPath != null ? ":\n" + logPath : " trong thư mục log\\error.txt."), "Agy Quota", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return proc.ExitCode;
            }
            return 0;
        }
        catch (Exception ex)
        {
            var logPath = LogError(baseDir, "Không thể khởi chạy Python (" + py + "): " + ex);
            MessageBox.Show("Không thể khởi chạy Agy Quota:\n" + ex.Message + (logPath != null ? "\n\nChi tiết: " + logPath : ""), "Agy Quota", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}

static class WebViewHost
{
    [DllImport("dwmapi.dll")]
    static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int attrValue, int attrSize);

    public static int Run(string url, string baseDir)
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);

        var form = new Form();
        form.Text = "Agy Quota";
        form.Size = new Size(1280, 860);
        form.MinimumSize = new Size(640, 480);
        form.StartPosition = FormStartPosition.CenterScreen;
        form.BackColor = Color.FromArgb(20, 21, 24);
        try
        {
            var icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            if (icon != null)
            {
                form.Icon = icon;
            }
            else
            {
                var icoPath = Path.Combine(baseDir, "data", "app.ico");
                if (File.Exists(icoPath)) form.Icon = new Icon(icoPath);
            }
        }
        catch { }

        form.HandleCreated += delegate
        {
            try
            {
                int dark = 1;
                DwmSetWindowAttribute(form.Handle, 20, ref dark, 4);
            }
            catch { }
        };

        var wv = new WebView2();
        wv.Dock = DockStyle.Fill;
        wv.DefaultBackgroundColor = Color.FromArgb(255, 20, 21, 24);
        form.Controls.Add(wv);

        FormWindowState lastState = form.WindowState;
        Action refreshWebView = delegate
        {
            if (form.IsDisposed || wv.IsDisposed || form.WindowState == FormWindowState.Minimized) return;
            try
            {
                wv.Bounds = form.ClientRectangle;
                wv.Visible = false;
                wv.Visible = true;
                wv.PerformLayout();
                wv.Invalidate(true);
                wv.Update();
                if (wv.CoreWebView2 != null)
                {
                    wv.CoreWebView2.ExecuteScriptAsync("window.dispatchEvent(new Event('resize'))");
                }
            }
            catch { }
        };

        Action<CoreWebView2MemoryUsageTargetLevel> setMemoryLevel = delegate(CoreWebView2MemoryUsageTargetLevel level)
        {
            try
            {
                if (!wv.IsDisposed && wv.CoreWebView2 != null)
                {
                    wv.CoreWebView2.MemoryUsageTargetLevel = level;
                }
            }
            catch { }
        };

        var idleMemTimer = new System.Windows.Forms.Timer();
        idleMemTimer.Interval = 15000;
        idleMemTimer.Tick += delegate
        {
            idleMemTimer.Stop();
            setMemoryLevel(CoreWebView2MemoryUsageTargetLevel.Low);
        };

        form.Deactivate += delegate
        {
            if (form.WindowState != FormWindowState.Minimized)
            {
                idleMemTimer.Stop();
                idleMemTimer.Start();
            }
        };

        form.Activated += delegate
        {
            idleMemTimer.Stop();
            if (form.WindowState != FormWindowState.Minimized)
            {
                setMemoryLevel(CoreWebView2MemoryUsageTargetLevel.Normal);
            }
        };

        form.FormClosed += delegate
        {
            idleMemTimer.Stop();
            idleMemTimer.Dispose();
        };

        form.SizeChanged += delegate
        {
            if (form.WindowState == FormWindowState.Minimized)
            {
                idleMemTimer.Stop();
                setMemoryLevel(CoreWebView2MemoryUsageTargetLevel.Low);
            }
            else if (lastState == FormWindowState.Minimized)
            {
                idleMemTimer.Stop();
                setMemoryLevel(CoreWebView2MemoryUsageTargetLevel.Normal);
                try { form.BeginInvoke((MethodInvoker)delegate { refreshWebView(); }); } catch { }
            }
            lastState = form.WindowState;
        };

        form.Shown += async delegate
        {
            try
            {
                var userData = Path.Combine(baseDir, "data", "webview2");
                var opts = new CoreWebView2EnvironmentOptions(
                    "--disable-extensions --disable-sync --disable-background-mode " +
                    "--disable-background-networking --disable-component-update " +
                    "--disk-cache-size=10485760 --js-flags=--max-old-space-size=64"
                );
                var env = await CoreWebView2Environment.CreateAsync(null, userData, opts);
                await wv.EnsureCoreWebView2Async(env);
                var settings = wv.CoreWebView2.Settings;
                settings.IsStatusBarEnabled = false;
                settings.IsZoomControlEnabled = false;
                settings.IsPinchZoomEnabled = false;
                settings.IsSwipeNavigationEnabled = false;
                settings.AreBrowserAcceleratorKeysEnabled = false;
                settings.AreDevToolsEnabled = false;
                settings.AreDefaultContextMenusEnabled = false;
                wv.CoreWebView2.ProcessFailed += delegate(object s, CoreWebView2ProcessFailedEventArgs e)
                {
                    if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessExited ||
                        e.ProcessFailedKind == CoreWebView2ProcessFailedKind.BrowserProcessExited)
                    {
                        Launcher.LogError(baseDir, "WebView2 ProcessFailed: " + e.ProcessFailedKind);
                        try
                        {
                            if (!form.IsDisposed && wv.CoreWebView2 != null) wv.Reload();
                        }
                        catch { }
                    }
                };
                wv.CoreWebView2.NewWindowRequested += delegate(object s, CoreWebView2NewWindowRequestedEventArgs e)
                {
                    e.Handled = true;
                    if (!string.IsNullOrEmpty(e.Uri) && (e.Uri.StartsWith("http://") || e.Uri.StartsWith("https://")))
                    {
                        try { Process.Start(new ProcessStartInfo(e.Uri) { UseShellExecute = true }); } catch { }
                    }
                };
                wv.CoreWebView2.Navigate(url);
                if (form.WindowState == FormWindowState.Minimized)
                {
                    setMemoryLevel(CoreWebView2MemoryUsageTargetLevel.Low);
                }
                else if (Form.ActiveForm != form)
                {
                    idleMemTimer.Stop();
                    idleMemTimer.Start();
                }
            }
            catch (Exception ex)
            {
                var logPath = Launcher.LogError(baseDir, "WebView2 init error: " + ex);
                MessageBox.Show("Không thể khởi tạo WebView2:\n" + ex.Message + (logPath != null ? "\n\nChi tiết: " + logPath : ""), "Agy Quota", MessageBoxButtons.OK, MessageBoxIcon.Error);
                Application.Exit();
            }
        };

        Application.Run(form);
        return 0;
    }
}
