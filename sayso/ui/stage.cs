// What the app and its setup share: the colours, and the sky with the mascot.
using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Automation.Peers;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Shapes;
using System.Windows.Threading;

// The colours of every window. `theme`: dark, light, or auto for the one Windows uses.
internal static class Palette {
  static readonly string[] Names = { "Paper", "Edge", "Ink", "Soft", "Well", "Raised", "Field", "Line", "LinkInk", "Hover", "Focus", "Alert", "Bolt" };
  static readonly string[] Light = { "#F2F6FC", "#FFFFFF", "#14233B", "#4C5D78", "#DCE5F2", "#FFFFFF", "#FFFFFF", "#6E84A5", "#1F56B3", "#E3EAF5", "#2F6FD6", "#A8321F", "#D98A00" };
  static readonly string[] Dark = { "#16202F", "#2B3A52", "#EDF3FC", "#A9B8CE", "#223047", "#41557A", "#1C2839", "#6C809E", "#8DB8FF", "#223047", "#7FB0FF", "#FF9C8A", "#FFC24D" };
  internal static void Dress(Window w, string theme) {
    bool dark = theme == "dark";
    if (theme == "auto") {
      object v = Microsoft.Win32.Registry.GetValue(@"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "AppsUseLightTheme", 1);
      dark = v is int && (int)v == 0;
    }
    for (int i = 0; i < Names.Length; i++)
      w.Resources[Names[i]] = new SolidColorBrush((Color)ColorConverter.ConvertFromString((dark ? Dark : Light)[i]));
  }
}

// The sky, the clouds and the mascot of the welcome window and the installer, and the way both windows move.
internal class Stage {
  internal static readonly IEasingFunction Out = new QuinticEase { EasingMode = EasingMode.EaseOut };
  static readonly IEasingFunction Both = new SineEase { EasingMode = EasingMode.EaseInOut };
  static readonly IEasingFunction Rise = new QuadraticEase { EasingMode = EasingMode.EaseOut }, Fall = new QuadraticEase { EasingMode = EasingMode.EaseIn };

