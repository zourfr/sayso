// Part of Sayso's windows (see ui.cs). C# 5 only. The Connectors tab: who does what, what is connected, and what could be.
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
  static string adding = ""; // the service whose box for a new key is open
  static string ownModel = "";
  static string newBase = "", newModel = ""; // typed for an address of one's own, kept while the list is made again
  static readonly Dictionary<string, List<string>> doers = new Dictionary<string, List<string>>(); // for each job
  static readonly string[] JobIds = { "tasks", "teach", "speech", "safety" }, JobNames = { "Do tasks", "Show me", "Write down speech", "Safety check" };
  static readonly string[] JobGaps = { "Nobody does tasks, so Sayso can't work.", "Nobody does Show me, so lessons won't start.",
    "Nobody writes down speech, so you can only type.", "Nobody does the safety check, so Sayso will ask you more often." };

  // Under this name the rest of the code, and the tests, can find it.
  static T Named<T>(T e, string name, string spoken) where T : FrameworkElement {
    if (pill.FindName(name) != null) pill.UnregisterName(name);
    pill.RegisterName(name, e);
    e.Name = name;
    AutomationProperties.SetName(e, spoken);
    return e;
  }
  static TextBlock Words(string text, double size, string color) {
    var t = new TextBlock { Text = text, FontSize = size, TextWrapping = TextWrapping.Wrap, VerticalAlignment = VerticalAlignment.Center };
    t.SetResourceReference(TextBlock.ForegroundProperty, color);
    return t;
  }
  static Button Small(string name, string icon, string spoken, bool on, Action act) {
    var b = Named(new Button { Style = (Style)pill.FindResource("DarkIcon"), Content = icon, FontSize = 12, Width = 28, Height = 28, ToolTip = spoken,
      IsEnabled = on, Opacity = on ? 1 : 0.3 }, name, spoken);
    b.Click += delegate { act(); };
    return b;
  }
  static StackPanel Arrows(string name, string what, bool up, bool down, Action<int> move) {
    var row = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
    row.Children.Add(Small("Up_" + name, "\uE70E", "Move " + what + " up", up, delegate { move(-1); }));
    row.Children.Add(Small("Down_" + name, "\uE70D", "Move " + what + " down", down, delegate { move(1); }));
    return row;
  }

  static Dictionary<string, object> connectors; // the last list, to lay out again when a card opens
  static string shownCard = "", joinBad = ""; // the open card, and why connecting without a key failed
  static bool Keyless(string id) { return id == "chatgpt" || id == "ollama" || id == "lmstudio"; }

  static void Services(Dictionary<string, object> m) {
    connectors = m;
    var list = Get<StackPanel>(pill, "ServiceList"); var more = Get<StackPanel>(pill, "MoreList");
    var focused = Keyboard.FocusedElement as FrameworkElement;
    string at = focused != null && (list.IsAncestorOf(focused) || more.IsAncestorOf(focused)) ? focused.Name : "";
    if (B(m, "added") && adding != "") { shownCard = adding; at = "Open_" + adding; adding = joinBad = newBase = newModel = ""; }
    m["added"] = false; // only once
    var open = pill.FindName("NewKey") as PasswordBox;
    string typed = adding != "" && open != null ? open.Password : "";
    hasKey = B(m, "key");
    var were = Places(list);
    foreach (var gone in new[] { list, more }) gone.Children.Clear();
    doers.Clear();
    foreach (string j in JobIds) doers[j] = new List<string>();
    Func<Dictionary<string, object>, string> brief = one => S(one, "name").Replace(" Subscription", "");
    var there = new List<Dictionary<string, object>>();
    foreach (object o in (IEnumerable)m["list"]) {
      var s = (Dictionary<string, object>)o;
      if (((ICollection)s["keys"]).Count > 0) there.Add(s); else more.Children.Add(Offer(s, typed));
    }
    for (int i = 0; i < there.Count; i++) {
      foreach (object j in (IEnumerable)there[i]["jobs"]) {
        if (j.ToString() == "safety" && S(there[i], "id") == "gemini") doers["safety"].Insert(0, brief(there[i])); // it has a model made for this
        else doers[j.ToString()].Add(brief(there[i]));
      }
      list.Children.Add(Service(there[i], i > 0, i < there.Count - 1, typed));
    }
    Show(Get<TextBlock>(pill, "MoreTitle"), more.Children.Count > 0);
    var fast = Get<Button>(pill, "Fastest");
    if (fast.Tag == null) { fast.Tag = ""; fast.Click += delegate { Send("t", "fastest"); }; }
    if (fast.IsKeyboardFocused && !B(m, "fastest") && there.Count > 0) at = "Open_" + S(there[0], "id"); // the button is about to go
    Show(fast, B(m, "fastest"));
    Overview();
    pill.Dispatcher.BeginInvoke(DispatcherPriority.Loaded, new Action(delegate {
      foreach (var p in Places(list)) { // what changed places slides there
        double was; if (were.TryGetValue(p.Key, out was) && Math.Abs(was - p.Value) > 2) Slide((UIElement)pill.FindName(p.Key)).BeginAnimation(TranslateTransform.YProperty, From(was - p.Value, 0, 240, Out));
      }
      if (at == "") return;
      var again = pill.FindName(at) as UIElement;
      // At the top there is no further up, so the other arrow gets the keyboard.
      if (again != null && !again.IsEnabled) again = pill.FindName(at.StartsWith("Up_") ? "Down_" + at.Substring(3) : "Up_" + at.Substring(5)) as UIElement;
      if (again != null) again.Focus();
    }));
  }
  static void Again() { if (connectors != null) Services(connectors); }

  // The overview: who is asked for each job, first come first.
  static void Overview() {
    var rows = Get<StackPanel>(pill, "WhoDoes");
    rows.Children.Clear();
    for (int i = 0; i < JobIds.Length; i++) {
      var names = doers[JobIds[i]];
      var row = new DockPanel { Margin = new Thickness(0, 3, 0, 3) };
      var job = Words(JobNames[i], 13.5, "Soft"); job.Width = 132; job.VerticalAlignment = VerticalAlignment.Top;
      row.Children.Add(job);
      string who = names.Count > 0 ? string.Join(", then ", names.ToArray()) : JobGaps[i];
      row.Children.Add(Named(Words(who, 13.5, names.Count > 0 ? "Ink" : "Alert"), "Who_" + JobIds[i], JobNames[i] + ": " + who));
      rows.Children.Add(row);
    }
  }

  static Border Frame(string id, string name, UIElement body) {
    var frame = Named(new Border { CornerRadius = new CornerRadius(14), BorderThickness = new Thickness(1), Padding = new Thickness(6), Margin = new Thickness(0, 8, 0, 0), Child = body }, "Service_" + id, name);
    frame.SetResourceReference(Border.BackgroundProperty, "Field");
    frame.SetResourceReference(Border.BorderBrushProperty, "Well");
    return frame;
  }

  // One that is not connected yet: what it is good for, and the button.
  static Border Offer(Dictionary<string, object> s, string typed) {
    string id = S(s, "id"), name = S(s, "name");
    var body = new StackPanel { Margin = new Thickness(10, 4, 4, 4) };
    var top = new DockPanel();
    if (adding != id) {
      var add = Link("Add_" + id, id == "chatgpt" ? "Sign in" : Keyless(id) ? "Connect" : id == "custom" ? "Add an address" : "Add a key", id == "chatgpt" ? "Sign in with ChatGPT" : "Connect " + name, delegate { Join(id); });
      DockPanel.SetDock(add, Dock.Right);
      top.Children.Add(add);
    }
    var words = new StackPanel { VerticalAlignment = VerticalAlignment.Center };
    var title = Words(name, 14.5, "Ink"); title.FontWeight = FontWeights.SemiBold;
    words.Children.Add(title); words.Children.Add(Words(S(s, "about"), 12.5, "Soft"));
    top.Children.Add(words);
    body.Children.Add(top);
    if (adding == id && !Keyless(id) && S(s, "note") != "") { var note = Words(S(s, "note"), 12.5, "Soft"); note.Margin = new Thickness(0, 6, 6, 0); body.Children.Add(note); }
    if (adding == id) body.Children.Add(Keyless(id) ? Joining(id, S(s, "note")) : NewKey(id, name, typed));
    return Frame(id, name, body);
  }
  static Button Link(string name, string text, string spoken, Action act) {
    var b = Named(new Button { Style = (Style)pill.FindResource("Link"), Content = text, VerticalAlignment = VerticalAlignment.Center }, name, spoken);
    b.Click += delegate { act(); };
    return b;
  }
  static void Join(string id) {
    adding = id; joinBad = "";
    if (Keyless(id)) Send("t", "connect", "service", id);
    Again();
    FocusSoon(Keyless(id) ? "CancelJoin" : id == "custom" ? "NewAddress" : "NewKey");
  }
  // Connecting without a key: waiting for the browser or for Ollama, or what went wrong.
  static StackPanel Joining(string id, string note) {
    var part = new StackPanel { Margin = new Thickness(0, 6, 6, 0) };
    part.Children.Add(Words(note, 12.5, "Soft"));
    bool gpt = id == "chatgpt";
    var how = Named(Words(joinBad != "" ? joinBad : gpt ? "Finish signing in in your browser. Sayso never sees your password." : "Looking for " + (id == "lmstudio" ? "LM Studio" : "Ollama"), 13.5, joinBad != "" ? "Alert" : "Ink"), "JoinNow", "");
    how.ClearValue(AutomationProperties.NameProperty); how.Margin = new Thickness(0, 8, 0, 0);
    AutomationProperties.SetLiveSetting(how, AutomationLiveSetting.Assertive);
    part.Children.Add(how);
    var row = new WrapPanel { Margin = new Thickness(-10, 0, 0, -4) };
    if (joinBad != "") row.Children.Add(Link("JoinAgain", "Try again", "Try again", delegate { Join(id); }));
    if (joinBad != "" && id == "ollama") row.Children.Add(Link("GetOllama", "Get Ollama", "Get Ollama from its website", delegate { System.Diagnostics.Process.Start("https://ollama.com/download"); }));
    if (joinBad != "" && id == "lmstudio") row.Children.Add(Link("GetLmStudio", "Get LM Studio", "Get LM Studio from its website", delegate { System.Diagnostics.Process.Start("https://lmstudio.ai/download"); }));
    row.Children.Add(Link("CancelJoin", "Cancel", "Cancel", delegate { if (gpt) Send("t", "connect_stop"); adding = joinBad = ""; Again(); FocusSoon("Add_" + id); }));
    part.Children.Add(row);
    return part;
  }

  // How far down each service is in the list, and each key in its service.
  static Dictionary<string, double> Places(StackPanel list) {
    var all = new Dictionary<string, double>();
    foreach (FrameworkElement card in list.Children) {
      if (!card.IsVisible) continue;
      all[card.Name] = VisualTreeHelper.GetOffset(card).Y;
      foreach (FrameworkElement part in ((Panel)((Border)card).Child).Children)
        if (part.Name.StartsWith("Body_")) foreach (FrameworkElement row in ((Panel)part).Children) if (row.Name.StartsWith("Key_")) all[row.Name] = VisualTreeHelper.GetOffset(row).Y;
    }
    return all;
  }

  // A connected one. Closed it is one line with its state, open it has everything else.
  static Border Service(Dictionary<string, object> s, bool up, bool down, string typed) {
    string id = S(s, "id"), name = S(s, "name"); bool open = shownCard == id, keyless = Keyless(id);
    int count = ((ICollection)s["keys"]).Count;
    var body = new StackPanel();
    var top = new DockPanel();
    var arrows = Arrows(id, name, up, down, delegate(int by) { Send("t", "service_move", "id", id, "by", by); });
    DockPanel.SetDock(arrows, Dock.Right);
    top.Children.Add(arrows);

    int ready = 0; string state = "", status = "";
    foreach (object o in (IEnumerable)s["keys"]) {
      var k = (Dictionary<string, object>)o; string how = S(k, "state");
      if (how == "ready" || how == "partly") ready++;
      if (state == "" || state != "ready" && how == "ready") { state = how; status = S(k, "status"); }
    }
    status = count > 1 ? ready + " of " + count + " keys ready" : status.Split('·')[0].Trim(); // the rest is inside
    if (ready > 0 && S(s, "speed") != "") status += " · " + S(s, "speed");
    var head = new StackPanel { Margin = new Thickness(0, 5, 0, 5) };
    var title = Words(name, 15, "Ink"); title.FontWeight = FontWeights.SemiBold;
    head.Children.Add(title);
    head.Children.Add(Dotted(status, state, "State_" + id));
    var line = new DockPanel();
    var turn = new TextBlock { Text = open ? "\uE70D" : "\uE76C", FontFamily = new FontFamily("Segoe Fluent Icons, Segoe MDL2 Assets"), FontSize = 10, Width = 20, VerticalAlignment = VerticalAlignment.Center };
    turn.SetResourceReference(TextBlock.ForegroundProperty, "Soft");
    line.Children.Add(turn); line.Children.Add(head);
    var toggle = Named(new Button { Style = (Style)pill.FindResource("Row"), Height = double.NaN, Content = line }, "Open_" + id, name + ", " + status + (open ? ", open" : ", closed"));
    toggle.Click += delegate { shownCard = shownCard == id ? "" : id; if (adding != "" && !Keyless(adding)) adding = ""; Again(); if (shownCard == id) Reveal(id); };
    top.Children.Add(toggle);
    body.Children.Add(top);
    if (!open) return Frame(id, name, body);

    var all = Named(new StackPanel { Margin = new Thickness(12, 4, 8, 4) }, "Body_" + id, name);
    if (S(s, "note") != "") { var note = Words(S(s, "note"), 12.5, "Soft"); note.Margin = new Thickness(0, 0, 0, 6); all.Children.Add(note); }
    var jobs = new System.Windows.Controls.Primitives.UniformGrid { Columns = 2, Margin = new Thickness(0, 0, 0, 4) };
    var does = (IList)s["jobs"];
    foreach (object j in (IEnumerable)s["can"]) {
      string job = j.ToString(), words = JobNames[Array.IndexOf(JobIds, job)];
      var box = Named(new CheckBox { Style = (Style)pill.FindResource("Check"), Content = words, IsChecked = does.Contains(job) }, "Job_" + id + "_" + job, name + ": " + words);
      RoutedEventHandler set = delegate { Send("t", "job", "service", id, "job", job, "on", box.IsChecked == true); Send("t", "services"); };
      box.Checked += set; box.Unchecked += set;
      jobs.Children.Add(box);
    }
    all.Children.Add(jobs);

    if (id == "ollama") all.Children.Add(LocalModels((IEnumerable)s["models"], S(s, "chosen")));
    int n = 0;
    foreach (object k in (IEnumerable)s["keys"]) {
      var key = (Dictionary<string, object>)k;
      if (!keyless) { all.Children.Add(KeyRow(key, n > 0, n < count - 1)); n++; continue; }
      if (S(key, "mask") != "") { var who = Named(Words("Signed in as " + S(key, "mask"), 13, "Ink"), "Mask_" + id, "Signed in as " + S(key, "mask")); who.Margin = new Thickness(0, 4, 0, 2); all.Children.Add(who); }
      all.Children.Add(Dotted(S(key, "status"), S(key, "state"), "Usage_" + id));
    }
    if (count > 1) { var free = Words("Free limits usually count for your whole account, so a second key from the same account may not give you more.", 12.5, "Soft"); free.Margin = new Thickness(0, 6, 0, 0); all.Children.Add(free); }
    if (adding == id) all.Children.Add(keyless ? Joining(id, "") : NewKey(id, name, typed));
    else {
      var row = new WrapPanel { Margin = new Thickness(-10, 4, 0, -4) };
      if (!keyless) row.Children.Add(Link("Add_" + id, id == "custom" ? "Add another address" : "Add another key", id == "custom" ? "Add another address of your own" : "Add another key for " + name, delegate { Join(id); }));
      if (id == "chatgpt" && state == "refused") row.Children.Add(Link("Add_" + id, "Sign in again", "Sign in with ChatGPT again", delegate { Join(id); }));
      Button test = null;
      test = Link("Test_" + id, "Test", "Test " + name, delegate { test.IsEnabled = false; test.Content = "Testing"; Send("t", "test", "service", id); });
      row.Children.Add(test);
      if (id == "chatgpt") row.Children.Add(Link("Manage", "Manage usage", "Open the usage page of ChatGPT", delegate { System.Diagnostics.Process.Start("https://chatgpt.com/settings/usage"); }));
      if (keyless) {
        Button leave = null; string says = id == "chatgpt" ? "Sign out" : "Disconnect"; bool sure = false;
        leave = Link("Remove_" + id, says, says + " of " + name, delegate {
          if (sure) { shownCard = ""; Send("t", "key_remove", "id", id); return; }
          sure = true; leave.Content = "Press again to " + says.ToLower(); // once more, so that one slip loses nothing
          leave.SetResourceReference(Control.ForegroundProperty, "Alert");
          After(4000, leave, delegate { sure = false; leave.Content = says; leave.SetResourceReference(Control.ForegroundProperty, "LinkInk"); });
        });
        row.Children.Add(leave);
      }
      all.Children.Add(row);
    }
    if (id == "openrouter") all.Children.Add(OwnModel());
    body.Children.Add(all);
    return Frame(id, name, body);
  }
  static void Reveal(string id) {
    var e = pill.FindName("Body_" + id) as FrameworkElement;
    if (e == null) return;
    pill.Dispatcher.BeginInvoke(DispatcherPriority.Loaded, new Action(delegate { ((FrameworkElement)pill.FindName("Service_" + id)).BringIntoView(); }));
    e.BeginAnimation(UIElement.OpacityProperty, From(0, 1, 160, Out));
    Slide(e).BeginAnimation(TranslateTransform.YProperty, From(-6, 0, 200, Out));
  }

  // What is installed in Ollama. Only one that sees pictures can work with the screen.
  static StackPanel LocalModels(IEnumerable models, string chosen) {
    var all = new StackPanel { Margin = new Thickness(0, 2, 0, 4) };
    var title = Words("Model on this PC", 13, "Soft"); title.Margin = new Thickness(0, 0, 0, 3);
    all.Children.Add(title);
    int n = 0;
    foreach (object o in models) {
      var m = (Dictionary<string, object>)o; string name = S(m, "name"); bool sees = B(m, "sees");
      string more = Convert.ToDouble(m["size"]).ToString("0.0") + " GB" + (sees ? "" : ", can't see pictures");
      var words = new TextBlock { TextTrimming = TextTrimming.CharacterEllipsis };
      words.Inlines.Add(new System.Windows.Documents.Run(name));
      var extra = new System.Windows.Documents.Run("  " + more) { FontSize = 12.5 };
      extra.SetResourceReference(System.Windows.Documents.TextElement.ForegroundProperty, "Soft");
      words.Inlines.Add(extra);
      var pick = Named(new RadioButton { Style = (Style)pill.FindResource("Option"), GroupName = "local", Content = words, IsChecked = name == chosen, IsEnabled = sees, Opacity = sees ? 1 : 0.55, ToolTip = name },
        "Local_" + n++, name + ", " + more);
      pick.Checked += delegate { Keep("local_model", name); Send("t", "services"); };
      all.Children.Add(pick);
    }
    if (n == 0) all.Children.Add(Words(chosen == "" ? "None found yet" : chosen, 14, "Ink"));
    return all;
  }
  static void FocusSoon(string name) { // the card is made again first, when the answer comes
    After(150, "focus", delegate { var e = pill.FindName(name) as UIElement; if (e != null) e.Focus(); });
  }

  // The name is a box to type in. Below it, how the key begins and ends.
  static Grid KeyRow(Dictionary<string, object> k, bool up, bool down) {
    string id = S(k, "id"), was = S(k, "name");
    var row = Named(new Grid { Margin = new Thickness(0, 6, 0, 4) }, "Key_" + id, was);
    row.ColumnDefinitions.Add(new ColumnDefinition());
    row.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
    row.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto }); row.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
    var under = new StackPanel();
    Grid.SetRow(under, 1); Grid.SetColumnSpan(under, 2);
    var name = Named(new TextBox { Style = (Style)pill.FindResource("FieldBox"), Text = was, MaxLength = 40, ToolTip = "Click to rename" }, "Name_" + id, "Name of this key");
    Action keep = delegate {
      string now = name.Text.Trim();
      if (now == "") name.Text = was;
      else if (now != was) { was = now; Send("t", "key_name", "id", id, "name", now); }
    };
    name.LostKeyboardFocus += delegate { keep(); };
    var later = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(500) }; // like the other boxes, without leaving it
    later.Tick += delegate { later.Stop(); if (name.Text.Trim() != "") keep(); };
    name.TextChanged += delegate { later.Stop(); later.Start(); };
    name.PreviewKeyDown += (o, e) => { if (Entered(e)) { e.Handled = true; keep(); name.SelectAll(); } };
    row.Children.Add(name);
    var mask = Named(Words(S(k, "mask"), 12.5, "Soft"), "Mask_" + id, "Starts and ends with " + S(k, "mask"));
    mask.FontFamily = new FontFamily("Cascadia Mono, Consolas"); mask.Margin = new Thickness(10, 3, 0, 0);
    under.Children.Add(mask);
    under.Children.Add(Usage(k));
    var right = Arrows(id, was, up, down, delegate(int by) { keep(); Send("t", "key_move", "id", id, "by", by); });
    right.VerticalAlignment = VerticalAlignment.Top; right.Margin = new Thickness(6, 3, 0, 0);
    Button remove = null; bool sure = false;
    remove = Small("Remove_" + id, "\uE74D", "Remove " + was, true, delegate {
      if (sure) { Gone(row, delegate { Send("t", "key_remove", "id", id); }); return; }
      sure = true; // the same button once more, so that one slip loses nothing
      remove.SetResourceReference(Control.ForegroundProperty, "Alert");
      mask.Text = "Press the bin again to remove"; mask.SetResourceReference(TextBlock.ForegroundProperty, "Alert");
      After(4000, remove, delegate {
        sure = false; remove.SetResourceReference(Control.ForegroundProperty, "Soft");
        mask.Text = S(k, "mask"); mask.SetResourceReference(TextBlock.ForegroundProperty, "Soft");
      });
    });
    right.Children.Add(remove);
    Grid.SetColumn(right, 1);
    row.Children.Add(right); row.Children.Add(under);
    return row;
  }

  static DockPanel Dotted(string text, string how, string name) {
    var line = new DockPanel();
    line.Children.Add(new System.Windows.Shapes.Ellipse { Width = 7, Height = 7, Margin = new Thickness(0, 5, 7, 0), VerticalAlignment = VerticalAlignment.Top, Fill = how == "ready" ? Good : how == "refused" ? (Brush)pill.FindResource("Alert") : Meh });
    line.Children.Add(Named(Words(text, 12.5, how == "refused" ? "Alert" : "Soft"), name, text));
    return line;
  }
  // How this key is doing: a dot, words, and a bar when the service tells how much is left today.
  static StackPanel Usage(Dictionary<string, object> k) {
    string how = S(k, "state"); double part = Convert.ToDouble(k["part"]);
    var all = new StackPanel { Margin = new Thickness(10, 3, 0, 0) };
    all.Children.Add(Dotted(S(k, "status"), how, "Usage_" + S(k, "id")));
    if (part < 0) return all;
    var track = new Border { Height = 4, CornerRadius = new CornerRadius(2), Margin = new Thickness(0, 5, 0, 0) };
    track.SetResourceReference(Border.BackgroundProperty, "Well");
    var size = new ScaleTransform(part, 1);
    track.Child = new Border { CornerRadius = new CornerRadius(2), Background = part > 0.15 ? Good : Meh, RenderTransform = size };
    track.IsVisibleChanged += delegate { if (track.IsVisible) size.BeginAnimation(ScaleTransform.ScaleXProperty, From(0, part, 280, Out)); };
    all.Children.Add(track);
    return all;
  }

  static StackPanel NewKey(string id, string name, string typed) {
    var part = new StackPanel { Margin = new Thickness(0, 8, 6, 0) };
    bool own = id == "custom";
    TextBox address = null, model = null;
    if (own) {
      address = Field(part, "NewAddress", "Address, such as https://example.com/v1", newBase, 200);
      model = Field(part, "NewModel", "Model (empty: the server's first one)", newModel, 100);
      part.Children.Add(Words("Key (leave empty if it needs none)", 12.5, "Soft"));
    }
    var frame = new Border { CornerRadius = new CornerRadius(12), BorderThickness = new Thickness(1.5), Height = 38 };
    frame.SetResourceReference(Border.BorderBrushProperty, "Line");
    var box = Named(new PasswordBox { BorderThickness = new Thickness(0), Background = Brushes.Transparent, FontSize = 14, VerticalContentAlignment = VerticalAlignment.Center,
      Margin = new Thickness(10, 0, 10, 0), Password = typed }, "NewKey", "New key for " + name);
    box.SetResourceReference(Control.ForegroundProperty, "Ink"); box.SetResourceReference(PasswordBox.CaretBrushProperty, "Ink");
    box.GotKeyboardFocus += delegate { frame.SetResourceReference(Border.BorderBrushProperty, "Focus"); };
    box.LostKeyboardFocus += delegate { frame.SetResourceReference(Border.BorderBrushProperty, "Line"); };
    frame.Child = box;
    part.Children.Add(frame);
    var problem = Named(Words("", 13, "Alert"), "NewKeyProblem", "");
    problem.Margin = new Thickness(0, 6, 0, 0); problem.Visibility = Visibility.Collapsed;
    problem.ClearValue(AutomationProperties.NameProperty);
    AutomationProperties.SetLiveSetting(problem, AutomationLiveSetting.Assertive);
    part.Children.Add(problem);
    var row = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(-10, 0, 0, -6) };
    Func<string, string, string, Button> link = (called, text, spoken) => { var b = Named(new Button { Style = (Style)pill.FindResource("Link"), Content = text }, called, spoken); row.Children.Add(b); return b; };
    var save = link("SaveKey", "Add", "Add this key");
    Func<bool> filled = () => own ? address.Text.Trim() != "" : box.Password.Trim() != "";
    save.IsEnabled = filled();
    box.PasswordChanged += delegate { save.IsEnabled = filled(); };
    Action go = delegate {
      if (!save.IsEnabled) return;
      save.IsEnabled = false; box.IsEnabled = false; save.Content = "Checking";
      Show(problem, false);
      if (own) Send("t", "key_add", "service", id, "key", box.Password.Trim(), "base", address.Text.Trim(), "model", model.Text.Trim());
      else Send("t", "key_add", "service", id, "key", box.Password.Trim());
    };
    if (own) {
      address.TextChanged += delegate { newBase = address.Text; save.IsEnabled = filled(); };
      model.TextChanged += delegate { newModel = model.Text; };
      address.PreviewKeyDown += (o, e) => { if (Entered(e)) { e.Handled = true; go(); } };
      model.PreviewKeyDown += (o, e) => { if (Entered(e)) { e.Handled = true; go(); } };
    }
    save.Click += delegate { go(); };
    box.PreviewKeyDown += (o, e) => { if (Entered(e)) { e.Handled = true; go(); } };
    link("CancelKey", "Cancel", "Cancel").Click += delegate { adding = newBase = newModel = ""; Again(); FocusSoon("Add_" + id); };
    if (!own) link("GetKey", "Get a key", "Get a key from " + name).Click += delegate {
      System.Diagnostics.Process.Start(id == "groq" ? "https://console.groq.com/keys" : id == "openrouter" ? "https://openrouter.ai/keys" :
        id == "openai" ? "https://platform.openai.com/api-keys" : id == "anthropic" ? "https://platform.claude.com/settings/keys" :
        id == "deepseek" ? "https://platform.deepseek.com/api_keys" : "https://aistudio.google.com/apikey");
    };
    part.Children.Add(row);
    return part;
  }
  static TextBox Field(Panel into, string called, string label, string text, int most) {
    into.Children.Add(Words(label, 12.5, "Soft"));
    var box = Named(new TextBox { Style = (Style)pill.FindResource("FieldBox"), Text = text, MaxLength = most, Margin = new Thickness(0, 3, 0, 8) }, called, label);
    into.Children.Add(box);
    return box;
  }
  static void AddBad(string service, string text) {
    if (Keyless(service)) {
      if (adding != service) return;
      joinBad = text; Again();
      var now = pill.FindName("JoinNow") as TextBlock; if (now != null) Stage.Tell(now);
      return;
    }
    var box = pill.FindName("NewKey") as PasswordBox; var problem = pill.FindName("NewKeyProblem") as TextBlock; var save = pill.FindName("SaveKey") as Button;
    if (adding != service || box == null || problem == null || save == null) return;
    box.IsEnabled = save.IsEnabled = true; save.Content = "Add";
    problem.Text = text; Show(problem, true); Stage.Tell(problem);
    box.Focus(); box.SelectAll();
  }

  static StackPanel OwnModel() {
    var all = new StackPanel { Margin = new Thickness(0, 10, 6, 0) };
    var title = Words("Model", 13, "Soft"); title.Margin = new Thickness(0, 0, 0, 5);
    all.Children.Add(title);
    var part = new Grid();
    var box = Named(new TextBox { Style = (Style)pill.FindResource("FieldBox"), Text = ownModel, MaxLength = 100 }, "OrModel", "OpenRouter model");
    var hint = Words("Leave empty for a free model", 14, "Soft");
    hint.Margin = new Thickness(13, 0, 10, 0); hint.IsHitTestVisible = false;
    Show(hint, ownModel == "");
    var later = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(500) };
    later.Tick += delegate { later.Stop(); ownModel = box.Text.Trim(); Keep("or_model", ownModel); };
    box.TextChanged += delegate { Show(hint, box.Text == ""); later.Stop(); later.Start(); };
    part.Children.Add(box); part.Children.Add(hint); all.Children.Add(part);
    return all;
  }
}
