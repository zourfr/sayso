// Part of Sayso's windows (see ui.cs). C# 5 only.
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Windows.Threading;
using D = System.Drawing;
using Forms = System.Windows.Forms;

public static partial class Ui {
  // ---- the icon near the clock. NotifyIcon puts it back by itself when Explorer restarts.
  [DllImport("user32.dll")] static extern bool DestroyIcon(IntPtr h);
  static Forms.NotifyIcon tray;
  static string trayState = "ready";
  static int trayFrame;
  static DispatcherTimer trayClock; // runs only while Sayso is busy
  static readonly Dictionary<string, D.Icon> trayIcons = new Dictionary<string, D.Icon>();
  static readonly List<IntPtr> trayHandles = new List<IntPtr>();

  static void BuildTray() {
    tray = new Forms.NotifyIcon();
    var menu = new Forms.ContextMenuStrip();
    var open = menu.Items.Add("Open Sayso", null, delegate { Open(); });
    open.Font = new D.Font(open.Font, D.FontStyle.Bold); // what a plain click does
    var stop = menu.Items.Add("Stop", null, delegate {
      if (trayState == "listening") Send("t", "mic"); else if (trayState != "ready") Send("t", "stop"); });
    var settings = menu.Items.Add("Settings", null, delegate { Open(); if (hasKey && !working) Card("Settings"); });
    var calm = menu.Items.Add("Turn off Turbo", null, delegate { Send("t", "set", "name", "mode", "value", "auto"); });
    var clear = menu.Items.Add("Remove notes and drawings", null, delegate { Send("t", "board", "name", "", "gone", true); });
    menu.Items.Add(new Forms.ToolStripSeparator());
    menu.Items.Add("Quit", null, delegate { Goodbye(true); });
    menu.Opening += delegate { stop.Visible = trayState != "ready"; settings.Enabled = hasKey && trayState == "ready"; clear.Visible = HasBoard; calm.Visible = Turbo; };
    tray.ContextMenuStrip = menu;
    tray.MouseClick += (s, e) => { if (e.Button == Forms.MouseButtons.Left) Open(); };
    tray.BalloonTipClicked += delegate { Open(); };
    tray.MouseMove += delegate { TrayText(); }; // the shortcut can change in Settings
    trayClock = new DispatcherTimer(DispatcherPriority.Background);
    trayClock.Tick += delegate { trayFrame++; TrayDraw(); };
    tray.Disposed += delegate {
      trayClock.Stop();
      tray = null;
      foreach (var i in trayIcons.Values) i.Dispose();
      foreach (IntPtr h in trayHandles) DestroyIcon(h);
      trayIcons.Clear(); trayHandles.Clear();
    };
    TrayState(state);
    tray.Visible = true;
  }

  // ready, working, listening, paused or teach. A red badge while Turbo is on
  static void TrayState(string next) {
    if (tray == null) return;
    if (next != trayState) trayFrame = 0;
    trayState = next;
    TrayText();
    TrayDraw();
    trayClock.Interval = TimeSpan.FromMilliseconds(next == "listening" ? 500 : 280);
    bool moves = TrayFrames(next) > 1;
    if (moves != trayClock.IsEnabled) { if (moves) trayClock.Start(); else trayClock.Stop(); }
  }
  static string TrayWords(string s) { // Windows allows 63 characters
    switch (s) {
      case "working": return "Sayso is working";
      case "listening": return "Sayso is listening";
      case "paused": return "Sayso is paused. Click to go on";
      case "teach": return "Sayso is showing you how. Your turn";
    }
    if (!hasKey) return "Sayso needs a key. Click to add it";
    if (Turbo) return "Turbo until " + turboUntil + ". Sayso won't ask you first";
    return "Sayso is running. " + (openKey < 0 ? "Click to open" : OpenNames[openKey] + " to open");
  }
  static void HideTray() { if (tray == null) return; tray.Visible = false; tray.Dispose(); }
  static void TrayText() {
    string t = TrayWords(trayState);
    if (tray != null && tray.Text != t) tray.Text = t;
  }
  // Said once, right after setup.
  static void TrayHello() {
    if (tray == null) return;
    tray.ShowBalloonTip(8000, "Sayso is running", "Its icon is near the clock. If you can't see it, click the ^ arrow there. You can drag it out to keep it in view.", Forms.ToolTipIcon.None);
  }

  static int TrayFrames(string s) { return s == "working" ? 6 : s == "listening" ? 2 : 1; }
  static void TrayDraw() {
    if (tray == null) return;
    int size = Forms.SystemInformation.SmallIconSize.Width, n = trayFrame % TrayFrames(trayState);
    string kind = trayState == "ready" && Turbo ? "turbo" : trayState, key = kind + n + "/" + size;
    D.Icon icon;
    if (!trayIcons.TryGetValue(key, out icon)) {
      if (kind == "ready") icon = new D.Icon(System.IO.Path.Combine(dir, "sayso.ico"), size, size);
      else using (var b = TrayPicture(kind, n, size)) {
        IntPtr h = b.GetHicon();
        trayHandles.Add(h); // Icon.FromHandle doesn't own it
        icon = D.Icon.FromHandle(h);
      }
      trayIcons[key] = icon;
    }
    if (tray.Icon != icon) tray.Icon = icon;
  }