  // ---- moving things
  // Holds `from` through the delay, so nothing flashes before it comes in. Without `from` it goes on from where it is.
  internal static void Move(IAnimatable t, DependencyProperty p, double? from, double to, int ms, int delay, IEasingFunction ease) {
    var a = new DoubleAnimationUsingKeyFrames();
    if (from != null) a.KeyFrames.Add(new DiscreteDoubleKeyFrame(from.Value, At(0)));
    if (from != null && delay > 0) a.KeyFrames.Add(new DiscreteDoubleKeyFrame(from.Value, At(delay)));
    if (from == null) a.BeginTime = TimeSpan.FromMilliseconds(delay);
    a.KeyFrames.Add(new EasingDoubleKeyFrame(to, At(from == null ? ms : delay + ms), ease));
    t.BeginAnimation(p, a);
  }
  static KeyTime At(double ms) { return KeyTime.FromTimeSpan(TimeSpan.FromMilliseconds(ms)); }
  // Pairs of milliseconds and value.
  static void Keys(IAnimatable t, DependencyProperty p, IEasingFunction ease, params double[] pairs) {
    var a = new DoubleAnimationUsingKeyFrames();
    for (int i = 0; i < pairs.Length; i += 2) a.KeyFrames.Add(new EasingDoubleKeyFrame(pairs[i + 1], At(pairs[i]), ease));
    t.BeginAnimation(p, a);
  }
  internal static TranslateTransform Slide(UIElement e) {
    var t = e.RenderTransform as TranslateTransform;
    if (t == null || t.IsFrozen) e.RenderTransform = t = new TranslateTransform();
    return t;
  }
  internal static void Shake(UIElement e) { Keys(Slide(e), TranslateTransform.XProperty, Both, 0, 0, 50, -7, 120, 6, 190, -4, 260, 2, 320, 0); }
  // The parts of a page come in one after the other; the parts of a table row together.
  internal static void Enter(Panel page, int way, int delay) {
    page.Tag = null;
    page.BeginAnimation(UIElement.OpacityProperty, null);
    Slide(page).BeginAnimation(TranslateTransform.XProperty, null);
    page.Visibility = Visibility.Visible;
    int row = 0;
    foreach (UIElement e in page.Children) {
      var table = e as Grid;
      if (table == null) { Come(e, way, delay + 50 * row++); continue; }
      foreach (UIElement cell in table.Children) Come(cell, way, delay + 50 * (row + Grid.GetRow(cell)));
      row += table.RowDefinitions.Count;
    }
  }
  static void Come(UIElement e, int way, int delay) {
    Move(e, UIElement.OpacityProperty, 0, 1, 260, delay, Out);
    Move(Slide(e), TranslateTransform.XProperty, 28 * way, 0, 280, delay, Out);
  }
  internal static void Leave(Panel page, int way) {
    page.Tag = "leaving";
    var a = new DoubleAnimation(0, TimeSpan.FromMilliseconds(130)) { EasingFunction = Out };
    a.Completed += delegate { if (page.Tag != null) page.Visibility = Visibility.Collapsed; };
    page.BeginAnimation(UIElement.OpacityProperty, a);
    Move(Slide(page), TranslateTransform.XProperty, null, -20 * way, 130, 0, Out);
  }
  // Has a screen reader say a text that just changed.
  internal static void Tell(TextBlock t) {
    if (AutomationProperties.GetLiveSetting(t) == AutomationLiveSetting.Off) return;
    var peer = UIElementAutomationPeer.CreatePeerForElement(t);
    if (peer != null) peer.RaiseAutomationEvent(AutomationEvents.LiveRegionChanged);
  }
  internal static void Swap(TextBlock t, string text) {
    if ((t.Tag as string ?? t.Text) == text) return;
    t.Tag = text;
    var a = new DoubleAnimation(0, TimeSpan.FromMilliseconds(90));
    a.Completed += delegate {
      t.Text = (string)t.Tag;
      Tell(t);
      Move(t, UIElement.OpacityProperty, 0, 1, 220, 0, Out);
      Move(Slide(t), TranslateTransform.YProperty, 8, 0, 260, 0, Out);
    };
    t.BeginAnimation(UIElement.OpacityProperty, a);
  }
  // The button grows or shrinks to its new words.
  internal static void Morph(Button b, string text) {
    double was = b.ActualWidth;
    b.BeginAnimation(FrameworkElement.WidthProperty, null);
    b.Content = text;
    b.Measure(new Size(double.PositiveInfinity, double.PositiveInfinity));
    double now = b.DesiredSize.Width - b.Margin.Left - b.Margin.Right;
    if (was > 0 && now > 0) b.BeginAnimation(FrameworkElement.WidthProperty,
      new DoubleAnimation(was, now, TimeSpan.FromMilliseconds(220)) { EasingFunction = Out, FillBehavior = FillBehavior.Stop });
  }

  // ---- the scene
  readonly Window w;
  readonly string id;
  readonly FrameworkElement root, mascot;
  readonly TranslateTransform far = new TranslateTransform(), near = new TranslateTransform(), nearLift = new TranslateTransform(),
    hop = new TranslateTransform(), lift = new TranslateTransform();
  readonly ScaleTransform squash = new ScaleTransform();
  readonly List<AnimationClock> loops = new List<AnimationClock>();
  readonly List<DispatcherTimer> timers = new List<DispatcherTimer>(), resting = new List<DispatcherTimer>();
  readonly Random random = new Random();
  internal readonly LinearGradientBrush Shimmer;
  internal Action Entered;
  double gazeX, gazeY, seenX, seenY;
  DateTime busyUntil = DateTime.MinValue; // while a gesture plays, it doesn't look around
  bool gone, leaving;
  internal bool Locked = false; // work is going on, so the window stays

