// Part of Sayso's windows (see ui.cs). C# 5 only.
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

public static partial class Ui {
  // ---- first run
  static Stage scene;
  static bool firstRun, checking;

  static void OpenSetup(int at) {
    pill.Hide();
    bool open = setup != null;
    if (!open) { BuildSetup(); Step(at); }
    else if (hasKey) Step(at); // without a key it stays where the user was
    if (!open) scene.Prepare();
    setup.Topmost = true; // Windows may refuse to activate it, so lift it above other windows once
    setup.Show();
    setup.Activate();
    setup.Topmost = false;
    if (step == 2) Get<PasswordBox>(setup, "Key").Focus();
  }
  static void BuildSetup() {
    if (!hasKey) firstRun = true;
    checking = false;
    setup = Load("setup.xaml");
    Theme(setup);
    scene = new Stage(setup, "S");
    demo = new DispatcherTimer();
    demo.Tick += delegate { DemoTick(); };
    scene.Add(demo);
    scene.Entered = delegate { Enter(1); if (step == 1) DemoStart(); };
    setup.SourceInitialized += delegate { HideFromCapture(setup); };
    setup.Closed += delegate {
      setup = null; scene = null; demo = null; step = 0;
      if (hasKey) { Open(); Hello(); } else Send("t", "quit");
    };
    Get<Button>(setup, "Shut").Click += delegate { setup.Close(); };
    // Without a key, closing ends Sayso, so Escape must not do it by accident.
    setup.KeyDown += (s, e) => { if (e.Key == Key.Escape && hasKey) { e.Handled = true; setup.Close(); } };
    Get<Border>(setup, "Sky").MouseLeftButtonDown += delegate { setup.DragMove(); };
    var key = Get<PasswordBox>(setup, "Key");
    var frame = Get<Border>(setup, "KeyFrame");
    key.PasswordChanged += delegate { Get<Button>(setup, "Next").IsEnabled = !checking && (step != 2 || key.Password.Trim() != ""); };
    key.GotKeyboardFocus += delegate { frame.SetResourceReference(Border.BorderBrushProperty, "Focus"); };
    key.LostKeyboardFocus += delegate { frame.SetResourceReference(Border.BorderBrushProperty, "Line"); };
    Get<Button>(setup, "Next").Click += delegate {
      if (step == 1) Step(2);
      else if (step == 2) { KeyTried(null, true); Send("t", "key", "key", key.Password.Trim()); }
      else setup.Close();
    };
    Get<Button>(setup, "Left").Click += delegate {
      System.Diagnostics.Process.Start("https://aistudio.google.com/apikey");
    };
    step = 0;
  }
  static void Hello() { if (firstRun) { firstRun = false; TrayHello(); } }

  // The key is tried with Google before it is saved. `problem` is null while waiting and "" when it works.
  static void KeyTried(string problem, bool waiting) {
    if (problem == "") hasKey = true; // even if the window was closed in the meantime
    checking = waiting;
    if (setup == null) { if (problem == "") { Open(); Hello(); } return; }
    if (step != 2) return;
    var next = Get<Button>(setup, "Next"); var key = Get<PasswordBox>(setup, "Key"); var note = Get<TextBlock>(setup, "KeyProblem");
    key.IsEnabled = !waiting;
    next.IsEnabled = !waiting;
    Stage.Morph(next, waiting ? "Checking the key" : "Agree and continue");
    if (waiting) { Show(note, false); scene.Gaze(1, 3); DemoSay("Checking your key", "stop"); return; }
    if (problem == "") { key.Clear(); Step(3); return; }
    note.Text = problem;
    Show(note, true);
    Stage.Tell(note);
    Stage.Move(note, UIElement.OpacityProperty, 0, 1, 200, 0, Stage.Out);
    Stage.Shake(Get<Border>(setup, "KeyFrame"));
    scene.No();
    DemoSay("Paste your key below", "go");
    key.Focus(); key.SelectAll();
  }
  static void Step(int n) {
    int was = step;
    step = n;
    Get<TextBlock>(setup, "OpenKeys").Text = openKey < 0 ? "Icon by the clock" : OpenNames[openKey];
    Get<TextBlock>(setup, "TalkKeys").Text = "Hold " + TalkNames[talkKey];
    Get<TextBlock>(setup, "HowItWorks").Text = mode != "plan" && !teaching ? "Sayso does what you ask. It checks with you before anything that's hard to undo."
      : teaching ? "Sayso shows you where to click, one step at a time." : "Sayso shows its first steps, then you decide.";
    var next = Get<Button>(setup, "Next");
    string words = n == 1 ? "Continue" : n == 2 ? "Agree and continue" : "Start using Sayso";
    next.IsEnabled = n != 2 || Get<PasswordBox>(setup, "Key").Password.Trim() != "";
    if (was == n) return;
    int way = n > was ? 1 : -1;
    for (int i = 1; i <= 3; i++) if (i != n && i != was) Show(Get<StackPanel>(setup, "Step" + i), false);
    if (was > 0) { Stage.Leave(Get<StackPanel>(setup, "Step" + was), way); Stage.Morph(next, words); }
    else next.Content = words;
    var left = Get<Button>(setup, "Left");
    Show(left, n == 2);
    if (n == 2) Stage.Move(left, UIElement.OpacityProperty, 0, 1, 220, 200, Stage.Out);
    Show(Get<TextBlock>(setup, "KeyProblem"), false);
    Get<PasswordBox>(setup, "Key").IsEnabled = true;
    scene.Pan(n);
    scene.Glow(n == 3 ? 1 : 0, 700);
    if (was > 0) Enter(way); else Show(Get<StackPanel>(setup, "Step" + n), true); // the first one waits for the window
    if (n == 1) { scene.Gaze(0, 0); if (was > 0) DemoStart(); }
    if (n == 2) { scene.Gaze(0, 2.5); DemoSay("Paste your key below", "go"); Get<PasswordBox>(setup, "Key").Focus(); }
    if (n == 3) { scene.Gaze(0, 0); DemoSay("Ready when you are", "done"); scene.Cheer(); next.Focus(); }
  }
  static void Enter(int way) { Stage.Enter(Get<StackPanel>(setup, "Step" + step), way, 60); }

