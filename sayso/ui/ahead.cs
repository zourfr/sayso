// Part of Sayso's windows (see ui.cs). C# 5 only. What Sayso can do with little or no AI: the line that says what will
// happen while the user types, the buttons for selected text, and what it has learned.
using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Shapes;

public static partial class Ui {
  static string picked = "", language = ""; // the text selected in the window the user came from, and what they last translated to
  static readonly HashSet<string> quick = new HashSet<string>(); // rows of the home card that need no AI

  static void Foresee(string words, string how, string text) {
    if (words != Get<TextBox>(pill, "Task").Text || state != "ready" || (shown != "" && !On("Ahead"))) return; // they typed on
    if (how == "") { if (On("Ahead")) Card(""); return; }
    var line = Get<TextBlock>(pill, "AheadText");
    bool news = line.Text != text;
    line.Text = text;
    Get<TextBlock>(pill, "AheadNote").Text = how == "answer" ? "Worked out on your PC" : how == "routine" ? "From your routine. Enter starts it" : how == "memory" ? "I know this one. Enter does it the same way as last time." : "Enter does it right away, without the AI";
    if (!On("Ahead")) Jump(Get<Path>(pill, "AheadBolt"));
    Card("Ahead");
    if (news) Tell("AheadText");
  }
  static void Jump(UIElement e) {
    var t = new ScaleTransform();
    e.RenderTransform = t;
    foreach (var p in new[] { ScaleTransform.ScaleXProperty, ScaleTransform.ScaleYProperty }) t.BeginAnimation(p, From(0.7, 1, 260, Over));
  }
  static Path BoltMark() {
    var p = new Path { Data = (Geometry)pill.FindResource("BoltShape"), Width = 9, Height = 13, Stretch = Stretch.Uniform, Margin = new Thickness(0, 2, 9, 0), VerticalAlignment = VerticalAlignment.Center };
    p.SetResourceReference(Shape.FillProperty, "Bolt");
    return p;
  }
  static void Bolt(Button row) {
    var text = (UIElement)row.Content;
    var both = new DockPanel();
    row.Content = both;
    both.Children.Add(BoltMark()); both.Children.Add(text);
    AutomationProperties.SetHelpText(row, "Needs no AI");
  }

  // ---- the selected text, at the top of the home card
  static void Picked(Panel to) {
    Heading(to, "You selected");
    var quote = new TextBlock { Text = "“" + picked + (picked.Length >= 160 ? "…" : "") + "”", FontSize = 15, LineHeight = 21, MaxHeight = 42, TextWrapping = TextWrapping.Wrap, TextTrimming = TextTrimming.CharacterEllipsis, Margin = new Thickness(12, 2, 12, 0) };
    quote.SetResourceReference(TextBlock.ForegroundProperty, "Ink");
    var row = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(12, 10, 0, 8) };
    Chip(row, "Fix", "Correct the spelling and grammar", delegate { Start("Fix the selected text", Real, false); });
    Chip(row, "Shorter", "Say the same in about half the words", delegate { Start("Make the selected text shorter", Real, false); });
    if (language != "") Chip(row, "To " + language, "Translate it", delegate { Start("Translate the selected text to " + language, Real, false); });
    else Chip(row, "Translate", "Type the language, then press Enter", delegate { Fill("Translate this to "); });
    Chip(row, "Explain", "Say it in plain words", delegate { Start("Explain the selected text", Real, false); });
    to.Children.Add(quote); to.Children.Add(row);
    Enter(quote, 0); Enter(row, 40);
  }
  static void Chip(Panel to, string text, string help, Action act) {
    var b = new Button { Content = text, Style = (Style)pill.FindResource("Quiet"), Height = 36, FontSize = 14, Padding = new Thickness(15, 0, 15, 0), Margin = new Thickness(0, 0, 8, 0), ToolTip = help };
    AutomationProperties.SetName(b, text + " the selected text");
    b.Click += delegate { act(); };
    to.Children.Add(b);
  }

  // ---- how a task was done, and what is known by now
  static void How(string how) {
    string text = how == "pc" ? "Done on your PC, without the AI" : how == "memory" ? "Done from memory" : how == "learned" ? "I'll know how to do this next time"
      : how == "text" ? "Only the selected text went to the AI" : "";
    Get<TextBlock>(pill, "HowText").Text = text;
    Show(Get<StackPanel>(pill, "How"), text != "");
    Show(Get<Button>(pill, "Afresh"), how == "memory");
  }
  static void Learned(int n) {
    Get<TextBlock>(pill, "LearnedNote").Text = n == 0 ? "Next time it needs no planning by the AI." : n == 1 ? "I know 1 task by heart." : "I know " + n + " tasks by heart.";
    Show(Get<Button>(pill, "Unlearn"), n > 0);
  }
}
