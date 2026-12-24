// Part of Sayso's windows (see ui.cs). C# 5 only.
using System;
using System.Collections;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Shapes;
using System.Windows.Threading;

public static partial class Ui {
  // ---- what it draws when asked, on a easel of its own that clicks go through
  [DllImport("user32.dll", EntryPoint = "GetAsyncKeyState")] static extern short KeyNow(int key);
  static Window easel;
  static IntPtr easelHandle;
  static Canvas paper;
  static DispatcherTimer easelWatch;
  static DateTime easelUntil;

  static void BuildEasel() {
    paper = new Canvas();
    easel = new Window { Title = "Sayso sketch", WindowStyle = WindowStyle.None, AllowsTransparency = true, Background = null, Topmost = true, ShowInTaskbar = false,
      ResizeMode = ResizeMode.NoResize, ShowActivated = false, Focusable = false, IsHitTestVisible = false, Width = 100, Height = 100, Content = paper };
    easelHandle = new WindowInteropHelper(easel).EnsureHandle();
    Style(easel, ToolWindow | NoActivate | ClickThrough, true);
    HideFromCapture(easel);
    // It never has the keyboard, so Esc is looked for while the drawing is there.
    easelWatch = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(60) };
    easelWatch.Tick += delegate { if ((KeyNow(0x1B) & 0x8000) != 0 || DateTime.UtcNow > easelUntil) Undoodle(); };
  }
  static void Undoodle() {
    if (easel == null) return;
    easelWatch.Stop();
    paper.Children.Clear();
    easel.Hide();
  }
  static int[] Ints(object list) {
    var all = list as IList ?? new object[0];
    var n = new int[all.Count];
    for (int i = 0; i < n.Length; i++) n[i] = Convert.ToInt32(all[i]);
    return n;
  }
  // box: x, y, width, height to draw into; on: the display's left, top, right, bottom. In pixels, both may be empty.
  static void Doodle(IEnumerable strokes, object box, object on) {
    if (easel == null) BuildEasel();
    Undoodle();
    int[] into = Ints(box), screen = Ints(on);
    var at = new Spot();
    if (into.Length == 4) { at.X = into[0] + into[2] / 2; at.Y = into[1] + into[3] / 2; }
    else if (screen.Length == 4) { at.X = (screen[0] + screen[2]) / 2; at.Y = (screen[1] + screen[3]) / 2; }
    Screen display = new Screen();
    Box me = new Box();
    easel.Show();
    InPixels(delegate {
      display = Info(MonitorFromPoint(at, 2));
      var a = display.All;
      for (int i = 0; i < 2; i++) SetWindowPos(easelHandle, new IntPtr(-1), a.L, a.T, a.R - a.L, a.B - a.T, 0x10); // twice, for a display with another scale
      if (pill.IsVisible) GetWindowRect(pillHandle, out me);
    });
    easel.UpdateLayout();
    var all = display.All;
    double sx = easel.ActualWidth / (all.R - all.L), sy = easel.ActualHeight / (all.B - all.T);
    Rect to;
    if (into.Length == 4) to = new Rect((into[0] - all.L) * sx, (into[1] - all.T) * sy, into[2] * sx, into[3] * sy);
    else {
      // the free part: the largest square beside, above or below Sayso's own window
      var w = display.Work;
      var free = new List<Box>();
      if (me.R > me.L && me.R > w.L && me.L < w.R && me.B > w.T && me.T < w.B) {
        Box left = w, right = w, above = w, below = w;
        left.R = me.L; right.L = me.R; above.B = me.T; below.T = me.B;
        free.AddRange(new[] { above, below, left, right });
      } else free.Add(w);
      Box best = free[0];
      foreach (var f in free) if (Math.Min(f.R - f.L, f.B - f.T) > Math.Min(best.R - best.L, best.B - best.T)) best = f;
      double side = Math.Max(200, Math.Min(Math.Min(best.R - best.L, best.B - best.T) * 0.85, (w.B - w.T) * 0.7));
      to = new Rect(((best.L + best.R - side) / 2 - all.L) * sx, ((best.T + best.B - side) / 2 - all.T) * sy, side * sx, side * sy);
    }
    DoodleLines(strokes, to);
    easelUntil = DateTime.UtcNow.AddSeconds(60);
    KeyNow(0x1B); // an Esc from before does not count
    easelWatch.Start();
  }
  static void DoodleLines(IEnumerable strokes, Rect to) {
    var lines = new List<PathGeometry>();
    var looks = new List<IDictionary<string, object>>();
    var lengths = new List<double>();
    double total = 0;
    foreach (IDictionary<string, object> one in strokes) {
      var figure = new PathFigure { IsFilled = false };
      double length = 0; // from point to point, also the ones that only bend the line: never shorter than the line itself
      Point last = new Point();
      foreach (IList seg in (IList)one["d"]) {
        var p = new Point[(seg.Count - 1) / 2];
        for (int i = 0; i < p.Length; i++) p[i] = new Point(to.X + Convert.ToDouble(seg[1 + 2 * i]) * to.Width / 1000, to.Y + Convert.ToDouble(seg[2 + 2 * i]) * to.Height / 1000);
        string kind = (string)seg[0];
        foreach (var q in p) { if (kind != "M") length += (q - last).Length; last = q; }
        if (kind == "M") figure.StartPoint = p[0];
        else if (kind == "L") figure.Segments.Add(new LineSegment(p[0], true));
        else if (kind == "Q") figure.Segments.Add(new QuadraticBezierSegment(p[0], p[1], true));
        else figure.Segments.Add(new BezierSegment(p[0], p[1], p[2], true));
      }
      var line = new PathGeometry(new[] { figure });
      lines.Add(line); looks.Add(one); lengths.Add(length + 1); total += length + 1;
    }
    int wait = 100;
    for (int i = 0; i < lines.Count; i++) {
      int ms = 25 + (int)((3600 - 100 - 25 * lines.Count) * lengths[i] / total);
      double width = Convert.ToDouble(looks[i]["w"]);
      var color = (Color)ColorConverter.ConvertFromString((string)looks[i]["c"]);
      // a pale edge under each line, so that it is seen on dark and light
      Ink(lines[i], Color.FromArgb(0xC0, 0xFF, 0xFF, 0xFF), width + 3, lengths[i], wait, ms);
      Ink(lines[i], color, width, lengths[i], wait, ms);
      wait += ms;
    }
  }
  static void Ink(Geometry line, Color color, double width, double length, int wait, int ms) {
    double dash = length / width + 2; // dashes are counted in widths of the line
    var path = new System.Windows.Shapes.Path { Data = line, Stroke = new SolidColorBrush(color), StrokeThickness = width, StrokeLineJoin = PenLineJoin.Round,
      StrokeStartLineCap = PenLineCap.Round, StrokeEndLineCap = PenLineCap.Round, StrokeDashCap = PenLineCap.Round, StrokeDashArray = new DoubleCollection { dash, dash } };
    paper.Children.Add(path);
    path.BeginAnimation(UIElement.OpacityProperty, Later(0, 1, wait, 1));
    var run = Later(dash, 0, wait, ms);
    run.Completed += delegate { path.StrokeDashArray = null; };
    path.BeginAnimation(Shape.StrokeDashOffsetProperty, run);
  }
}
