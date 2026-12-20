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
        try
        {
            var start = new ProcessStartInfo(Path.Combine(root, @"runtime\python\pythonw.exe"), line);
            start.UseShellExecute = false;
            start.WorkingDirectory = root;
            var process = Process.Start(start);
            if (quit) process.WaitForExit(40000);        // the installer waits for this before replacing files
            return 0;
        }
        catch (Exception e)
        {
            MessageBox.Show("Slipstream could not start: " + e.Message + "\n\nRun the Slipstream installer again to repair it.", "Slipstream");
            return 1;
        }
    }
}
