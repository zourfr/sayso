// Part of Sayso's windows (see ui.cs). C# 5 only.
using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Shapes;
using System.Windows.Threading;

public static partial class Ui {
  // ---- the pointer that shows where Sayso acts
  static IntPtr pointerHandle;
  static Box pointerArea;
  static void BuildPointer() {
    pointer = Load("pointer.xaml");
    pointer.Left = pointer.Top = 0; pointer.Width = pointer.Height = 100;
    pointerHandle = new WindowInteropHelper(pointer).EnsureHandle();
    Style(pointer, ToolWindow | NoActivate | ClickThrough, true);
    HideFromCapture(pointer);
  }
  // Up and down again, so a straight way becomes a light curve.
  class Bow : EasingFunctionBase {
    protected override double EaseInCore(double t) { double p = 1 - Math.Pow(1 - t, 4); return 4 * p * (1 - p); }
    protected override Freezable CreateInstanceCore() { return new Bow(); }
  }
  // ---- how it looks says what it is doing: another face, not only another color
  static readonly Dictionary<string, string> Looks = new Dictionary<string, string> { { "click", "#FF9A4F" }, { "type", "#FF9A4F" }, { "drag", "#FF9A4F" }, { "listen", "#FF9A4F" },
    { "think", "#FFC05C" }, { "show", "#7DB4F5" }, { "ask", "#FFD34D" }, { "paused", "#B8B4AE" }, { "stuck", "#F2777A" }, { "done", "#5FC48D" } };
  static string look = "", doing = "click"; // what it shows, and what the last step was
  static void Look(string to) {
    if (!Looks.ContainsKey(to)) to = "click";
    if (to == look) return;
    look = to;
    Get<System.Windows.Shapes.Path>(pointer, "Body").Fill = new SolidColorBrush((Color)ColorConverter.ConvertFromString(Looks[to]));
    string face = to == "listen" || to == "drag" || to == "show" ? "Click" : char.ToUpper(to[0]) + to.Substring(1);
    foreach (string f in new[] { "Click", "Think", "Type", "Ask", "Paused", "Stuck", "Done" }) {
      var one = Get<FrameworkElement>(pointer, "Look" + f);
      one.BeginAnimation(UIElement.OpacityProperty, null);
      one.Opacity = f == face ? 1 : 0;
    }
    Get<Border>(pointer, "LookDrag").Opacity = to == "drag" ? 1 : 0;
    if (to == "type" || to == "think") // a caret that blinks, dots that breathe; twenty times is long enough to wait and does not go on for ever
      Get<FrameworkElement>(pointer, "Look" + face).BeginAnimation(UIElement.OpacityProperty, new DoubleAnimation(1, to == "type" ? 0.1 : 0.35, TimeSpan.FromMilliseconds(520)) { AutoReverse = true, RepeatBehavior = new RepeatBehavior(20), FillBehavior = FillBehavior.Stop });
    Rings(to == "listen" || to == "show" ? 20 : 0, 40);
    if (to != "show") Get<Border>(pointer, "Outline").BeginAnimation(UIElement.OpacityProperty, To(0, 120, Out));
  }
  static void LookLike(string s) { // the pill's state, for a pointer that is on the screen
    if (!pointer.IsVisible || Get<Canvas>(pointer, "Spot").Opacity < 0.1 || state == "teach") return;
    if (s == "listening") Look("listen"); else if (s == "paused") Look("paused");
  }
  static void Rings(int times, int wait) {
    var ring = Get<Ellipse>(pointer, "Ring");
    var scale = Get<ScaleTransform>(pointer, "RingScale");
    if (times == 0) { ring.BeginAnimation(UIElement.OpacityProperty, null); return; }
    int ms = times > 1 ? 1100 : 480;
    ring.BeginAnimation(UIElement.OpacityProperty, new DoubleAnimation(0.9, 0, TimeSpan.FromMilliseconds(ms)) { BeginTime = TimeSpan.FromMilliseconds(wait), RepeatBehavior = new RepeatBehavior(times) });
    foreach (var prop in new[] { ScaleTransform.ScaleXProperty, ScaleTransform.ScaleYProperty })
      scale.BeginAnimation(prop, new DoubleAnimation(0.45, 1.25, TimeSpan.FromMilliseconds(ms)) { BeginTime = TimeSpan.FromMilliseconds(wait), EasingFunction = Out, RepeatBehavior = new RepeatBehavior(times) });
  }

