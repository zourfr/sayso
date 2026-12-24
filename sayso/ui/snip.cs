// Part of Sayso's windows (see ui.cs). C# 5 only. Drawing a box around a part of the screen and asking about it,
// and the grey rest of a sentence that Tab adds.
using System;
using System.IO;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Shapes;

public static partial class Ui {
  // ---- the box
  static Window sheer; // the dimmed screen
  static IntPtr sheerHandle;
  static RectangleGeometry hole;
  static Rectangle frame;
  static Spot from;
  static Point begun;
  static bool drawing, held; // held: a picture waits for a question

  static void BuildSheer() {
    var all = new RectangleGeometry(new Rect(0, 0, 20000, 20000));
    hole = new RectangleGeometry(Rect.Empty, 4, 4);
    var dim = new GeometryGroup { FillRule = FillRule.EvenOdd };
    dim.Children.Add(all); dim.Children.Add(hole);
    frame = new Rectangle { Stroke = new SolidColorBrush(Color.FromRgb(0xFF, 0xD2, 0x7A)), StrokeThickness = 2, RadiusX = 5, RadiusY = 5, Visibility = Visibility.Collapsed };
    var paint = new Canvas();
    paint.Children.Add(new System.Windows.Shapes.Path { Data = dim, Fill = new SolidColorBrush(Color.FromArgb(0x73, 0x07, 0x1A, 0x38)) });
    paint.Children.Add(frame);
    var words = new Border { Background = new SolidColorBrush(Color.FromRgb(0x1D, 0x3F, 0x73)), CornerRadius = new CornerRadius(20), Padding = new Thickness(20, 10, 20, 11), Margin = new Thickness(0, 60, 0, 0),
      HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Top, IsHitTestVisible = false,
      Child = new TextBlock { Text = "Drag a box around what you want to ask about. Esc cancels.", FontFamily = pill.FontFamily, FontSize = 16, Foreground = Brushes.White } };
    var sheet = new Grid { Background = new SolidColorBrush(Color.FromArgb(1, 0, 0, 0)) };
    sheet.Children.Add(paint); sheet.Children.Add(words);
    sheer = new Window { Title = "Sayso: draw a box", WindowStyle = WindowStyle.None, AllowsTransparency = true, Background = null, Topmost = true, ShowInTaskbar = false,
      ResizeMode = ResizeMode.NoResize, Width = 100, Height = 100, Cursor = Cursors.Cross, Content = sheet };
    sheerHandle = new WindowInteropHelper(sheer).EnsureHandle();
    Style(sheer, ToolWindow, true);
    HideFromCapture(sheer);
    sheer.MouseLeftButtonDown += (s, e) => { InPixels(delegate { GetCursorPos(out from); }); words.Visibility = Visibility.Collapsed; BoxFrom(e.GetPosition(sheet)); sheer.CaptureMouse(); };
    sheer.MouseMove += (s, e) => { if (drawing) BoxTo(e.GetPosition(sheet)); };
    sheer.MouseLeftButtonUp += delegate {
      if (!drawing) return;
      var to = new Spot(); InPixels(delegate { GetCursorPos(out to); });
      Boxed(from.X, from.Y, to.X, to.Y);
    };
    sheer.MouseRightButtonUp += delegate { Unsheer(true); };
    sheer.PreviewKeyDown += (s, e) => { if (e.Key == Key.Escape) { Unsheer(true); e.Handled = true; } };
    sheer.Deactivated += delegate { if (sheer.IsVisible) Unsheer(false); };
    sheer.IsVisibleChanged += delegate { if (sheer.IsVisible) words.Visibility = Visibility.Visible; };
  }
  static void Snipping() {
    if (working) return;
    if (sheer == null) BuildSheer();
    Remember(); // the window it is about
    Send("t", "opened", "window", lastApp.ToInt64());
    Card("");
    hole.Rect = Rect.Empty; Show(frame, false); drawing = false;
    sheer.Opacity = 0; sheer.Show();
    InPixels(delegate {
      Spot at; GetCursorPos(out at);
      var a = Info(MonitorFromPoint(at, 2)).All;
      for (int i = 0; i < 2; i++) SetWindowPos(sheerHandle, new IntPtr(-1), a.L, a.T, a.R - a.L, a.B - a.T, 0x10); // twice, for a display with another scale
    });
    sheer.BeginAnimation(UIElement.OpacityProperty, From(0, 1, 120, Out));
    sheer.Activate();
  }
  static void BoxFrom(Point p) { drawing = true; begun = p; BoxTo(p); Show(frame, true); }
  static void BoxTo(Point p) {
    var r = new Rect(begun, p);
    hole.Rect = r;
    Canvas.SetLeft(frame, r.X); Canvas.SetTop(frame, r.Y); frame.Width = r.Width; frame.Height = r.Height;
  }
  static void Boxed(int x1, int y1, int x2, int y2) {
    Unsheer(false);
    Send("t", "snip", "box", new[] { Math.Min(x1, x2), Math.Min(y1, y2), Math.Max(x1, x2), Math.Max(y1, y2) });
  }
  static void Unsheer(bool back) {
    drawing = false;
    if (sheer.IsMouseCaptured) sheer.ReleaseMouseCapture();
    sheer.Hide();
    if (back) Open();
  }
  static void Snipped(string png) {
    if (png == "" || working) { if (!working) Open(); return; } // only a click: nothing to look at
    var picture = new BitmapImage();
    picture.BeginInit(); picture.CacheOption = BitmapCacheOption.OnLoad; picture.StreamSource = new MemoryStream(Convert.FromBase64String(png)); picture.EndInit();
    Get<Image>(pill, "SnipPicture").Source = picture;
    Get<Button>(pill, "SnipTranslate").Content = language == "" ? "Translate" : "To " + language;
    held = true;
    Get<TextBox>(pill, "Task").Text = "";
    Card("SnipCard");
    Open();
    Get<TextBlock>(pill, "Hint").Text = "Ask about it";
  }
  static void Unsnip(bool asked) {
    if (!held) return;
    held = false;
    Get<Image>(pill, "SnipPicture").Source = null;
    Get<TextBlock>(pill, "Hint").Text = "What should I do?";
    if (!asked) Send("t", "snip_drop");
  }
  static void BuildSnip() {
    Get<Button>(pill, "Snip").Click += delegate { Snipping(); };
    Get<Button>(pill, "SnipCopy").Click += delegate { Start("Copy the text in the box", Real, false); };
    Get<Button>(pill, "SnipExplain").Click += delegate { Start("Explain what is in the box", Real, false); };
    Get<Button>(pill, "SnipTranslate").Click += delegate { if (language != "") Start("Translate the text in the box", Real, false); else Fill("Translate this to "); };
  }