  // The mascot of mascot.xaml, looking around, with a badge that says what is going on. Drawn large, then reduced.
  static D.Bitmap TrayPicture(string s, int frame, int size) {
    const int Big = 384;
    float u = Big / 48f;
    using (var big = new D.Bitmap(Big, Big, D.Imaging.PixelFormat.Format32bppPArgb)) {
      using (var g = D.Graphics.FromImage(big))
      using (var body = new D.Drawing2D.GraphicsPath()) {
        g.SmoothingMode = D.Drawing2D.SmoothingMode.AntiAlias;
        g.ScaleTransform(u, u);
        float[] p = { 25,4, 36.5f,4, 45,12.2f, 45,23, 45,33.8f, 36.5f,41.5f, 25,41.5f, 21.8f,41.5f, 19,41, 16.4f,39.9f, 13.2f,42.8f, 9,44.4f, 4.6f,43.9f,
          7.4f,41.2f, 8.6f,38, 8.1f,34.4f, 6.1f,31.2f, 5,27.3f, 5,23, 5,12.2f, 13.5f,4, 25,4 };
        var points = new D.PointF[p.Length / 2];
        for (int i = 0; i < points.Length; i++) points[i] = new D.PointF(p[2 * i], p[2 * i + 1]);
        body.AddBeziers(points);
        body.CloseFigure();
        using (var round = new D.Drawing2D.GraphicsPath()) {
          round.AddEllipse(-10, -14, 63, 63);
          using (var fill = new D.Drawing2D.PathGradientBrush(round)) {
            fill.CenterPoint = new D.PointF(19, 13);
            fill.InterpolationColors = new D.Drawing2D.ColorBlend {
              Colors = new[] { Hex("#F47B3E"), Hex("#FF9A4F"), Hex("#FFD071"), Hex("#FFF3C9") }, Positions = new[] { 0f, 0.14f, 0.58f, 1f } };
            g.FillPath(fill, body);
          }
        }
        // Working: looks left, ahead, right, ahead, and blinks once.
        float look = s == "teach" ? 3 : s == "working" ? new[] { -4f, -4f, 0f, 4f, 4f, 0f }[frame] : 0;
        bool shut = s == "working" && frame == 5 || s == "paused";
        float wide = size < 24 ? 6 : 5, tall = shut ? 3 : 11;
        using (var dark = new D.SolidBrush(Hex("#3B2114")))
          foreach (float x in new[] { 18f, 30f }) Pebble(g, dark, x + look - wide / 2, 20 - tall / 2, wide, tall);

        // The badge, cut free of the face so it reads on any taskbar.
        float r = 12, cx = 36, cy = 36;
        if (s == "working") r *= frame % 2 == 0 ? 1 : 0.82f;
        if (s == "listening") r *= frame == 0 ? 1 : 0.84f;
        g.CompositingMode = D.Drawing2D.CompositingMode.SourceCopy;
        using (var hole = new D.SolidBrush(D.Color.Transparent)) g.FillEllipse(hole, cx - r - 2.5f, cy - r - 2.5f, 2 * r + 5, 2 * r + 5);
        g.CompositingMode = D.Drawing2D.CompositingMode.SourceOver;
        using (var disc = new D.SolidBrush(Hex(s == "listening" ? "#FF3B6B" : s == "turbo" ? "#F0402F" : s == "paused" ? "#EDF3FC" : "#3D8BFF")))
          if (s != "paused") g.FillEllipse(disc, cx - r, cy - r, 2 * r, 2 * r);
          else using (var ring = new D.SolidBrush(Hex("#24344F"))) {
            g.FillEllipse(ring, cx - r, cy - r, 2 * r, 2 * r);
            foreach (float x in new[] { -1, 1 }) // on whole pixels, or they blur at this size
              if (size < 20) g.FillRectangle(disc, cx + x * 4.5f - 1.5f, cy - 6, 3, 12); else Pebble(g, disc, cx + x * 4 - 2, cy - 6, 4, 12);
          }
      }
      var small = new D.Bitmap(size, size, D.Imaging.PixelFormat.Format32bppArgb);
      using (var g = D.Graphics.FromImage(small)) {
        g.InterpolationMode = D.Drawing2D.InterpolationMode.HighQualityBicubic;
        g.PixelOffsetMode = D.Drawing2D.PixelOffsetMode.HighQuality;
        g.DrawImage(big, 0, 0, size, size);
      }
      return small;
    }
  }
  static D.Color Hex(string s) { return D.ColorTranslator.FromHtml(s); }
  static void Pebble(D.Graphics g, D.Brush b, float x, float y, float w, float h) {
    float d = Math.Min(w, h);
    using (var p = new D.Drawing2D.GraphicsPath()) {
      p.AddArc(x, y, d, d, 180, 90); p.AddArc(x + w - d, y, d, d, 270, 90);
      p.AddArc(x + w - d, y + h - d, d, d, 0, 90); p.AddArc(x, y + h - d, d, d, 90, 90);
      p.CloseFigure();
      g.FillPath(b, p);
    }
  }
}
