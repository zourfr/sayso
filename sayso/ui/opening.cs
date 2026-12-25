// Part of Sayso's windows (see ui.cs). C# 5 only. Sayso comes and goes: the opening with its progress bar, the goodbye,
// and the line that says it is closed when it ended some other way.
using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Threading;

public static partial class Ui {
  [StructLayout(LayoutKind.Sequential)] struct Memory { public uint Size, Load; public ulong a, b, c, d, e, f, g; }
  [DllImport("kernel32.dll")] static extern bool GlobalMemoryStatusEx(ref Memory m);
  [DllImport("kernel32.dll")] static extern bool GetSystemTimes(out long idle, out long kernel, out long user);
  const double AtX = 180, AtY = 165; // where Sayso stands in opening.xaml
  static bool parting;               // it says goodbye already
  static Action letGo = delegate { }; // from here on, a new start is a real one

  static Window Figure() {
    var w = Load("opening.xaml");
    w.SourceInitialized += delegate { Style(w, NoActivate | ToolWindow | ClickThrough, true); };
    new WindowInteropHelper(w).EnsureHandle();
    return w;
  }
  static Rect Work(IntPtr near) { // in real pixels
    var area = new Box();
    InPixels(delegate { area = Info(MonitorFromWindow(near, 1)).Work; });
    return new Rect(area.L, area.T, area.R - area.L, area.B - area.T);
  }
  static double Unit(Window w) { // real pixels for each of WPF's
    var b = new Box();
    InPixels(delegate { GetWindowRect(new WindowInteropHelper(w).Handle, out b); });
    return Math.Max(0.5, (b.R - b.L) / w.Width);
  }
  // Moves the window so that Sayso stands at `p`.
  static void Stand(Window w, Point p) {
    double u = Unit(w);
    InPixels(delegate { SetWindowPos(new WindowInteropHelper(w).Handle, IntPtr.Zero, (int)(p.X - AtX * u), (int)(p.Y - AtY * u), 0, 0, 0x15); });
  }
  static Point FaceInBar(Rect area, string side, double u) { // see Place
    double left = side == "left" ? area.Left - 34 * u : side == "right" ? area.Right - 566 * u : area.Left + (area.Width - 600 * u) / 2;
    return new Point(left + 85 * u, area.Top + 44 * u);
  }
  static void Grow(Window w, double from, double to, int ms, IEasingFunction ease) {
    var size = Get<ScaleTransform>(w, "BuddySize");
    foreach (var p in new[] { ScaleTransform.ScaleXProperty, ScaleTransform.ScaleYProperty }) size.BeginAnimation(p, From(from, to, ms, ease));
  }
  static void Fade(Window w, string name, double to, int ms) { Get<UIElement>(w, name).BeginAnimation(UIElement.OpacityProperty, To(to, ms, Out)); }
  static void Wait(int ms, Action act) {
    var t = new DispatcherTimer(DispatcherPriority.Normal) { Interval = TimeSpan.FromMilliseconds(ms) };
    t.Tick += delegate { t.Stop(); act(); };
    t.Start();
  }
  static void Fly(Window w, Point from, Point to, int ms) {
    var clock = Stopwatch.StartNew();
    EventHandler frame = null;
    frame = delegate {
      double t = Math.Min(1, clock.ElapsedMilliseconds / (double)ms), s = Both.Ease(t);
      Stand(w, new Point(from.X + (to.X - from.X) * s, from.Y + (to.Y - from.Y) * s));
      if (t >= 1) CompositionTarget.Rendering -= frame;
    };
    CompositionTarget.Rendering += frame;
  }
  // Happy: a jump with squash and stretch, and light all around.
  static void Jump(Window w, double high) {
    var body = Get<ScaleTransform>(w, "SquashP");
    double[] tall = { 0.84, 1.12, 1.05, 0.88, 1.04, 1 };
    Through(body, ScaleTransform.ScaleYProperty, 640, tall);
    Through(body, ScaleTransform.ScaleXProperty, 640, Array.ConvertAll(tall, v => 1 + (1 - v) * 0.7));
    Through(Get<TranslateTransform>(w, "HopP"), TranslateTransform.YProperty, 640, 0, -high, -high * 0.9, 0, 0, 0);
    Get<UIElement>(w, "HappyP").Opacity = 1; Get<UIElement>(w, "EyesP").Opacity = 0;
    var light = new DoubleAnimationUsingKeyFrames();
    foreach (var k in new[] { new[] { 240, 0.95 }, new[] { 900, 0.5 } }) light.KeyFrames.Add(new EasingDoubleKeyFrame(k[1], KeyTime.FromTimeSpan(TimeSpan.FromMilliseconds(k[0])), Both));
    Get<UIElement>(w, "Glow").BeginAnimation(UIElement.OpacityProperty, light);
    foreach (var p in new[] { ScaleTransform.ScaleXProperty, ScaleTransform.ScaleYProperty })
      Through(Get<ScaleTransform>(w, "GlowSize"), p, 900, 0.8, 1.08, 1);
  }

