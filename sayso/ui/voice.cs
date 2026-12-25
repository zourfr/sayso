// Part of Sayso's windows (see ui.cs). C# 5 only. The voice check: ten sentences to read, and what became of each.
using System;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

public static partial class Ui {
  static bool reading; // the check is listening
  static string better = ""; // the microphone it suggests

  static void OpenVoice() {
    if (!On("VoiceCheck")) { VoiceIs(false); Get<StackPanel>(pill, "VoiceList").Children.Clear(); VoiceSays("Read ten short sentences aloud. Sayso learns the names it hears wrong, and compares your microphones. It takes about a minute and uses up to ten requests of your speech service."); }
    Card("VoiceCheck");
  }
  static void VoiceSays(string text) {
    var t = Get<TextBlock>(pill, "VoiceText");
    t.Text = text; Show(t, text != "");
  }
  static void VoiceIs(bool on) {
    reading = on;
    Show(Get<StackPanel>(pill, "VoiceRead"), on);
    var go = Get<Button>(pill, "VoiceGo");
    go.Content = on ? "Stop" : "Start"; go.IsEnabled = true;
    if (!on) better = "";
    Show(Get<Button>(pill, "VoiceMic"), false);
  }
  static void VoicePressed() {
    if (reading) { Get<Button>(pill, "VoiceGo").IsEnabled = false; Send("t", "voice_stop"); return; }
    Get<StackPanel>(pill, "VoiceList").Children.Clear();
    VoiceSays("");
    VoiceIs(true);
    Get<TextBlock>(pill, "VoiceLine").Text = "One moment…";
    Get<TextBlock>(pill, "VoiceCount").Text = "";
    Send("t", "voice_check");
  }
  static void VoiceLine(int n, int of, string text) {
    if (!reading) return;
    var line = Get<TextBlock>(pill, "VoiceLine");
    line.Text = text; Enter(line, 0);
    Get<TextBlock>(pill, "VoiceCount").Text = "Read this aloud, " + n + " of " + of;
    var row = Line(Spinner(), text, "Ink");
    Show(row, false); // from the next sentence on
    var list = Get<StackPanel>(pill, "VoiceList");
    foreach (UIElement e in list.Children) Show(e, true);
    list.Children.Add(row);
    Get<ScrollViewer>(pill, "VoiceRows").ScrollToEnd();
  }
  static void VoiceMark(int n, bool good, string text) {
    var list = Get<StackPanel>(pill, "VoiceList");
    if (n < 1 || n > list.Children.Count) return;
    var row = (Grid)list.Children[n - 1];
    row.Tag = true;
    ((Border)row.Children[0]).Child = good ? Tick() : Cross();
    Show(row, true);
    if (text != "") {
      var says = (TextBlock)row.Children[1]; row.Children.Remove(says);
      var both = new StackPanel(); both.Children.Add(says); both.Children.Add(Words(text, 13, "Soft"));
      Grid.SetColumn(both, 1); row.Children.Add(both);
    }
    Get<ScrollViewer>(pill, "VoiceRows").ScrollToEnd();
  }
  static void VoiceDone(string text, string mic) {
    VoiceIs(false);
    var list = Get<StackPanel>(pill, "VoiceList");
    for (int i = list.Children.Count - 1; i >= 0; i--) // what was not read or not written down
      if (((Grid)list.Children[i]).Tag == null) list.Children.RemoveAt(i);
    VoiceSays(text != "" ? text : "Stopped. What was learned before that is kept.");
    if (list.Children.Count > 0) Get<Button>(pill, "VoiceGo").Content = "Check again";
    better = mic;
    var use = Get<Button>(pill, "VoiceMic");
    use.Content = "Use " + mic; Show(use, mic != "");
  }
  static void VoiceLevel(double v) {
    Get<ScaleTransform>(pill, "VoiceLevel").BeginAnimation(ScaleTransform.ScaleXProperty, To(Math.Max(0.02, v), v > 0.1 ? 80 : 220, Out));
  }
}
