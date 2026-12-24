// The installer, a small program of its own. The same source makes two files:
//   the setup      compiled with SETUP, the app's files attached behind it as a zip; installs them for this user only, no administrator needed
//   Uninstall.exe  nothing attached; lies beside the app and removes it
// Kept apart from the app on purpose: a scanner that finds packed files, shortcuts for the keyboard, screenshots and deleting
// in one program takes it for malware.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Markup;
using System.Windows.Media;
using Microsoft.Win32;

static class Installer {
  [STAThread]
  static int Main(string[] args) {
#if SETUP
    using (var me = File.OpenRead(Assembly.GetExecutingAssembly().Location)) {
      try { using (new ZipArchive(me, ZipArchiveMode.Read, true)) { } } // the end of the file is missing when a download broke off
      catch (InvalidDataException) {
        if (!args.Contains("--quiet")) MessageBox.Show("This setup file is damaged. Download it again.", "Sayso Setup");
        return 1;
      }
      return Setup.Install(me, args);
    }
#else
    return Setup.Uninstall(args);
#endif
  }
}

static class Setup {
  const string Uninstaller = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\Sayso";
  const string AtLogin = @"Software\Microsoft\Windows\CurrentVersion\Run";
  // Tests set this to a folder of their own; the registry is then left alone.
  static readonly string Sandbox = Environment.GetEnvironmentVariable("SAYSO_SETUP_ROOT");
  static string Place(Environment.SpecialFolder f) {
    return Sandbox == null ? Environment.GetFolderPath(f) : Directory.CreateDirectory(Path.Combine(Sandbox, f.ToString())).FullName;
  }
  static string Home { get { return Path.Combine(Place(Environment.SpecialFolder.LocalApplicationData), "Programs", "Sayso"); } }
  static string Exe { get { return Path.Combine(Home, "Sayso.exe"); } }
  static string Remover { get { return Path.Combine(Home, "Uninstall.exe"); } }
  static string StartLink { get { return Path.Combine(Place(Environment.SpecialFolder.Programs), "Sayso.lnk"); } }
  static string DeskLink { get { return Path.Combine(Place(Environment.SpecialFolder.DesktopDirectory), "Sayso.lnk"); } }

