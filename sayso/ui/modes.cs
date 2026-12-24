// Part of Sayso's windows (see ui.cs). C# 5 only. How much Sayso may do by itself, the tabs of the settings, what a
// routine still needs to know, and the past tasks.
using System;
using System.Collections;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Threading;

public static partial class Ui {
  // ---- permission modes. Python decides which one counts; it forgets Turbo after an hour and at every start.
  static readonly string[] ModeIds = { "always", "plan", "auto", "turbo" }, ModeButtons = { "ModeAlways", "ModePlan", "ModeAuto", "ModeTurbo" },
    ModeNames = { "Always ask", "Rehearse", "Auto", "Turbo" };
  static readonly string[] WayButtons = { "WayHands", "WayAlong", "WayShow" };
  static bool teaching;
  static string way = "hands"; // or "alongside": without the user's mouse
  static string turboUntil = "";
  static bool Turbo { get { return mode == "turbo"; } }
  static string Manner { get { return teaching ? "teach" : mode; } } // how the next task is done
  static string Real { get { return mode == "plan" ? "auto" : mode; } } // for buttons that mean "do it now"
  static string ModeName { get { return teaching ? "Show me" : ModeNames[Array.IndexOf(ModeIds, mode)]; } }

  static void BuildModes() {
    for (int i = 0; i < ModeIds.Length; i++) {
      string id = ModeIds[i];
      Get<RadioButton>(pill, ModeButtons[i]).Checked += delegate {
        Show(Get<StackPanel>(pill, "Sure"), id == "turbo" && !Turbo);
        if (loading || id == mode) return;
        if (id == "turbo") { Enter(Get<StackPanel>(pill, "Sure"), 0); Soon(delegate { Tell("SureText"); }); return; } // one more press, so that a slip of the mouse is not enough
        Send("t", "set", "name", "mode", "value", id);
      };
    }
    Get<Button>(pill, "TurboOn").Click += delegate { Send("t", "set", "name", "mode", "value", "turbo"); };
    Thumb(WayButtons);
    for (int i = 0; i < WayButtons.Length; i++) {
      int n = i;
      Get<RadioButton>(pill, WayButtons[i]).Checked += delegate {
        teaching = n == 2;
        if (n < 2) way = n == 0 ? "hands" : "alongside";
        ModeShown();
        if (n < 2) Keep("way", way);
        Keep("teach", teaching);
      };
    }
    Get<Button>(pill, "Mode").Click += delegate { Card(On("Modes") ? "" : "Modes"); };
    Get<Button>(pill, "ChangeMode").Click += delegate { Card("Modes"); Soon(delegate { if (On("Modes")) Get<RadioButton>(pill, ModeButtons[Array.IndexOf(ModeIds, mode)]).Focus(); }); };
  }
  static void SetMode(string next, bool teach, string until, string works) {
    bool hot = next == "turbo", was = Turbo;
    mode = next; teaching = teach; turboUntil = until; way = works == "alongside" ? works : "hands";
    ModesAsTheyAre();
    ModeShown();
    if (hot == was) return;
    Get<Border>(pill, "Hot").BeginAnimation(UIElement.OpacityProperty, To(hot ? 1 : 0, 240, Out));
    TrayState(state);
    Tell("Mode");
    if (hot && On("Modes")) { Squash(300, 0.86, 1.1, 1); Card(""); }
  }
  static void ModesAsTheyAre() { // an unconfirmed Turbo is forgotten when the card opens again
    bool was = loading;
    loading = true;
    Get<RadioButton>(pill, ModeButtons[Array.IndexOf(ModeIds, mode)]).IsChecked = true;
    Get<RadioButton>(pill, WayButtons[teaching ? 2 : way == "alongside" ? 1 : 0]).IsChecked = true;
    loading = was;
    Show(Get<StackPanel>(pill, "Sure"), false);
    Get<TextBlock>(pill, "TurboNote").Text = Turbo ? "Never asks, until " + turboUntil : "Never asks, for one hour";
    AutomationProperties.SetHelpText(Get<RadioButton>(pill, "ModeTurbo"), Get<TextBlock>(pill, "TurboNote").Text);
  }
  static void ModeShown() {
    var chip = Get<Button>(pill, "Mode");
    chip.Content = teaching ? "Show me" : mode == "always" ? "Ask" : ModeName;
    chip.ToolTip = "Permission: " + ModeName + (Turbo ? " until " + turboUntil : "");
    AutomationProperties.SetName(chip, "Permission: " + ModeName);
    Get<TextBlock>(pill, "ModeNow").Text = "Permission: " + ModeName;
    Get<TextBlock>(pill, "ModeNote").Text = teaching ? "Sayso points and explains, one step at a time. You do the clicking."
      : mode == "always" ? "Asks before anything that changes something. Looking and reading don't ask."
      : mode == "plan" ? "Points at its first steps without touching anything. Then you decide."
      : mode == "auto" ? "Works in your apps. Asks before sending, deleting, buying or signing in."
      : "Never asks, until " + turboUntil + ". Passwords and card numbers on payment pages, dangerous commands and your never-touch list stay off limits.";
    Get<TextBlock>(pill, "WayNote").Text = teaching ? "Sayso frames what to click and explains it. It never clicks or types."
      : way == "alongside" ? "Sayso works in one window while you use another, and leaves your mouse alone. It asks when a step needs your mouse." : "Sayso uses your mouse and keyboard. Move the mouse and it waits.";
    TrayText();
  }

