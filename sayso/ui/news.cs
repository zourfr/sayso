// Part of Sayso's windows (see ui.cs). C# 5 only. A newer version: what is new, the download, and the restart.
using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

public static partial class Ui {
  static string news = ""; // what the card is about: looking, none, failed, new, loading or ready
  static bool newsAsked;   // it was opened from the settings

  static void BuildNews() {
    Get<Button>(pill, "OpenNews").Click += delegate { newsAsked = true; Send("t", "update", "do", "look"); };
    Get<Button>(pill, "NewsBack").Click += delegate { Card(newsAsked ? "Settings" : ""); };
    Get<Button>(pill, "NewsPage").Click += delegate { Send("t", "update", "do", "page"); };
    Get<Button>(pill, "NewsGo").Click += delegate { Send("t", "update", "do", news == "ready" ? "install" : news == "new" ? "get" : "look"); };
    Get<Button>(pill, "NewsLater").Click += delegate { if (news == "loading") Send("t", "update", "do", "stop"); else Card(newsAsked ? "Settings" : ""); };
    Get<Border>(pill, "NewsBar").Background = Good;
  }
  static void News(Dictionary<string, object> m) {
    string s = S(m, "s"), version = S(m, "version"), have = S(m, "have"), problem = S(m, "text");
    bool changed = s != news, open = On("News");
    news = s;
    bool there = s == "new" || s == "ready";
    Get<Button>(pill, "OpenNews").Content = there ? "Update to " + version : "Check for updates";
    var bar = Get<ScaleTransform>(pill, "NewsLevel");
    if (s == "loading") {
      double v = Convert.ToDouble(m["v"]);
      bar.BeginAnimation(ScaleTransform.ScaleXProperty, changed ? From(0.01, Math.Max(0.01, v), 200, Out) : To(Math.Max(0.01, v), 200, Out));
      if (!changed && !B(m, "show")) return;
    }
    if (!open && !there && !B(m, "show")) return;
    string title = "Updates", text = "Looking on GitHub…", go = "", later = "";
    if (s == "none") { title = "Sayso is up to date"; text = "You have " + have + ", the newest version."; go = "Check again"; }
    if (s == "failed") { title = "Couldn't look for updates"; text = problem; go = "Try again"; }
    if (s == "new") {
      title = "Sayso " + version + " is out"; later = "Later";
      text = "You have " + have + "." + (B(m, "can") ? " The download is " + S(m, "size") + "." : "");
      go = B(m, "can") ? "Update now" : "Open the download page";
    }
    if (s == "loading") { title = "Downloading Sayso " + version; text = "You can keep using Sayso."; later = "Stop"; }
    if (s == "ready") {
      title = "Sayso " + version + " is ready"; go = "Restart and update"; later = "Later";
      text = "The download is complete and checked. Sayso closes, Windows installs it in about half a minute, and Sayso opens again by itself. Your keys, settings and routines stay.";
    }
    if (problem != "" && s != "failed") text = problem + "\n" + text;
    Get<TextBlock>(pill, "NewsTitle").Text = title;
    Get<TextBlock>(pill, "NewsText").Text = text;
    string notes = s == "new" ? S(m, "notes") : "";
    Get<TextBlock>(pill, "NewsNotes").Text = notes;
    var scroll = Get<ScrollViewer>(pill, "NewsScroll");
    Show(scroll, notes != ""); scroll.ScrollToTop();
    Show(Get<Border>(pill, "NewsTrack"), s == "loading");
    foreach (var b in new[] { new[] { "NewsGo", go }, new[] { "NewsLater", later } }) { Get<Button>(pill, b[0]).Content = b[1]; Show(Get<Button>(pill, b[0]), b[1] != ""); }
    Show(Get<Button>(pill, "NewsPage"), s == "new" && B(m, "can"));
    Get<Button>(pill, "NewsBack").Content = newsAsked ? "Back" : "Close";
    if (!Up) Arrive();
    Card("News");
    if (changed) { Tell("NewsTitle"); if (s == "ready" || s == "none") Cheer(); }
  }
}