  internal Stage(Window window, string mascotId) {
    w = window; id = mascotId;
    root = (FrameworkElement)w.Content;
    mascot = (FrameworkElement)w.FindName("Mascot");
    foreach (string n in new[] { "Far", "Near" }) {
      var drift = new TranslateTransform();
      var moves = new TransformGroup();
      moves.Children.Add(drift); moves.Children.Add(n == "Far" ? far : near);
      if (n == "Near") moves.Children.Add(nearLift);
      ((UIElement)w.FindName("Cloud" + n)).RenderTransform = moves;
      Loop(drift, TranslateTransform.XProperty, n == "Far" ? -10 : 18, n == "Far" ? 14 : -16, n == "Far" ? 11000 : 8000);
    }
    var bob = new TranslateTransform();
    var body = new TransformGroup();
    foreach (Transform t in new Transform[] { squash, hop, bob, lift }) body.Children.Add(t);
    mascot.RenderTransformOrigin = new Point(0.5, 0.92);
    mascot.RenderTransform = body;
    Loop(bob, TranslateTransform.YProperty, 0, -6, 1500);

    Shimmer = new LinearGradientBrush { StartPoint = new Point(0, 0), EndPoint = new Point(1, 0) };
    Shimmer.GradientStops.Add(new GradientStop(Color.FromRgb(207, 224, 247), 0.2));
    Shimmer.GradientStops.Add(new GradientStop(Colors.White, 0.5));
    Shimmer.GradientStops.Add(new GradientStop(Color.FromRgb(207, 224, 247), 0.8));
    var pass = new TranslateTransform();
    Shimmer.RelativeTransform = pass;
    Loop(pass, TranslateTransform.XProperty, -0.8, 0.8, 900);

    var life = new DispatcherTimer { Interval = TimeSpan.FromSeconds(1.6) };
    life.Tick += delegate {
      life.Interval = TimeSpan.FromSeconds(1.5 + random.NextDouble() * 2.2);
      if (DateTime.Now < busyUntil) return;
      if (random.Next(3) > 0) Eyes(0, 1, 80, 0.1, 160, 1);
      if (random.Next(2) == 0) Look(gazeX, gazeY, 260); else Look(gazeX + random.Next(-3, 4), gazeY + random.Next(-2, 2), 260);
    };
    Add(life);
    life.Start();
    // It notices the mouse.
    w.MouseMove += (s, e) => {
      var at = e.GetPosition(mascot);
      double x = Math.Max(-3.5, Math.Min(3.5, (at.X - mascot.ActualWidth / 2) / 55)), y = Math.Max(-2.5, Math.Min(3, (at.Y - mascot.ActualHeight / 2) / 55));
      if (DateTime.Now < busyUntil || Math.Abs(x - seenX) + Math.Abs(y - seenY) < 0.7) return;
      Look(x, y, 200);
    };
    w.IsVisibleChanged += delegate { Rest(!w.IsVisible); };
    w.StateChanged += delegate { Rest(w.WindowState == WindowState.Minimized); };
    w.Closing += (s, e) => { // a quick way out
      if (gone) return;
      e.Cancel = true;
      if (leaving || Locked) return;
      leaving = true;
      var a = new DoubleAnimation(0, TimeSpan.FromMilliseconds(140)) { EasingFunction = Out };
      a.Completed += delegate { gone = true; w.Close(); };
      root.BeginAnimation(UIElement.OpacityProperty, a);
      Move(Slide(root), TranslateTransform.YProperty, null, 10, 140, 0, Out);
    };
    w.Closed += delegate {
      foreach (var t in timers) t.Stop();
      foreach (var c in loops) c.Controller.Remove();
      timers.Clear(); loops.Clear();
    };
  }
  void Loop(IAnimatable t, DependencyProperty p, double from, double to, int ms) {
    var a = new DoubleAnimation(from, to, TimeSpan.FromMilliseconds(ms)) { AutoReverse = true, RepeatBehavior = RepeatBehavior.Forever, EasingFunction = Both };
    Timeline.SetDesiredFrameRate(a, 30); // slow drifting doesn't need more
    var c = a.CreateClock();
    t.ApplyAnimationClock(p, c);
    loops.Add(c);
  }
  internal void Add(DispatcherTimer t) { timers.Add(t); }
  void Rest(bool rest) { // nothing runs behind a window that can't be seen
    foreach (var c in loops) if (rest) c.Controller.Pause(); else c.Controller.Resume();
    if (rest) foreach (var t in timers) { if (t.IsEnabled) { resting.Add(t); t.Stop(); } }
    else { foreach (var t in resting) t.Start(); resting.Clear(); }
  }