  // ---- what no longer asks
  static void AllowedList(IEnumerable all) {
    var list = Get<StackPanel>(pill, "Allowed");
    if (list.IsKeyboardFocusWithin) Get<Button>(pill, "ChangeMode").Focus(); // the focused row is about to go
    list.Children.Clear();
    foreach (object one in all) {
      string what = one.ToString();
      var row = Row(what, delegate { });
      row.IsHitTestVisible = row.Focusable = false; // only its cross does something
      list.Children.Add(Removable(row, what, delegate { Send("t", "disallow", "shown", what); }));
    }
    Show(Get<TextBlock>(pill, "AllowedNote"), list.Children.Count == 0);
  }

  // ---- the tabs of the settings
  static readonly string[] Tabs = { "General", "Voice", "Keys", "Safety", "Memory" }, TabButtons = { "TabGeneral", "TabVoice", "TabKeys", "TabSafety", "TabMemory" };
  static string tab = "General";
  static void BuildTabs() {
    Thumb(TabButtons);
    for (int i = 0; i < Tabs.Length; i++) {
      string to = Tabs[i];
      Get<RadioButton>(pill, TabButtons[i]).Checked += delegate {
        if (to == tab) return;
        int side = Array.IndexOf(Tabs, to) > Array.IndexOf(Tabs, tab) ? 18 : -18;
        if (tab == "Keys" && adding != "" && !Keyless(adding)) { adding = ""; Again(); } // a key that was not added is not kept
        tab = to;
        foreach (string t in Tabs) Show(Get<StackPanel>(pill, t), t == to);
        Get<ScrollViewer>(pill, "SettingsScroll").ScrollToTop();
        var page = Get<StackPanel>(pill, to);
        page.BeginAnimation(UIElement.OpacityProperty, From(0, 1, 160, Out));
        Slide(page).BeginAnimation(TranslateTransform.XProperty, From(side, 0, 220, Out));
      };
    }
    Get<RadioButton>(pill, TabButtons[0]).IsChecked = true;
    Get<Button>(pill, "OpenHistory").Click += delegate { OpenHistory(); };
    var clear = Get<Button>(pill, "ClearHistory");
    clear.Click += delegate {
      if ((string)clear.Content == "Clear the list") { // once more, so that one slip loses nothing
        clear.Content = "Press again to clear";
        After(4000, clear, delegate { clear.Content = "Clear the list"; });
        return;
      }
      Send("t", "history", "clear", true);
      clear.Content = "Cleared";
      After(1500, clear, delegate { clear.Content = "Clear the list"; });
    };
  }