  // ---- a number on everything that can be clicked, until one is said or they are told to go
  static void Numbers(System.Collections.IEnumerable all) {
    var on = Get<Canvas>(pointer, "Numbers");
    on.Children.Clear();
    foreach (System.Collections.IList one in all) {
      if (on.Children.Count == 0) { pointer.Show(); Cover(Convert.ToInt32(one[1]), Convert.ToInt32(one[2])); pointer.UpdateLayout(); }
      var p = Here(Convert.ToInt32(one[1]), Convert.ToInt32(one[2]));
      var tag = new Border { CornerRadius = new CornerRadius(6), Background = new SolidColorBrush(Color.FromRgb(0x2A, 0x55, 0x95)), BorderBrush = Brushes.White, BorderThickness = new Thickness(1), Padding = new Thickness(5, 0, 5, 1),
        Child = new TextBlock { Text = one[0].ToString(), Foreground = Brushes.White, FontSize = 12.5, FontWeight = FontWeights.SemiBold } };
      Canvas.SetLeft(tag, Math.Max(0, p.X)); Canvas.SetTop(tag, Math.Max(0, p.Y));
      on.Children.Add(tag);
    }
    if (on.Children.Count == 0 && Get<Canvas>(pointer, "Spot").Opacity < 0.1) pointer.Hide();
    else on.BeginAnimation(UIElement.OpacityProperty, From(0, 1, 120, Out));
  }
  static bool Cover(int x, int y) { // the overlay covers one display at a time, whatever its scale
    bool moved = false;
    InPixels(delegate {
      var a = Info(MonitorFromPoint(new Spot { X = x, Y = y }, 2)).All;
      if (a.Equals(pointerArea)) return;
      pointerArea = a; moved = true;
      for (int i = 0; i < 2; i++) SetWindowPos(pointerHandle, new IntPtr(-1), a.L, a.T, a.R - a.L, a.B - a.T, 0x10);
    });
    return moved;
  }
  static Point Here(int x, int y) {
    return new Point((x - pointerArea.L) * pointer.ActualWidth / (pointerArea.R - pointerArea.L), (y - pointerArea.T) * pointer.ActualHeight / (pointerArea.B - pointerArea.T));
  }

