// Part of Sayso's windows (see ui.cs). C# 5 only. Reminders that ring, in the lower right corner until they are answered.
using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Effects;

public static partial class Ui {
  static Window bells; // one window for all of them; where it is empty, clicks go through
  static StackPanel bellList;
  static void BuildBells() {
    bellList = new StackPanel { Width = 360 };
    bells = new Window { Title = "Sayso reminder", WindowStyle = WindowStyle.None, AllowsTransparency = true, Background = null, Topmost = true, ShowInTaskbar = false, ShowActivated = false,
      ResizeMode = ResizeMode.NoResize, SizeToContent = SizeToContent.WidthAndHeight, Content = bellList, Left = 0, Top = 0,
      FontFamily = new FontFamily("Segoe UI Variable Text, Segoe UI") };
    foreach (object k in pill.Resources.Keys) bells.Resources[k] = pill.Resources[k];
    new WindowInteropHelper(bells).EnsureHandle();
    Style(bells, ToolWindow | NoActivate, true);
    HideFromCapture(bells);
    bells.SizeChanged += delegate { Corner(); };
  }
  static void Corner() {
    var h = new WindowInteropHelper(bells).Handle;
    InPixels(delegate {
      var a = Info(MonitorFromWindow(lastApp != IntPtr.Zero ? lastApp : pillHandle, 1)).Work;
      for (int i = 0; i < 2; i++) { Box b; GetWindowRect(h, out b); SetWindowPos(h, new IntPtr(-1), a.R - (b.R - b.L), a.B - (b.B - b.T), 0, 0, 0x11); }
    });
  }
  // Like the notes: while Sayso works, its own clicks go through to the app below.
  static void BellState() { if (bells != null) Style(bells, ClickThrough, state == "working"); }

  static readonly Dictionary<string, Action> onScreen = new Dictionary<string, Action>(); // a plan that starts by itself takes its card away
  static void Unremind(string id) { Action gone; if (onScreen.TryGetValue(id, out gone)) gone(); }
  static void Remind(string id, string text, string when, string routine) {
    if (bells == null) BuildBells();
    Theme(bells);
    bool download = when == "Download", plan = id.StartsWith("plan");
    var body = new StackPanel { Margin = new Thickness(18, 14, 18, 16) };
    var top = new DockPanel();
    var swing = new RotateTransform();
    var bell = new TextBlock { Text = download ? "\uE896" : "\uEA8F", FontFamily = new FontFamily("Segoe Fluent Icons, Segoe MDL2 Assets"), FontSize = 15, VerticalAlignment = VerticalAlignment.Center,
      Margin = new Thickness(0, 0, 9, 0), RenderTransformOrigin = new Point(0.5, 0), RenderTransform = swing };
    bell.SetResourceReference(TextBlock.ForegroundProperty, "Focus");
    top.Children.Add(bell);
    top.Children.Add(Words(when, 13, "Soft"));
    body.Children.Add(top);
    var words = Words(plan ? text : routine != "" ? "Time for \u201C" + routine + "\u201D" + (text != routine ? "\n" + text : "") : text, 17, "Ink");
    words.Margin = new Thickness(0, 6, 0, 0); words.LineHeight = 24; words.MaxHeight = 170; words.TextTrimming = TextTrimming.CharacterEllipsis;
    AutomationProperties.SetLiveSetting(words, AutomationLiveSetting.Assertive);
    body.Children.Add(words);
    var row = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(-4, 14, 0, 0) };
    body.Children.Add(row);

    var face = new Border { CornerRadius = new CornerRadius(20), BorderThickness = new Thickness(1), Margin = new Thickness(16, 0, 20, 20), Child = body,
      Effect = new DropShadowEffect { BlurRadius = 18, ShadowDepth = 4, Direction = 270, Opacity = 0.3 } };
    face.SetResourceReference(Border.BackgroundProperty, "Paper"); face.SetResourceReference(Border.BorderBrushProperty, "Edge");
    Action<string> leave = delegate(string what) {
      onScreen.Remove(id);
      if (what != "shown") Send("t", "reminder", "id", id, "what", what);
      row.IsHitTestVisible = false;
      face.BeginAnimation(UIElement.OpacityProperty, To(0, 120, Out));
      Slide(face).BeginAnimation(TranslateTransform.XProperty, To(18, 130, Out));
      After(130, face, delegate { bellList.Children.Remove(face); turns.Remove(face); if (bellList.Children.Count == 0) bells.Hide(); });
    };
    Action<string, string, string, Action> button = delegate(string name, string says, string style, Action act) {
      var b = new Button { Name = name, Content = says, Style = (Style)pill.FindResource(style), Height = 38, FontSize = 14, Padding = new Thickness(16, 0, 16, 0) };
      b.Click += delegate { act(); };
      row.Children.Add(b);
    };
    onScreen[id] = delegate { leave("shown"); };
    if (plan) button("BellStart", text.EndsWith("?") ? "Yes, do it" : "Start now", "Main", delegate { leave("start"); });
    else if (routine != "") button("BellStart", "Start", "Main", delegate {
      if (working) { words.Text = "I'm busy with a task. Press Start again when it's done."; return; }
      leave("done");
      Arrive();
      Start(routine, Manner, false);
    });
    button("BellDone", routine != "" ? "Skip" : download ? "OK" : "Done", routine != "" ? "Quiet" : "Main", delegate { leave("done"); });
    if (!download) button("BellLater", "In 10 minutes", "Quiet", delegate { leave("later"); });

    bellList.Children.Add(face);
    BellState();
    bells.Show();
    Corner();
    face.BeginAnimation(UIElement.OpacityProperty, From(0, 1, 160, Out));
    Slide(face).BeginAnimation(TranslateTransform.XProperty, From(36, 0, 280, Out));
    if (!download) Through(swing, RotateTransform.AngleProperty, 900, 16, -14, 11, -8, 4, 0);
    System.Media.SystemSounds.Exclamation.Play();
    Say(plan ? text : routine != "" ? "Time for " + routine : text);
  }
}