  // ---- the rest of a sentence, in grey behind the words. Tab adds it.
  static string rest = "";
  static void Ghost(string more) {
    var box = Get<TextBox>(pill, "Task"); var ghost = Get<TextBlock>(pill, "Rest");
    rest = "";
    if (more != "" && box.Text != "" && state == "ready" && box.CaretIndex == box.Text.Length) {
      var end = box.GetRectFromCharacterIndex(box.Text.Length);
      if (!end.IsEmpty && box.ActualWidth - end.X > 60) { rest = more; ghost.Margin = new Thickness(end.X, 0, 0, 1); }
    }
    ghost.Text = rest;
    Show(ghost, rest != "");
    AutomationProperties.SetHelpText(box, rest == "" ? "" : "Tab adds: " + rest);
  }
  // The user typed on: what is still right stays, without a flicker until the next answer.
  static string typed = "";
  static void Typed(string now) {
    string old = rest, before = typed;
    typed = now;
    bool fits = old != "" && now.Length > before.Length && now.StartsWith(before) && old.StartsWith(now.Substring(before.Length), StringComparison.OrdinalIgnoreCase);
    Ghost(fits ? old.Substring(now.Length - before.Length) : "");
  }
  static bool Finish() {
    var box = Get<TextBox>(pill, "Task");
    if (rest == "" || !box.IsKeyboardFocused || Keyboard.Modifiers != ModifierKeys.None) return false;
    box.Text += rest;
    box.CaretIndex = box.Text.Length;
    return true;
  }
}