  static void StopRunning() {
    using (new EventWaitHandle(false, EventResetMode.ManualReset, "Local\\Sayso.Updating")) StopAll(); // so it does not offer to open again
  }
  static void StopAll() {
    var ours = new List<KeyValuePair<DateTime, Process>>();
    foreach (var p in Process.GetProcessesByName("Sayso"))
      try {
        if (p.Id != Process.GetCurrentProcess().Id && string.Equals(p.MainModule.FileName, Exe, StringComparison.OrdinalIgnoreCase))
          ours.Add(new KeyValuePair<DateTime, Process>(p.StartTime, p));
      } catch (Exception) { } // it ended by itself
    // The first one started the others. Without it they end by themselves, and take the icon near the clock with them.
    bool first = true;
    foreach (var p in ours.OrderBy(x => x.Key).Select(x => x.Value))
      try {
        if (first || !p.WaitForExit(1500)) { p.Kill(); p.WaitForExit(4000); }
        first = false;
      } catch (Exception) { }
  }
  // Windows' own shortcut object: WScript.Shell cannot save one when the path has letters outside the PC's code page.
  [ComImport, Guid("00021401-0000-0000-C000-000000000046")] class ShellLink { }
  [ComImport, Guid("000214F9-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IShellLink { // in Windows' order; only the three with an argument are called
    void GetPath(); void GetIDList(); void SetIDList(); void GetDescription();
    void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string text);
    void GetWorkingDirectory();
    void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string folder);
    void GetArguments(); void SetArguments(); void GetHotkey(); void SetHotkey(); void GetShowCmd(); void SetShowCmd();
    void GetIconLocation(); void SetIconLocation(); void SetRelativePath(); void Resolve();
    void SetPath([MarshalAs(UnmanagedType.LPWStr)] string file);
  }
  static void Link(string where) {
    var link = (IShellLink)new ShellLink();
    link.SetPath(Exe); link.SetWorkingDirectory(Home); link.SetDescription("Say it, and your PC does it");
    ((System.Runtime.InteropServices.ComTypes.IPersistFile)link).Save(where, true);
  }
  // What an older version left behind could still be imported instead of the new code. Only used inside Home.
  static void Prune(DirectoryInfo dir, string name, HashSet<string> keep) {
    if (!dir.Exists || (dir.Attributes & FileAttributes.ReparsePoint) != 0) return; // never follow a link elsewhere
    foreach (var d in dir.GetDirectories()) {
      Prune(d, name + "\\" + d.Name, keep);
      try { if (!d.EnumerateFileSystemInfos().Any()) d.Delete(); } catch (Exception) { }
    }
    foreach (var f in dir.GetFiles())
      if (!keep.Contains(name + "\\" + f.Name)) try { f.Attributes = FileAttributes.Normal; f.Delete(); } catch (Exception) { }
  }
  static void Unpack(Stream payload, bool desktop, Action<double> progress) {
    StopRunning();
    using (var zip = new ZipArchive(payload, ZipArchiveMode.Read, true)) {
      double all = Math.Max(1, zip.Entries.Sum(e => e.Length)), done = 0;
      foreach (var e in zip.Entries) {
        string to = Path.Combine(Home, e.FullName);
        string folder = Path.GetDirectoryName(to);
        if (File.Exists(folder)) File.Delete(folder);
        Directory.CreateDirectory(folder);
        if (File.Exists(to)) File.SetAttributes(to, FileAttributes.Normal); // read-only would stop the update halfway
        using (var from = e.Open()) using (var file = File.Create(to)) from.CopyTo(file); // dated now: the opening tells a first start by it
        done += e.Length;
        progress(0.98 * done / all); // the shortcuts are the rest
      }
      var keep = new HashSet<string>(zip.Entries.Select(e => e.FullName.Replace('/', '\\')), StringComparer.OrdinalIgnoreCase);
      foreach (var name in new[] { "lib", "licenses" }) Prune(new DirectoryInfo(Path.Combine(Home, name)), name, keep);
    }
    Link(StartLink);
    if (desktop) Link(DeskLink);
    if (Sandbox != null) return;
    using (var k = Registry.CurrentUser.CreateSubKey(Uninstaller)) {
      k.SetValue("DisplayName", "Sayso"); k.SetValue("DisplayVersion", Version.Number); k.SetValue("DisplayIcon", Exe);
      k.SetValue("InstallLocation", Home); k.SetValue("Publisher", "Sayso");
      k.SetValue("UninstallString", "\"" + Remover + "\""); k.SetValue("QuietUninstallString", "\"" + Remover + "\" --quiet");
      k.SetValue("NoModify", 1); k.SetValue("NoRepair", 1);
      k.SetValue("EstimatedSize", (int)(new DirectoryInfo(Home).GetFiles("*", SearchOption.AllDirectories).Sum(f => f.Length) / 1024));
    }
  }
  internal static Window Load(string styles, string mascot, string page) {
    return (Window)XamlReader.Parse(page.Replace("{STYLES}", styles).Replace("{MASCOT}", mascot.Replace("@", "")));
  }
  static Window Page() { return Load(Text("styles.xaml"), Text("mascot.xaml"), Text("install.xaml")); }
  static string Text(string name) {
    using (var r = new StreamReader(Assembly.GetExecutingAssembly().GetManifestResourceStream(name))) return r.ReadToEnd();
  }
  static T Get<T>(Window w, string n) where T : class { return (T)w.FindName(n); }

  // Runs `work` away from the window while the bar and the sky show how far it is. Ends with what went wrong, or null.
  static async Task<string> Show(Window w, Stage scene, Action<Action<double>> work) {
    var bar = Get<ProgressBar>(w, "Bar"); var tick = Get<CheckBox>(w, "Tick"); var go = Get<Button>(w, "Go"); var shut = Get<Button>(w, "Shut");
    scene.Locked = true; // half an app is worse than waiting
    go.IsEnabled = shut.IsEnabled = tick.IsEnabled = false;
    bar.BeginAnimation(ProgressBar.ValueProperty, null);
    bar.Visibility = Visibility.Visible;
    Stage.Move(tick, UIElement.OpacityProperty, null, 0, 120, 0, Stage.Out);
    Stage.Move(bar, UIElement.OpacityProperty, null, 1, 200, 100, Stage.Out);
    scene.Gaze(0, 2.5);
    Stage.Swap(Get<TextBlock>(w, "Body"), "This takes a few seconds.");
    IProgress<double> at = new Progress<double>(v => { Stage.Move(bar, ProgressBar.ValueProperty, null, v, 240, 0, Stage.Out); scene.Climb(v); });
    string problem = null;
    try { await Task.Run(() => { work(at.Report); at.Report(1); }); } catch (Exception ex) { problem = ex.Message; }
    if (problem == null) await Task.Delay(320); // let the bar arrive
    tick.Visibility = Visibility.Hidden;
    scene.Locked = false;
    go.IsEnabled = shut.IsEnabled = true;
    bar.Visibility = Visibility.Hidden;
    scene.Gaze(0, 0);
    if (problem != null) {
      if (problem.Length > 160) problem = problem.Substring(0, 160) + "...";
      w.Height = 580; // room for the message; the choice made in the box still counts
      Stage.Swap(Get<TextBlock>(w, "Heading"), "That didn't work"); Stage.Swap(Get<TextBlock>(w, "Body"), "Couldn't finish. Quit Sayso if it's open, check there's free space, then try again.\n\nWindows said: " + problem);
      go.Content = "Try again";
      scene.Climb(0);
      scene.No();
    }
    return problem;
  }
  static Stage Open(Window w) {
    Palette.Dress(w, "auto"); // light or dark, like Windows
    Get<Button>(w, "Shut").Click += delegate { w.Close(); };
    Get<Border>(w, "Sky").MouseLeftButtonDown += delegate { w.DragMove(); };
    var scene = new Stage(w, "");
    scene.Entered = delegate { Stage.Enter(Get<StackPanel>(w, "Words"), 1, 120); };
    return scene;
  }
  // The version that is installed. Null when there is none, 0.0 when the file doesn't say.
  internal static System.Version Installed() {
    if (!File.Exists(Exe)) return null;
    System.Version v;
    return System.Version.TryParse(FileVersionInfo.GetVersionInfo(Exe).FileVersion ?? "", out v) ? v : new System.Version(0, 0);
  }
  // What this setup would do to it: heading (also on the button), text, heading while it works, heading and text when it's done.
  internal static string[] Say(System.Version have, System.Version mine) {
    string to = "v" + mine.ToString(3), find = "You'll find it in the Start menu.", stay = "Your keys, settings and routines stay as they are.";
    if (have == null) return new[] { "Install Sayso", "Say it, and your PC does it. Installs just for you, no administrator needed.", "Installing Sayso", "Sayso is installed", find };
    if (have.Major == 0 && have.Minor == 0) return new[] { "Update Sayso to " + to, stay, "Updating Sayso", "Sayso is now " + to, find };
    string from = "v" + have.ToString(3);
    if (have < mine) return new[] { "Update Sayso to " + to, "You have " + from + ". " + stay, "Updating Sayso", "Sayso is now " + to, find };
    if (have > mine) return new[] { "Downgrade Sayso to " + to, "You have " + from + ", which is newer. Your keys and routines stay, but settings this older version doesn't know go back to normal.",
      "Downgrading Sayso", "Sayso is back on " + to, "To get the newer one again, run its setup." };
    return new[] { "Repair Sayso", "You already have " + to + ". This puts any missing or damaged files back. " + stay, "Repairing Sayso", "Sayso is repaired", "All files of " + to + " are back in place." };
  }
  internal static Stage InstallScene(Window w, System.Version have, System.Version mine, Action<bool, Action<double>> work, Action open) {
    var scene = Open(w);
    bool done = false;
    var go = Get<Button>(w, "Go"); var title = Get<TextBlock>(w, "Heading"); var body = Get<TextBlock>(w, "Body");
    var desktop = Get<CheckBox>(w, "Tick");
    bool fresh = have == null; string[] say = Say(have, mine);
    title.Text = say[0]; body.Text = say[1]; go.Content = fresh ? "Install" : say[0];
    if (!fresh) desktop.Visibility = Visibility.Hidden;
    go.Click += async delegate {
      if (done) { open(); w.Close(); return; }
      bool icon = desktop.IsChecked == true && fresh;
      Stage.Swap(title, say[2]);
      go.Content = "One moment";
      if (await Show(w, scene, report => work(icon, report)) != null) return;
      done = true;
      Stage.Swap(title, say[3]);
      Stage.Swap(body, say[4]);
      go.Content = "Open Sayso";
      go.Focus();
      scene.Cheer();
    };
    return scene;
  }
  public static int Install(Stream payload, string[] args) {
    if (args.Contains("--quiet"))
      try { Unpack(payload, args.Contains("--desktop"), v => { }); return 0; }
      catch (Exception ex) { Console.Error.WriteLine(ex.Message); return 1; }
    var w = Page();
    InstallScene(w, Installed(), new System.Version(Version.Number), (icon, report) => { payload.Position = 0; Unpack(payload, icon, report); },
      delegate { Process.Start(new ProcessStartInfo(Exe) { WorkingDirectory = Home }); }).Prepare();
    new Application().Run(w);
    return 0;
  }

  [DllImport("advapi32.dll", CharSet = CharSet.Unicode)] static extern bool CredEnumerate(string filter, int flags, out int count, out IntPtr list);
  [DllImport("advapi32.dll")] static extern void CredFree(IntPtr list);
  [DllImport("advapi32.dll", CharSet = CharSet.Unicode)] static extern bool CredDelete(string target, int type, int flags);
  static Stage RemoveScene(Window w, Action<bool, Action<double>> work) {
    var scene = Open(w);
    bool done = false;
    var go = Get<Button>(w, "Go"); var title = Get<TextBlock>(w, "Heading"); var body = Get<TextBlock>(w, "Body");
    title.Text = "Remove Sayso?"; body.Text = "The app and its shortcuts will be deleted.";
    go.Content = "Remove"; Get<CheckBox>(w, "Tick").Content = "Also delete my keys, sign-in and settings";
    go.Click += async delegate {
      if (done) { w.Close(); return; }
      bool forget = Get<CheckBox>(w, "Tick").IsChecked == true;
      Stage.Swap(title, "Removing Sayso");
      go.Content = "One moment";
      if (await Show(w, scene, report => work(forget, report)) != null) return;
      done = true;
      Stage.Swap(title, "Sayso is removed"); Stage.Swap(body, "Thanks for trying it.");
      go.Content = "Close";
      scene.Climb(0);
      scene.Sink();
      await Task.Delay(2600);
      w.Close();
    };
    return scene;
  }
  static void ForgetKeys() {
    IntPtr list; int count;
    if (!CredEnumerate("Sayso *", 0, out count, out list)) return; // none
    try {
      for (int i = 0; i < count; i++) {
        IntPtr one = Marshal.ReadIntPtr(list, i * IntPtr.Size);
        string name = Marshal.PtrToStringUni(Marshal.ReadIntPtr(one, 8)); // after flags and type
        if (name.StartsWith("Sayso key ") || name.StartsWith("Sayso ChatGPT sign-in") || name.EndsWith(" API key")) CredDelete(name, 1, 0);
      }
    } finally { CredFree(list); }
  }
  // Everything but the folder itself.
  static void Forget(bool forget, Action<double> report) {
    StopRunning();
    report(0.5);
    File.Delete(StartLink); File.Delete(DeskLink);
    if (Sandbox != null) return;
    if (forget) {
      ForgetKeys();
      string data = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Sayso");
      if (Directory.Exists(data)) Directory.Delete(data, true);
    }
    report(0.8);
    using (var k = Registry.CurrentUser.OpenSubKey(AtLogin, true)) if (k != null) k.DeleteValue("Sayso", false);
    Registry.CurrentUser.DeleteSubKeyTree(Uninstaller, false); // last, so a failed try can be repeated from Windows Settings
  }
  // Windows can move a running program but not delete it. So this one steps aside into the folder for temporary files, which
  // Windows clears by itself, and then removes its old place. No second program is needed.
  static void RemoveHome() {
    Environment.CurrentDirectory = Environment.SystemDirectory;
    try { File.Move(Remover, Path.Combine(Path.GetTempPath(), "Sayso-removed-" + Guid.NewGuid().ToString("N").Substring(0, 8) + ".exe")); } catch (Exception) { }
    for (int i = 0; i < 20 && Directory.Exists(Home); i++) // what just ended may hold its files for a moment
      try {
        foreach (var f in new DirectoryInfo(Home).GetFiles("*", SearchOption.AllDirectories)) if (f.IsReadOnly) f.IsReadOnly = false;
        Directory.Delete(Home, true);
      } catch (Exception) { Thread.Sleep(250); }
  }
  public static int Uninstall(string[] args) {
    string home = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
    // Only ever delete the folder Sayso itself made.
    if (!string.Equals(home, Home, StringComparison.OrdinalIgnoreCase)) return 2;
    if (args.Contains("--quiet")) Forget(false, v => { });
    else {
      var w = Page();
      bool removed = false;
      RemoveScene(w, (forget, report) => { Forget(forget, report); removed = true; }).Prepare();
      new Application().Run(w);
      if (!removed) return 1;
    }
    RemoveHome();
    return 0;
  }
}
