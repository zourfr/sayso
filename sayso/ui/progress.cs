// Part of Sayso's windows (see ui.cs). C# 5 only. What Sayso is doing right now, step by step, and the check-up.
using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Shapes;
using System.Windows.Threading;

public static partial class Ui {
  static readonly Brush Good = new SolidColorBrush(Color.FromRgb(46, 158, 107)), Meh = new SolidColorBrush(Color.FromRgb(214, 150, 20));

  // ---- marks in front of a line
  static Path Drawn(string data, double length, Brush ink) { // draws itself
    var p = new Path { Data = Geometry.Parse(data), Width = 18, Height = 18, Stroke = ink, StrokeThickness = 2.2, StrokeStartLineCap = PenLineCap.Round, StrokeEndLineCap = PenLineCap.Round,
      StrokeLineJoin = PenLineJoin.Round, StrokeDashArray = new DoubleCollection { length, 100 } };
    p.BeginAnimation(Shape.StrokeDashOffsetProperty, From(length, 0, 220, Out));
    return p;
  }
  static UIElement Tick() { return Drawn("M4,9.5 L7.6,13 L14,5.8", 7, Good); }
  static UIElement Cross() { return Drawn("M5,5 L13,13 M13,5 L5,13", 6, (Brush)pill.FindResource("Alert")); }
  static UIElement Dash() { return Drawn("M5,9 L13,9", 4, (Brush)pill.FindResource("Soft")); }
  static UIElement Spinner() {
    var turn = new RotateTransform();
    turn.BeginAnimation(RotateTransform.AngleProperty, Endless(new DoubleAnimation(0, 360, TimeSpan.FromMilliseconds(800))));
    return new Path { Data = Geometry.Parse("M9,2.5 A6.5,6.5 0 1 1 2.5,9"), Width = 18, Height = 18, Stroke = (Brush)pill.FindResource("Focus"), StrokeThickness = 2.2,
      StrokeStartLineCap = PenLineCap.Round, StrokeEndLineCap = PenLineCap.Round, RenderTransformOrigin = new Point(0.5, 0.5), RenderTransform = turn };
  }

  // ---- the steps of a task
  class Act { public string Text; public bool Skipped; }
  static readonly List<Act> steps = new List<Act>();
  static Border lastMark; // of the step that is still going on
  static bool stepsAlways, stepsOpen;
  static string who = "";
  static DateTime began;
  static DispatcherTimer seconds;
  static string Back() { return state == "working" && stepsOpen ? "Steps" : ""; } // the card that belongs here when another one closes