  // Call before the window is shown: it comes in once its first picture is there.
  internal void Prepare() {
    root.Opacity = 0;
    w.ContentRendered += delegate { Arrive(); };
  }
  internal void Arrive() {
    root.Opacity = 1;
    Move(root, UIElement.OpacityProperty, 0, 1, 260, 0, Out);
    Move(Slide(root), TranslateTransform.YProperty, 24, 0, 460, 0, Out);
    Move(nearLift, TranslateTransform.YProperty, 46, 0, 900, 0, Out);
    // The mascot drops in and lands softly.
    busyUntil = DateTime.Now.AddMilliseconds(1100);
    Move(mascot, UIElement.OpacityProperty, 0, 1, 120, 180, Out);
    var y = new DoubleAnimationUsingKeyFrames();
    y.KeyFrames.Add(new DiscreteDoubleKeyFrame(-64, At(0)));
    y.KeyFrames.Add(new DiscreteDoubleKeyFrame(-64, At(180)));
    y.KeyFrames.Add(new EasingDoubleKeyFrame(0, At(440), Fall));
    hop.BeginAnimation(TranslateTransform.YProperty, y);
    Keys(squash, ScaleTransform.ScaleYProperty, Both, 0, 1.05, 440, 1.05, 520, 0.87, 660, 1.04, 800, 1);
    Keys(squash, ScaleTransform.ScaleXProperty, Both, 0, 0.97, 440, 0.97, 520, 1.09, 660, 0.98, 800, 1);
    Eyes(0, 1, 480, 1, 540, 0.12, 700, 0.12, 780, 1);
    if (Entered != null) Entered();
  }
  void Eyes(params double[] pairs) {
    foreach (string e in new[] { "EyeL", "EyeR" }) {
      var t = w.FindName(e + id) as ScaleTransform;
      if (t != null) Keys(t, ScaleTransform.ScaleYProperty, Both, pairs);
    }
  }
  void Look(double x, double y, int ms) {
    seenX = x; seenY = y;
    var t = w.FindName("Look" + id) as TranslateTransform;
    if (t == null) return;
    Move(t, TranslateTransform.XProperty, null, x, ms, 0, Out);
    Move(t, TranslateTransform.YProperty, null, y, ms, 0, Out);
  }
  internal void Gaze(double x, double y) { gazeX = x; gazeY = y; Look(x, y, 240); }
  internal void No() { // shakes its head
    busyUntil = DateTime.Now.AddMilliseconds(900);
    var t = w.FindName("Look" + id) as TranslateTransform;
    if (t != null) Keys(t, TranslateTransform.XProperty, Both, 90, -4, 210, 4, 330, -3.5, 450, 3, 600, gazeX);
    Keys(hop, TranslateTransform.XProperty, Both, 90, -5, 210, 5, 330, -3, 450, 2, 600, 0);
  }
  internal void Cheer() {
    busyUntil = DateTime.Now.AddMilliseconds(1500);
    var y = new DoubleAnimationUsingKeyFrames();
    y.KeyFrames.Add(new EasingDoubleKeyFrame(0, At(110), Rise));
    y.KeyFrames.Add(new EasingDoubleKeyFrame(-26, At(300), Rise));
    y.KeyFrames.Add(new EasingDoubleKeyFrame(0, At(480), Fall));
    y.KeyFrames.Add(new EasingDoubleKeyFrame(0, At(560), Rise));
    y.KeyFrames.Add(new EasingDoubleKeyFrame(-10, At(680), Rise));
    y.KeyFrames.Add(new EasingDoubleKeyFrame(0, At(790), Fall));
    hop.BeginAnimation(TranslateTransform.YProperty, y);
    Keys(squash, ScaleTransform.ScaleYProperty, Both, 110, 0.88, 220, 1.07, 480, 1.03, 550, 0.9, 680, 1.02, 790, 0.95, 900, 1);
    Keys(squash, ScaleTransform.ScaleXProperty, Both, 110, 1.08, 220, 0.96, 480, 0.98, 550, 1.07, 680, 0.99, 790, 1.03, 900, 1);
    // Laughing eyes take the place of the open ones for a moment.
    var open = w.FindName("Eyes" + id) as UIElement; var happy = w.FindName("Happy" + id) as UIElement;
    if (open == null || happy == null) Eyes(160, 0.28, 1300, 0.28, 1420, 1);
    else { Keys(open, UIElement.OpacityProperty, Both, 110, 1, 170, 0, 1400, 0, 1480, 1); Keys(happy, UIElement.OpacityProperty, Both, 110, 0, 170, 1, 1400, 1, 1480, 0); }
    Look(0, -1.5, 160);
    Sparks();
  }
  // A few warm sparks fly out from behind the mascot, once.
  void Sparks() {
    var sky = w.FindName("Sparks") as Canvas;
    if (sky == null) return;
    var paint = new[] { "#FFF3C9", "#FFFFFF", "#FFD071", "#FFB36B" };
    const int Count = 12;
    for (int i = 0; i < Count; i++) {
      double angle = 2 * Math.PI * (i + 0.5) / Count, reach = i % 2 == 0 ? 118 : 92, size = i % 3 == 0 ? 19 : 13;
      var move = new TranslateTransform();
      var grow = new ScaleTransform(0.4, 0.4);
      var both = new TransformGroup();
      both.Children.Add(grow); both.Children.Add(move);
      var star = new Path { Data = Geometry.Parse("M5,0 C5.4,3.4 6.6,4.6 10,5 C6.6,5.4 5.4,6.6 5,10 C4.6,6.6 3.4,5.4 0,5 C3.4,4.6 4.6,3.4 5,0 Z"), Stretch = Stretch.Fill,
        Width = size, Height = size, Fill = (Brush)new BrushConverter().ConvertFromString(paint[i % 4]), Opacity = 0, RenderTransformOrigin = new Point(0.5, 0.5), RenderTransform = both };
      Canvas.SetLeft(star, -size / 2); Canvas.SetTop(star, -size / 2);
      sky.Children.Add(star);
      int late = 200 + i % 3 * 40;
      Move(move, TranslateTransform.XProperty, Math.Cos(angle) * 34, Math.Cos(angle) * reach * 1.25, 820, late, Out);
      Move(move, TranslateTransform.YProperty, Math.Sin(angle) * 34, Math.Sin(angle) * reach * 0.8, 820, late, Out);
      foreach (var p in new[] { ScaleTransform.ScaleXProperty, ScaleTransform.ScaleYProperty }) Keys(grow, p, Both, late, 0.4, late + 240, 1, late + 850, 0.5);
      var fade = new DoubleAnimationUsingKeyFrames();
      foreach (var k in new[] { new[] { late, 0.0 }, new[] { late + 90, 1.0 }, new[] { late + 420, 1.0 }, new[] { late + 850, 0.0 } }) fade.KeyFrames.Add(new LinearDoubleKeyFrame(k[1], At(k[0])));
      fade.Completed += delegate { sky.Children.Remove(star); };
      star.BeginAnimation(UIElement.OpacityProperty, fade);
    }
  }
  internal void Pan(int step) { // the clouds pass, the near ones faster
    Move(far, TranslateTransform.XProperty, null, -9 * (step - 1), 700, 0, Out);
    Move(near, TranslateTransform.XProperty, null, -24 * (step - 1), 700, 0, Out);
  }
  internal void Glow(double to, int ms) { Move((UIElement)w.FindName("Glow"), UIElement.OpacityProperty, null, to, ms, 0, Out); }
  // The installer's progress: it climbs out of the clouds as the morning comes up.
  internal void Climb(double part) {
    Glow(part, 320);
    Move(lift, TranslateTransform.YProperty, null, -14 * part, 320, 0, Out);
    Move(nearLift, TranslateTransform.YProperty, null, 26 * part, 320, 0, Out);
  }
  internal void Sink() { // goodbye
    busyUntil = DateTime.MaxValue;
    Eyes(160, 0.12);
    Move(nearLift, TranslateTransform.YProperty, null, -14, 700, 0, Out);
    Move(hop, TranslateTransform.YProperty, null, 120, 620, 260, Both);
    Move(mascot, UIElement.OpacityProperty, null, 0, 200, 640, Both);
  }
}