  // ---- opening
  static readonly string[] Doing = { "Starting Sayso", "Reading your settings", "Getting the bar ready", "Ready" };
  static readonly double[] Far = { 0.32, 0.55, 0.92, 1 };
  static EventWaitHandle Signal(string name) { return new EventWaitHandle(false, EventResetMode.ManualReset, "Local\\Sayso.Opening." + name); }

  public static void Opening(string folder, int parent) {
    dir = folder;
    SetProcessDpiAwarenessContext(new IntPtr(-2));
    RenderOptions.ProcessRenderMode = RenderMode.SoftwareOnly;
    var steps = new[] { Signal("1"), Signal("2"), Signal("3"), Signal("4") }; // see opening.py
    if (steps[2].WaitOne(0) || steps[3].WaitOne(0)) return; // Sayso was quicker
    var app = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
    Process sayso = null;
    try { sayso = Process.GetProcessById(parent); } catch (Exception) { }
    using (var shown = Signal("shown")) using (var over = Signal("over")) {
      OpeningScene(delegate {
        if (steps[3].WaitOne(0) || sayso == null || sayso.HasExited) return -1;
        return steps[2].WaitOne(0) ? 3 : steps[1].WaitOne(0) ? 2 : steps[0].WaitOne(0) ? 1 : 0;
      }, delegate { over.Set(); }, app.Shutdown);
      shown.Set();
      app.Run();
      over.Set();
    }
  }
  // `at` says how far Sayso is, or -1 when it could not start. `over` is called when the bar can come.
  internal static Window OpeningScene(Func<int> at, Action over, Action end) {
    var w = Figure();
    Rect area = Work(GetForegroundWindow());
    var middle = new Point(area.Left + area.Width / 2, area.Top + area.Height * 0.46);
    double u = Unit(w);
    Stand(w, middle);
    w.Show();
    var clock = Stopwatch.StartNew();
    var now = Get<TextBlock>(w, "Now"); var why = Get<TextBlock>(w, "Why"); var fill = Get<Border>(w, "Fill");
    long idle0, kernel0, user0; GetSystemTimes(out idle0, out kernel0, out user0);
    int step = -1, asked = 0; bool bar = false, words = false, leaving = false; double hop = 0;
    Fade(w, "Buddy", 1, 140);
    Grow(w, 0.6, 1, 300, Over);
    var tick = new DispatcherTimer(DispatcherPriority.Normal) { Interval = TimeSpan.FromMilliseconds(40) };
    tick.Tick += delegate {
      double t = clock.ElapsedMilliseconds;
      if (leaving) return;
      int have = at();
      if (have < 0 || t > 90000) { leaving = true; foreach (string n in new[] { "Buddy", "Glow", "Track", "Words" }) Fade(w, n, 0, 160); Wait(200, delegate { tick.Stop(); w.Close(); end(); }); return; }
      if (t > 200 && t - hop > 1500 && have < 3 || hop == 0 && t > 200) { hop = t; Jump(w, hop < 400 ? 9 : 4); }
      if (!bar && t > 420) { bar = true; Fade(w, "Track", 1, 220); }
      if (have != step) {
        step = have;
        now.Text = Doing[step];
        fill.BeginAnimation(FrameworkElement.WidthProperty, To(190 * Far[step], step == 3 ? 260 : 2400, Out)); // it creeps on, so it never looks stuck
      }
      if (!words && t > 500 && have < 3) { words = true; Fade(w, "Words", 1, 180); }
      if (t > 5000 && t - asked > 3000 && have < 3) {
        asked = (int)t;
        long idle, kernel, user; GetSystemTimes(out idle, out kernel, out user);
        double all = kernel - kernel0 + user - user0; // kernel time holds the idle time too
        var memory = new Memory { Size = (uint)Marshal.SizeOf(typeof(Memory)) }; GlobalMemoryStatusEx(ref memory);
        why.Text = Reason((int)t / 1000, all > 0 ? (int)(100 - 100 * (idle - idle0) / all) : 0, (int)memory.Load, Fresh());
        why.Visibility = Visibility.Visible;
      }
      if (have == 3 && t > 850) {
        leaving = true;
        tick.Stop();
        Jump(w, 8);
        Wait(240, delegate { Fade(w, "Track", 0, 140); Fade(w, "Words", 0, 100); });
        Wait(360, delegate { // it becomes the face in the bar
          Fly(w, middle, FaceInBar(area, Side(), u), 460);
          Grow(w, 1, 0.38, 460, Both);
          Fade(w, "Glow", 0, 360);
          Wait(300, over);
          Wait(450, delegate { Fade(w, "Buddy", 0, 170); });
          Wait(660, delegate { w.Close(); end(); });
        });
      }
    };
    tick.Start();
    return w;
  }
  internal static string Reason(int seconds, int busy, int full, bool fresh) {
    if (seconds >= 30) return "Something may be stuck. Restart your PC. If that doesn't help, run Sayso's setup again and choose Repair.";
    if (full >= 90) return "Your PC is almost out of memory (" + full + "% in use). Close an app or some browser tabs to speed this up.";
    if (busy >= 85) return "Your PC is very busy right now (" + busy + "%). Sayso is waiting its turn. Closing a heavy app helps.";
    if (fresh) return "This is the first start after installing. Windows checks the new files once, so the next start is quicker.";
    return "This takes longer than usual. An antivirus may be checking Sayso's files. Nothing to do, just a moment.";
  }
  static bool Fresh() { // the setup sets this file's time
    try { return DateTime.Now - File.GetLastWriteTime(System.Reflection.Assembly.GetEntryAssembly().Location) < TimeSpan.FromMinutes(20); } catch (Exception) { return false; }
  }
  static string Side() {
    try {
      string saved = File.ReadAllText(System.IO.Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Sayso", "settings.json"));
      return Regex.Match(saved, "\"place\":\\s*\"(left|right)\"").Groups[1].Value;
    } catch (Exception) { return ""; }
  }

  // ---- goodbye. From Settings Sayso comes out of the bar; from the tray it looks out beside the clock.
  static void Goodbye(bool corner, string words = "Bye! See you soon.") {
    if (parting) return;
    parting = true;
    Send("t", "quit"); // what it was doing ends now, not after the show
    letGo();
    HideTray();
    var w = Figure();
    Rect area = Work(corner ? IntPtr.Zero : pillHandle);
    double u = Unit(w);
    Point from, to;
    if (corner) { from = new Point(area.Right - 100 * u, area.Bottom + 40 * u); to = new Point(area.Right - 100 * u, area.Bottom - 120 * u); }
    else { from = FaceInBar(area, home, u); to = new Point(area.Left + area.Width / 2, area.Top + area.Height * 0.42); }
    Stand(w, from);
    w.Show();
    Leave();
    if (setup != null) setup.Hide();
    double size = corner ? 0.75 : 1;
    int trip = corner ? 320 : 460;
    Get<TextBlock>(w, "Now").Text = words;
    Fade(w, "Buddy", 1, 90);
    Grow(w, corner ? 0.5 : 0.38, size, trip, Both);
    Fly(w, from, to, trip);
    Wait(trip, delegate {
      Jump(w, 7);
      Fade(w, "Words", 1, 160);
      Through(Get<RotateTransform>(w, "TiltP"), RotateTransform.AngleProperty, 760, -9, 9, -7, 6, 0); // it waves with all it has
    });
    Wait(trip + 900, delegate {
      Fade(w, "Words", 0, 140); Fade(w, "Glow", 0, 260);
      Grow(w, size, 0.2, 280, new BackEase { EasingMode = EasingMode.EaseIn, Amplitude = 0.35 });
      if (corner) Fly(w, to, from, 280);
      Wait(170, delegate { Fade(w, "Buddy", 0, 110); });
      Wait(320, Application.Current.Shutdown);
    });
  }

  // ---- "Sayso is closed.", for every other end
  public static void OnlyClosed(string folder) {
    dir = folder;
    SetProcessDpiAwarenessContext(new IntPtr(-2));
    RenderOptions.ProcessRenderMode = RenderMode.SoftwareOnly;
    var app = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
    app.Startup += delegate { Closed(); };
    app.Run();
  }
  static void Closed() {
    parting = true;
    letGo();
    HideTray();
    foreach (Window old in Application.Current.Windows) old.Hide();
    EventWaitHandle updating;
    if (EventWaitHandle.TryOpenExisting("Local\\Sayso.Updating", out updating)) { Application.Current.Shutdown(); return; }
    string exe = System.Reflection.Assembly.GetEntryAssembly() == null ? "" : System.Reflection.Assembly.GetEntryAssembly().Location;
    bool can = System.IO.Path.GetFileName(exe).Equals("Sayso.exe", StringComparison.OrdinalIgnoreCase);
    const string Is = "Sayso is closed.", Click = "Click to open Sayso.";
    var text = new TextBlock { Text = Is, FontSize = 15, FontWeight = FontWeights.SemiBold, TextAlignment = TextAlignment.Right, VerticalAlignment = VerticalAlignment.Center,
      FontFamily = new FontFamily("SF Pro Text, SF Pro Display, Inter, Segoe UI Variable Text, Segoe UI") }; // the Mac's font only when the user has it
    var room = new Border { Background = new SolidColorBrush(Color.FromArgb(1, 0, 0, 0)), Padding = new Thickness(12, 8, 12, 8), Child = text, Opacity = 0 };
    var w = new Window { Title = "Sayso is closed", Width = 200, Height = 40, WindowStyle = WindowStyle.None, AllowsTransparency = true, Background = null, Topmost = true,
      ShowInTaskbar = false, ShowActivated = false, ResizeMode = ResizeMode.NoResize, Content = room, Cursor = can ? Cursors.Hand : null };
    w.SourceInitialized += delegate { Style(w, NoActivate | ToolWindow, true); };
    Rect area = SystemParameters.WorkArea;
    w.Left = area.Right - w.Width - 12; w.Top = area.Bottom - w.Height - 10;
    bool light = Bright(w.Left + 60, w.Top, w.Width - 60, w.Height); // black on a light background, white on a dark one
    text.Foreground = light ? new SolidColorBrush(Color.FromRgb(0x1C, 0x1C, 0x1E)) : Brushes.White;
    text.Effect = new System.Windows.Media.Effects.DropShadowEffect { ShadowDepth = 0, BlurRadius = 7, Opacity = 0.75, Color = light ? Colors.White : Colors.Black };
    AutomationProperties.SetName(w, Is);
    Action<string> say = words => {
      text.BeginAnimation(UIElement.OpacityProperty, From(0, 1, 160, Out));
      text.Text = words;
    };
    var hide = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(2300) };
    hide.Tick += delegate {
      hide.Stop();
      room.BeginAnimation(UIElement.OpacityProperty, To(0, 200, Out));
      Wait(210, Application.Current.Shutdown);
    };
    if (can) {
      w.MouseEnter += delegate { hide.Stop(); say(Click); }; // it stays while the mouse is on it
      w.MouseLeave += delegate { say(Is); hide.Interval = TimeSpan.FromMilliseconds(1000); hide.Start(); };
      w.MouseLeftButtonUp += delegate {
        hide.Stop();
        try { System.Diagnostics.Process.Start(new ProcessStartInfo(exe) { UseShellExecute = false }); } catch (Exception) { }
        Application.Current.Shutdown();
      };
    }
    w.Show();
    room.BeginAnimation(UIElement.OpacityProperty, To(1, 200, Out));
    hide.Start();
  }
  static bool Bright(double x, double y, double wide, double high) {
    try {
      double u = System.Windows.Forms.Screen.PrimaryScreen.Bounds.Width / SystemParameters.PrimaryScreenWidth;
      using (var b = new System.Drawing.Bitmap(16, 4)) using (var all = new System.Drawing.Bitmap((int)(wide * u), (int)(high * u))) {
        using (var g = System.Drawing.Graphics.FromImage(all)) g.CopyFromScreen((int)(x * u), (int)(y * u), 0, 0, all.Size);
        using (var g = System.Drawing.Graphics.FromImage(b)) g.DrawImage(all, 0, 0, 16, 4);
        double sum = 0;
        for (int i = 0; i < 16; i++) for (int j = 0; j < 4; j++) sum += b.GetPixel(i, j).GetBrightness();
        return sum / 64 > 0.6;
      }
    } catch (Exception) { return false; }
  }
}
