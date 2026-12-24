// Part of Sayso's windows (see ui.cs). C# 5 only. Notes, timers, stopwatches, counters and drawings that Sayso puts on the screen.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Effects;
using System.Windows.Shapes;
using System.Windows.Threading;

public static partial class Ui {
  class Slip { // a note, a timer, a stopwatch or a counter
    public string Name, Text, Kind; public double Size; public Window W; public Border Face; public StackPanel Body; public Button Close;
    public StackPanel Keys; public Button Less, Hold, Zero, More, Plus;
    public TextBlock Clock; public ScaleTransform Gauge; public bool Rang, Paused; public Dictionary<string, object> Said;
    public DateTime Mark; public double Still, Total; public int Value; // Mark: when a timer ends, or when a stopwatch was at zero
  }
  class Sheet { public Window W; public Box Area; public Canvas On; } // a clear, click-through window over one display
  static readonly Dictionary<string, Slip> slips = new Dictionary<string, Slip>();
  static readonly List<Sheet> sheets = new List<Sheet>();
  static readonly Dictionary<string, FrameworkElement> shapes = new Dictionary<string, FrameworkElement>();
  const double Rest = 0.55; // the buttons of a timer, until the mouse is over it
  const double Rim = 16; // room for the shadow around a note
  static DispatcherTimer boardClock;
  static bool HasBoard { get { return slips.Count + shapes.Count > 0; } }

  static Brush Paint(string color) { return color == "none" ? new SolidColorBrush(Color.FromArgb(1, 0, 0, 0)) : (Brush)new BrushConverter().ConvertFromString(color); }
  static FontFamily Letters(string font) {
    return new FontFamily(font == "serif" ? "Georgia" : font == "hand" ? "Segoe Print" : font == "mono" ? "Cascadia Mono, Consolas" : "Segoe UI Variable Text, Segoe UI");
  }
  static int N(Dictionary<string, object> m, string k) { return Convert.ToInt32(m[k]); }

  static void Draw(Dictionary<string, object> m) {
    string kind = S(m, "kind");
    if (kind == "note" || kind == "timer" || kind == "stopwatch" || kind == "counter") { Unshape(S(m, "name")); Write(m); }
    else { Tear(S(m, "name")); Sketch(m); }
  }
  static void Undraw(string name) { Tear(name); Unshape(name); }

