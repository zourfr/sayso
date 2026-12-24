// Sayso.exe, the app: runs the bundled Python, or one of its helper roles (--ui, --read, --opening, --closed).
// Installing and removing is another program: installer.cs.
using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;

static class Host {
  [DllImport("python312.dll", CharSet = CharSet.Unicode, CallingConvention = CallingConvention.Cdecl)]
  static extern int Py_Main(int argc, [MarshalAs(UnmanagedType.LPArray, ArraySubType = UnmanagedType.LPWStr)] string[] argv);
  [DllImport("user32.dll")] static extern bool AllowSetForegroundWindow(int pid);

  [STAThread]
  static int Main(string[] args) {
    string role = args.Length > 0 ? args[0] : "";
    if (role == "--ui") { Ui.Run(args[1]); return 0; }
    if (role == "--read") { Reader.Run(); return 0; }
    if (role == "--opening") { Ui.Opening(args[1], int.Parse(args[2])); return 0; }
    if (role == "--closed") { Ui.OnlyClosed(args[1]); return 0; }
    // Already running? Then just bring its bar up. The name is taken here, before Python starts, so two quick starts
    // cannot both go on. ui.cs waits on the same event, and a signal sent before it does is kept.
    bool first;
    var open = new EventWaitHandle(false, EventResetMode.AutoReset, "Local\\Sayso.Open", out first);
    if (!first) { AllowSetForegroundWindow(-1); open.Set(); return 0; }
    string me = Assembly.GetExecutingAssembly().Location;
    if (!args.Contains("--background")) // the animation runs beside Python's start, in a process that ends with it
      try {
        string ui = Path.Combine(Path.GetDirectoryName(me), "lib", "sayso", "ui");
        Process.Start(new ProcessStartInfo(me, "--opening \"" + ui + "\" " + Process.GetCurrentProcess().Id) { UseShellExecute = false });
        args = args.Concat(new[] { "--opening" }).ToArray();
      } catch (Exception) { }
    var python = new[] { me, "-m", "sayso" }.Concat(args).ToArray();
    int code = Py_Main(python.Length, python);
    GC.KeepAlive(open);
    return code;
  }
}
