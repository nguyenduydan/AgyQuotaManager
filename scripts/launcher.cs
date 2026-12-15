using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

static class Launcher
{
    [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
    static extern int SetCurrentProcessExplicitAppUserModelID(string appID);

    [DllImport("user32.dll")]
    static extern IntPtr SetProcessDpiAwarenessContext(IntPtr dpiContext);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool SetDllDirectory(string lpPathName);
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
                    var p = Path.Combine(d.Trim().Trim('"'), exe);
                    if (File.Exists(p)) return p;
                }
                catch { }
            }
        }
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
        if (args.Length >= 2 && args[0] == "--view")
        {
            try { SetCurrentProcessExplicitAppUserModelID("AgyQuota.App"); } catch { }
            try { SetProcessDpiAwarenessContext((IntPtr)(-4)); } catch { }
            var wv2Dir = Path.Combine(baseDir, "app", "webview2");
            try { SetDllDirectory(wv2Dir); } catch { }
            AppDomain.CurrentDomain.AssemblyResolve += delegate(object sender, ResolveEventArgs e)
            {
                var name = new AssemblyName(e.Name).Name + ".dll";
                var path = Path.Combine(wv2Dir, name);
                return File.Exists(path) ? Assembly.LoadFrom(path) : null;
            };
            return WebViewHost.Run(args[1], baseDir);
        }
        var script = Path.Combine(baseDir, "app", "agyquota.py");
        if (!File.Exists(script))
        {
            MessageBox.Show("Không tìm thấy file app\\agyquota.py.", "Agy Quota", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        var py = FindPython();
        if (py == null)
        {
            MessageBox.Show("Không tìm thấy Python. Vui lòng cài đặt Python 3.10+ và chọn \"Add Python to PATH\".", "Agy Quota", MessageBoxButtons.OK, MessageBoxIcon.Error);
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
                CreateNoWindow = true
            };
            Process.Start(psi);
            return 0;
        }
        catch (Exception ex)
        {
            MessageBox.Show("Không thể khởi chạy Agy Quota:\n" + ex.Message, "Agy Quota", MessageBoxButtons.OK, MessageBoxIcon.Error);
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

        form.Shown += async delegate
        {
            try
            {
                var userData = Path.Combine(baseDir, "data", "webview2");
                var env = await CoreWebView2Environment.CreateAsync(null, userData);
                await wv.EnsureCoreWebView2Async(env);
                wv.CoreWebView2.Settings.IsStatusBarEnabled = false;
                wv.CoreWebView2.Settings.IsZoomControlEnabled = true;
                wv.CoreWebView2.NewWindowRequested += delegate(object s, CoreWebView2NewWindowRequestedEventArgs e)
                {
                    e.Handled = true;
                    if (!string.IsNullOrEmpty(e.Uri) && (e.Uri.StartsWith("http://") || e.Uri.StartsWith("https://")))
                    {
                        try { Process.Start(new ProcessStartInfo(e.Uri) { UseShellExecute = true }); } catch { }
                    }
                };
                wv.CoreWebView2.Navigate(url);
            }
            catch (Exception ex)
            {
                MessageBox.Show("Không thể khởi tạo WebView2:\n" + ex.Message, "Agy Quota", MessageBoxButtons.OK, MessageBoxIcon.Error);
                Application.Exit();
            }
        };

        Application.Run(form);
        return 0;
    }
}
