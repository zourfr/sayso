// Part of Sayso's windows (see ui.cs). C# 5 only. What Sayso heard, shown under the bar so a wrong word can be put
// right, and the look first when the user spoke another language.
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;

public static partial class Ui {
  static string spoken = "";   // what it heard
  static string fixing;        // the heard words, while they are in the box to be put right
  static bool untried;         // and nothing has been done with them yet: it was another language
  static bool fixAsked;        // clicked while it works: they go in the box once it has paused
  static bool bySpeech;        // the task that is starting was spoken
  static string corrected;     // what was heard, for the task that is starting with other words
  static string tongue = "";   // the language it asks about

  static void BuildHeard() {
    Get<Button>(pill, "HeardWords").Click += delegate {
      if (!working || state == "paused") InBox(spoken);
      else { fixAsked = true; Send("t", "fix"); } // the task holds still first
    };
    Get<Button>(pill, "TrustLanguage").Click += delegate {
      Send("t", "trust", "language", tongue);
      Card("");
      Submit();
    };
  }
  static void Spoken(string words) {
    Unfix(true);
    spoken = words; fixAsked = false;
    HeardShown();
  }
  // The box is the user's own again. `clear` takes the heard words out of it too.
  static void Unfix(bool clear) {
    if (fixing == null) return;
    fixing = null; untried = false;
    var box = Get<TextBox>(pill, "Task");
    box.ToolTip = null;
    if (clear) box.Text = "";
    HeardShown();
  }
  // The small line under the bar: the words, or what to do with them while they are in the box.
  static void HeardShown() {
    var row = Get<Grid>(pill, "HeardRow");
    bool room = shown == "" || On("Result") || On("Steps") || On("Ask") || On("Teach") || On("Ahead");
    bool on = spoken != "" && room && state != "listening" && (state != "ready" || On("Result") || fixing != null);
    if (!on) { Show(row, false); return; }
    var button = Get<Button>(pill, "HeardWords");
    var line = Get<TextBlock>(pill, "HeardText");
    string text = fixing != null ? "Fix the word, then press Enter" : "\u201C" + spoken.Replace("\r", "").Replace("\n", " ") + "\u201D";
    bool news = line.Text != text || row.Visibility != Visibility.Visible;
    line.Text = text;
    Show(Get<TextBlock>(pill, "HeardPencil"), fixing == null); // the hint is not a button
    button.IsHitTestVisible = button.Focusable = fixing == null;
    button.ToolTip = fixing == null ? "Click to fix a word" : null;
    AutomationProperties.SetName(button, fixing == null ? "Fix what I heard: " + spoken : text);
    Show(row, true);
    if (news) Enter(row, 0);
  }
  // The heard words go in the box, with the keyboard, ready to be put right.
  static void InBox(string words) {
    fixAsked = false;
    if (words == "") return;
    var box = Get<TextBox>(pill, "Task");
    fixing = words;
    box.Text = words;
    box.CaretIndex = box.Text.Length;
    box.ToolTip = "Fix the word, then press Enter";
    Remember();
    Arrive();
    pill.Activate();
    SetForegroundWindow(pillHandle);
    box.Focus();
    HeardShown();
  }
  // Another language than English is easy to mishear, so nothing starts before the user has looked.
  // The same when an app's name was not clear: the box has the one that was probably meant.
  static void CheckWords(string words, string language, bool during, string heard, string name) {
    Spoken("");
    State(during ? "paused" : "ready", "");
    Arrive();
    tongue = language;
    Notice(name != "" ? "Did you mean " + name + "? I heard \u201C" + heard + "\u201D. Press Enter if that's right, or type the right word."
      : "That sounded like " + language + ". I may mishear other languages than English. If a word is wrong, type it, then press Enter.");
    notice = during; // with no task waiting, "ready" must not take the card away
    var trust = Get<Button>(pill, "TrustLanguage");
    trust.Content = "Don't check " + language + " again";
    Show(trust, name == "");
    InBox(words);
    untried = true;
    Say(Get<TextBlock>(pill, "ResultText").Text);
  }
}
