// Sayso's windows. Talks to Python in JSON lines: commands on stdin, what the user did on stdout.
// C# 5 only: this is built with the compiler that comes with Windows.
using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Automation.Peers;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Shapes;
using System.Windows.Threading;

public static partial class Ui {
  [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll")] static extern int GetWindowTextLength(IntPtr h);
  [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr h, int i);
  [DllImport("user32.dll")] static extern int SetWindowLong(IntPtr h, int i, int v);
  [DllImport("user32.dll")] static extern bool SetWindowDisplayAffinity(IntPtr h, uint a);
  [DllImport("user32.dll")] static extern bool RegisterHotKey(IntPtr h, int id, uint mods, uint vk);
  [DllImport("user32.dll")] static extern bool UnregisterHotKey(IntPtr h, int id);
  [DllImport("user32.dll")] static extern bool AllowSetForegroundWindow(int pid);
  [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr c);
  const int NoActivate = 0x08000000, ToolWindow = 0x80, ClickThrough = 0x20;

  static string dir;
  static Window pill, setup, pointer;
  static IntPtr pillHandle, lastApp;
  static readonly JavaScriptSerializer json = new JavaScriptSerializer();
  static StreamWriter output;
  const bool motion = true;
  // Always on: the user wants Sayso animated even when Windows' own animation effects are off.
  static bool working, hasKey, loading, speak;
  static string task = "", state = "ready", home = "center", mode = "auto", theme = "auto";
  static int step = 1;
  static readonly Random random = new Random();
  static readonly IEasingFunction Out = new QuarticEase { EasingMode = EasingMode.EaseOut };
  static readonly IEasingFunction Both = new SineEase { EasingMode = EasingMode.EaseInOut };
  static readonly IEasingFunction Over = new BackEase { EasingMode = EasingMode.EaseOut, Amplitude = 0.45 }; // for things that carry others, never for text

  // ---- plumbing
  static Window Load(string file) {
    string mascot = File.ReadAllText(System.IO.Path.Combine(dir, "mascot.xaml"));
    string x = File.ReadAllText(System.IO.Path.Combine(dir, file))
      .Replace("{STYLES}", File.ReadAllText(System.IO.Path.Combine(dir, "styles.xaml")))
      .Replace("{MASCOT:P}", mascot.Replace("@", "P")).Replace("{MASCOT:S}", mascot.Replace("@", "S"));
    return (Window)XamlReader.Parse(x);
  }
  static T Get<T>(Window w, string name) where T : class { return (T)w.FindName(name); }
  static void Show(UIElement e, bool on) { e.Visibility = on ? Visibility.Visible : Visibility.Collapsed; }
  static void Send(params object[] pairs) {
    var d = new Dictionary<string, object>();
    for (int i = 0; i < pairs.Length; i += 2) d[(string)pairs[i]] = pairs[i + 1];
    lock (output) { output.WriteLine(json.Serialize(d)); output.Flush(); }
  }
  static DoubleAnimation To(double to, int ms, IEasingFunction ease) {
    return new DoubleAnimation(to, TimeSpan.FromMilliseconds(ms)) { EasingFunction = ease };
  }
  static void Loop(Animatable t, DependencyProperty p, double from, double to, int ms) {
    t.BeginAnimation(p, Endless(new DoubleAnimation(from, to, TimeSpan.FromMilliseconds(ms)) { AutoReverse = true, EasingFunction = Both }));
  }
  // What goes on and on gets 30 pictures a second: half the work, and nobody sees it. Short movements keep the screen's own speed.
  static DoubleAnimation Endless(DoubleAnimation a) {
    a.RepeatBehavior = RepeatBehavior.Forever;
    Timeline.SetDesiredFrameRate(a, 30);
    return a;
  }
  static void Style(Window w, int add, bool on) {
    IntPtr h = new WindowInteropHelper(w).Handle;
    int s = GetWindowLong(h, -20);
    SetWindowLong(h, -20, on ? s | add : s & ~add);
  }
  static void HideFromCapture(Window w) {
    // The model must see the user's apps, not this one.
    if (Environment.GetEnvironmentVariable("SAYSO_CAPTURABLE") != "1")
      SetWindowDisplayAffinity(new WindowInteropHelper(w).EnsureHandle(), 0x11);
  }
  static Brush Shimmer() {
    var b = new LinearGradientBrush { StartPoint = new Point(0, 0), EndPoint = new Point(1, 0) };
    b.GradientStops.Add(new GradientStop(Color.FromRgb(207, 224, 247), 0.0));
    b.GradientStops.Add(new GradientStop(Colors.White, 0.5));
    b.GradientStops.Add(new GradientStop(Color.FromRgb(207, 224, 247), 1.0));
    var move = new TranslateTransform();
    b.RelativeTransform = move;
    move.BeginAnimation(TranslateTransform.XProperty, Endless(new DoubleAnimation(-0.9, 0.9, TimeSpan.FromMilliseconds(1500))));
    return b;
  }
  static void Blink(Window w, string id) {
    var t = new DispatcherTimer { Interval = TimeSpan.FromSeconds(3.4) };
    t.Tick += delegate {
      t.Interval = TimeSpan.FromSeconds(2.4 + random.NextDouble() * 3);
      if (!w.IsVisible) return;
      var times = new RepeatBehavior(random.Next(5) == 0 ? 2 : 1);
      foreach (string eye in new[] { "EyeL", "EyeR" })
        Get<ScaleTransform>(w, eye + id).BeginAnimation(ScaleTransform.ScaleYProperty,
          new DoubleAnimation(1, 0.1, TimeSpan.FromMilliseconds(80)) { AutoReverse = true, RepeatBehavior = times, EasingFunction = Both });
    };
    t.Start();
  }

  // ---- motion. Short, eased out, and always able to turn round half way.
  static DoubleAnimation From(double from, double to, int ms, IEasingFunction ease) {
    return new DoubleAnimation(from, to, TimeSpan.FromMilliseconds(ms)) { EasingFunction = ease };
  }
  // From where it is now through the given values. The last one is where it rests.
  static void Through(Animatable t, DependencyProperty p, int ms, params double[] values) {
    var a = new DoubleAnimationUsingKeyFrames { Duration = TimeSpan.FromMilliseconds(ms) };
    for (int i = 0; i < values.Length; i++)
      a.KeyFrames.Add(new EasingDoubleKeyFrame(values[i], KeyTime.FromPercent((i + 1.0) / values.Length), Both));
    t.BeginAnimation(p, a);
  }
  // Waits at `from` for its turn, then moves to `to`, where it also rests without the animation.
  static DoubleAnimationUsingKeyFrames Later(double from, double to, int wait, int ms) {
    var a = new DoubleAnimationUsingKeyFrames { FillBehavior = FillBehavior.Stop };
    a.KeyFrames.Add(new DiscreteDoubleKeyFrame(from, KeyTime.FromTimeSpan(TimeSpan.Zero)));
    a.KeyFrames.Add(new DiscreteDoubleKeyFrame(from, KeyTime.FromTimeSpan(TimeSpan.FromMilliseconds(wait))));
    a.KeyFrames.Add(new EasingDoubleKeyFrame(to, KeyTime.FromTimeSpan(TimeSpan.FromMilliseconds(wait + ms)), Out));
    return a;
  }
  // Each thing has a turn number. What was planned for an older turn does not happen.
  static readonly Dictionary<object, int> turns = new Dictionary<object, int>();
  static int Turn(object of) { int n; turns.TryGetValue(of, out n); return turns[of] = n + 1; }
  static void After(int ms, object of, Action act) {
    int mine = Turn(of);
    var t = new DispatcherTimer(DispatcherPriority.Normal) { Interval = TimeSpan.FromMilliseconds(ms) };
    t.Tick += delegate { t.Stop(); if (turns[of] == mine) act(); };
    t.Start();
  }
  static TranslateTransform Slide(UIElement e) {
    var t = e.RenderTransform as TranslateTransform;
    if (t == null || t.IsFrozen) e.RenderTransform = t = new TranslateTransform();
    return t;
  }
  // Comes in from below. Buttons only fade, because their transform belongs to the press.
  static void Enter(UIElement e, int wait) {
    e.BeginAnimation(UIElement.OpacityProperty, Later(0, 1, wait, 170));
    if (!(e is Button)) Slide(e).BeginAnimation(TranslateTransform.YProperty, Later(8, 0, wait, 200));
  }
  // Lets a screen reader say the new text.
  static void Tell(string name) {
    if (!AutomationPeer.ListenerExists(AutomationEvents.LiveRegionChanged)) return;
    var peer = UIElementAutomationPeer.CreatePeerForElement(Get<UIElement>(pill, name));
    if (peer != null) peer.RaiseAutomationEvent(AutomationEvents.LiveRegionChanged);
  }
  static readonly HashSet<UIElement> leavingParts = new HashSet<UIElement>();
  // Shows or hides a part of the pill. New parts come from below, old ones leave upwards.
  static void Swap(string name, bool on, bool atOnce) {
    var e = Get<UIElement>(pill, name);
    bool there = e.Visibility == Visibility.Visible;
    if ((there && !leavingParts.Contains(e)) == on) return;
    e.IsHitTestVisible = on;
    if (on) {
      Turn(e);
      leavingParts.Remove(e);
      Show(e, true);
      e.BeginAnimation(UIElement.OpacityProperty, there ? To(1, 150, Out) : From(0, 1, 180, Out));
      if (!(e is Button)) Slide(e).BeginAnimation(TranslateTransform.YProperty, there ? To(0, 150, Out) : From(9, 0, 220, Out));
      return;
    }
    if (atOnce) { Turn(e); leavingParts.Remove(e); Show(e, false); return; }
    leavingParts.Add(e);
    e.BeginAnimation(UIElement.OpacityProperty, To(0, 100, Out));
    if (!(e is Button)) Slide(e).BeginAnimation(TranslateTransform.YProperty, To(-7, 110, Out));
    After(110, e, delegate { leavingParts.Remove(e); Show(e, false); });
  }
  static void Pop(Button b) {
    var t = b.RenderTransform as ScaleTransform;
    if (t == null || t.IsFrozen) b.RenderTransform = t = new ScaleTransform();
    foreach (var p in new[] { ScaleTransform.ScaleXProperty, ScaleTransform.ScaleYProperty }) {
      var a = From(0.78, 1, 240, Over);
      a.FillBehavior = FillBehavior.Stop;
      t.BeginAnimation(p, a);
    }
  }
  static void PopIn(string name, bool on) {
    var b = Get<Button>(pill, name);
    bool was = b.Visibility == Visibility.Visible;
    Show(b, on);
    if (on && !was) Pop(b);
  }

  // The whole bar. Typing works from the first moment; only the picture is still arriving.
  static bool leaving;
  static bool Up { get { return pill.IsVisible && !leaving; } }
  static void Whole(bool start, double opacity, double y, double scale, int ms, IEasingFunction ease) {
    Get<UIElement>(pill, "Stack").BeginAnimation(UIElement.OpacityProperty, start ? From(0, opacity, 140, Out) : To(opacity, Math.Min(ms, 140), Out));
    Get<TranslateTransform>(pill, "StackMove").BeginAnimation(TranslateTransform.YProperty, start ? From(-16, y, ms, ease) : To(y, ms, ease));
    var size = Get<ScaleTransform>(pill, "StackScale");
    foreach (var p in new[] { ScaleTransform.ScaleXProperty, ScaleTransform.ScaleYProperty })
      size.BeginAnimation(p, start ? From(0.94, scale, ms, ease) : To(scale, ms, ease));
  }
  static void Arrive() {
    if (Up) return;
    var stack = Get<UIElement>(pill, "Stack");
    bool back = pill.IsVisible; // called back while it was leaving
    Turn(stack);
    leaving = false;
    stack.IsHitTestVisible = true;
    Whole(!back, 1, 0, 1, back ? 160 : 260, back ? Out : Over);
    pill.Show();
  }
  static void Leave() {
    if (!Up) return;
    var stack = Get<UIElement>(pill, "Stack");
    leaving = true;
    stack.IsHitTestVisible = false;
    Whole(false, 0, -10, 0.97, 120, Out);
    After(130, stack, delegate { leaving = false; pill.Hide(); Unfix(false); spoken = ""; HeardShown(); Wait(3000, Tidy); });
  }
  // Out of sight it gives back the memory that cards and pictures took.
  static void Tidy() {
    if (pill.IsVisible) return;
    GC.Collect(); GC.WaitForPendingFinalizers(); GC.Collect();
    SetProcessWorkingSetSize(new IntPtr(-1), new IntPtr(-1), new IntPtr(-1));
  }
  [DllImport("kernel32.dll")] static extern bool SetProcessWorkingSetSize(IntPtr process, IntPtr least, IntPtr most);

  // ---- the mascot
  static void Squash(int ms, params double[] tall) {
    var t = Get<ScaleTransform>(pill, "SquashP");
    Through(t, ScaleTransform.ScaleYProperty, ms, tall);
    Through(t, ScaleTransform.ScaleXProperty, ms, Array.ConvertAll(tall, v => 1 + (1 - v) * 0.7));
  }
  static void Look(double x, double y, int ms) {
    var look = Get<TranslateTransform>(pill, "LookP");
    look.BeginAnimation(TranslateTransform.XProperty, To(x, ms, Out));
    look.BeginAnimation(TranslateTransform.YProperty, To(y, ms, Out));
  }
  static double Lean() { return shown == "Ask" ? 7 : state == "listening" ? 9 : state == "paused" ? -5 : 0; }
  static void Pose() {
    bool talking = state == "working" || state == "teach";
    Get<RotateTransform>(pill, "TiltP").BeginAnimation(RotateTransform.AngleProperty, To(Lean(), 240, Out));
    var lids = Get<ScaleTransform>(pill, "LidsP"); // sleepy when paused, wide awake when listening
    lids.BeginAnimation(ScaleTransform.ScaleYProperty, To(state == "paused" ? 0.3 : state == "listening" ? 1.14 : 1, 220, Out));
    if (shown == "Ask") Look(1, 3.4, 200);
    else if (talking) Look(3, 2, 200);
    else if (state == "listening") Look(3, -1.5, 200);
    else if (state == "paused") Look(0, 2.6, 260);
    else if (shown == "Result") Look(1, 3.2, 200);
    else Look(0, 0, 200);
  }
  static void Shake() { Through(Get<TranslateTransform>(pill, "HopP"), TranslateTransform.XProperty, 380, -2.6, 2.6, -2, 1.4, 0); }
  static void Cheer() {
    Squash(560, 0.8, 1.14, 1.04, 0.9, 1.03, 1);
    Through(Get<TranslateTransform>(pill, "HopP"), TranslateTransform.YProperty, 560, 0, -5, -5.5, 0, 0, 0);
    foreach (string n in new[] { "HappyP", "EyesP" }) { // these eyes for a second, then the others again
      var a = new DoubleAnimationUsingKeyFrames { Duration = TimeSpan.FromMilliseconds(1100), FillBehavior = FillBehavior.Stop };
      a.KeyFrames.Add(new DiscreteDoubleKeyFrame(n == "HappyP" ? 1 : 0, KeyTime.FromTimeSpan(TimeSpan.Zero)));
      Get<UIElement>(pill, n).BeginAnimation(UIElement.OpacityProperty, a);
    }
  }
  [DllImport("user32.dll")] static extern bool GetCursorPos(out Spot p);
  static Spot mouse;
  // Looks at a place on the screen, in real pixels.
  static void LookAt(Spot at) {
    double x = 0, y = 0;
    InPixels(delegate {
      Box b; GetWindowRect(pillHandle, out b);
      double scale = (b.R - b.L) / pill.Width;
      var face = Get<Grid>(pill, "Grip").TranslatePoint(new Point(26, 24), Get<UIElement>(pill, "Stack")) + new Vector((pill.Width - Get<StackPanel>(pill, "Stack").ActualWidth) / 2, 14);
      x = (at.X - b.L) / scale - face.X; y = (at.Y - b.T) / scale - face.Y;
    });
    double far = Math.Sqrt(x * x + y * y) + 90; // small moves when it is near, never more than the face has room for
    Look(3.6 * x / far, 3 * y / far, 260);
  }
  static void Watch() {
    if (!Up || state != "ready" || shown == "Result") return;
    var now = new Spot();
    InPixels(delegate { GetCursorPos(out now); });
    if (Math.Abs(now.X - mouse.X) + Math.Abs(now.Y - mouse.Y) < 6) return;
    mouse = now;
    LookAt(now);
  }

  // ---- screens. Windows gives this process scaled numbers, so real pixels need the other view for a moment.
  [StructLayout(LayoutKind.Sequential)] struct Box { public int L, T, R, B; }
  [StructLayout(LayoutKind.Sequential)] struct Spot { public int X, Y; }
  [StructLayout(LayoutKind.Sequential)] struct Screen { public int Size; public Box All, Work; public int Flags; }
  [DllImport("user32.dll")] static extern IntPtr SetThreadDpiAwarenessContext(IntPtr c);
  [DllImport("user32.dll")] static extern IntPtr MonitorFromPoint(Spot p, uint f);
  [DllImport("user32.dll")] static extern IntPtr MonitorFromWindow(IntPtr h, uint f);
  [DllImport("user32.dll")] static extern bool GetMonitorInfo(IntPtr m, ref Screen s);
  [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out Box b);
  [DllImport("user32.dll")] static extern bool IsWindow(IntPtr h);
  [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int w, int hh, uint f);
  static void InPixels(Action a) {
    IntPtr was = SetThreadDpiAwarenessContext(new IntPtr(-4));
    try { a(); } finally { SetThreadDpiAwarenessContext(was); }
  }
  static Screen Info(IntPtr monitor) {
    var s = new Screen { Size = Marshal.SizeOf(typeof(Screen)) };
    GetMonitorInfo(monitor, ref s);
    return s;
  }
  static void Place(string side, IntPtr near) {
    int moved = 0;
    InPixels(delegate {
      var area = Info(MonitorFromWindow(near, 1)).Work;
      for (int i = 0; i < 2; i++) { // a display with another scale changes the size, so measure again
        Box me; GetWindowRect(pillHandle, out me);
        int w = me.R - me.L, edge = (int)(34 * w / pill.Width);
        int x = side == "left" ? area.L - edge : side == "right" ? area.R - w + edge : area.L + (area.R - area.L - w) / 2;
        SetWindowPos(pillHandle, IntPtr.Zero, x, area.T, 0, 0, 0x15);
        moved += x - me.L;
      }
    });
    if (!Up || Math.Abs(moved) < 8) return; // it lands with a short slide from where it was
    Get<TranslateTransform>(pill, "StackMove").BeginAnimation(TranslateTransform.XProperty, From(moved > 0 ? -34 : 34, 0, 240, Out));
    Get<UIElement>(pill, "Stack").BeginAnimation(UIElement.OpacityProperty, From(0.3, 1, 160, Out));
  }
  static void MoveAside(int x) {
    bool right = false;
    InPixels(delegate { var a = Info(MonitorFromWindow(pillHandle, 1)).All; right = x < (a.L + a.R) / 2; });
    Place(right ? "right" : "left", pillHandle);
  }

  // ---- looks
  static void Theme(Window w) { if (w != null) Palette.Dress(w, theme); }

  // ---- reading aloud
  static dynamic voice;
  static bool aloud; // the user asked for this text, so the answer does not talk over it
  static void Aloud(string text) {
    bool was = speak;
    aloud = false; speak = true;
    try { Say(text.Length > 700 ? text.Substring(0, 1) : text); if (text.Length > 700) voice.Speak(text, 19); } catch (Exception) { } // the first Say makes the voice
    speak = was; aloud = text != "";
  }
  static void Say(string text) {
    try {
      if (text == "") aloud = false; else if (aloud) return;
      if (text == "") { if (voice != null) voice.Speak("", 3); return; }
      if (!speak) return;
      if (voice == null) voice = Activator.CreateInstance(Type.GetTypeFromProgID("SAPI.SpVoice"));
      voice.Speak(text.Length > 700 ? text.Substring(0, 700) : text, 19); // in the background, instead of the last one, as plain text
    } catch (Exception) { } // no voice installed: the text is on screen anyway
  }

  // ---- the pill
  static void Resize(double width) {
    Get<Grid>(pill, "Pill").BeginAnimation(FrameworkElement.WidthProperty, To(width, 220, Out));
  }
  static readonly string[] Cards = { "Ask", "Result", "Settings", "Modes", "Blanks", "History", "Checkup", "VoiceCheck", "News", "Going", "Pair", "Waiting", "Steps", "Teach", "Home", "Ahead", "SnipCard" };
  static string shown = ""; // the open card
  static bool On(string card) { return shown == card; }
  static bool fresh; // the card just opened, so its height has nothing to ease from
  static void Card(string which) {
    if (which == "Settings") { Send("t", "mics"); Send("t", "services"); } // microphones come and go
    if (which == "Modes") ModesAsTheyAre();
    if (which != "News") newsAsked = which == "Settings" && newsAsked;
    if (which != "Blanks" && state != "listening") blankTask = ""; // closed: what is said next is a new request
    string was = shown;
    if (which == "" && was == "") return;
    if (was == "VoiceCheck" && which != "VoiceCheck" && reading) { VoiceIs(false); Send("t", "voice_stop"); }
    if (was == "SnipCard" && which != "SnipCard" && state == "ready") Unsnip(false);
    var card = Get<Grid>(pill, "Card");
    var scale = Get<ScaleTransform>(pill, "CardScale");
    var move = Get<TranslateTransform>(pill, "CardMove");
    bool there = card.Visibility == Visibility.Visible;
    shown = which;
    HeardShown();
    card.IsHitTestVisible = which != "";
    if (which == "") {
      if (card.IsKeyboardFocusWithin) { // a key pressed now must not reach a button that is fading
        var box = Get<TextBox>(pill, "Task");
        if (!box.IsVisible || !box.Focus()) pill.Focus();
      }
      card.BeginAnimation(UIElement.OpacityProperty, To(0, 100, Out));
      foreach (var p in new[] { ScaleTransform.ScaleXProperty, ScaleTransform.ScaleYProperty }) scale.BeginAnimation(p, To(0.98, 110, Out));
      move.BeginAnimation(TranslateTransform.YProperty, To(-6, 110, Out));
      After(110, card, delegate { Show(card, false); });
      Pose();
      return;
    }
    Turn(card);
    foreach (string n in Cards) Show(Get<FrameworkElement>(pill, n), n == which);
    Show(card, true);
    if (!there) {
      fresh = true;
      pill.Dispatcher.BeginInvoke(DispatcherPriority.Loaded, new Action(delegate { fresh = false; })); // after the layout
    }
    if (!there || was == "") {
      card.BeginAnimation(UIElement.OpacityProperty, there ? To(1, 120, Out) : From(0, 1, 140, Out));
      foreach (var p in new[] { ScaleTransform.ScaleXProperty, ScaleTransform.ScaleYProperty })
        scale.BeginAnimation(p, there ? To(1, 160, Out) : From(0.96, 1, 220, Out));
      move.BeginAnimation(TranslateTransform.YProperty, there ? To(0, 160, Out) : From(-12, 0, 220, Out));
    }
    if (was != which) { Deal(which, was); Pose(); }
  }
  // Lays out what is on the card one after the other.
  static readonly string[] Under = { "Modes", "History", "Checkup", "VoiceCheck", "News", "Going" }; // cards that open from the settings
  static void Deal(string which, string was) {
    // Deeper comes in from the right, back from the left. Everything else from below.
    int side = was == "Settings" && Array.IndexOf(Under, which) >= 0 ? 22 : which == "Settings" && Array.IndexOf(Under, was) >= 0 ? -22 : 0;
    object e = Get<FrameworkElement>(pill, which == "Settings" ? tab : which);
    if (which == "Settings") Enter((UIElement)Get<UniformGrid>(pill, "TabRow"), 0);
    if (e is ScrollViewer) e = ((ScrollViewer)e).Content;
    if (e is Grid) e = ((Grid)e).Children[0];
    int n = 0;
    foreach (UIElement part in ((Panel)e).Children) {
      if (part.Visibility != Visibility.Visible) continue;
      // Settings come in as sections: a title brings what is under it.
      var text = part as TextBlock;
      if (which != "Settings" || part is CheckBox || (text != null && text.FontWeight == FontWeights.SemiBold)) n++;
      if (side == 0) { Enter(part, 20 + Math.Min(n, 7) * 32); continue; }
      part.BeginAnimation(UIElement.OpacityProperty, From(0, 1, 160, Out));
      if (!(part is Button)) Slide(part).BeginAnimation(TranslateTransform.XProperty, From(side, 0, 220, Out));
    }
  }
  // The card's paper follows the height of what is on it.
  static void Plates(double height) {
    var body = Get<StackPanel>(pill, "Body");
    double now = Get<Border>(pill, "PlateFront").Height;
    bool jump = fresh || double.IsNaN(now);
    foreach (string n in new[] { "PlateBack", "PlateFront" }) {
      var plate = Get<Border>(pill, n);
      plate.BeginAnimation(FrameworkElement.HeightProperty, null);
      plate.Height = jump ? height : now; // `now` until the animation has its first frame
      if (!jump) plate.BeginAnimation(FrameworkElement.HeightProperty, From(now, height, 200, Out));
    }
    if (jump) { body.Clip = null; return; }
    var clip = new RectangleGeometry(new Rect(0, 0, 420, now));
    body.Clip = clip;
    clip.BeginAnimation(RectangleGeometry.RectProperty, new RectAnimation(new Rect(0, 0, 420, now), new Rect(0, 0, 420, height), TimeSpan.FromMilliseconds(200)) { EasingFunction = Out });
  }
  static string said = ""; // what the user asked for, on its way out of the bar
  // Something to know while a task waits, such as a microphone that does not work. It leaves when the task goes on.
  static bool notice;
  static void Notice(string text) {
    Show(Get<TextBlock>(pill, "ResultTask"), false);
    Get<TextBlock>(pill, "ResultText").Text = text;
    Show(Get<WrapPanel>(pill, "ResultButtons"), false);
    Show(Get<StackPanel>(pill, "Naming"), false);
    Show(Get<StackPanel>(pill, "How"), false);
    Show(Get<ScrollViewer>(pill, "DoneSteps"), false);
    Show(Get<Button>(pill, "TrustLanguage"), false);
    Card("Result");
    notice = true;
    Tell("ResultText");
  }
  static void State(string next, string text) {
    if (next != "paused" && On("Waiting")) Card(next == "working" ? Back() : "");
    if (notice && next != "paused") { notice = false; if (On("Result")) Card(""); }
    bool changed = next != state, typing = next == "ready" || next == "paused", talking = next == "working" || next == "teach";
    state = next;
    working = next != "ready";
    if (next == "ready" || next == "listening") fixAsked = false;
    if (next == "working" || next == "listening") Unfix(true); // it went on without them
    HeardShown();
    BoardState(); BellState();
    var doing = Get<TextBlock>(pill, "Doing");
    if (talking) {
      bool roll = said != "" || Get<UIElement>(pill, "Status").Visibility == Visibility.Visible;
      string before = said != "" ? said : doing.Text;
      if (roll && before != text) {
        var did = Get<TextBlock>(pill, "Did");
        did.Text = before;
        did.Visibility = Visibility.Visible;
        did.BeginAnimation(UIElement.OpacityProperty, From(1, 0, 130, Out));
        Slide(did).BeginAnimation(TranslateTransform.YProperty, From(0, -11, 160, Out));
        After(170, did, delegate { did.Text = ""; did.Visibility = Visibility.Hidden; });
        doing.BeginAnimation(UIElement.OpacityProperty, Later(0, 1, 30, 170));
        Slide(doing).BeginAnimation(TranslateTransform.YProperty, Later(12, 0, 30, 200));
      }
      bool news = doing.Text != text || changed;
      doing.Text = text;
      doing.ToolTip = text;
      if (news) Tell("Doing");
      if (text.StartsWith("Skipped:")) Shake();
    }
    // The words the user typed roll away as a status line, so the box itself leaves at once.
    Swap("Compose", typing, said != "");
    Swap("Status", talking, false);
    if (said != "") { // it is already in place
      var row = Get<UIElement>(pill, "Status");
      row.BeginAnimation(UIElement.OpacityProperty, null);
      Slide(row).BeginAnimation(TranslateTransform.YProperty, null);
    }
    said = "";
    Swap("Listen", next == "listening", false);
    Swap("Gear", next == "ready", false);
    Swap("Mic", next == "ready", false);
    Swap("Mode", next == "ready", true);
    Show(Get<Button>(pill, "Snip"), next == "ready" && Get<TextBox>(pill, "Task").Text == "");
    if (next != "ready") Ghost("");
    PopIn("More", next == "working");
    PopIn("Go", typing);
    PopIn("Stop", working);
    Get<TextBox>(pill, "Task").IsReadOnly = !typing;
    AutomationProperties.SetName(Get<Button>(pill, "Stop"), next == "listening" ? "Done speaking" : "Stop");
    Get<Button>(pill, "Stop").ToolTip = next == "listening" ? "Done speaking (Esc twice cancels)" : "Stop (Esc twice)";
    if (next != "teach" && On("Teach")) Card("");
    if (!changed) return;
    TrayState(next);
    LookLike(next);
    Get<TextBlock>(pill, "Hint").Text = next == "paused" ? "Paused. Go on, or change it?" : held ? "Ask about it" : "What should I do?";
    Get<Button>(pill, "Go").IsEnabled = next == "paused" || Get<TextBox>(pill, "Task").Text.Trim() != "";
    AutomationProperties.SetName(Get<Button>(pill, "Go"), next == "paused" ? "Continue" : "Start");
    Get<Button>(pill, "Go").ToolTip = next == "paused" ? "Continue (Enter)" : "Start (Enter)";
    if (next == "ready") Place(home, pillHandle);
    if (next == "working" && shown == "") Card(Back());
    if (next == "ready" && held && shown == "") Card("SnipCard"); // it heard nothing
    if (next == "listening") {
      Say("");
      Card("");
      Heard("");
      loud = aim = 0;
      listen.Start();
    } else listen.Stop();
    // While it works, clicking this window must not take the keyboard from the user's app.
    Style(pill, NoActivate, working && next != "paused");
    Resize(typing ? 500 : next == "listening" ? 300 : 400);
    Pose();
    if (next == "listening") Squash(260, 0.9, 1.05, 1); // pricks up
    var bob = Get<TranslateTransform>(pill, "Bob");
    if (next == "working") Loop(bob, TranslateTransform.YProperty, 0, -3, 620);
    else bob.BeginAnimation(TranslateTransform.YProperty, To(0, 160, Out));
    var old = doing.Foreground as LinearGradientBrush;
    if (old != null) old.RelativeTransform.BeginAnimation(TranslateTransform.XProperty, null); // or it would go on unseen
    doing.Foreground = next == "working" ? Shimmer() : Brushes.White;
  }

  // ---- listening
  static readonly List<Rectangle> bars = new List<Rectangle>();
  static readonly List<ScaleTransform> barSize = new List<ScaleTransform>();
  static readonly List<TranslateTransform> barAt = new List<TranslateTransform>();
  static readonly System.Diagnostics.Stopwatch clock = System.Diagnostics.Stopwatch.StartNew();
  static DispatcherTimer listen; // runs only while it listens
  static double loud, aim;
  static void BuildBars() {
    var panel = Get<Canvas>(pill, "Bars");
    for (int i = 0; i < 17; i++) {
      var size = new ScaleTransform(1, 0.14); var at = new TranslateTransform(i * 9, 0); var both = new TransformGroup();
      both.Children.Add(size); both.Children.Add(at);
      var bar = new Rectangle { Width = 4, Height = 30, RadiusX = 2, RadiusY = 2, Fill = Brushes.White, RenderTransformOrigin = new Point(0.5, 0.5), RenderTransform = both };
      Canvas.SetLeft(bar, 2.5);
      bars.Add(bar); barSize.Add(size); barAt.Add(at);
      panel.Children.Add(bar);
    }
    listen = new DispatcherTimer(DispatcherPriority.Render) { Interval = TimeSpan.FromMilliseconds(33) };
    listen.Tick += delegate { Ripple(clock.Elapsed.TotalSeconds); };
  }
  static void Level(double v) { aim = v; }
  // Quiet: a slow wave runs through the bars. A voice lifts them quickly and lets them fall slowly.
  static void Ripple(double t) {
    loud += (aim - loud) * (aim > loud ? 0.7 : 0.24);
    for (int i = 0; i < bars.Count; i++) {
      double shape = 1 - Math.Abs(i - bars.Count / 2) / (bars.Count / 2.0 + 2);
      double idle = 0.14 + 0.3 * shape * (0.5 + 0.5 * Math.Sin(t * 4.6 - i * 0.62));
      double voice = loud * shape * (0.95 + 0.38 * Math.Sin(t * 13 + i * 2.1) + 0.22 * Math.Sin(t * 21 - i * 1.3));
      barSize[i].ScaleY = Math.Min(1, Math.Max(idle, voice));
    }
  }
  static void Gather(bool few) { // makes room for the words
    for (int i = 0; i < bars.Count; i++) {
      barAt[i].BeginAnimation(TranslateTransform.XProperty, To(few ? (i + 1) / 4 * 9 : i * 9, 220, Out));
      bars[i].BeginAnimation(UIElement.OpacityProperty, To(!few || i % 4 == 0 ? 1 : 0, 160, Out));
    }
    Get<Canvas>(pill, "Bars").BeginAnimation(FrameworkElement.WidthProperty, To(few ? 45 : 153, 220, Out));
  }
  static string heard = "";
  static double heardLeft;
  static void Heard(string words) {
    var t = Get<TextBlock>(pill, "Heard");
    string old = heard;
    heard = words;
    if (words == "") { t.Text = ""; heardLeft = 0; Gather(false); return; }
    if (old == "") { Gather(true); Resize(500); }
    // What was there stays, the new words fade in after it.
    int same = 0;
    while (same < old.Length && same < words.Length && old[same] == words[same]) same++;
    var ink = new SolidColorBrush(Colors.White);
    ink.BeginAnimation(Brush.OpacityProperty, From(0, 1, 260, Out));
    t.Inlines.Clear();
    t.Inlines.Add(new System.Windows.Documents.Run(words.Substring(0, same)));
    t.Inlines.Add(new System.Windows.Documents.Run(words.Substring(same)) { Foreground = ink });
    t.Measure(new Size(double.PositiveInfinity, 40));
    double room = 312, left = Math.Min(0, room - t.DesiredSize.Width);
    bool fits = left == 0;
    Canvas.SetLeft(t, fits ? 0 : double.NaN);
    Canvas.SetRight(t, fits ? double.NaN : 0);
    if (left != heardLeft) Slide(t).BeginAnimation(TranslateTransform.XProperty, From(heardLeft - left, 0, 240, Out));
    heardLeft = left;
  }
  static readonly uint me = (uint)System.Diagnostics.Process.GetCurrentProcess().Id;
  // The app the user is in, so it can have the keyboard back.
  static void Remember() {
    IntPtr h = GetForegroundWindow(); uint pid;
    GetWindowThreadProcessId(h, out pid);
    if (h != IntPtr.Zero && (pid != me || h == practiceHandle) && GetWindowTextLength(h) > 0) lastApp = h;
  }
  static void GiveBack() { if (GetForegroundWindow() == pillHandle && lastApp != IntPtr.Zero) SetForegroundWindow(lastApp); }
  static void Open() {
    Remember();
    picked = "";
    if (!hasKey) { OpenSetup(2); return; }
    if (!working && IsWindow(lastApp)) Place(home, lastApp); // on the display the user is on
    Arrive();
    if (On("Ask")) Style(pill, NoActivate, false); // answer with the keyboard
    else if (working && state != "paused") return;
    pill.Activate();
    SetForegroundWindow(pillHandle);
    if (On("Ask")) { Get<Button>(pill, "No").Focus(); return; }
    var box = Get<TextBox>(pill, "Task");
    box.Focus();
    if (working) return;
    if (box.Text == "" && shown == "") Home();
    Send("t", "opened", "window", lastApp.ToInt64());
  }
  static void Toggle() {
    if (Up && !working) { bool mine = pill.IsActive; Card(""); Leave(); if (mine && lastApp != IntPtr.Zero) SetForegroundWindow(lastApp); }
    else Open();
  }
  static void Start(string words, string how, bool follow) { Start(words, how, follow, false); }
  static void Start(string words, string how, bool follow, bool fresh) {
    words = words.Trim();
    var filled = values; values = null;
    string wrong = corrected; corrected = null;
    if (words == "" || working) return;
    Unfix(false);
    if (!bySpeech) spoken = "";
    blankTask = "";
    Unsnip(true); // the words are about it
    task = words;
    said = words.Replace("\r", "").Replace("\n", " ");
    Card("");
    Say("");
    Begin();
    State("working", "Looking at your screen");
    Get<TextBox>(pill, "Task").Text = "";
    AllowSetForegroundWindow(-1); // so an app Sayso opens can come to the front
    GiveBack();
    if (wrong == null) Send("t", "run", "task", words, "mode", how, "follow", follow, "fresh", fresh, "values", filled);
    else Send("t", "run", "task", words, "mode", how, "follow", follow, "fresh", fresh, "values", filled, "fixed", wrong);
  }
  static void Copied(Button on, string text) {
    object before = on.Content;
    if ("\uE73E".Equals(before)) return; // it still says so
    try { Clipboard.SetText(text); } catch (ExternalException) { return; } // another app holds the clipboard
    on.Content = "\uE73E"; Pop(on);
    After(1400, on, delegate { on.Content = before; });
  }
  static void NameIt(string called, string steps) {
    var name = Get<TextBox>(pill, "RoutineName");
    name.Text = called;
    Get<TextBox>(pill, "RoutineTask").Text = steps;
    Show(Get<WrapPanel>(pill, "ResultButtons"), false);
    Show(Get<StackPanel>(pill, "Naming"), true);
    Enter(Get<StackPanel>(pill, "Naming"), 0);
    pill.Activate(); name.Focus(); name.SelectAll(); pill.UpdateLayout(); name.ScrollToHome();
  }
  // ---- a routine as text, to send to someone. It is one line, because the box takes one.
  static readonly Regex Shared = new Regex("^\\s*Sayso routine [\u201C\"](.{1,60}?)[\u201D\"]: (.+)$");
  static string AsText(string name, string steps) { return "Sayso routine \u201C" + name + "\u201D: " + steps.Replace("\r", "").Replace("\n", " "); }
  // It comes from someone else, so the user reads it first and nothing runs.
  static bool Received(string words) {
    var m = Shared.Match(words);
    if (!m.Success) return false;
    string name = m.Groups[1].Value.Trim();
    Notice(routines.Exists(r => string.Equals(r[0], name, StringComparison.CurrentCultureIgnoreCase))
      ? "You already have a routine called \u201C" + name + "\u201D. Saving this one replaces it, unless you change the name."
      : "Someone shared this routine. Read what it does, then save it if you like.");
    notice = false;
    Get<TextBox>(pill, "Task").Text = "";
    Show(Get<StackPanel>(pill, "How"), false);
    NameIt(name, m.Groups[2].Value.Trim());
    return true;
  }
  static void Submit() {
    var box = Get<TextBox>(pill, "Task");
    if (state != "paused" && !working && Received(box.Text)) return;
    string change = box.Text.Trim(), old = fixing;
    bool first = untried; // the words in the box were never acted on
    string wrong = old != null && change != "" && change != old.Trim() ? old : null;
    if (state != "paused") {
      if (first) { bySpeech = true; spoken = change; }
      corrected = wrong;
      Start(change, Manner, false);
      bySpeech = false;
      return;
    }
    if (old != null && !first && wrong == null) change = ""; // nothing was changed, so it goes on as it was
    Unfix(false);
    if (old != null && change != "") spoken = change;
    if (first) Say("");
    said = change;
    State("working", "Going on");
    box.Text = "";
    GiveBack();
    if (wrong == null) Send("t", "continue", "text", change);
    else Send("t", "continue", "text", change, "fixed", wrong);
  }
  static void Answer(bool yes) { Answer(yes, false); }
  static bool askRest; // "always" on the question means: for the rest of this task
  static void Answer(bool yes, bool always) {
    if (!On("Ask")) return; // already answered
    Card(Back());
    if (yes) Squash(240, 0.9, 1.05, 1); else Shake(); // a nod, or no
    Style(pill, NoActivate, true);
    GiveBack();
    Send("t", "answer", "yes", yes, "always", always && !askRest, "rest", always && askRest);
  }

  // ---- what to do again, shown under an empty bar
  static readonly string[] Examples = { "Open Notepad and write a shopping list", "Search the web for the weather this weekend", "Remind me at 6 pm to call mom", "What's 18% of 2450" };
  static readonly List<string[]> routines = new List<string[]>();
  static readonly List<string> recent = new List<string>();
  static readonly List<string[]> reminders = new List<string[]>();
  static void Heading(Panel to, string text) {
    var t = new TextBlock { Text = text, FontSize = 13, Margin = new Thickness(12, to.Children.Count == 0 ? 2 : 10, 0, 4) };
    t.SetResourceReference(TextBlock.ForegroundProperty, "Soft");
    to.Children.Add(t);
  }
  static Button Row(string text, Action act) {
    var b = new Button { Content = new TextBlock { Text = text.Replace("\r", "").Replace("\n", " "), TextTrimming = TextTrimming.CharacterEllipsis }, Style = (Style)pill.Resources["Row"], ToolTip = new TextBlock { Text = text, TextWrapping = TextWrapping.Wrap, MaxWidth = 360 } };
    AutomationProperties.SetName(b, text);
    b.Click += delegate { act(); };
    return b;
  }
  // A row with a cross. The row comes first, so the keyboard meets it before Remove.
  static Grid Removable(Button row, string name, Action remove) {
    var line = new Grid();
    line.ColumnDefinitions.Add(new ColumnDefinition());
    line.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
    var x = new Button { Content = "\uE711", FontSize = 10, Style = (Style)pill.Resources["DarkIcon"], ToolTip = "Remove" };
    AutomationProperties.SetName(x, "Remove " + name);
    x.Click += delegate { Gone(line, remove); };
    line.Children.Add(row);
    Grid.SetColumn(x, 1);
    line.Children.Add(x);
    return line;
  }
  // Something the user removes leaves to the side, then it is really taken away.
  static void Gone(UIElement e, Action then) {
    e.IsHitTestVisible = false;
    e.BeginAnimation(UIElement.OpacityProperty, To(0, 110, Out));
    Slide(e).BeginAnimation(TranslateTransform.XProperty, To(14, 120, Out));
    After(120, e, delegate { turns.Remove(e); then(); });
  }
  static void Home() {
    var list = Get<StackPanel>(pill, "Home");
    list.Children.Clear();
    if (picked != "") Picked(list);
    if (routines.Count > 0) Heading(list, "Routines");
    foreach (var r in routines) {
      string name = r[0];
      var line = Removable(Row(name, delegate { Start(name, Manner, false); }), name, delegate { Send("t", "routine", "remove", true, "name", name); });
      string text = AsText(name, r[1]);
      line.ColumnDefinitions.Insert(1, new ColumnDefinition { Width = GridLength.Auto });
      Grid.SetColumn(line.Children[1], 2);
      var share = new Button { Content = "\uE72D", FontSize = 12, Style = (Style)pill.Resources["DarkIcon"], ToolTip = "Copy it to share" };
      AutomationProperties.SetName(share, "Copy " + name + " to share");
      share.Click += delegate { Copied(share, text); };
      Grid.SetColumn(share, 1);
      line.Children.Insert(1, share);
      list.Children.Add(line);
      if (quick.Contains(name)) Bolt((Button)((Grid)list.Children[list.Children.Count - 1]).Children[0]);
    }
    if (reminders.Count > 0) Heading(list, "Planned");
    for (int i = 0; i < reminders.Count && i < 8; i++) {
      var r = reminders[i];
      string words = r[1] + "  \u00B7  " + r[2]; // to change one, its text goes into the box
      if (r[3] != "") { // a plan: a click puts it into the box to change it, and it can be paused
        var plan = Removable(Row(words, delegate { Send("t", "reminder", "id", r[0], "what", "edit"); }), words, delegate { Send("t", "reminder", "id", r[0], "what", "remove"); });
        plan.ColumnDefinitions.Insert(1, new ColumnDefinition { Width = GridLength.Auto });
        Grid.SetColumn(plan.Children[1], 2);
        var hold = new Button { Content = r[3] == "pause" ? "\uE769" : "\uE768", FontSize = 12, Style = (Style)pill.Resources["DarkIcon"], ToolTip = r[3] == "pause" ? "Pause it" : "Go on with it" };
        AutomationProperties.SetName(hold, (r[3] == "pause" ? "Pause " : "Go on with ") + r[2]);
        hold.Click += delegate { Send("t", "reminder", "id", r[0], "what", r[3]); };
        Grid.SetColumn(hold, 1);
        plan.Children.Insert(1, hold);
        list.Children.Add(plan);
        continue;
      }
      list.Children.Add(Removable(Row(words, delegate { Fill("Change the reminder “" + r[2] + "”: "); }), words, delegate { Send("t", "reminder", "id", r[0], "what", "remove"); }));
    }
    if (picked != "") { } // they came for the text, so the card stays short
    else if (recent.Count > 0) {
      Heading(list, "Run again");
      for (int i = 0; i < recent.Count && i < 4; i++) { string t = recent[i]; var row = Row(t, delegate { Start(t, Manner, false); }); if (quick.Contains(t)) Bolt(row); list.Children.Add(row); }
      var past = new Button { Content = "Past tasks", Style = (Style)pill.FindResource("Link"), HorizontalAlignment = HorizontalAlignment.Left, Margin = new Thickness(2, 2, 0, -2) };
      past.Click += delegate { OpenHistory(); };
      list.Children.Add(past);
    } else if (routines.Count + reminders.Count == 0) {
      Heading(list, "Try one of these");
      foreach (string e in Examples) {
        string t = e;
        list.Children.Add(Row(t, delegate { Fill(t); }));
      }
    }
    Card("Home");
  }
  static void Fill(string text) { var box = Get<TextBox>(pill, "Task"); box.Text = text; box.Focus(); box.CaretIndex = text.Length; }
  static void Lists(Dictionary<string, object> m) {
    routines.Clear(); recent.Clear(); reminders.Clear(); quick.Clear();
    foreach (object q in (System.Collections.IEnumerable)m["quick"]) quick.Add(q.ToString());
    Learned(Convert.ToInt32(m["learned"]));
    AllowedList((System.Collections.IEnumerable)m["allowed"]);
    foreach (Dictionary<string, object> r in (System.Collections.IEnumerable)m["reminders"]) reminders.Add(new[] { S(r, "id"), S(r, "when"), S(r, "text"), !r.ContainsKey("plan") ? "" : B(r, "paused") ? "resume" : "pause" });
    foreach (Dictionary<string, object> r in (System.Collections.IEnumerable)m["routines"]) routines.Add(new[] { S(r, "name"), S(r, "task") });
    foreach (object r in (System.Collections.IEnumerable)m["recent"]) recent.Add(r.ToString());
    if (On("Home")) Home();
  }

  // ---- settings
  static readonly string[] OpenIds = { "ctrl+space", "ctrl+shift+space", "alt+s" }, OpenNames = { "Ctrl + Space", "Ctrl + Shift + Space", "Alt + S" };
  static readonly uint[] OpenMods = { 0x4002, 0x4006, 0x4001 }, OpenVks = { 0x20, 0x20, 0x53 };
  static readonly string[] TalkIds = { "f9", "f8", "rightctrl" }, TalkNames = { "F9", "F8", "Right Ctrl" };
  static int openKey = -1, talkKey;
  // Registers the shortcut. When another app already has it, keeps the last one or takes the next free one.
  static void OpenWith(int want) {
    int before = openKey;
    if (before == want) return;
    if (before >= 0) UnregisterHotKey(pillHandle, 1);
    openKey = -1;
    foreach (int k in new[] { want, before, 0, 1, 2 })
      if (k >= 0 && RegisterHotKey(pillHandle, 1, OpenMods[k], OpenVks[k])) { openKey = k; break; }
    var note = Get<TextBlock>(pill, "KeyNote");
    Show(note, openKey != want);
    note.Text = OpenNames[want] + " is used by another app. " + (openKey < 0 ? "Open Sayso from its icon near the clock." : "Using " + OpenNames[openKey] + " instead.");
    if (openKey != want) Tell("KeyNote");
  }
  static void Keep(string name, object value) { if (!loading) Send("t", "set", "name", name, "value", value); }
  static void Notes() {
    ModeShown();
    Get<Button>(pill, "Mic").ToolTip = "Speak (or hold " + TalkNames[talkKey] + ")";
    Get<TextBlock>(pill, "AskKeys").Text = openKey < 0 ? "" : "Or press " + OpenNames[openKey] + ", then Y or N";
  }
  // The raised part of a row of choices slides to the one that is picked.
  static void Thumb(string[] buttons) {
    var row = (UniformGrid)Get<RadioButton>(pill, buttons[0]).Parent;
    var track = (Border)row.Parent;
    var both = new Grid(); var at = new TranslateTransform();
    var thumb = new Border { CornerRadius = new CornerRadius(16), HorizontalAlignment = HorizontalAlignment.Left, RenderTransform = at, BorderThickness = new Thickness(1) };
    thumb.SetResourceReference(Border.BorderBrushProperty, "Line");
    thumb.SetResourceReference(Border.BackgroundProperty, "Raised");
    track.Child = null;
    both.Children.Add(thumb); both.Children.Add(row);
    track.Child = both;
    int on = 0;
    both.SizeChanged += delegate {
      thumb.Width = both.ActualWidth / buttons.Length;
      at.BeginAnimation(TranslateTransform.XProperty, null);
      at.X = on * thumb.Width;
    };
    for (int i = 0; i < buttons.Length; i++) {
      int n = i;
      Get<RadioButton>(pill, buttons[i]).Checked += delegate {
        on = n;
        if (both.ActualWidth > 0) at.BeginAnimation(TranslateTransform.XProperty, To(n * thumb.Width, 220, Out));
      };
    }
  }
  static void Choice(string[] buttons, string[] values, string name, Action<int> picked) {
    Thumb(buttons);
    for (int i = 0; i < buttons.Length; i++) {
      int n = i;
      Get<RadioButton>(pill, buttons[i]).Checked += delegate { picked(n); Keep(name, values[n]); Notes(); };
    }
  }
  static void Pick(string[] buttons, string[] values, string value) {
    Get<RadioButton>(pill, buttons[Math.Max(0, Array.IndexOf(values, value))]).IsChecked = true;
  }
  static readonly string[] ModelIds = { "Smart", "Fast" }, ThemeIds = { "auto", "light", "dark" };
  static readonly string[] ModelButtons = { "ModelSmart", "ModelFast" },
    ThemeButtons = { "ThemeAuto", "ThemeLight", "ThemeDark" }, OpenButtons = { "Open1", "Open2", "Open3" }, TalkButtons = { "Talk1", "Talk2", "Talk3" },
    QuietButtons = { "Quiet1", "Quiet2", "Quiet3", "Quiet4", "Quiet5" }, QuietIds = { "0.75", "1", "1.5", "2.5", "never" };
  static readonly string[] DictateButtons = { "Dictate1", "Dictate2", "Dictate3", "Dictate4" }, DictateIds = { "f8", "f9", "rightctrl", "off" };
  static string dictateKey = "f8";
  static void DictateShown() { Show(Get<TextBlock>(pill, "DictateNote"), dictateKey == TalkIds[talkKey]); }
  static void BuildSettings() {
    BuildModes(); BuildTabs(); BuildHistory();
    Tickbox("KeepHistory", "history", on => { });
    Choice(ModelButtons, ModelIds, "model", n => { });
    Choice(ThemeButtons, ThemeIds, "theme", n => { theme = ThemeIds[n]; Theme(pill); Theme(setup); Theme(bells); });
    Choice(OpenButtons, OpenIds, "open_key", OpenWith);
    Choice(TalkButtons, TalkIds, "talk_key", n => { talkKey = n; DictateShown(); });
    Choice(DictateButtons, DictateIds, "dictate_key", n => { dictateKey = DictateIds[n]; DictateShown(); });
    Choice(QuietButtons, QuietIds, "quiet_after", n => { });
    Tickbox("Speak", "speak", on => { speak = on; if (!on) Say(""); });
    Tickbox("Early", "early", on => { });
    Tickbox("MicReady", "mic_ready", on => { });
    Tickbox("AllSteps", "steps", on => { stepsAlways = on; });
    Tickbox("Learn", "learn", on => { });
    Tickbox("Clips", "clips", on => { });
    Get<Button>(pill, "Unlearn").Click += delegate { Send("t", "unlearn"); };
    Tickbox("Autostart", "autostart", on => { });
    KeepText("Standing", "instructions");
    KeepText("Never", "never");
    Tickbox("Names", "names", on => { });
    KeepText("Words", "words");
    KeepText("AppNotes", "app_notes");
  }
  static void Tickbox(string name, string setting, Action<bool> set) {
    var box = Get<CheckBox>(pill, name);
    RoutedEventHandler changed = delegate { set(box.IsChecked == true); Keep(setting, box.IsChecked == true); };
    box.Checked += changed; box.Unchecked += changed; // not Click: a screen reader or Voice Access never clicks
  }
  // A box of the settings card: saved half a second after the last letter, with a hint while it is empty.
  static void KeepText(string name, string setting) {
    var box = Get<TextBox>(pill, name);
    var later = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(500) };
    later.Tick += delegate { later.Stop(); Keep(setting, box.Text.Trim()); };
    box.TextChanged += delegate {
      Show(Get<TextBlock>(pill, name + "Hint"), box.Text == "");
      if (!loading) { later.Stop(); later.Start(); }
    };
  }
  static void Microphones(Dictionary<string, object> m) {
    var list = Get<StackPanel>(pill, "Mics"); string chosen = S(m, "chosen");
    var names = new List<string> { "" };
    foreach (object n in (System.Collections.IEnumerable)m["names"]) if (!names.Contains(n.ToString())) names.Add(n.ToString());
    if (!names.Contains(chosen)) chosen = ""; // it is not plugged in now, so another one is used
    list.Children.Clear();
    foreach (string n in names) {
      string name = n; // Windows cuts these names off after 31 letters
      var one = new RadioButton { GroupName = "mic", Style = (Style)pill.FindResource("Option"), IsChecked = name == chosen,
        Content = name == "" ? "Automatic" : name.Length == 31 ? name + "\u2026" : name };
      one.Checked += delegate { Keep("mic", name); };
      list.Children.Add(one);
    }
  }
  static void LoadSettings(Dictionary<string, object> m) {
    loading = true;
    home = S(m, "place"); speak = B(m, "speak");
    SetMode(S(m, "mode"), B(m, "teach"), "", S(m, "way"));
    Get<CheckBox>(pill, "KeepHistory").IsChecked = B(m, "history");
    Pick(ModelButtons, ModelIds, S(m, "model"));
    Pick(ThemeButtons, ThemeIds, S(m, "theme"));
    Pick(OpenButtons, OpenIds, S(m, "open_key"));
    Pick(TalkButtons, TalkIds, S(m, "talk_key"));
    Pick(DictateButtons, DictateIds, S(m, "dictate_key"));
    Pick(QuietButtons, QuietIds, S(m, "quiet_after"));
    Pick(SecondButtons, SecondIds, S(m, "second"));
    Get<CheckBox>(pill, "Speak").IsChecked = speak;
    Get<CheckBox>(pill, "Early").IsChecked = B(m, "early");
    Get<CheckBox>(pill, "MicReady").IsChecked = B(m, "mic_ready");
    Get<CheckBox>(pill, "AllSteps").IsChecked = B(m, "steps");
    Get<CheckBox>(pill, "Learn").IsChecked = B(m, "learn");
    Get<CheckBox>(pill, "Clips").IsChecked = B(m, "clips");
    Get<CheckBox>(pill, "Autostart").IsChecked = B(m, "autostart");
    Show(Get<CheckBox>(pill, "Autostart"), B(m, "can_autostart"));
    Get<TextBlock>(pill, "Version").Text = "Sayso " + S(m, "version");
    Get<TextBox>(pill, "Standing").Text = S(m, "instructions");
    Get<TextBox>(pill, "Never").Text = S(m, "never");
    Get<CheckBox>(pill, "Names").IsChecked = B(m, "names");
    Get<TextBox>(pill, "Words").Text = S(m, "words");
    Get<TextBox>(pill, "AppNotes").Text = S(m, "app_notes");
    ownModel = S(m, "or_model");
    loading = false;
    Lists(m);
    Notes();
    Theme(pill);
    Place(home, pillHandle);
  }