  // ---- notes
  static void Write(Dictionary<string, object> m) {
    string name = S(m, "name"); Slip s; bool fresh = !slips.TryGetValue(name, out s); double was = 0;
    if (fresh) { s = Paper(name); slips[name] = s; } else was = s.Face.ActualWidth;
    s.Said = m; s.Text = S(m, "text"); s.Size = Convert.ToDouble(m["size"]);
    int counted = s.Value; string before = s.Kind; s.Kind = S(m, "kind");
    double left = m.ContainsKey("left") ? Convert.ToDouble(m["left"]) : 0;
    s.Paused = m.ContainsKey("paused") && (bool)m["paused"]; s.Still = left;
    s.Mark = DateTime.UtcNow.AddSeconds(s.Kind == "stopwatch" ? -left : left);
    s.Total = m.ContainsKey("total") ? Convert.ToDouble(m["total"]) : Math.Max(1, left);
    s.Value = m.ContainsKey("value") ? N(m, "value") : 0;
    if (s.Rang) Hush(s);
    s.Rang = s.Rang && s.Kind == "timer" && left <= 0; // a new color does not ring it again
    Fill(s);
    if (before == "counter" && s.Kind == "counter" && counted != s.Value) {
      var step = new TranslateTransform(); s.Clock.RenderTransform = step; // up for more, down for less
      step.BeginAnimation(TranslateTransform.YProperty, From(s.Value > counted ? 6 : -6, 0, 150, Out));
    }
    s.W.Show();
    s.W.UpdateLayout();
    Settle(s, m.ContainsKey("x"));
    if (fresh) { s.Face.BeginAnimation(UIElement.OpacityProperty, From(0, 1, 160, Out)); Pop(s, 0.94, 200); }
    else if (was > 0 && Math.Abs(was - s.Face.ActualWidth) > 2) Pop(s, Math.Max(0.5, Math.Min(1.04, was / s.Face.ActualWidth)), 220);
    if (boardClock == null) { boardClock = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(200) }; boardClock.Tick += delegate { Count(); }; }
    if (slips.Values.Any(Ticking)) boardClock.Start();
  }
  static void Pop(Slip s, double from, int ms) {
    var t = (ScaleTransform)s.Face.RenderTransform;
    t.BeginAnimation(ScaleTransform.ScaleXProperty, From(from, 1, ms, Out)); t.BeginAnimation(ScaleTransform.ScaleYProperty, From(from, 1, ms, Out));
  }
  static ControlTemplate Pill(double round) { // a flat rounded button in its own colors
    var back = new FrameworkElementFactory(typeof(Border));
    back.SetValue(Border.CornerRadiusProperty, new CornerRadius(round)); back.SetValue(Border.BackgroundProperty, new TemplateBindingExtension(Control.BackgroundProperty));
    var mark = new FrameworkElementFactory(typeof(ContentPresenter));
    mark.SetValue(FrameworkElement.HorizontalAlignmentProperty, HorizontalAlignment.Center); mark.SetValue(FrameworkElement.VerticalAlignmentProperty, VerticalAlignment.Center);
    mark.SetValue(FrameworkElement.MarginProperty, new TemplateBindingExtension(Control.PaddingProperty));
    back.AppendChild(mark);
    return new ControlTemplate(typeof(Button)) { VisualTree = back };
  }
  static Button SlipKey(Slip s, string does, string label, string called, double wide) {
    var b = new Button { Content = label, MinWidth = wide, Height = 24, FontSize = 12, Padding = new Thickness(8, 0, 8, 0), Margin = new Thickness(0, 0, 6, 0),
      Cursor = Cursors.Hand, Focusable = false, Template = Pill(12) };
    AutomationProperties.SetName(b, called);
    b.Click += delegate { Send("t", "board", "name", s.Name, "do", does); };
    s.Keys.Children.Add(b);
    return b;
  }
  static void Reveal(Slip s, bool on) { // the small buttons come with the pointer; a counter's are always there
    s.Close.BeginAnimation(UIElement.OpacityProperty, To(on ? 1 : 0, 120, Out));
    s.Keys.BeginAnimation(UIElement.OpacityProperty, To(on || s.Kind == "counter" ? 1 : Rest, 120, Out));
  }
  static Slip Paper(string name) {
    var s = new Slip { Name = name, Body = new StackPanel() };
    s.Close = new Button { Content = "\u2715", Width = 24, Height = 24, FontSize = 12, Padding = new Thickness(0), Cursor = Cursors.Hand, Focusable = false, Opacity = 0,
      HorizontalAlignment = HorizontalAlignment.Right, VerticalAlignment = VerticalAlignment.Top, Margin = new Thickness(0, 4, 4, 0),
      Template = Pill(12), Background = new SolidColorBrush(Color.FromArgb(170, 20, 30, 48)), Foreground = Brushes.White };
    AutomationProperties.SetName(s.Close, "Close the note");
    s.Keys = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 6, 0, 0), Opacity = 0 };
    s.Less = SlipKey(s, "less", "\u2212", "One less", 36); s.Hold = SlipKey(s, "pause", "Pause", "Pause", 56); s.Zero = SlipKey(s, "zero", "Reset", "Set to zero", 0);
    s.More = SlipKey(s, "more", "+1 min", "Add 1 minute", 0); s.Plus = SlipKey(s, "plus", "+", "One more", 36);
    var column = new StackPanel(); column.Children.Add(s.Body); column.Children.Add(s.Keys);
    var inside = new Grid(); inside.Children.Add(column); inside.Children.Add(s.Close);
    s.Face = new Border { CornerRadius = new CornerRadius(14), Child = inside, RenderTransform = new ScaleTransform(), RenderTransformOrigin = new Point(0.5, 0.5), Margin = new Thickness(Rim), Cursor = Cursors.SizeAll,
      Effect = new DropShadowEffect { BlurRadius = 16, ShadowDepth = 3, Direction = 270, Opacity = 0.32 } };
    s.W = new Window { Title = "Sayso note", WindowStyle = WindowStyle.None, AllowsTransparency = true, Background = null, Topmost = true, ShowInTaskbar = false, ShowActivated = false,
      ResizeMode = ResizeMode.NoResize, SizeToContent = SizeToContent.WidthAndHeight, Content = s.Face, Left = 0, Top = 0 };
    new WindowInteropHelper(s.W).EnsureHandle();
    Style(s.W, ToolWindow | NoActivate, true); Style(s.W, ClickThrough, state == "working");
    HideFromCapture(s.W);
    s.Face.MouseEnter += delegate { Reveal(s, true); };
    s.Face.MouseLeave += delegate { Reveal(s, false); };
    s.Close.Click += delegate { Send("t", "board", "name", name, "gone", true); Tear(name); };
    s.Face.MouseLeftButtonDown += delegate { try { s.W.DragMove(); } catch (InvalidOperationException) { return; } Report(s); };
    s.Face.MouseWheel += (o, e) => {
      s.Size = Math.Max(10, Math.Min(200, Math.Round(s.Size * (e.Delta > 0 ? 1.12 : 1 / 1.12) + (e.Delta > 0 ? 0.5 : -0.5))));
      Fill(s); s.W.UpdateLayout(); Report(s); e.Handled = true;
    };
    return s;
  }
  static void Fill(Slip s) {
    var m = s.Said; var ink = Paint(S(m, "ink")); bool clear = S(m, "color") == "none";
    s.Face.Background = Paint(S(m, "color"));
    ((DropShadowEffect)s.Face.Effect).Opacity = clear ? 0.95 : 0.32; // bare letters need the dark edge to be read
    s.Face.Padding = new Thickness(Math.Max(14, s.Size * 0.6), Math.Max(10, s.Size * 0.4), Math.Max(14, s.Size * 0.6), Math.Max(10, s.Size * 0.45));
    s.Close.Margin = new Thickness(0, 4 - s.Face.Padding.Top, 4 - s.Face.Padding.Right, 0); // in the corner of the paper
    s.Body.Children.Clear(); s.Clock = null; s.Gauge = null;
    Func<string, double, TextBlock> words = (text, size) => new TextBlock { Text = text, FontSize = size, LineHeight = size * 1.35, Foreground = ink, FontFamily = Letters(S(m, "font")),
      TextWrapping = TextWrapping.Wrap, MaxWidth = Math.Min(SystemParameters.PrimaryScreenWidth * 0.7, Math.Max(280, size * 16)), HorizontalAlignment = HorizontalAlignment.Left };
    if (s.Kind != "note") { // the big number
      s.Clock = words(s.Kind == "counter" ? s.Value.ToString() : Reading(s), s.Size * 2); s.Clock.FontWeight = FontWeights.SemiBold;
      s.Clock.Margin = new Thickness(0, 0, 18, 0); // the close button stays off the digits
      System.Windows.Documents.Typography.SetNumeralAlignment(s.Clock, FontNumeralAlignment.Tabular); s.Body.Children.Add(s.Clock);
    }
    if (s.Kind == "timer") { // a line under the clock that runs down
      s.Gauge = new ScaleTransform(Share(s), 1);
      var bar = new Grid { Height = 3, Margin = new Thickness(0, 2, 0, 4) };
      bar.Children.Add(new Border { Background = ink, Opacity = 0.2, CornerRadius = new CornerRadius(1.5) });
      bar.Children.Add(new Border { Background = ink, CornerRadius = new CornerRadius(1.5), RenderTransform = s.Gauge });
      s.Body.Children.Add(bar);
    }
    Buttons(s, ink);
    var lines = s.Text == "" ? new string[0] : s.Text.Replace("\r", "").Split('\n');
    for (int i = 0; i < lines.Length; i++) {
      string line = lines[i]; int n = i;
      if (!line.StartsWith("[ ]") && !line.StartsWith("[x]") && !line.StartsWith("[X]")) { s.Body.Children.Add(words(line, s.Size)); continue; }
      bool on = line[1] != ' '; double side = s.Size * 0.95;
      var box = new Border { Width = side, Height = side, CornerRadius = new CornerRadius(side * 0.26), BorderThickness = new Thickness(Math.Max(1.5, s.Size / 13)), BorderBrush = ink,
        Background = on ? ink : Paint("none"), VerticalAlignment = VerticalAlignment.Top, Margin = new Thickness(0, s.Size * 0.22, s.Size * 0.45, 0) };
      if (on) box.Child = Tick(Math.Max(0.2, (side * 0.76 - 2 * box.BorderThickness.Left - 2.4) / 10.5), clear ? Brushes.Black : s.Face.Background);
      var row = new DockPanel { Background = Paint("none"), Cursor = Cursors.Hand }; var said = words(line.Substring(3).TrimStart(), s.Size);
      if (on) { said.TextDecorations = TextDecorations.Strikethrough; said.Opacity = 0.6; }
      row.Children.Add(box); row.Children.Add(said);
      int at = s.Body.Children.Count; // where this row is after the next Fill too
      row.MouseLeftButtonDown += (o, e) => {
        e.Handled = true;
        lines[n] = (on ? "[ ]" : "[x]") + line.Substring(3); s.Text = string.Join("\n", lines); m["text"] = s.Text;
        Fill(s); if (!on) Strike((DockPanel)s.Body.Children[at], ink); s.W.UpdateLayout(); Report(s);
      };
      s.Body.Children.Add(row);
    }
    AutomationProperties.SetName(s.W, char.ToUpper(s.Kind[0]) + s.Kind.Substring(1) + ": " + s.Text);
  }
  static void Buttons(Slip s, Brush ink) {
    bool timer = s.Kind == "timer", watch = s.Kind == "stopwatch", counter = s.Kind == "counter";
    Show(s.Keys, s.Kind != "note");
    Show(s.Less, counter); Show(s.Plus, counter); Show(s.More, timer); Show(s.Zero, watch); Show(s.Hold, watch || (timer && !s.Rang));
    s.Hold.Content = s.Paused ? "Go on" : "Pause"; AutomationProperties.SetName(s.Hold, (string)s.Hold.Content);
    var soft = ink.Clone(); soft.Opacity = 0.16;
    foreach (Button b in s.Keys.Children) { b.Foreground = ink; b.Background = soft; }
    s.Keys.BeginAnimation(UIElement.OpacityProperty, null); s.Keys.Opacity = counter || s.Face.IsMouseOver ? 1 : Rest;
  }
  // The tick is built at its real size, so the dash that draws it can be measured.
  static Path Tick(double k, Brush ink) {
    var g = new PathFigure { StartPoint = new Point(0, 3.5 * k) };
    g.Segments.Add(new LineSegment(new Point(3.8 * k, 7.3 * k), true)); g.Segments.Add(new LineSegment(new Point(10.5 * k, 0), true));
    return new Path { Data = new PathGeometry(new[] { g }), Stroke = ink, StrokeThickness = 2.4, StrokeStartLineCap = PenLineCap.Round, StrokeEndLineCap = PenLineCap.Round,
      HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center, Tag = 15.3 * k };
  }
  // Draws a stroke from its start, then takes the dash off again.
  static void Trace(Path p, double length, int ms) {
    double dashes = length / p.StrokeThickness + 0.05;
    p.StrokeDashArray = new DoubleCollection { dashes, dashes + 4 }; p.StrokeDashCap = PenLineCap.Round;
    var a = From(dashes + 2, 0, ms, Out); a.FillBehavior = FillBehavior.Stop;
    a.Completed += delegate { p.StrokeDashArray = null; };
    p.BeginAnimation(Shape.StrokeDashOffsetProperty, a);
  }
  // A line just ticked: the tick is drawn and the strike runs across the words.
  static void Strike(DockPanel row, Brush ink) {
    var tick = (Path)((Border)row.Children[0]).Child;
    Trace(tick, (double)tick.Tag, 180);
    var color = ((SolidColorBrush)ink).Color; var wipe = new TranslateTransform();
    var pen = new LinearGradientBrush { StartPoint = new Point(0, 0), EndPoint = new Point(1, 0), RelativeTransform = wipe };
    pen.GradientStops.Add(new GradientStop(color, 1)); pen.GradientStops.Add(new GradientStop(Color.FromArgb(0, color.R, color.G, color.B), 1));
    ((TextBlock)row.Children[1]).TextDecorations = new TextDecorationCollection {
      new TextDecoration { Location = TextDecorationLocation.Strikethrough, Pen = new Pen(pen, 1), PenThicknessUnit = TextDecorationUnit.FontRecommended } };
    wipe.BeginAnimation(TranslateTransform.XProperty, From(-1, 0, 180, Out));
  }
  static Box Frame(Slip s) { // of the paper itself, in real pixels
    var b = new Box(); InPixels(delegate { GetWindowRect(new WindowInteropHelper(s.W).Handle, out b); });
    int rim = (int)Math.Round(Rim * (b.R - b.L) / Math.Max(1, s.W.ActualWidth));
    return new Box { L = b.L + rim, T = b.T + rim, R = b.R - rim, B = b.B - rim };
  }
  static void Report(Slip s) {
    var b = Frame(s);
    Send("t", "board", "name", s.Name, "x", b.L, "y", b.T, "w", b.R - b.L, "h", b.B - b.T, "size", (int)s.Size, "text", s.Text);
  }
  // Where it was asked to be, or else in the upper right corner below the others. Never partly off the display.
  static void Settle(Slip s, bool placed) {
    var b = Frame(s); int w = b.R - b.L, h = b.B - b.T, x, y; var m = s.Said; Box a = new Box();
    int px = 0, py = 0;
    if (placed) { px = N(m, "x"); py = N(m, "y"); }
    else if (m.ContainsKey("screen")) { var c = ((System.Collections.IEnumerable)m["screen"]).Cast<object>().Select(Convert.ToInt32).ToArray(); px = (c[0] + c[2]) / 2; py = (c[1] + c[3]) / 2; }
    InPixels(delegate { a = Info(MonitorFromPoint(new Spot { X = px, Y = py }, 2)).Work; });
    if (placed) { x = px; y = py; }
    else {
      x = a.R - w - 24; y = a.T + 24;
      foreach (var o in slips.Values.Where(o => o != s && o.W.IsVisible).Select(Frame).OrderBy(o => o.T))
        if (o.R > x && o.L < x + w && o.B > y && o.T < y + h) y = o.B + 14;
      if (y + h > a.B) y = a.T + 24;
    }
    x = Math.Max(a.L, Math.Min(x, a.R - w)); y = Math.Max(a.T, Math.Min(y, a.B - h));
    InPixels(delegate { SetWindowPos(new WindowInteropHelper(s.W).Handle, new IntPtr(-1), x - (b.L - Outer(s).L), y - (b.T - Outer(s).T), 0, 0, 0x11); });
    m["x"] = x; m["y"] = y;
    Report(s);
  }
  static Box Outer(Slip s) { var b = new Box(); GetWindowRect(new WindowInteropHelper(s.W).Handle, out b); return b; }
  static void Tear(string name) {
    Slip s; if (!slips.TryGetValue(name, out s)) return;
    slips.Remove(name);
    s.Face.BeginAnimation(UIElement.OpacityProperty, To(0, 120, Out));
    var t = (ScaleTransform)s.Face.RenderTransform;
    t.BeginAnimation(ScaleTransform.ScaleXProperty, To(0.96, 120, Out)); t.BeginAnimation(ScaleTransform.ScaleYProperty, To(0.96, 120, Out));
    After(130, s, delegate { s.W.Close(); turns.Remove(s); });
  }
  // While Sayso works, its clicks go through the notes to the app below.
  static void BoardState() { foreach (var s in slips.Values) Style(s.W, ClickThrough, state == "working"); }

  // ---- timers and stopwatches
  static bool Ticking(Slip s) { return !s.Paused && (s.Kind == "stopwatch" || (s.Kind == "timer" && !s.Rang)); }
  static double Seconds(Slip s) { // left on a timer, counted by a stopwatch
    if (s.Paused) return s.Still;
    return Math.Max(0, (s.Kind == "stopwatch" ? DateTime.UtcNow - s.Mark : s.Mark - DateTime.UtcNow).TotalSeconds);
  }
  static double Share(Slip s) { return Math.Round(Math.Min(1, Seconds(s) / Math.Max(1, s.Total)) * 500) / 500; }
  static string Reading(Slip s) {
    var t = TimeSpan.FromSeconds(s.Kind == "stopwatch" ? Math.Floor(Seconds(s)) : Math.Ceiling(Seconds(s)));
    return t.TotalHours >= 1 ? string.Format("{0}:{1:00}:{2:00}", (int)t.TotalHours, t.Minutes, t.Seconds) : string.Format("{0}:{1:00}", t.Minutes, t.Seconds);
  }
  static void Count() {
    foreach (var s in slips.Values.Where(Ticking).ToList()) {
      s.Clock.Text = Reading(s);
      if (s.Gauge != null) s.Gauge.ScaleX = Share(s);
      if (s.Kind != "timer" || DateTime.UtcNow < s.Mark) continue;
      s.Rang = true; Show(s.Hold, false);
      System.Media.SystemSounds.Exclamation.Play();
      var t = (ScaleTransform)s.Face.RenderTransform;
      foreach (var p in new[] { ScaleTransform.ScaleXProperty, ScaleTransform.ScaleYProperty })
        t.BeginAnimation(p, new DoubleAnimation(1, 0.94, TimeSpan.FromMilliseconds(260)) { AutoReverse = true, RepeatBehavior = new RepeatBehavior(6), EasingFunction = Both });
      Say(s.Text == "" ? "Time's up" : s.Text);
    }
    if (!slips.Values.Any(Ticking)) boardClock.Stop();
  }
  static void Hush(Slip s) { // stops the pulse of one that rang
    var t = (ScaleTransform)s.Face.RenderTransform;
    t.BeginAnimation(ScaleTransform.ScaleXProperty, null); t.BeginAnimation(ScaleTransform.ScaleYProperty, null);
  }

  // ---- drawings
  static Sheet SheetAt(int x, int y) {
    Box a = new Box(); InPixels(delegate { a = Info(MonitorFromPoint(new Spot { X = x, Y = y }, 2)).All; });
    var sheet = sheets.FirstOrDefault(o => o.Area.Equals(a));
    if (sheet != null) return sheet;
    sheet = new Sheet { Area = a, On = new Canvas() };
    sheet.W = new Window { Title = "Sayso drawing", WindowStyle = WindowStyle.None, AllowsTransparency = true, Background = null, Topmost = true, ShowInTaskbar = false, ShowActivated = false,
      ResizeMode = ResizeMode.NoResize, IsHitTestVisible = false, Focusable = false, Content = sheet.On, Left = 0, Top = 0, Width = 100, Height = 100 };
    var h = new WindowInteropHelper(sheet.W).EnsureHandle();
    Style(sheet.W, ToolWindow | NoActivate | ClickThrough, true);
    HideFromCapture(sheet.W);
    sheet.W.Show();
    InPixels(delegate { for (int i = 0; i < 2; i++) SetWindowPos(h, new IntPtr(-1), a.L, a.T, a.R - a.L, a.B - a.T, 0x10); });
    sheet.W.UpdateLayout();
    sheets.Add(sheet);
    return sheet;
  }
  static void Sketch(Dictionary<string, object> m) {
    string name = S(m, "name"), kind = S(m, "kind"), text = S(m, "text");
    bool fresh = !shapes.ContainsKey(name);
    var sheet = SheetAt(N(m, "x"), N(m, "y")); var a = sheet.Area;
    double sx = sheet.W.ActualWidth / (a.R - a.L), sy = sheet.W.ActualHeight / (a.B - a.T), size = Convert.ToDouble(m["size"]);
    Point p = new Point((N(m, "x") - a.L) * sx, (N(m, "y") - a.T) * sy), q = new Point((N(m, "x2") - a.L) * sx, (N(m, "y2") - a.T) * sy);
    Geometry g; var box = new Rect(p, q); double length; // of the stroke, to draw it from its start
    if (kind == "box") { g = new RectangleGeometry(box, 10, 10); length = 2 * (box.Width + box.Height); }
    else if (kind == "circle") {
      g = new EllipseGeometry(box); double w = box.Width / 2, h = box.Height / 2;
      length = Math.PI * (3 * (w + h) - Math.Sqrt((3 * w + h) * (w + 3 * h)));
    }
    else { // one stroke: along the line, and for an arrow out to one side of the head, back and to the other
      var way = p - q; length = way.Length; if (way.Length < 1) way = new Vector(1, 0); way.Normalize();
      var side = new Vector(-way.Y, way.X); double head = size * 2.2 + 8;
      var stroke = new PathFigure { StartPoint = p }; stroke.Segments.Add(new LineSegment(q, true));
      if (kind == "arrow") {
        foreach (var to in new[] { q + (way + side * 0.75) * head, q, q + (way - side * 0.75) * head }) stroke.Segments.Add(new LineSegment(to, true));
        length += 3 * head * 1.25; // each wing of the head is 1.25 long
      }
      g = new PathGeometry(new[] { stroke });
    }
    var on = new Canvas();
    var path = new Path { Data = g, Stroke = Paint(S(m, "color")), StrokeThickness = size, StrokeLineJoin = PenLineJoin.Round, StrokeStartLineCap = PenLineCap.Round, StrokeEndLineCap = PenLineCap.Round,
      Effect = new DropShadowEffect { BlurRadius = 6, ShadowDepth = 0, Opacity = 0.5 } };
    on.Children.Add(path);
    if (text != "") {
      var tag = new Border { CornerRadius = new CornerRadius(10), Background = Paint(S(m, "color")), Padding = new Thickness(10, 4, 10, 5), MaxWidth = 340,
        Child = new TextBlock { Text = text, FontSize = 15, FontFamily = Letters(S(m, "font")), Foreground = Paint(S(m, "ink")), TextWrapping = TextWrapping.Wrap } };
      tag.Measure(new Size(340, 400)); var need = tag.DesiredSize;
      bool closed = kind == "box" || kind == "circle"; // above it, or at the end an arrow starts from
      double x = closed ? box.Left : p.X - need.Width / 2, y = closed ? box.Top - need.Height - size - 4 : p.Y + (p.Y > q.Y ? size + 6 : -need.Height - size - 6);
      if (closed && y < 4) y = box.Bottom + size + 4;
      Canvas.SetLeft(tag, Math.Max(4, Math.Min(x, sheet.W.ActualWidth - need.Width - 4))); Canvas.SetTop(tag, Math.Max(4, Math.Min(y, sheet.W.ActualHeight - need.Height - 4)));
      on.Children.Add(tag);
      if (fresh) tag.BeginAnimation(UIElement.OpacityProperty, Later(0, 1, 350, 160));
    }
    Unshape(name, true);
    shapes[name] = on; sheet.On.Children.Add(on);
    if (fresh) Trace(path, length, 350);
  }
  static void Unshape(string name, bool swap = false) {
    FrameworkElement e; if (!shapes.TryGetValue(name, out e)) return;
    shapes.Remove(name);
    var sheet = sheets.First(o => o.On.Children.Contains(e));
    sheet.On.Children.Remove(e);
    if (sheet.On.Children.Count == 0 && !swap) { sheets.Remove(sheet); sheet.W.Close(); } // no clear window stays over the display
  }
}