  static void Unpoint(string last) {
    var spot = Get<Canvas>(pointer, "Spot");
    if (!pointer.IsVisible) return;
    bool stay = last != "" && spot.Opacity > 0.5; // how it went is seen for a moment
    if (stay) { Look(last); Show(Get<Border>(pointer, "Tag"), false); }
    if (stay && last == "done") foreach (var prop in new[] { ScaleTransform.ScaleXProperty, ScaleTransform.ScaleYProperty }) Get<ScaleTransform>(pointer, "Tip").BeginAnimation(prop, new DoubleAnimation(0.8, 1, TimeSpan.FromMilliseconds(260)) { EasingFunction = Over, FillBehavior = FillBehavior.Stop });
    if (stay) After(850, spot, delegate { Vanish(); }); else Vanish();
  }
  static void Vanish() {
    var spot = Get<Canvas>(pointer, "Spot");
    Get<Border>(pointer, "Outline").BeginAnimation(UIElement.OpacityProperty, To(0, 120, Out));
    spot.BeginAnimation(UIElement.OpacityProperty, To(0, 120, Out));
    After(140, spot, delegate { // nothing to show: no ring that goes on unseen, and no window over the whole display
      Get<Ellipse>(pointer, "Ring").BeginAnimation(UIElement.OpacityProperty, null);
      foreach (var p in new[] { ScaleTransform.ScaleXProperty, ScaleTransform.ScaleYProperty }) Get<ScaleTransform>(pointer, "RingScale").BeginAnimation(p, null);
      if (Get<Canvas>(pointer, "Numbers").Children.Count == 0) pointer.Hide();
    });
  }
  static void PointAt(int x, int y, string label, string how, int[] around) {
    var spot = Get<Canvas>(pointer, "Spot");
    var at = Get<TranslateTransform>(pointer, "At");
    Turn(spot);
    pointer.Show();
    bool jump = spot.Opacity < 0.1;
    jump |= Cover(x, y);
    pointer.UpdateLayout();
    double w = pointer.ActualWidth, h = pointer.ActualHeight;
    var p = Here(x, y);
    doing = how; Look(how);
    var frame = Get<Border>(pointer, "Outline");
    if (around != null) { // what to click, framed
      Point a = Here(around[0], around[1]), b = Here(around[0] + around[2], around[1] + around[3]);
      Canvas.SetLeft(frame, a.X - 6); Canvas.SetTop(frame, a.Y - 6);
      frame.Width = Math.Max(12, b.X - a.X + 12); frame.Height = Math.Max(12, b.Y - a.Y + 12);
      frame.BeginAnimation(UIElement.OpacityProperty, Later(0, 1, 120, 180));
    } else frame.BeginAnimation(UIElement.OpacityProperty, To(0, 100, Out));
    var words = Get<TextBlock>(pointer, "Label");
    bool news = jump || words.Text != label;
    words.Text = label;
    var tag = Get<Border>(pointer, "Tag");
    Show(tag, label != "");
    tag.Measure(new Size(300, 60));
    bool flipX = p.X + 52 + tag.DesiredSize.Width > w, flipY = p.Y + 64 > h, left = p.X + 46 > w; // at an edge it leans the other way
    Get<ScaleTransform>(pointer, "Side").ScaleX = Get<ScaleTransform>(pointer, "Face").ScaleX = left ? -1 : 1; // the face twice, so a tick stays a tick
    Get<ScaleTransform>(pointer, "Side").ScaleY = flipY ? -1 : 1;
    Get<ScaleTransform>(pointer, "Face").ScaleY = flipY ? -1 : 1; Get<ScaleTransform>(pointer, "Face").CenterY = 22;
    Canvas.SetLeft(tag, flipX ? -tag.DesiredSize.Width - (left ? 48 : 8) : left ? 8 : 48);
    Canvas.SetTop(tag, flipY ? -38 : 7);
    var way = new Vector(p.X - at.X, p.Y - at.Y);
    int ms = jump ? 1 : (int)Math.Min(260, 150 + way.Length * 0.12), there = jump ? 60 : ms * 6 / 10; // when it looks as if it is there
    at.BeginAnimation(TranslateTransform.XProperty, To(p.X, ms, Out));
    at.BeginAnimation(TranslateTransform.YProperty, To(p.Y, ms, Out));
    var arc = Get<TranslateTransform>(pointer, "Arc");
    var bow = new Bow { EasingMode = EasingMode.EaseIn };
    double bend = jump || way.Length < 40 ? 0 : Math.Min(36, way.Length * 0.09) / way.Length * (way.X < 0 ? -1 : 1); // always over the top
    arc.BeginAnimation(TranslateTransform.XProperty, From(0, way.Y * bend, ms, bow));
    arc.BeginAnimation(TranslateTransform.YProperty, From(0, -way.X * bend, ms, bow));
    spot.BeginAnimation(UIElement.OpacityProperty, To(1, 100, Out));
    if (state == "working" || state == "teach") LookAt(new Spot { X = x, Y = y });
    if (news && label != "") {
      var size = Get<ScaleTransform>(pointer, "TagScale");
      size.CenterX = flipX ? tag.DesiredSize.Width : 0; size.CenterY = flipY ? 30 : 0; // grows out of the pointer
      tag.BeginAnimation(UIElement.OpacityProperty, Later(0, 1, there / 2, 140));
      foreach (var prop in new[] { ScaleTransform.ScaleXProperty, ScaleTransform.ScaleYProperty }) size.BeginAnimation(prop, Later(0.88, 1, there / 2, 180));
    }
    // While teaching, the ring keeps calling until the user has clicked. Otherwise the pointer presses once.
    bool calling = how == "show";
    var tip = Get<ScaleTransform>(pointer, "Tip");
    if (calling || how == "click" || how == "drag" || how == "") Rings(calling ? 20 : 1, there + 40);
    foreach (var prop in new[] { ScaleTransform.ScaleXProperty, ScaleTransform.ScaleYProperty }) {
      if (calling) { tip.BeginAnimation(prop, null); continue; }
      var press = new DoubleAnimationUsingKeyFrames { BeginTime = TimeSpan.FromMilliseconds(there), FillBehavior = FillBehavior.Stop };
      press.KeyFrames.Add(new EasingDoubleKeyFrame(0.8, KeyTime.FromTimeSpan(TimeSpan.FromMilliseconds(80)), Out));
      press.KeyFrames.Add(new EasingDoubleKeyFrame(1, KeyTime.FromTimeSpan(TimeSpan.FromMilliseconds(240)), Over));
      tip.BeginAnimation(prop, press);
    }
  }
}