  // ---- a routine with blanks. They can be typed, or spoken one after the other.
  static readonly List<TextBox> blanks = new List<TextBox>();
  static string blankTask = "";
  static void AskBlanks(string words, IEnumerable names) {
    var list = Get<StackPanel>(pill, "BlankList");
    list.Children.Clear(); blanks.Clear();
    blankTask = words;
    Get<TextBlock>(pill, "BlankTask").Text = words;
    Get<TextBlock>(pill, "BlankHint").Text = "Type, or hold " + TalkNames[talkKey] + " and say it";
    foreach (object n in names) {
      string name = n.ToString();
      var label = Words(name.Substring(0, 1).ToUpper() + name.Substring(1), 13, "Soft");
      label.Margin = new Thickness(0, 12, 0, 5);
      var box = Named(new TextBox { Style = (Style)pill.FindResource("FieldBox"), Height = 42, FontSize = 15, VerticalContentAlignment = VerticalAlignment.Center, MaxLength = 1000, Tag = name }, "Blank" + blanks.Count, name);
      box.TextChanged += delegate { BlankReady(); };
      box.KeyDown += (s, e) => { if (Entered(e)) { e.Handled = true; Soon(delegate { BlankNext(); }); } };
      blanks.Add(box);
      list.Children.Add(label); list.Children.Add(box);
    }
    BlankReady();
    Arrive();
    Card("Blanks");
    pill.Activate();
    Soon(delegate { if (On("Blanks")) blanks[0].Focus(); });
  }
  static void BlankReady() { Get<Button>(pill, "BlankGo").IsEnabled = blanks.TrueForAll(b => b.Text.Trim() != ""); }
  static void BlankNext() { // to the next empty one, or off it goes
    var empty = blanks.Find(b => b.Text.Trim() == "");
    if (empty != null) { empty.Focus(); return; }
    values = new Dictionary<string, object>();
    foreach (var b in blanks) values[(string)b.Tag] = b.Text.Trim();
    string words = blankTask;
    blankTask = "";
    Start(words, Manner, false);
  }
  static Dictionary<string, object> values; // for the task that starts now
  static bool BlankSaid(string words) { // spoken while the card waits for an answer
    if (blankTask == "") return false;
    var empty = blanks.Find(b => b.Text.Trim() == "") ?? blanks[blanks.Count - 1];
    empty.Text = words.Trim().TrimEnd('.');
    Card("Blanks");
    BlankNext();
    return true;
  }