  static void Begin() {
    steps.Clear(); who = ""; began = DateTime.UtcNow; stepsOpen = stepsAlways; lastMark = null;
    var list = Get<StackPanel>(pill, "StepList");
    list.Children.Clear();
    list.Children.Add(Line(Spinner(), "Looking at your screen", "Soft"));
    Turned();
    Who();
    if (seconds == null) { seconds = new DispatcherTimer { Interval = TimeSpan.FromSeconds(1) }; seconds.Tick += delegate { if (state == "ready") seconds.Stop(); else Who(); }; }
    seconds.Start();
  }
  // Who writes the steps, how many there were, and the time once it takes long enough to wonder.
  static void Who() {
    var parts = new List<string>();
    if (who != "") parts.Add(who);
    if (steps.Count > 0) parts.Add("step " + steps.Count);
    var t = DateTime.UtcNow - began;
    if (t.TotalSeconds >= 5) parts.Add(string.Format("{0}:{1:00}", (int)t.TotalMinutes, t.Seconds));
    var line = Get<TextBlock>(pill, "Who");
    string text = string.Join("  \u00B7  ", parts.ToArray());
    if (text != "" && !line.IsVisible) line.BeginAnimation(UIElement.OpacityProperty, From(0, 1, 180, Out));
    line.Text = text;
    Show(line, text != "");
  }
  static Grid Line(UIElement mark, string text, string color) {
    var row = new Grid { Margin = new Thickness(0, 3, 0, 3) };
    row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(28) }); row.ColumnDefinitions.Add(new ColumnDefinition());
    row.Children.Add(new Border { Child = mark, HorizontalAlignment = HorizontalAlignment.Left, VerticalAlignment = VerticalAlignment.Top, Margin = new Thickness(0, 1, 0, 0) });
    var words = Words(text, 14, color); words.LineHeight = 20;
    Grid.SetColumn(words, 1);
    row.Children.Add(words);
    return row;
  }
  static void Stepped(string text, bool skipped) {
    var list = Get<StackPanel>(pill, "StepList");
    if (steps.Count == 0) list.Children.Clear();
    if (lastMark != null) lastMark.Child = Tick();
    steps.Add(new Act { Text = text, Skipped = skipped });
    var row = Line(skipped ? Dash() : Spinner(), skipped ? "Skipped: " + text : text, skipped ? "Soft" : "Ink");
    lastMark = skipped ? null : (Border)row.Children[0];
    list.Children.Add(row);
    Enter(row, 0);
    Get<ScrollViewer>(pill, "Steps").ScrollToEnd();
    Who();
  }
  static void ToggleSteps() {
    if (state != "working" || (shown != "" && !On("Steps"))) return;
    stepsOpen = !On("Steps");
    Card(Back());
    Turned();
  }
  static void Turned() { // the arrow shows which way the steps go
    var b = Get<Button>(pill, "More");
    var turn = Get<RotateTransform>(pill, "MoreTurn");
    turn.BeginAnimation(RotateTransform.AngleProperty, To(stepsOpen ? 180 : 0, 200, Out));
    System.Windows.Automation.AutomationProperties.SetName(b, stepsOpen ? "Hide the steps" : "Show the steps");
    b.ToolTip = stepsOpen ? "Hide the steps" : "Show the steps";
  }
  // Under a result: what was done to get there.
  static void Done() {
    var button = Get<Button>(pill, "ShowSteps");
    Show(button, steps.Count > 0);
    button.Content = steps.Count == 1 ? "1 step" : steps.Count + " steps";
    Show(Get<ScrollViewer>(pill, "DoneSteps"), false);
  }
  static void ShowDone() {
    var part = Get<ScrollViewer>(pill, "DoneSteps"); var list = Get<StackPanel>(pill, "DoneList");
    bool open = part.Visibility != Visibility.Visible;
    Show(part, open);
    if (!open) return;
    list.Children.Clear();
    for (int i = 0; i < steps.Count; i++) {
      var row = Line(steps[i].Skipped ? Dash() : Tick(), steps[i].Skipped ? "Skipped: " + steps[i].Text : steps[i].Text, steps[i].Skipped ? "Soft" : "Ink");
      list.Children.Add(row);
      Enter(row, Math.Min(i, 7) * 32);
    }
    part.ScrollToTop();
  }

  // ---- the check-up
  class Checked { public Border Mark; public TextBlock Text; public ScaleTransform Level; }
  static readonly Dictionary<string, Checked> checks = new Dictionary<string, Checked>();
  static void CheckUp() {
    checks.Clear();
    Get<StackPanel>(pill, "CheckList").Children.Clear();
    Get<Button>(pill, "CheckAgain").IsEnabled = false;
    Card("Checkup");
    Send("t", "checkup");
  }
  static void Check(string id, string name, string how, string text) {
    Checked c;
    if (!checks.TryGetValue(id, out c)) {
      var row = Line(null, name, "Ink");
      row.Margin = new Thickness(0, 9, 0, 3);
      var title = (TextBlock)row.Children[1]; row.Children.Remove(title);
      title.FontWeight = FontWeights.SemiBold;
      c = checks[id] = new Checked { Mark = (Border)row.Children[0], Text = Words("", 13, "Soft"), Level = new ScaleTransform(0, 1) };
      System.Windows.Automation.AutomationProperties.SetLiveSetting(c.Text, System.Windows.Automation.AutomationLiveSetting.Polite);
      var right = new StackPanel(); right.Children.Add(title); right.Children.Add(c.Text);
      if (id == "mic") { // moves with the voice, so silence can be seen
        var bar = new Border { Height = 4, CornerRadius = new CornerRadius(2), Margin = new Thickness(0, 6, 8, 0), Background = Good, RenderTransform = c.Level, Visibility = Visibility.Collapsed };
        right.Children.Add(bar);
        c.Mark.Tag = bar;
      }
      Grid.SetColumn(right, 1); row.Children.Add(right);
      Get<StackPanel>(pill, "CheckList").Children.Add(row);
      Enter(row, 0);
    }
    c.Mark.Child = how == "ok" ? Tick() : how == "bad" ? Cross() : Spinner();
    c.Text.Text = text; Show(c.Text, text != "");
    c.Text.SetResourceReference(TextBlock.ForegroundProperty, how == "bad" ? "Alert" : "Soft");
    if (c.Mark.Tag != null) Show((UIElement)c.Mark.Tag, how == "run" && text.StartsWith("Say"));
  }
  static void CheckLevel(double v) {
    Checked c; if (checks.TryGetValue("mic", out c)) c.Level.BeginAnimation(ScaleTransform.ScaleXProperty, To(Math.Max(0.02, v), v > 0.1 ? 80 : 220, Out));
  }
}