  // ---- the small bar in the sky acts out a few requests
  static readonly string[][] Scenes = {
    new[] { "Write a shopping list in Notepad", "Typing your list", "Your list is ready" },
    new[] { "Tell Maya I'm running late", "Writing the message", "OK to send it?" },
    new[] { "Turn on dark mode", "Opening Settings", "Dark mode is on" } };
  static DispatcherTimer demo;
  static int sceneAt, letter; // letter -1: working, -2: done, -3: on to the next one
  static void DemoStart() { sceneAt = 0; DemoNext(); }
  static void DemoNext() {
    letter = 0;
    DemoGlyph("go");
    DemoText("", false);
    DemoWidth(Scenes[sceneAt][0]);
    DemoIn(320);
  }
  static void DemoIn(int ms) { demo.Stop(); demo.Interval = TimeSpan.FromMilliseconds(ms); demo.Start(); }
  static void DemoTick() {
    string[] s = Scenes[sceneAt];
    if (letter >= 0 && letter < s[0].Length) {
      letter++;
      Get<TextBlock>(setup, "Demo").Text = s[0].Substring(0, letter);
      DemoIn(letter == s[0].Length ? 520 : s[0][letter - 1] == ' ' ? 75 : 26 + random.Next(30));
    } else if (letter >= 0) { letter = -1; DemoSay(s[1], "stop"); DemoIn(1500); }
    else if (letter == -1) { letter = -2; DemoSay(s[2], s[2].EndsWith("?") ? "ask" : "done"); DemoIn(1700); }
    else { sceneAt = (sceneAt + 1) % Scenes.Length; DemoNext(); }
  }
  static void DemoSay(string text, string glyph) {
    demo.Stop();
    DemoGlyph(glyph);
    DemoText(text, glyph == "stop");
    DemoWidth(text);
  }
  static void DemoText(string text, bool busy) {
    var t = Get<TextBlock>(setup, "Demo");
    t.Text = text;
    t.Foreground = busy ? (Brush)scene.Shimmer : Brushes.White;
    Show(Get<Rectangle>(setup, "Caret"), text == "");
    if (text == "") { t.BeginAnimation(UIElement.OpacityProperty, null); return; }
    Stage.Move(t, UIElement.OpacityProperty, 0, 1, 200, 40, Stage.Out);
    Stage.Move(Stage.Slide(t), TranslateTransform.YProperty, 8, 0, 240, 40, Stage.Out);
  }
  static void DemoWidth(string text) {
    var probe = new TextBlock { Text = text, FontSize = 18, FontFamily = setup.FontFamily };
    probe.Measure(new Size(double.PositiveInfinity, 60));
    Stage.Move(Get<Grid>(setup, "DemoBar"), FrameworkElement.WidthProperty, null, Math.Ceiling(probe.DesiredSize.Width) + 100, 280, 0, Stage.Out);
  }
  static void DemoGlyph(string which) {
    foreach (string g in new[] { "go", "stop", "done", "ask" }) {
      var e = Get<FrameworkElement>(setup, "Glyph_" + g);
      bool on = g == which;
      if (on == (e.Opacity > 0.5 && e.Tag != null)) continue;
      e.Tag = on ? "on" : null;
      Stage.Move(e, UIElement.OpacityProperty, null, on ? 1 : 0, 140, 0, Stage.Out);
      var size = (ScaleTransform)e.RenderTransform;
      foreach (var p in new[] { ScaleTransform.ScaleXProperty, ScaleTransform.ScaleYProperty }) Stage.Move(size, p, null, on ? 1 : 0.6, 200, 0, Stage.Out);
    }
  }
}
