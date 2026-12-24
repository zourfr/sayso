// Part of Sayso's windows (see ui.cs). C# 5 only. A pretend app to try Sayso on: nothing in it is saved or sent.
using System;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Media;

public static partial class Ui {
  static Window practice;
  static IntPtr practiceHandle; // it is in this process, but Sayso works in it like in any other app

  static void Practice() {
    if (practice != null) { practice.WindowState = WindowState.Normal; practice.Activate(); return; }
    practice = BuildPractice();
    practice.Closed += delegate { practice = null; practiceHandle = IntPtr.Zero; };
    practiceHandle = new WindowInteropHelper(practice).EnsureHandle();
    practice.Show();
    practice.Activate();
  }

  static Window BuildPractice() {
    var w = new Window { Title = "Sayso practice", Width = 500, SizeToContent = SizeToContent.Height, MaxHeight = SystemParameters.WorkArea.Height,
      WindowStartupLocation = WindowStartupLocation.CenterScreen, FontFamily = new FontFamily("Segoe UI Variable Text, Segoe UI") };
    foreach (object k in pill.Resources.Keys) w.Resources[k] = pill.Resources[k];
    Theme(w);
    w.SetResourceReference(Window.BackgroundProperty, "Paper");
    w.SetResourceReference(Window.ForegroundProperty, "Ink");
    var body = new StackPanel { Margin = new Thickness(24, 16, 24, 20) };
    w.Content = new ScrollViewer { Content = body, VerticalScrollBarVisibility = ScrollBarVisibility.Auto };
    Action<string> label = delegate(string text) { body.Children.Add(new TextBlock { Text = text, Style = (Style)w.FindResource("Label"), Margin = new Thickness(0, 14, 0, 6) }); };
    Func<FrameworkElement, string, FrameworkElement> add = delegate(FrameworkElement e, string name) {
      AutomationProperties.SetName(e, name);
      body.Children.Add(e);
      return e;
    };
    Func<string, string, Button> button = delegate(string says, string style) {
      var b = new Button { Content = says, Style = (Style)w.FindResource(style), HorizontalAlignment = HorizontalAlignment.Left, Margin = new Thickness(0, 10, 0, 0) };
      add(b, says);
      return b;
    };

    body.Children.Add(Words("Try saying:\n\u201CType Sam in the To field\u201D\n\u201CTick the checkbox and pick Friday\u201D\n\u201CDelete the second item\u201D", 15, "Soft"));
    label("To");
    var to = (TextBox)add(new TextBox { Style = (Style)w.FindResource("FieldBox") }, "To");
    label("Message");
    var message = (TextBox)add(new TextBox { Style = (Style)w.FindResource("FieldBox"), Height = 70, AcceptsReturn = true, TextWrapping = TextWrapping.Wrap }, "Message");
    var send = button("Send", "Main");
    var told = Words("", 14, "Soft");
    AutomationProperties.SetLiveSetting(told, AutomationLiveSetting.Polite);
    body.Children.Add(told); // no name of its own: its words are its name
    send.Click += delegate { told.Text = "Pretend-sent. Nothing left this PC."; };

    label("Notes");
    // black on white in both themes: the plain list and dropdown draw their own light highlights
    var list = (ListBox)add(new ListBox { FontSize = 14, Background = Brushes.Transparent, Padding = new Thickness(4) }, "Notes");
    list.SetResourceReference(Control.ForegroundProperty, "Ink"); list.SetResourceReference(Control.BorderBrushProperty, "Edge");
    var delete = button("Delete", "Quiet");
    delete.Click += delegate {
      if (list.SelectedIndex < 0) told.Text = "Pick a note first.";
      else list.Items.RemoveAt(list.SelectedIndex);
    };
    var urgent = (CheckBox)add(new CheckBox { Content = "Mark as urgent", Style = (Style)w.FindResource("Check"), Margin = new Thickness(0, 14, 0, 0) }, "Mark as urgent");
    label("Text size");
    var size = (Slider)add(new Slider { Minimum = 10, Maximum = 30, TickFrequency = 1, IsSnapToTickEnabled = true }, "Text size");
    size.ValueChanged += delegate { message.FontSize = size.Value; };
    label("Day");
    var day = (ComboBox)add(new ComboBox { ItemsSource = new[] { "Monday", "Wednesday", "Friday" }, Foreground = Brushes.Black, FontSize = 14, Padding = new Thickness(8, 5, 8, 5) }, "Day");
    var over = button("Start over", "Quiet");
    Action fresh = delegate {
      to.Text = message.Text = told.Text = "";
      list.Items.Clear();
      foreach (string s in new[] { "Buy milk", "Call the dentist", "Water the plants" }) list.Items.Add(s);
      urgent.IsChecked = false;
      size.Value = 14;
      day.SelectedIndex = 0;
    };
    over.Click += delegate { fresh(); };
    fresh();
    return w;
  }
}