  // ---- past tasks
  static DispatcherTimer finding;
  static void BuildHistory() {
    var box = Get<TextBox>(pill, "Find");
    finding = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(120) };
    finding.Tick += delegate { finding.Stop(); Send("t", "history", "words", box.Text); };
    box.TextChanged += delegate { Show(Get<TextBlock>(pill, "FindHint"), box.Text == ""); finding.Stop(); finding.Start(); };
    Get<Button>(pill, "HistoryBack").Click += delegate { if (historyFrom == "Settings") { Card("Settings"); Soon(delegate { Get<Button>(pill, "OpenHistory").Focus(); }); } else { Home(); Get<TextBox>(pill, "Task").Focus(); } };
  }
  static string historyFrom = "";
  static void OpenHistory() {
    historyFrom = shown;
    Get<TextBox>(pill, "Find").Text = "";
    Send("t", "history", "words", "");
    Card("History");
    Get<TextBox>(pill, "Find").Focus();
  }
  static void PastTasks(Dictionary<string, object> m) {
    if (S(m, "words") != Get<TextBox>(pill, "Find").Text) return; // they typed on
    var list = Get<StackPanel>(pill, "HistoryList");
    list.Children.Clear();
    foreach (Dictionary<string, object> e in (IEnumerable)m["list"]) list.Children.Add(Past(e));
    if (list.Children.Count > 0) return;
    var none = Words(S(m, "words") != "" ? "Nothing found. Try another word." : Get<CheckBox>(pill, "KeepHistory").IsChecked == true ? "No tasks yet. What Sayso does will be listed here."
      : "The list is off. Turn it on in Settings, under Memory.", 14, "Soft");
    none.Margin = new Thickness(10, 6, 0, 8);
    Named(none, "NothingFound", none.Text);
    AutomationProperties.SetLiveSetting(none, AutomationLiveSetting.Polite);
    list.Children.Add(none);
    Soon(delegate { if (none.IsVisible) Tell("NothingFound"); });
  }
  static UIElement Past(Dictionary<string, object> e) {
    string id = S(e, "id"), what = S(e, "task");
    var all = new StackPanel();
    var more = new StackPanel { Margin = new Thickness(12, 2, 8, 12), Visibility = Visibility.Collapsed };
    UIElement name = null;
    var row = Row(what, delegate {
      bool on = !more.IsVisible;
      if (on && more.Children.Count == 0) PastMore(more, all, e);
      foreach (StackPanel other in ((Panel)all.Parent).Children) if (other != all && other.Children[1].IsVisible) ((Button)other.Children[0]).RaiseEvent(new RoutedEventArgs(System.Windows.Controls.Primitives.ButtonBase.ClickEvent)); // one at a time
      Show(more, on);
      AutomationProperties.SetName(all.Children[0], what + (on ? ", open" : ", closed"));
      ((TextBlock)name).TextWrapping = on ? TextWrapping.Wrap : TextWrapping.NoWrap;
      if (on) { more.BeginAnimation(UIElement.OpacityProperty, From(0, 1, 160, Out)); Soon(delegate { all.BringIntoView(); }); }
    });
    row.Height = double.NaN; row.MinHeight = 50;
    row.HorizontalContentAlignment = HorizontalAlignment.Stretch;
    var two = new StackPanel { Margin = new Thickness(0, 5, 0, 6) };
    var when = Words(S(e, "ago") + (B(e, "ok") ? "" : "  \u00B7  Not finished"), 12.5, "Soft");
    name = (UIElement)row.Content;
    row.Content = two;
    two.Children.Add(name); two.Children.Add(when);
    AutomationProperties.SetHelpText(row, when.Text);
    AutomationProperties.SetName(row, what + ", closed");
    all.Children.Add(row); all.Children.Add(more);
    return all;
  }
  static void PastMore(StackPanel to, UIElement all, Dictionary<string, object> e) {
    string what = S(e, "task"), id = S(e, "id");
    if (S(e, "text") != "") to.Children.Add(Words(S(e, "text"), 14, "Ink"));
    var steps = new StackPanel { Margin = new Thickness(0, 6, 0, 0) };
    foreach (object s in (IEnumerable)e["steps"]) steps.Children.Add(Line(Tick(), s.ToString(), "Soft"));
    if (steps.Children.Count > 0) to.Children.Add(steps);
    var row = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 10, 0, 0) };
    var again = new Button { Content = "Run again", Style = (Style)pill.FindResource("Quiet"), Height = 36, FontSize = 14, Padding = new Thickness(15, 0, 15, 0), Margin = new Thickness(0, 0, 4, 0) };
    again.Click += delegate { Start(what, Manner, false); };
    var gone = new Button { Content = "Remove", Style = (Style)pill.FindResource("Link") };
    gone.Click += delegate { Get<TextBox>(pill, "Find").Focus(); Gone(all, delegate { Send("t", "history", "remove", id, "words", Get<TextBox>(pill, "Find").Text); }); };
    row.Children.Add(again); row.Children.Add(gone);
    to.Children.Add(row);
  }
}