  static bool Entered(KeyEventArgs e) { return (e.Key == Key.ImeProcessed ? e.ImeProcessedKey : e.Key) == Key.Enter; }
  // After an input method, such as Vietnamese, has put its last word in the box.
  static void Soon(Action act) { pill.Dispatcher.BeginInvoke(DispatcherPriority.Background, act); }
  static void BuildPill() {
    pill = Load("pill.xaml");
    pillHandle = new WindowInteropHelper(pill).EnsureHandle();
    Style(pill, ToolWindow, true);
    HideFromCapture(pill);
    var box = Get<TextBox>(pill, "Task");
    var go = Get<Button>(pill, "Go");
    go.IsEnabled = false;
    go.IsEnabledChanged += delegate { if (go.IsEnabled && Up) Pop(go); };
    Get<StackPanel>(pill, "Body").SizeChanged += (s, e) => { if (e.HeightChanged) Plates(e.NewSize.Height); };
    box.TextChanged += delegate {
      Show(Get<TextBlock>(pill, "Hint"), box.Text == "");
      Show(Get<Button>(pill, "Snip"), box.Text == "" && state == "ready");
      Typed(box.Text);
      go.IsEnabled = state == "paused" || box.Text.Trim() != "";
      if (box.Text != "" && !working) Look(3.2, 0.6, 160); // reads along
      if (box.Text != "" && state == "ready") Send("t", "typing", "text", box.Text);
      if (box.Text == "" && state == "ready") Unfix(false); // emptied: what comes now is new
      if ((On("Home") || On("Blanks") || On("Modes")) && box.Text != "") Card("");
      else if (box.Text == "" && !working && (shown == "" || On("Ahead"))) { if (box.IsKeyboardFocused) Home(); else Card(""); }
    };
    box.KeyDown += (s, e) => { if (Entered(e)) Soon(Submit); };
    box.SelectionChanged += delegate { if (rest != "" && box.CaretIndex != box.Text.Length) Ghost(""); };
    pill.PreviewKeyDown += (s, e) => {
      Key k = e.Key == Key.ImeProcessed ? e.ImeProcessedKey : e.Key;
      if (On("Ask")) {
        if ((k == Key.Y || k == Key.N) && (e.IsRepeat || Keyboard.Modifiers != ModifierKeys.None)) return; // only a deliberate press
        if (k == Key.Y) { Answer(true); e.Handled = true; }
        else if (k == Key.N || k == Key.Escape) { Answer(false); e.Handled = true; }
        else if (k == Key.A && askRest && !e.IsRepeat && Keyboard.Modifiers == ModifierKeys.None) { Answer(true, true); e.Handled = true; }
        return;
      }
      if (e.Key == Key.ImeProcessed) return; // it belongs to the input method
      if (k == Key.Tab && Finish()) { e.Handled = true; return; }
      if (On("Home") && (k == Key.Down || k == Key.Up)) {
        var at = Keyboard.FocusedElement as UIElement;
        if (at == box) { if (k == Key.Down) Get<StackPanel>(pill, "Home").MoveFocus(new TraversalRequest(FocusNavigationDirection.First)); }
        else if (at != null && !at.MoveFocus(new TraversalRequest(k == Key.Down ? FocusNavigationDirection.Down : FocusNavigationDirection.Up))) box.Focus();
        e.Handled = true;
        return;
      }
      if (k != Key.Escape) return;
      if (state == "paused" && box.Text != "") { Unfix(false); box.Text = ""; e.Handled = true; }
      if (working) return;
      if (On("Result") && Get<StackPanel>(pill, "Naming").IsVisible) {
        Show(Get<StackPanel>(pill, "Naming"), false);
        Show(Get<WrapPanel>(pill, "ResultButtons"), true);
        Enter(Get<WrapPanel>(pill, "ResultButtons"), 0);
        Get<Button>(pill, "Save").Focus();
        e.Handled = true;
        return;
      }
      if (On("Ahead")) { box.Text = ""; e.Handled = true; return; }
      if (On("Home")) Toggle();
      else if (shown != "") { Card(""); box.Focus(); }
      else if (box.Text != "") box.Text = ""; else Toggle();
      e.Handled = true;
    };
    pill.Deactivated += delegate { if (On("Home") || On("Ahead") || On("Modes")) Card(""); };
    go.Click += delegate { Submit(); };
    Get<Button>(pill, "Stop").Click += delegate { Say(""); Send("t", state == "listening" ? "mic" : "stop"); };
    Get<Button>(pill, "Mic").Click += delegate { Send("t", "mic"); };
    Get<Button>(pill, "Gear").Click += delegate { Card(On("Settings") ? "" : "Settings"); };
    Get<Button>(pill, "Yes").Click += delegate { Answer(true); };
    Get<Button>(pill, "No").Click += delegate { Answer(false); };
    Get<Button>(pill, "Always").Click += delegate { Answer(true, true); };
    Get<Button>(pill, "BlankGo").Click += delegate { BlankNext(); };
    Get<Button>(pill, "NextStep").Click += delegate { Send("t", "next"); };
    Get<Button>(pill, "CloseCard").Click += delegate { Card(""); Say(""); };
    Get<Button>(pill, "ShowSteps").Click += delegate { ShowDone(); };
    Get<Button>(pill, "More").Click += delegate { ToggleSteps(); };
    Get<Grid>(pill, "Status").MouseLeftButtonUp += delegate { ToggleSteps(); };
    var copy = Get<Button>(pill, "Copy");
    copy.Click += delegate { Copied(copy, Get<TextBlock>(pill, "ResultText").Text); };
    Get<Button>(pill, "OpenVoice").Click += delegate { OpenVoice(); };
    Get<Button>(pill, "VoiceBack").Click += delegate { Card("Settings"); };
    Get<Button>(pill, "VoiceGo").Click += delegate { VoicePressed(); };
    Get<Button>(pill, "VoiceMic").Click += delegate { Keep("mic", better); VoiceSays("Sayso listens to " + better + " from now on."); Show(Get<Button>(pill, "VoiceMic"), false); };
    Get<Border>(pill, "VoiceBar").Background = Good;
    BuildNews();
    BuildGoing();
    Get<Button>(pill, "OpenCheck").Click += delegate { CheckUp(); };
    Get<Button>(pill, "CheckAgain").Click += delegate { CheckUp(); };
    Get<Button>(pill, "CheckBack").Click += delegate { Card("Settings"); };
    Get<Button>(pill, "Afresh").Click += delegate { Start(task, Real, false, true); };
    Get<Button>(pill, "DoIt").Click += delegate { Start(task, Real, true); };
    Get<Button>(pill, "Undo").Click += delegate { Start("Undo the last task", Real, false); };
    Get<Button>(pill, "Quit").Click += delegate { Goodbye(false); };
    var name = Get<TextBox>(pill, "RoutineName"); var does = Get<TextBox>(pill, "RoutineTask");
    Get<Button>(pill, "Save").Click += delegate {
      NameIt(task.Length > 40 ? task.Substring(0, Math.Max(task.LastIndexOf(' ', 40), 20)).Trim() : task, task);
    };
    Action save = delegate {
      if (name.Text.Trim() == "" || does.Text.Trim() == "") return;
      Send("t", "routine", "name", name.Text, "task", does.Text);
      Show(Get<StackPanel>(pill, "Naming"), false);
      Get<TextBlock>(pill, "ResultText").Text = "Saved. Say or type “" + name.Text.Trim() + "” to run it.";
      Enter(Get<TextBlock>(pill, "ResultText"), 0);
      Tell("ResultText");
      Get<Button>(pill, "CloseCard").Focus();
      Cheer();
    };
    Get<Button>(pill, "SaveName").Click += delegate { save(); };
    foreach (var part in new[] { name, does }) part.KeyDown += (s, e) => { if (Entered(e)) Soon(save); };
    Get<Grid>(pill, "Grip").MouseLeftButtonDown += delegate {
      Squash(160, 1.08); // picked up
      pill.DragMove();
      Squash(260, 0.88, 1.05, 1);
      InPixels(delegate {
        Box b; GetWindowRect(pillHandle, out b);
        var a = Info(MonitorFromWindow(pillHandle, 2)).Work;
        int middle = (b.L + b.R) / 2 - a.L, third = (a.R - a.L) / 3;
        home = middle < third ? "left" : middle > third * 2 ? "right" : "center";
      });
      Place(home, pillHandle);
      Keep("place", home);
    };
    BuildBars();
    Blink(pill, "P");
    BuildSettings();
    BuildHeard();
    BuildSnip();

    HwndSource.FromHwnd(pillHandle).AddHook((IntPtr h, int m, IntPtr w, IntPtr l, ref bool done) => {
      if (m == 0x312) { if (pill.IsActive) Toggle(); else Open(); done = true; } // from another app it comes to the user, from the bar it closes
      return IntPtr.Zero;
    });
    var watch = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(150) };
    watch.Tick += delegate { Remember(); Watch(); };
    watch.Start();
  }

  // ---- orders from Python
  static string S(Dictionary<string, object> m, string k) { return m.ContainsKey(k) && m[k] != null ? m[k].ToString() : ""; }
  static bool B(Dictionary<string, object> m, string k) { return m.ContainsKey(k) && m[k] is bool && (bool)m[k]; }
  // Did the task go well? Python says so with "ok"; without it, by how the answer begins.
  static readonly string[] Trouble = { "Something went wrong", "Google ", "Could not", "Stopped", "I stopped", "You moved", "That was a long", "I didn't", "I couldn't", "I can't", "Hold the key" };
  static bool Went(Dictionary<string, object> m) {
    if (m.ContainsKey("ok")) return B(m, "ok");
    string text = S(m, "text");
    return S(m, "task") != "" && working && !text.Contains("\n\nI skipped:") && !Array.Exists(Trouble, t => text.StartsWith(t));
  }
  static void Handle(Dictionary<string, object> m) {
    switch (S(m, "t")) {
      case "init":
        hasKey = B(m, "key");
        LoadSettings(m);
        if (!hasKey) OpenSetup(1); else if (!B(m, "quiet")) Open();
        break;
      case "lists": Lists(m); break;
      case "foresee": Foresee(S(m, "words"), S(m, "how"), S(m, "text")); if (S(m, "words") == Get<TextBox>(pill, "Task").Text) Ghost(S(m, "rest")); break;
      case "snip": Snipping(); break;
      case "snipped": Snipped(S(m, "picture")); break;
      case "picked": picked = S(m, "text"); language = S(m, "language"); if (picked != "" && !working && Get<TextBox>(pill, "Task").Text == "" && (shown == "" || On("Home") || On("Result"))) Home(); break;
      case "open": Open(); break;
      case "state":
        if (S(m, "s") != "ready") Arrive();
        State(S(m, "s"), S(m, "text"));
        if (state == "ready" && On("Steps")) Card(""); // stopped
        if (state == "paused" && S(m, "text") != "") Notice(S(m, "text"));
        if (state == "paused" && fixAsked) InBox(spoken);
        break;
      case "task": State("ready", ""); if (!BlankSaid(S(m, "text"))) { bySpeech = true; Start(S(m, "text"), Manner, false); bySpeech = false; } break;
      case "aloud": Aloud(S(m, "text")); break;
      case "spoken": Spoken(S(m, "text")); break;
      case "check_words": CheckWords(S(m, "text"), S(m, "language"), B(m, "during"), S(m, "heard"), S(m, "name")); break;
      case "words": // Sayso added a name
        var mine = Get<TextBox>(pill, "Words");
        if (!mine.IsKeyboardFocused) { loading = true; mine.Text = S(m, "text"); loading = false; }
        break;
      case "blanks": AskBlanks(S(m, "task"), (System.Collections.IEnumerable)m["names"]); break;
      case "history": PastTasks(m); break;
      case "mode": SetMode(S(m, "mode"), B(m, "teach"), S(m, "until"), S(m, "way")); break;
      case "away": MoveAside(Convert.ToInt32(m["x"])); break;
      case "level": Level(Convert.ToDouble(m["v"])); break;
      case "heard": Heard(S(m, "text")); break;
      case "ask":
        Get<TextBlock>(pill, "AskAction").Text = S(m, "action");
        Get<TextBlock>(pill, "AskWhy").Text = S(m, "why");
        Get<ScrollViewer>(pill, "AskScroll").ScrollToTop();
        askRest = B(m, "rest");
        string more = askRest ? "Allow the rest of this task" : "Always allow: " + S(m, "always");
        Show(Get<Button>(pill, "Always"), askRest || S(m, "always") != "");
        Get<TextBlock>(pill, "AskKeys").Text = openKey < 0 ? "" : "Or press " + OpenNames[openKey] + ", then Y or N" + (askRest ? ", or A for the rest" : "");
        Get<Button>(pill, "Always").Content = new TextBlock { Text = more, TextWrapping = TextWrapping.Wrap, TextAlignment = TextAlignment.Center };
        AutomationProperties.SetName(Get<Button>(pill, "Always"), more);
        Get<Button>(pill, "Always").ToolTip = askRest ? "Sending, deleting, buying and signing in still ask" : "You can take this back in Settings, under Safety";
        if (pointer.IsVisible) Look("ask");
        Card("Ask");
        Tell("AskAction");
        Shake();
        Say("Is this OK? " + S(m, "action"));
        break;
      case "ask_close": if (pointer.IsVisible && look == "ask") Look(doing); if (On("Ask")) Card(Back()); break;
      case "who": who = S(m, "name"); Who(); break;
      case "step": Stepped(S(m, "text"), B(m, "skipped")); break;
      case "sketch": Doodle((System.Collections.IEnumerable)m["strokes"], m["box"], m["on"]); break;
      case "unsketch": Undoodle(); break;
      case "update": News(m); break;
      case "restart": Goodbye(false, "Back in a moment!"); break;
      case "practice": Practice(); break;
      case "fill": Fill(S(m, "text")); break;
      case "remind_close": Unremind(S(m, "id")); break;
      case "remind": Remind(S(m, "id"), S(m, "text"), S(m, "when"), S(m, "routine")); break;
      case "check": Check(S(m, "id"), S(m, "name"), S(m, "state"), S(m, "text")); break;
      case "check_level": if (reading) VoiceLevel(Convert.ToDouble(m["v"])); else CheckLevel(Convert.ToDouble(m["v"])); break;
      case "voice_open": State("ready", ""); OpenVoice(); break;
      case "voice_line": VoiceLine(Convert.ToInt32(m["n"]), Convert.ToInt32(m["of"]), S(m, "text")); break;
      case "voice_mark": VoiceMark(Convert.ToInt32(m["n"]), S(m, "state") == "ok", S(m, "text")); break;
      case "voice_done": if (On("VoiceCheck")) VoiceDone(S(m, "text"), S(m, "mic")); break;
      case "checked": Get<Button>(pill, "CheckAgain").IsEnabled = true; break;
      case "teach":
        State("teach", "Your turn");
        Get<TextBlock>(pill, "TeachText").Text = S(m, "text");
        if (On("Teach")) Enter(Get<TextBlock>(pill, "TeachText"), 0); // the next step on the same card
        Card("Teach");
        Tell("TeachText");
        Say(S(m, "text"));
        break;
      case "result":
        bool well = Went(m);
        State("ready", "");
        task = S(m, "task");
        bool known = task == "" || routines.Exists(r => string.Equals(r[0], task, StringComparison.CurrentCultureIgnoreCase));
        Get<TextBlock>(pill, "ResultTask").Text = task;
        Show(Get<TextBlock>(pill, "ResultTask"), task != "");
        Get<TextBlock>(pill, "ResultText").Text = S(m, "text");
        Show(Get<Button>(pill, "DoIt"), B(m, "preview"));
        string how = S(m, "how");
        known |= how == "pc" || how == "text" || how == "memory"; // these are quicker to ask for again than to look up
        Show(Get<Button>(pill, "Save"), !known);
        Show(Get<Button>(pill, "Undo"), B(m, "undo"));
        Show(Get<Button>(pill, "OpenPair"), B(m, "pair"));
        was = now = null; // the pictures of the last task
        Get<Image>(pill, "PairPicture").Source = null;
        How(how);
        Done();
        if (how == "pc" || how == "text") Show(Get<Button>(pill, "ShowSteps"), false);
        if (task == "") Show(Get<Button>(pill, "ShowSteps"), false);
        Show(Get<WrapPanel>(pill, "ResultButtons"), B(m, "preview") || !known || how == "memory" || B(m, "undo") || B(m, "pair") || Get<Button>(pill, "ShowSteps").Visibility == Visibility.Visible);
        Show(Get<StackPanel>(pill, "Naming"), false);
        Show(Get<Button>(pill, "TrustLanguage"), false);
        if (task != "") Get<TextBlock>(pill, "Hint").Text = "Anything else?";
        Arrive();
        Card("Result");
        Tell("ResultText");
        if (well) Cheer();
        Say(S(m, "text"));
        break;
      case "mics": Microphones(m); break;
      case "waiting": Waiting(m); break;
      case "going": Going(m); break;
      case "pair": Pair(S(m, "before"), S(m, "after")); break;
      case "services": Services(m); break;
      case "add_bad": AddBad(S(m, "service"), S(m, "text")); break;
      case "board": Draw(m); break;
      case "unboard": Undraw(S(m, "name")); break;
      case "settings": Card("Settings"); break;
      case "home": Home(); break;
      case "key_ok": KeyTried("", false); break;
      case "key_bad": KeyTried(S(m, "text"), false); break;
      case "setup": OpenSetup(Convert.ToInt32(m["step"])); break;
      case "point":
        int[] around = null;
        if (m.ContainsKey("around") && m["around"] != null) { var b = (System.Collections.IList)m["around"]; around = new[] { Convert.ToInt32(b[0]), Convert.ToInt32(b[1]), Convert.ToInt32(b[2]), Convert.ToInt32(b[3]) }; }
        PointAt(Convert.ToInt32(m["x"]), Convert.ToInt32(m["y"]), S(m, "label"), S(m, "look"), around); break;
      case "look": Look(S(m, "s")); break;
      case "unpoint": Unpoint(S(m, "look")); break;
      case "numbers": Numbers((System.Collections.IEnumerable)m["list"]); break;
      case "quit": if (!parting) Application.Current.Shutdown(); break;
    }
  }
  public static void Run(string folder) {
    dir = folder;
    SetProcessDpiAwarenessContext(new IntPtr(-2));
    output = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false));
    RenderOptions.ProcessRenderMode = RenderMode.SoftwareOnly; // see-through windows are copied back from the graphics card for each picture, so this takes a third of the memory
    var app = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
    BuildPill();
    BuildPointer();
    BuildTray();
    Microsoft.Win32.SystemEvents.UserPreferenceChanged += delegate { app.Dispatcher.BeginInvoke(new Action(delegate { Theme(pill); Theme(setup); Theme(bells); })); };
    var reader = new Thread(delegate() {
      var input = new StreamReader(Console.OpenStandardInput(), new UTF8Encoding(false));
      string line;
      while ((line = input.ReadLine()) != null) {
        var m = json.Deserialize<Dictionary<string, object>>(line);
        app.Dispatcher.BeginInvoke(new Action(delegate { Handle(m); }));
      }
      app.Dispatcher.BeginInvoke(new Action(delegate { if (!parting) Closed(); })); // Python is gone
    }) { IsBackground = true };
    reader.Start();
    var again = new EventWaitHandle(false, EventResetMode.AutoReset, "Local\\Sayso.Open"); // Sayso was started a second time
    app.SessionEnding += delegate { parting = true; }; // Windows is closing everything, so there is nothing to say
    var watch = ThreadPool.RegisterWaitForSingleObject(again, delegate { app.Dispatcher.BeginInvoke(new Action(Open)); }, null, -1, false);
    letGo = delegate { watch.Unregister(null); again.Close(); };
    Send("t", "ready");
    try { app.Run(); } finally { HideTray(); }
  }
}
