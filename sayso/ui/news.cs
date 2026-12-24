// Part of Sayso's windows (see ui.cs). C# 5 only. A newer release: the card for notices, with one more button.
using System;
using System.ComponentModel;
using System.Windows;
using System.Windows.Controls;

public static partial class Ui {
  static Button getIt;
  static void News(string version, string notes) {
    var row = Get<StackPanel>(pill, "ResultButtons");
    if (getIt == null) {
      getIt = new Button { Name = "GetIt", Content = "Get it", Style = (Style)pill.FindResource("Main"), Margin = new Thickness(0, 0, 8, 0) };
      getIt.Click += delegate { Send("t", "get_update"); Card(""); };
      row.Children.Add(getIt);
      // whatever the card says next, this button is not part of it
      DependencyPropertyDescriptor.FromProperty(TextBlock.TextProperty, typeof(TextBlock))
        .AddValueChanged(Get<TextBlock>(pill, "ResultText"), delegate { Show(getIt, false); });
    }
    Arrive();
    Notice("Sayso " + version + " is out." + (notes == "" ? "" : "\n\n" + notes));
    notice = false; // it stays like an answer, not only until the next change of state
    foreach (UIElement e in row.Children) Show(e, e == getIt);
    Show(row, true);
  }
}
