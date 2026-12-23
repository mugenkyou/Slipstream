// Slipstream.exe: starts desktop\launch_slipstream.pyw with the Python that ships next to it. It exists so that shortcuts,
// Task Manager's Startup list and the taskbar say "Slipstream" (with its icon) instead of "Python".
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("Slipstream")]
[assembly: AssemblyDescription("Slipstream")]
[assembly: AssemblyProduct("Slipstream")]
[assembly: AssemblyCompany("mugenkyou")]
[assembly: AssemblyCopyright("MIT License")]

static class Launcher
{
    [STAThread]
    static int Main(string[] args)
    {
        string root = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
        string line = "-I \"" + Path.Combine(root, @"desktop\launch_slipstream.pyw") + "\"";
        bool quit = false;
        foreach (string a in args)                       // only the app's own switches are passed on
        {
            if (a == "--background" || a == "--quit") line += " " + a;
            quit = quit || a == "--quit";
        }
        if (!quit && !HasWebView2())                     // the installer adds it; the portable copy cannot
        {
            if (MessageBox.Show("Slipstream needs the Microsoft Edge WebView2 Runtime, which this PC does not have.\n\nOpen Microsoft's download page?",
                    "Slipstream", MessageBoxButtons.YesNo) == DialogResult.Yes)
                Process.Start("https://go.microsoft.com/fwlink/p/?LinkId=2124703");
            return 1;
        }
        try
        {
            var start = new ProcessStartInfo(Path.Combine(root, @"runtime\python\pythonw.exe"), line);
            start.UseShellExecute = false;
            start.WorkingDirectory = root;
            var process = Process.Start(start);
            if (!quit) return 0;
            return process.WaitForExit(40000) ? process.ExitCode : 1;    // the installer waits for this before replacing files
        }
        catch (Exception e)
        {
            MessageBox.Show("Slipstream could not start: " + e.Message + "\n\nRun the Slipstream installer again to repair it.", "Slipstream");
            return 1;
        }
    }

    static bool HasWebView2()
    {
        const string client = @"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}";
        foreach (string key in new[] { @"HKEY_LOCAL_MACHINE\SOFTWARE\WOW6432Node\" + client, @"HKEY_CURRENT_USER\Software\" + client })
        {
            string version = Microsoft.Win32.Registry.GetValue(key, "pv", null) as string;
            if (!string.IsNullOrEmpty(version) && version != "0.0.0.0") return true;
        }
        return false;
    }
}
