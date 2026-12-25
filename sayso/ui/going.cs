// Part of Sayso's windows (see ui.cs). C# 5 only. Why a task waits, how the tasks go, and the screen before and after one.
using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;

public static partial class Ui {
  static readonly string[] SecondButtons = { "Second1", "Second2", "Second3", "Second4", "Second5" }, SecondIds = { "", "es", "fr", "de", "vi" };
  static readonly string[] PairButtons = { "PairWas", "PairIs" };
  static ImageSource was, now;

  static void BuildGoing() {
    Get<Button>(pill, "WaitGo").Click += delegate { Submit(); };
    Get<Button>(pill, "WaitStay").Click += delegate { Send("t", "hush"); };
    Get<Button>(pill, "WaitStop").Click += delegate { Say(""); Send("t", "stop"); };
    Get<Button>(pill, "OpenGoing").Click += delegate { Send("t", "going"); };
    Get<Button>(pill, "GoingBack").Click += delegate { Card("Settings"); };
    Get<Button>(pill, "GoingClear").Click += delegate { Send("t", "going_clear"); };
    Get<Button>(pill, "OpenPair").Click += delegate { Send("t", "pair"); };
    Get<Button>(pill, "PairBack").Click += delegate { Card("Result"); };
    Choice(SecondButtons, SecondIds, "second", n => { });
    Thumb(PairButtons);
    Get<RadioButton>(pill, "PairWas").Checked += delegate { Get<Image>(pill, "PairPicture").Source = was; };
    Get<RadioButton>(pill, "PairIs").Checked += delegate { Get<Image>(pill, "PairPicture").Source = now; };
  }
  // ---- why nothing happens
  static void Waiting(Dictionary<string, object> m) {
    if (state != "paused") return;
    int left = Convert.ToInt32(m["left"]);
    Get<TextBlock>(pill, "WaitText").Text = S(m, "text");
    Get<TextBlock>(pill, "WaitNote").Text = left > 0 ? "Leave the mouse still and I go on in " + left + (left == 1 ? " second." : " seconds.") : "Press Continue, or say what to change.";
    var later = new List<string>();
    foreach (object one in (IEnumerable)m["later"]) later.Add((string)one);
    Get<TextBlock>(pill, "WaitLater").Text = "After this: " + string.Join("; ", later);
    Show(Get<TextBlock>(pill, "WaitLater"), later.Count > 0);
    Show(Get<Button>(pill, "WaitStay"), left > 0);
    if (On("Waiting")) { if (B(m, "again")) Shake(); return; }
    Card("Waiting");
    Tell("WaitText");
  }
  // ---- how it's going
  static void Going(Dictionary<string, object> m) {
    Get<TextBlock>(pill, "GoingHead").Text = S(m, "head");
    Get<TextBlock>(pill, "GoingText").Text = S(m, "text");
    var list = Get<StackPanel>(pill, "GoingRows");
    list.Children.Clear();
    foreach (Dictionary<string, object> r in (IEnumerable)m["rows"]) {
      double part = Convert.ToDouble(r["part"]);
      var line = new DockPanel { Margin = new Thickness(0, list.Children.Count == 0 ? 0 : 11, 0, 0) };
      var value = new TextBlock { Text = S(r, "value"), FontSize = 14, FontWeight = FontWeights.SemiBold };
      value.SetResourceReference(TextBlock.ForegroundProperty, "Ink");
      DockPanel.SetDock(value, Dock.Right);
      var name = new TextBlock { Text = S(r, "name"), FontSize = 14 };
      name.SetResourceReference(TextBlock.ForegroundProperty, "Ink");
      line.Children.Add(value); line.Children.Add(name);
      list.Children.Add(line);
      if (part < 0) continue;
      var full = new Border { Height = 6, CornerRadius = new CornerRadius(3), Margin = new Thickness(0, 5, 0, 0) };
      full.SetResourceReference(Border.BackgroundProperty, "Line");
      var scale = new ScaleTransform(Math.Max(0.02, part), 1);
      full.Child = new Border { CornerRadius = new CornerRadius(3), Background = Good, RenderTransform = scale };
      scale.BeginAnimation(ScaleTransform.ScaleXProperty, From(0.02, Math.Max(0.02, part), 320, Out));
      list.Children.Add(full);
    }
    Show(list, list.Children.Count > 0);
    Show(Get<Button>(pill, "GoingClear"), list.Children.Count > 0);
    if (!Up) Arrive();
    Card("Going");
    Tell("GoingHead");
  }
  // ---- before and after
  static ImageSource Picture(string png) {
    var picture = new BitmapImage();
    picture.BeginInit(); picture.CacheOption = BitmapCacheOption.OnLoad; picture.StreamSource = new MemoryStream(Convert.FromBase64String(png)); picture.EndInit();
    return picture;
  }
  static void Pair(string before, string after) {
    bool same = before == "";
    was = same ? null : Picture(before); now = same ? null : Picture(after);
    Get<TextBlock>(pill, "PairText").Text = same ? "Nothing on the screen looks different." : "The part that changed. Only in memory, until the next task.";
    foreach (string part in new[] { "PairFrame", "PairTrack" }) Show(Get<Border>(pill, part), !same);
    Get<RadioButton>(pill, "PairWas").IsChecked = true; // so that the next line always is a change
    Get<RadioButton>(pill, "PairIs").IsChecked = true;
    Card("Pair");
  }
}
