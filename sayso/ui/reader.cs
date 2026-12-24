// Reads the buttons and fields of a window, and the Start menu. One request per line in, one JSON line out.
// A row is [name, role, x, y, w, h, password, focused, value, state], in physical pixels.
// "do HWND X Y click|type|over|up|down [TEXT]" acts on what the last look found there, without the mouse; TEXT is base64. ["ok"], or [] when the app
// has no way for that.
// "at X Y" answers [row] or [] for the control at that place; "held" then answers [value] of it while it is a text field.
// "page HWND N" and "sel HWND N" answer [text] or []: the window's document, or what is selected in it, N letters at most.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;

public static class Reader {
  // ---- Windows' own UI Automation (faster than the .NET wrapper, and with timeouts). Only the methods used here have
  // names; the others hold their place, because the order is what counts.
  [StructLayout(LayoutKind.Sequential)]
  struct Spot { public int X, Y; }
  [ComImport, Guid("34723aff-0c9d-49d0-9896-7ab52df8cd8a"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IAutomation {
    void a3(); void a4(); void a5(); void a6(); void a7(); void a8(); void a9();
    IElement ElementFromHandleBuildCache(IntPtr hwnd, ICache cache);
    IElement ElementFromPointBuildCache(Spot at, ICache cache);
    IElement GetFocusedElementBuildCache(ICache cache);
    void a13(); void a14(); void a15(); void a16(); void a17(); void a18(); void a19();
    ICache CreateCacheRequest();
    void a21(); void a22();
    ICondition CreatePropertyCondition(int property, object value);
    void a24();
    ICondition CreateAndCondition(ICondition a, ICondition b);
    void a26(); void a27();
    void a28();
    void a29(); void a30(); ICondition CreateNotCondition(ICondition c); void a32(); void a33(); void a34(); void a35(); void a36(); void a37(); void a38();
    void a39(); void a40(); void a41(); void a42(); void a43(); void a44(); void a45(); void a46(); void a47(); void a48();
    void a49(); void a50(); void a51(); void a52(); void a53(); void a54(); void a55(); void a56(); void a57();
    void a58(); void SetAutoSetFocus([MarshalAs(UnmanagedType.Bool)] bool on);
    void a60(); void SetConnectionTimeout(uint ms);
    void a62(); void SetTransactionTimeout(uint ms);
  }
  [ComImport, Guid("352ffba8-0973-437c-a61f-f64cafd81df9"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface ICondition { }
  [ComImport, Guid("b32a92b5-bc25-4078-9c08-d7ee95c48e03"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface ICache {
    void AddProperty(int property); void a4(); void a5(); void a6(); void SetTreeScope(int scope);
    void a8(); void SetTreeFilter(ICondition filter);
  }
  [ComImport, Guid("14314595-b4bc-4055-95f2-58f2e42c9855"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IElements { int Length(); IElement GetElement(int i); }
  [ComImport, Guid("d22108aa-8ac5-49a5-837b-37bbb3d7591e"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IElement {
    void a3(); void a4(); void a5(); void a6(); void a7();
    IElements FindAllBuildCache(int scope, ICondition condition, ICache cache);
    IElement BuildUpdatedCache(ICache cache);
    [return: MarshalAs(UnmanagedType.Struct)] object GetCurrentPropertyValue(int property);
    void a11();
    [return: MarshalAs(UnmanagedType.Struct)] object GetCachedPropertyValue(int property);
    void a13(); void a14(); void a15();
    [return: MarshalAs(UnmanagedType.IUnknown)] object GetCurrentPattern(int pattern);
    void a17(); void a18();
    IElements GetCachedChildren();
  }
  [ComImport, Guid("32eba289-3583-42c9-9c59-3b6d9a1e9b6a"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface ITextPattern { void a3(); void a4(); IRanges GetSelection(); void a6(); IRange DocumentRange(); }
  [ComImport, Guid("fb377fbe-8ea6-46d5-9c73-6499642d3059"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IInvoke { void Invoke(); }
  [ComImport, Guid("94cf8058-9b8d-4ab9-8bfd-4cd0a33c8c70"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IToggle { void Toggle(); }
  [ComImport, Guid("a8efa66a-0fda-421a-9194-38021f3578ea"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IChoose { void Select(); }
  [ComImport, Guid("619be086-1f4e-4ee4-bafa-210128738730"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IExpand { void Expand(); void Collapse(); int State(); }
  [ComImport, Guid("a94cd8b1-0844-4cd6-9d2d-640537ab39e9"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IValue { void SetValue([MarshalAs(UnmanagedType.BStr)] string to); [return: MarshalAs(UnmanagedType.BStr)] string Now(); [return: MarshalAs(UnmanagedType.Bool)] bool ReadOnly(); }
  [ComImport, Guid("88f4d42a-e881-459d-a77c-73bbbb7e02dc"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IScroll { void Scroll(int across, int down); }
  [ComImport, Guid("828055ad-355b-4435-86d5-3b51c14a9b1b"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface ILegacy { void Select(int flags); void DoDefaultAction(); }
  [ComImport, Guid("ce4ae76a-e717-4c98-81ea-47371d028eb6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IRanges { int Length(); IRange GetElement(int i); }
  [ComImport, Guid("a543cc6a-f4ae-494b-8239-c814481187a8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IRange {
    void a3(); void a4(); void a5(); void a6(); void a7(); void a8(); void a9(); void a10(); void a11();
    [return: MarshalAs(UnmanagedType.BStr)] string GetText(int most);
  }

  [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr v);
  [DllImport("user32.dll")] static extern IntPtr SetThreadDpiAwarenessContext(IntPtr v);
  [DllImport("user32.dll")] static extern bool IsHungAppWindow(IntPtr h);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);
  [DllImport("user32.dll")] static extern IntPtr GetWindow(IntPtr h, uint which);
  [DllImport("user32.dll")] static extern IntPtr GetTopWindow(IntPtr h);
  [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr h, int index);
  [DllImport("user32.dll")] static extern int GetSystemMetrics(int n);
  [DllImport("user32.dll")] static extern int GetWindowThreadProcessId(IntPtr h, out int pid);
  [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out Box r);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int max);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern IntPtr SendMessageTimeout(IntPtr h, int message, IntPtr w, StringBuilder l, int flags, int ms, out IntPtr result);
  delegate bool Visit(IntPtr h, IntPtr p);
  [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr h, Visit v, IntPtr p);
  [DllImport("dwmapi.dll")] static extern int DwmGetWindowAttribute(IntPtr h, int what, out Box r, int size);
  [DllImport("dwmapi.dll")] static extern int DwmGetWindowAttribute(IntPtr h, int what, out int v, int size);

  [StructLayout(LayoutKind.Sequential)]
  struct Box {
    public int L, T, R, B;
    public bool Empty { get { return R - L < 3 || B - T < 3; } }
    public Box And(Box o) { return new Box { L = Math.Max(L, o.L), T = Math.Max(T, o.T), R = Math.Min(R, o.R), B = Math.Min(B, o.B) }; }
    public bool Near(Box o) { return Math.Abs(L - o.L) < 4 && Math.Abs(T - o.T) < 4 && Math.Abs(R - o.R) < 4 && Math.Abs(B - o.B) < 4; }
    public bool Holds(Box o) { int x = (o.L + o.R) / 2, y = (o.T + o.B) / 2; return x >= L && x < R && y >= T && y < B; }
  }

  // ---- what is asked about every control
  const int Rectangle = 30001, Process = 30002, Kind = 30003, Name = 30005, AccessKey = 30007, Focus = 30008, Focusable = 30009,
    Enabled = 30010, Id = 30011, Help = 30013, LabeledBy = 30018, Password = 30019, Offscreen = 30022, Framework = 30024,
    CanInvoke = 30031, CanRange = 30033, CanToggle = 30041, Value = 30045, Number = 30047, Selection = 30059, Expanded = 30070, Selected = 30079,
    Toggled = 30086, LegacyName = 30092, Dialog = 30174;
  // Every one of these costs time for every control; the rest is asked only where it matters.
  static readonly int[] Cached = { Rectangle, Kind, Name, Focus, Enabled, Password, CanInvoke, Expanded, Selected, Toggled };
  static readonly Dictionary<int, string> Roles = new Dictionary<int, string> {
    { 50000, "Button" }, { 50002, "CheckBox" }, { 50003, "ComboBox" }, { 50004, "Edit" }, { 50005, "Hyperlink" }, { 50007, "ListItem" },
    { 50009, "Menu" }, { 50011, "MenuItem" }, { 50013, "RadioButton" }, { 50015, "Slider" }, { 50016, "Spinner" }, { 50019, "TabItem" },
    { 50024, "TreeItem" }, { 50029, "DataItem" }, { 50030, "Document" }, { 50031, "SplitButton" }, { 50035, "HeaderItem" } };
  // these count only when they can be clicked; the others only say where a control is
  static readonly Dictionary<int, string> Clickable = new Dictionary<int, string> {
    { 50006, "Image" }, { 50020, "Text" }, { 50025, "Custom" }, { 50026, "Group" }, { 50033, "Pane" } };
  const int ScrollBar = 50014, List = 50008, Tree = 50023, Grid = 50028, Table = 50036, Window_ = 50032;
  const int Most = 250, Limit = 2300; // rows, milliseconds

  static readonly HashSet<string> Loose = new HashSet<string> { "Image", "Text", "Custom", "Group", "Pane", "ListItem", "DataItem", "TreeItem", "Menu" };
  static readonly HashSet<string> Leaf = new HashSet<string> { "Button", "CheckBox", "RadioButton", "Edit", "Hyperlink", "Slider", "HeaderItem", "Text", "Image" };
  static readonly Regex Secret = new Regex(@"pass\s?-?_?(word|code|phrase|wort)|\b(pin|cvv|cvc|otp|ssn|iban)\b|secret|token|api.?key|security code|(card|account) ?(number|no\b)|recovery|kennwort|contrase|mot de passe",
    RegexOptions.IgnoreCase);
  static readonly Regex TypeName = new Regex(@"^[A-Za-z_]\w*(\.[A-Za-z_][\w+`]*){1,}(, .*)?$");
  static readonly string[] Vaults = { "1password", "bitwarden", "keepassxc", "keepass", "dashlane", "lastpass", "protonpass", "enpass", "nordpass" };

  class Node {
    public IElement E; public Node Up; public List<Node> Kids = new List<Node>();
    public int Kind, Order, Score; public string Role, Name = "", State = "", Value = ""; public Box At;
    public bool Known, Valued, Password, Focused, Popup, Chrome, Dialog, Off, Clicks;
  }

  static string Clean(string s) {
    if (string.IsNullOrEmpty(s)) return "";
    var b = new StringBuilder(); bool gap = false;
    foreach (char c in s) { // icon fonts put their pictures in the private use area: no name for anybody
      if (char.IsWhiteSpace(c) || char.IsControl(c) || (c >= '\uE000' && c <= '\uF8FF') || c == '\uFFFC') { gap = b.Length > 0; continue; }
      if (gap) b.Append(' ');
      gap = false; b.Append(c);
      if (b.Length >= 300) break;
    }
    return b.ToString();
  }
  // "btnOpenFile" and "refresh-button" say something; "button7", "PART_Grid" and "a3f9c2" do not.
  static string FromId(string id) {
    if (string.IsNullOrEmpty(id) || id.Length > 40 || id.StartsWith("PART_") || Regex.IsMatch(id, @"\d{3}|[{}:.]|^view_|^radix|^react")) return "";
    var words = Regex.Replace(Regex.Replace(id, @"([a-z0-9])([A-Z])", "$1 $2"), @"[^A-Za-z]+", " ").Trim().Split(' ')
      .Where(w => !Regex.IsMatch(w, @"^(btn|txt|cmd|cmb|chk|lbl|tb|cb|id|ui|button|control|element|item|text|box|field|image|icon|view|input)$", RegexOptions.IgnoreCase)).ToArray();
    return words.Any(w => w.Length > 2 && Regex.IsMatch(w, "[aeiouyAEIOUY]")) ? string.Join(" ", words).ToLowerInvariant() : "";
  }
  static object Now(IElement e, int p) { try { return e.GetCurrentPropertyValue(p); } catch { return null; } }
  static object Ask(IElement e, int p) { try { return e.GetCachedPropertyValue(p); } catch { return null; } }
  static bool Is(IElement e, int p) { return Ask(e, p) as bool? == true; }

  // ---- one look at one window. A worker fills it; whoever waits may take what is there when time is up.
  class Look {
    readonly IAutomation ui; readonly IntPtr hwnd; readonly Stopwatch clock = Stopwatch.StartNew();
    readonly List<Node> nodes = new List<Node>(); // locked while it grows
    readonly HashSet<int> pids = new HashSet<int>(); ICache tree, near, one, words; bool web; readonly Box screen; readonly bool quiet;
    public readonly ManualResetEvent Done = new ManualResetEvent(false);
    public volatile List<Node> Best; public volatile string InList;
    // A list with a thousand live rows keeps its app busy long after we gave up on it, and the next look would get nothing.
    public static readonly Dictionary<string, DateTime> Slow = new Dictionary<string, DateTime>();
    public bool Nothing { get { lock (nodes) return nodes.Count == 0; } }
    int Left { get { return Limit - (int)clock.ElapsedMilliseconds; } }

    public Look(IAutomation a, IntPtr h) {
      ui = a; hwnd = h;
      int left = GetSystemMetrics(76), top = GetSystemMetrics(77); // all displays together; may start below zero
      screen = new Box { L = left, T = top, R = left + GetSystemMetrics(78), B = top + GetSystemMetrics(79) };
      int pid; GetWindowThreadProcessId(h, out pid); pids.Add(pid);
      try { using (var p = System.Diagnostics.Process.GetProcessById(pid)) quiet = Vaults.Any(v => p.ProcessName.ToLowerInvariant().Contains(v)); } catch { }
    }
    ICache Cache(int scope, bool text, params int[] ask) {
      var c = ui.CreateCacheRequest(); ICondition shown = ui.CreatePropertyCondition(Offscreen, false);
      foreach (int p in ask) try { c.AddProperty(p); } catch { } // an older Windows may not know one
      if (!text) shown = ui.CreateAndCondition(shown, ui.CreateNotCondition(ui.CreatePropertyCondition(Kind, 50020)));
      c.SetTreeScope(scope); c.SetTreeFilter(shown);
      return c;
    }

    static string ClassOf(IntPtr h) { var s = new StringBuilder(100); GetClassName(h, s, 100); return s.ToString(); }
    Box Frame(IntPtr h) {
      Box b;
      if (DwmGetWindowAttribute(h, 9, out b, 16) != 0 || b.Empty) GetWindowRect(h, out b); // without the invisible resize border
      return b.And(screen);
    }
    // Menus, lists and other small windows of the same program that lie above this one.
    List<IntPtr> Popups() {
      var found = new List<IntPtr>(); int n = 0;
      for (var h = GetTopWindow(IntPtr.Zero); h != IntPtr.Zero && h != hwnd && n++ < 2000; h = GetWindow(h, 2)) {
        int pid, cloaked; if (!IsWindowVisible(h)) continue;
        GetWindowThreadProcessId(h, out pid); if (!pids.Contains(pid)) continue;
        int style = GetWindowLong(h, -16), extra = GetWindowLong(h, -20); string name = ClassOf(h);
        bool owned = GetWindow(h, 4) == hwnd, menu = name == "#32768";
        if ((extra & 0x20) != 0 || name.StartsWith("tooltips_class") || (!menu && !owned && ((style & 0xC00000) == 0xC00000 || style >= 0))) continue;
        if (DwmGetWindowAttribute(h, 14, out cloaked, 4) == 0 && cloaked != 0 || Frame(h).Empty) continue;
        found.Add(h);
      }
      return found;
    }

    Node Make(IElement e, Node up, bool popup) {
      var n = new Node { E = e, Up = up, Popup = popup, Kind = Ask(e, Kind) as int? ?? 0, Name = Clean(Ask(e, Name) as string) };
      var r = Ask(e, Rectangle) as double[];
      if (r != null && r.Length == 4 && r.All(v => Math.Abs(v) < 1e6)) n.At = new Box { L = (int)r[0], T = (int)r[1], R = (int)(r[0] + r[2]), B = (int)(r[1] + r[3]) };
      n.Password = Is(e, Password); n.Focused = Is(e, Focus); n.Off = !Is(e, Enabled); n.Clicks = Is(e, CanInvoke);
      n.Chrome = web; n.Dialog = up != null && (n.Kind == Window_ || web && Is(e, Dialog));
      if (!Roles.TryGetValue(n.Kind, out n.Role) && (!(n.Clicks || n.Focused && Now(e, Focusable) as bool? == true) || !Clickable.TryGetValue(n.Kind, out n.Role))) n.Role = null;
      if (n.Role == null) return n;
      if (TypeName.IsMatch(n.Name) && n.Role != "Edit" && !n.Name.Contains("www.") && Regex.IsMatch(n.Name, @"^System\.|\.[A-Z]\w*$") && n.Role != "Hyperlink" && !n.Chrome) n.Name = "";
      var state = new List<string>();
      int t = Ask(e, Toggled) as int? ?? 2; // two is also the answer of what has no such state
      if (t < 2 || n.Kind == 50002 && Now(e, CanToggle) as bool? == true) { state.Add(t == 1 ? "on" : t == 0 ? "off" : "partly on"); }
      if (Is(e, Selected)) state.Add("selected");
      int x = Ask(e, Expanded) as int? ?? 3; if (x < 3) state.Add(x == 0 ? "collapsed" : "expanded");
      n.State = string.Join(" ", state);
      return n;
    }
    static IEnumerable<IElement> Kids(IElement e) {
      IElements k = null; int n = 0;
      try { k = e.GetCachedChildren(); if (k != null) n = k.Length(); } catch { }
      for (int i = 0; i < n; i++) yield return k.GetElement(i);
    }
    static void Grow(IElement e, Node n, bool popup, List<Node> into, Look look) {
      into.Add(n);
      foreach (var k in Kids(e)) { var c = look.Make(k, n, popup); n.Kids.Add(c); Grow(k, c, popup, into, look); }
    }

    // The top level first, then each part of it. Long lists come after everything else is finished, so they can never cost the rest.
    readonly List<Action> late = new List<Action>();
    void Read(IntPtr h, bool popup) {
      var e = ui.ElementFromHandleBuildCache(h, near); var root = Make(e, null, popup); root.Role = null;
      var parts = new List<KeyValuePair<Node, IElement>>(); var first = new List<Node> { root };
      foreach (var k in Kids(e)) {
        var n = Make(k, root, popup); n.Order = parts.Count + 1; root.Kids.Add(n); first.Add(n); parts.Add(new KeyValuePair<Node, IElement>(n, k));
      }
      int start; lock (nodes) { start = nodes.Count; nodes.AddRange(first); }
      parts.RemoveAll(p => p.Key.Role != null && Leaf.Contains(p.Key.Role) && p.Key.Name != "" || p.Key.Kind == ScrollBar || p.Key.Kind == 50020);
      if (parts.Count > 40) { // too many trips: all in one
        var all = new List<Node>(); var whole = ui.ElementFromHandleBuildCache(h, tree); var top = Make(whole, null, popup); top.Role = null;
        Grow(whole, top, popup, all, this);
        lock (nodes) { nodes.RemoveRange(start, first.Count); nodes.AddRange(all); }
        return;
      }
      foreach (var p in parts) {
        var part = p; string key = hwnd + "," + p.Key.Kind + "," + p.Key.Order;
        Action read = delegate {
          DateTime when; lock (Slow) if (Slow.TryGetValue(key, out when) && DateTime.UtcNow < when) return;
          InList = key; Part(root, part.Key, part.Value); InList = null;
        };
        if (p.Key.Kind == List || p.Key.Kind == Tree || p.Key.Kind == Grid || p.Key.Kind == Table || p.Key.Kind == 50030) late.Add(read); else read();
      }
    }
    void Part(Node root, Node old, IElement e) {
      if (Left < 50) return;
      try {
        var some = new List<Node>(); var full = e.BuildUpdatedCache(tree); var n = Make(full, root, root.Popup); n.Order = old.Order;
        Grow(full, n, root.Popup, some, this);
        lock (nodes) { nodes[nodes.IndexOf(old)] = n; root.Kids[root.Kids.IndexOf(old)] = n; some.RemoveAt(0); nodes.AddRange(some); }
      } catch (Exception) { } // it went away, or did not answer in time
    }

    // Browsers and apps made with one build their list of controls only after somebody asked for it.
    static readonly Dictionary<IntPtr, DateTime> Empty = new Dictionary<IntPtr, DateTime>();
    bool Asleep() {
      lock (nodes) return !nodes.Any(n => !n.Popup && (n.Kind == 50030 ? n.Name != "" : n.Role != null && Above(n).Any(u => u.Kind == 50030)));
    }
    // Every process with a part in this window, and whether it shows a web page.
    void Family() {
      web = Regex.IsMatch(ClassOf(hwnd), "^(Chrome_WidgetWin|Mozilla)");
      EnumChildWindows(hwnd, delegate(IntPtr c, IntPtr p) {
        int pid; GetWindowThreadProcessId(c, out pid); pids.Add(pid);
        if (IsWindowVisible(c) && ClassOf(c).StartsWith("Chrome_RenderWidget")) web = true;
        return true;
      }, IntPtr.Zero);
    }
    public void Work() {
      try {
        SetThreadDpiAwarenessContext(new IntPtr(-4));
        Family();
        var ask = web ? Cached.Concat(new[] { Dialog }).ToArray() : Cached;
        tree = Cache(7, !web, ask); near = Cache(3, true, ask); one = Cache(1, true, ask); words = Cache(7, true, Kind, Name);
        foreach (var h in Popups()) try { Read(h, true); } catch (Exception) { }
        Read(hwnd, false); if (web) Late();
        DateTime when; lock (Empty) if (web && Empty.TryGetValue(hwnd, out when) && DateTime.UtcNow - when < TimeSpan.FromSeconds(20)) web = false;
        if (web && Asleep()) {
          while (Asleep() && clock.ElapsedMilliseconds < 1500) {
            Thread.Sleep(100);
            lock (nodes) nodes.RemoveAll(n => !n.Popup);
            Read(hwnd, false); Late();
          }
          if (Asleep()) lock (Empty) Empty[hwnd] = DateTime.UtcNow; // a page without anything: do not wait again
        }
        FindFocus(); Finish();
        if (late.Count > 0) { Late(); Finish(); }
      } catch (Exception) { } finally { Done.Set(); }
    }

    public IEnumerable<IScroll> Scrolls(int x, int y) { // what scrolls there, the innermost first
      List<Node> all; lock (nodes) all = nodes.Where(n => x >= n.At.L && x < n.At.R && y >= n.At.T && y < n.At.B).OrderBy(n => (long)(n.At.R - n.At.L) * (n.At.B - n.At.T)).ToList();
      foreach (var n in all) if (Now(n.E, 30034) as bool? == true && Now(n.E, 30058) as bool? == true) { var s = By<IScroll>(n.E, 10004); if (s != null) yield return s; }
    }
    void Late() { var todo = late.ToList(); late.Clear(); foreach (var read in todo) read(); }
    void Finish() { Best = Pick(); Details(); Best = Pick(); Values(Best); }

    void FindFocus() {
      lock (nodes) if (nodes.Any(n => n.Focused && n.Role != null)) return;
      try {
        var n = Make(ui.GetFocusedElementBuildCache(one), null, false);
        if (n.Role == null || n.Role == "Pane" || n.At.Empty || !pids.Contains(Now(n.E, Process) as int? ?? 0) || !Frame(hwnd).Holds(n.At)) return;
        lock (nodes) {
          var same = nodes.FirstOrDefault(o => o.Kind == n.Kind && o.Name == n.Name && o.At.Near(n.At));
          if (same != null) { same.Focused = true; same.Role = n.Role; } else { n.Focused = true; nodes.Add(n); }
        }
      } catch (Exception) { }
    }

    // ---- the words of the window: the text of its main document, or what is selected there
    public volatile string Found = "";
    public void Text(bool selected, int most) {
      try {
        SetThreadDpiAwarenessContext(new IntPtr(-4));
        if (quiet) return;
        Family();
        var cache = ui.CreateCacheRequest(); cache.AddProperty(Rectangle);
        while (true) {
          bool awake = false;
          if (selected) try {
            var f = ui.GetFocusedElementBuildCache(cache);
            if (pids.Contains(Now(f, Process) as int? ?? 0) && Frame(hwnd).Holds(Place(f)) && Now(f, Password) as bool? == false) Found = Chosen(f, most);
          } catch (Exception) { }
          foreach (var d in Documents(cache)) {
            var t = Pattern(d);
            if (t == null) { if (Found.Trim() == "") Found = Field(d, selected, most); continue; }
            try {
              if (selected) { awake |= t.DocumentRange().GetText(1) != ""; if (Found.Trim() == "") Found = Chosen(d, most); }
              else { string all = t.DocumentRange().GetText(most) ?? ""; if (all.Trim().Length > Found.Trim().Length) Found = all; }
            } catch (Exception) { }
          }
          if (Found.Trim() != "" || !web || awake || clock.ElapsedMilliseconds > 2000) break;
          Thread.Sleep(100); // a browser that was not asked before
        }
      } catch (Exception) { } finally { Done.Set(); }
    }
    static Box Place(IElement e) {
      var r = Ask(e, Rectangle) as double[];
      if (r == null || r.Length != 4 || !r.All(v => Math.Abs(v) < 1e6)) return new Box();
      return new Box { L = (int)r[0], T = (int)r[1], R = (int)(r[0] + r[2]), B = (int)(r[1] + r[3]) };
    }
    // The documents in sight, the largest first. Without one, a text field that fills much of the window (old Notepad).
    List<IElement> Documents(ICache cache) {
      var root = ui.ElementFromHandleBuildCache(hwnd, cache); Box frame = Frame(hwnd);
      foreach (int kind in new[] { 50030, 50004 }) {
        var want = ui.CreateAndCondition(ui.CreatePropertyCondition(Kind, kind),
          ui.CreateAndCondition(ui.CreatePropertyCondition(Offscreen, false), ui.CreatePropertyCondition(Password, false)));
        var all = root.FindAllBuildCache(5, want, cache); // this element and everything in it
        var found = new List<KeyValuePair<long, IElement>>();
        for (int i = 0, n = all == null ? 0 : all.Length(); i < n; i++) {
          var e = all.GetElement(i); Box b = Place(e).And(frame);
          long area = b.Empty ? 0 : (long)(b.R - b.L) * (b.B - b.T);
          if (area > 0 && (kind == 50030 || area * 4 >= (long)(frame.R - frame.L) * (frame.B - frame.T))) found.Add(new KeyValuePair<long, IElement>(area, e));
        }
        if (found.Count > 0) return found.OrderByDescending(p => p.Key).Take(4).Select(p => p.Value).ToList();
      }
      return new List<IElement>();
    }
    static ITextPattern Pattern(IElement e) { try { return e.GetCurrentPattern(10014) as ITextPattern; } catch (Exception) { return null; } }
    static string Chosen(IElement e, int most) {
      var s = new StringBuilder(); var t = Pattern(e);
      if (t != null) try {
        var all = t.GetSelection();
        for (int i = 0; all != null && i < all.Length() && s.Length < most; i++) {
          string one = all.GetElement(i).GetText(most - s.Length);
          if (!string.IsNullOrEmpty(one)) { if (s.Length > 0) s.Append('\n'); s.Append(one); }
        }
      } catch (Exception) { }
      return s.ToString();
    }

    // A plain Win32 text field has no TextPattern, so its window is asked.
    public static string Field(IElement e, bool selected, int most) {
      var h = new IntPtr(Now(e, 30020) as int? ?? 0);
      if (ClassOf(h).IndexOf("edit", StringComparison.OrdinalIgnoreCase) < 0 || (GetWindowLong(h, -16) & 0x20) != 0) return ""; // 0x20: a password
      var s = new StringBuilder(65536); IntPtr sel;
      if (SendMessageTimeout(h, 0xD, new IntPtr(s.Capacity), s, 2, 500, out sel) == IntPtr.Zero) return ""; // WM_GETTEXT
      string all = s.ToString();
      if (selected) {
        if (SendMessageTimeout(h, 0xB0, IntPtr.Zero, null, 2, 500, out sel) == IntPtr.Zero) return ""; // EM_GETSEL
        int from = (int)(sel.ToInt64() & 0xFFFF), to = (int)((sel.ToInt64() >> 16) & 0xFFFF);
        all = from < to && to <= all.Length ? all.Substring(from, to - from) : "";
      }
      return all.Length > most ? all.Substring(0, most) : all;
    }

    static void Words(Node n, List<string> into) {
      foreach (var k in n.Kids) {
        if (into.Count > 3) return;
        if ((k.Kind == 50020 || k.Kind == 50006) && k.Name != "") into.Add(k.Name);
        else if (k.Role == null || Clickable.ContainsKey(k.Kind)) Words(k, into);
      }
    }
    static string ByWords(Node n) {
      if (n.Role == "Edit" || n.Role == "ComboBox" || n.Role == "Document" || n.Role == "Slider" || n.Role == "Spinner" || n.Role == "Menu" || n.Password) return "";
      var w = new List<string>(); Words(n, w); return Clean(string.Join(" ", w.Distinct()));
    }
    int asked, valued;
    void Details() {
      List<Node> all; lock (nodes) all = nodes.Where(n => n.Role != null && !n.At.Empty && !n.Off && !n.Known).ToList();
      foreach (var n in all) {
        n.Known = true;
        if (Loose.Contains(n.Role) && n.Name != "" && n.Up != null && n.Up.Kids.Count(k => k.Name == n.Name && k.Kind == n.Kind) > 1) {
          string own = ByWords(n); if (own != "") n.Name = own; // entries that all carry the name of their class
        }
        if (n.Name != "") continue;
        n.Name = ByWords(n);
        if (n.Name != "" || n.Role == "Document" || n.Role == "Menu" || asked > 40 || Left < 600) continue;
        asked++;
        if (web && Loose.Contains(n.Role)) try { // here the text was left out, for speed
          var top = new Node { Kind = n.Kind, Role = n.Role }; Spell(n.E.BuildUpdatedCache(words), top); n.Name = ByWords(top);
        } catch (Exception) { }
        if (n.Name == "") n.Name = Clean(Now(n.E, Help) as string);
        if (n.Name == "") { var by = Now(n.E, LabeledBy) as IElement; if (by != null) n.Name = Clean(Now(by, Name) as string); }
        if (n.Name == "") n.Name = Clean(Now(n.E, LegacyName) as string);
        if (TypeName.IsMatch(n.Name)) n.Name = "";
        if (n.Name == "") n.Name = FromId(Now(n.E, Id) as string);
        string key = n.Name == "" ? Clean(Now(n.E, AccessKey) as string) : "";
        if (key != "") n.Name = "key " + key;
      }
    }
    static void Spell(IElement e, Node n) {
      foreach (var k in Kids(e)) { var c = new Node { Up = n, Kind = Ask(k, Kind) as int? ?? 0, Name = Clean(Ask(k, Name) as string) }; Roles.TryGetValue(c.Kind, out c.Role); n.Kids.Add(c); Spell(k, c); }
    }
    // Asked one by one, so that what is in a password field never even reaches this process.
    void Values(List<Node> rows) {
      foreach (var n in rows) {
        bool number = n.Role == "Slider" || n.Role == "Spinner";
        if (n.Role != "Edit" && n.Role != "ComboBox" && !number || n.Valued || n.Password || quiet || valued > 40 || Left < 200) continue;
        valued++; n.Valued = true;
        if (Secret.IsMatch(n.Name) || Secret.IsMatch(Now(n.E, Id) as string ?? "")) continue;
        string v = "";
        if (number && Now(n.E, CanRange) as bool? == true) v = Convert.ToString(Now(n.E, Number), System.Globalization.CultureInfo.InvariantCulture);
        if (v == "") v = Clean(Now(n.E, Value) as string);
        if (v == "" && n.Role == "ComboBox") {
          var chosen = Now(n.E, Selection) as IElements; // what is chosen, or else the words it shows
          if (chosen != null) try { if (chosen.Length() > 0) v = Clean(Now(chosen.GetElement(0), Name) as string); } catch (Exception) { }
        }
        if (v == "" && n.Role == "ComboBox") { var w = new List<string>(); Words(n, w); v = w.FirstOrDefault() ?? ""; }
        if (Now(n.E, Password) as bool? != false) { n.Password = true; continue; } // it may have changed since
        n.Value = v.Length > 60 ? v.Substring(0, 60) + "\u2026" : v;
      }
    }

    static IEnumerable<Node> Above(Node n) { for (var u = n.Up; u != null; u = u.Up) yield return u; }
    static void Number_(Node n, ref int i) { n.Order = i++; foreach (var k in n.Kids) Number_(k, ref i); }

    public List<Node> Pick() {
      List<Node> all; lock (nodes) { all = nodes.ToList(); int i = 0; foreach (var n in all.Where(n => n.Up == null)) Number_(n, ref i); }
      Box frame = Frame(hwnd); var keep = new HashSet<Node>(); var boxes = new Dictionary<Node, Box>(); var names = new Dictionary<string, List<Node>>();
      foreach (var n in all.Where(n => n.Role != null && !n.Off).OrderBy(n => n.Popup ? 0 : 1).ThenBy(n => n.Order)) {
        var at = n.At.And(n.Popup ? screen : frame);
        bool drop = at.Empty;
        foreach (var u in Above(n)) {
          if (u.Kind == ScrollBar) drop = true;
          if (n.Chrome || u.At.Empty || u.Kind != List && u.Kind != Tree && u.Kind != Grid && u.Kind != 50030) continue;
          at = at.And(u.At); if (at.Empty) drop = true; // scrolled out of its list, or half: then the visible half counts
        }
        if (drop) continue;
        if (n.Name == "" && Loose.Contains(n.Role) && !n.Focused) continue;
        boxes[n] = at;
        string key = n.Role + "\n" + n.Name; List<Node> like;
        if (!names.TryGetValue(key, out like)) names[key] = like = new List<Node>();
        var twin = like.FirstOrDefault(o => keep.Contains(o) && boxes[o].Near(at));
        if (twin != null) { twin.Focused |= n.Focused; twin.Password |= n.Password; continue; }
        bool hidden = false;
        foreach (var u in Above(n)) {
          if (!keep.Contains(u)) continue;
          bool solid = !Loose.Contains(u.Role) && u.Role != "Document";
          if (Clickable.ContainsKey(n.Kind) && !n.Focused && (solid || u.Name == n.Name || Clickable.ContainsKey(u.Kind) && boxes[u].Near(at))) { hidden = true; break; }
          if (u.Name != n.Name || n.Name == "" || u.Role == "Document" || n.Role == "Document") continue;
          if (!solid && !Loose.Contains(n.Role)) { // a list entry around the link that is the same thing
            n.Focused |= u.Focused; if (n.State == "") n.State = u.State; keep.Remove(u); continue;
          }
          u.Focused |= n.Focused; u.Password |= n.Password; if (u.State == "") u.State = n.State; hidden = true; break;
        }
        if (hidden) continue;
        keep.Add(n); like.Add(n);
      }
      foreach (var m in keep.Where(n => n.Role == "Document" && n.Name == "").ToList()) if (keep.Any(n => n != m && n.Role == "Document" && boxes[n].Near(boxes[m]))) keep.Remove(m);
      foreach (var m in keep.Where(n => n.Role == "Menu").ToList()) if (keep.Any(n => n != m && Above(n).Contains(m))) keep.Remove(m);
      foreach (var group in keep.Where(n => n.Popup).GroupBy(n => Above(n).LastOrDefault() ?? n).ToList()) { // what lies under an open menu cannot be clicked
        var b = new Box { L = group.Min(n => boxes[n].L), T = group.Min(n => boxes[n].T), R = group.Max(n => boxes[n].R), B = group.Max(n => boxes[n].B) };
        keep.RemoveWhere(n => !n.Popup && !n.Focused && b.Holds(boxes[n]));
      }
      var crowd = new Dictionary<string, int>();
      foreach (var n in keep.OrderBy(n => n.Order)) {
        bool inside = false, dialog = false;
        foreach (var u in Above(n)) { inside |= u.Kind == List || u.Kind == Tree || u.Kind == Grid || u.Kind == Table || u.Kind == 50030; dialog |= u.Dialog; }
        bool light = n.Role == "Hyperlink" || Loose.Contains(n.Role) || n.Role == "HeaderItem";
        n.Score = n.Focused ? 200 : (n.Popup ? 100 : dialog ? 85 : !inside ? 70 : light ? 40 : 60) + (n.State.Contains("selected") ? 10 : 0) - (n.Name == "" ? 30 : 0);
        string key = n.Role + (n.Up == null ? 0 : n.Up.Order) + "," + (n.At.R - n.At.L) / 9 + "," + (n.At.B - n.At.T) / 9; int c; crowd.TryGetValue(key, out c);
        crowd[key] = c + 1; if (c >= 60) n.Score -= 35; // the 61st of the same kind matters less than what comes after them
      }
      var best = keep.OrderByDescending(n => n.Score).ThenBy(n => n.Order).Take(Most).OrderBy(n => n.Popup ? 0 : 1).ThenBy(n => n.Order).ToList();
      foreach (var n in best) n.At = boxes[n];
      return best;
    }
  }

  static IAutomation ui;
  // A look at this window, or null when there is nothing to see.
  static Look At(IntPtr h) {
    if (!IsWindowVisible(h) || IsIconic(h) || IsHungAppWindow(h)) return null;
    Open();
    return new Look(ui, h);
  }
  static void Open() {
    if (ui == null) {
      ui = (IAutomation)Activator.CreateInstance(Type.GetTypeFromCLSID(new Guid("e22ad333-b25f-460c-83d0-0581107395c9")));
      try { ui.SetAutoSetFocus(false); ui.SetConnectionTimeout(1500); ui.SetTransactionTimeout(3200); } catch (Exception) { }
    }
  }
  // ---- one control, at a place, while the user is being watched
  static IElement held;
  static string Held(IElement e) { // what a text field holds; never a password
    if (e == null || Now(e, Password) as bool? != false) return "";
    try {
      var v = By<IValue>(e, 10002); if (v != null) { string s = v.Now() ?? ""; return s.Length > 4000 ? s.Substring(0, 4000) : s; }
      var t = By<ITextPattern>(e, 10014); if (t != null) return t.DocumentRange().GetText(4000) ?? "";
      return Look.Field(e, false, 4000);
    } catch (Exception) { return ""; }
  }
  static List<object[]> Spotted(int x, int y) {
    var rows = new List<object[]>(); IElement found = null; held = null;
    var worker = new Thread(delegate() {
      try {
        Open();
        var e = ui.ElementFromPointBuildCache(new Spot { X = x, Y = y }, ui.CreateCacheRequest());
        if (e == null) return;
        int kind = Now(e, Kind) as int? ?? 0; string role;
        if (!Roles.TryGetValue(kind, out role) && !Clickable.TryGetValue(kind, out role)) role = "";
        bool password = Now(e, Password) as bool? != false, field = kind == 50003 || kind == 50004 || kind == 50030;
        var r = Now(e, Rectangle) as double[]; if (r == null || r.Length != 4 || !r.All(v => Math.Abs(v) < 1e6)) r = new double[4];
        var row = new object[] { Clean(Now(e, Name) as string), role, (int)r[0], (int)r[1], (int)r[2], (int)r[3], password, false, field && !password ? Held(e) : "", "" };
        if (field && !password) found = e;
        lock (rows) rows.Add(row);
      } catch (Exception) { }
    }) { IsBackground = true };
    worker.Start();
    if (!worker.Join(1500)) { ui = null; return new List<object[]>(); }
    held = found;
    return rows;
  }
  static string[] Holding() {
    var e = held; string value = "";
    if (e == null) return new string[0];
    var worker = new Thread(() => value = Held(e)) { IsBackground = true };
    worker.Start();
    return worker.Join(1000) && value != "" ? new[] { value } : new string[0];
  }
  static string[] Text(long handle, bool selected, int most) {
    var look = At(new IntPtr(handle));
    if (look == null) return new string[0];
    new Thread(() => look.Text(selected, most)) { IsBackground = true }.Start();
    if (!look.Done.WaitOne(3500)) ui = null; // winio.Controls gives up after four seconds
    string found = look.Found;
    return found == "" ? new string[0] : new[] { found };
  }
  // ---- acting without the mouse, on what the last look at that window found
  static Look seen; static long seenOf;
  static T By<T>(IElement e, int pattern) where T : class { try { return e.GetCurrentPattern(pattern) as T; } catch (Exception) { return null; } }
  static string[] Act(long handle, int x, int y, string what, string text) {
    if (seen == null || seenOf != handle) return new string[0];
    var hits = (seen.Best ?? seen.Pick()).Where(n => x >= n.At.L && x < n.At.R && y >= n.At.T && y < n.At.B).OrderBy(n => (long)(n.At.R - n.At.L) * (n.At.B - n.At.T)).ToList();
    if (what != "up" && what != "down") hits = hits.Take(1).ToList();
    bool did = false;
    var worker = new Thread(delegate() { // a button that opens a dialog may not answer before that is closed
      if (what == "up" || what == "down") { did = seen.Scrolls(x, y).Any(s => { try { s.Scroll(2, what == "up" ? 0 : 3); return true; } catch (Exception) { return false; } }); return; }
      foreach (var n in hits) did = !n.Off && !n.Password && (what == "click" ? Press(n) : Write(n, text, what == "over"));
    }) { IsBackground = true };
    worker.Start();
    return worker.Join(1500) ? did ? new[] { "ok" } : new string[0] : what == "click" ? new[] { "ok" } : new string[0];
  }
  static bool Press(Node n) {
    if (n.Role == "Edit" || n.Role == "Document") return true; // nothing to press: what is typed next goes there
    var e = n.E;
    try {
      var press = By<IInvoke>(e, 10000); if (press != null) { press.Invoke(); return true; }
      var toggle = By<IToggle>(e, 10015); if (toggle != null) { toggle.Toggle(); return true; }
      var choose = By<IChoose>(e, 10010); if (choose != null) { choose.Select(); return true; }
      var open = By<IExpand>(e, 10005); if (open != null) { if (open.State() == 0) open.Expand(); else open.Collapse(); return true; }
      var old = By<ILegacy>(e, 10018); if (old != null && (Now(e, 30100) as string ?? "") != "") { old.DoDefaultAction(); return true; }
    } catch (Exception) { }
    return false;
  }
  static bool Write(Node n, string text, bool over) {
    var v = By<IValue>(n.E, 10002);
    try {
      if (v == null || v.ReadOnly()) return false;
      string want = (over ? "" : v.Now() ?? "") + text;
      v.SetValue(want);
      return (v.Now() ?? "").Replace("\r", "").Replace("\n", "") == want.Replace("\r", "").Replace("\n", ""); // some say yes and do nothing
    } catch (Exception) { return false; }
  }

  static List<object[]> Window(long handle) {
    var h = new IntPtr(handle); var rows = new List<object[]>();
    var look = At(h);
    seen = look; seenOf = handle;
    if (look == null) return rows;
    new Thread(look.Work) { IsBackground = true }.Start();
    // Nothing at all yet helps nobody, so then a busy app gets one second more. winio.Controls gives up after four.
    if (!look.Done.WaitOne(Limit) && !(look.Nothing && look.Done.WaitOne(1000))) {
      ui = null; // that one may be stuck: the next look gets a fresh one
      string list = look.InList; if (list != null) lock (Look.Slow) Look.Slow[list] = DateTime.UtcNow.AddSeconds(60);
    }
    foreach (var n in look.Best ?? look.Pick())
      rows.Add(new object[] { n.Name, n.Role, n.At.L, n.At.T, n.At.R - n.At.L, n.At.B - n.At.T, n.Password, n.Focused, n.Password ? "" : n.Value, n.State });
    return rows;
  }
  static List<object[]> Apps() {
    var rows = new List<object[]>();
    dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("Shell.Application"));
    foreach (dynamic item in shell.NameSpace("shell:AppsFolder").Items()) rows.Add(new object[] { (string)item.Name, (string)item.Path });
    return rows;
  }
  public static void Run() {
    SetProcessDpiAwarenessContext(new IntPtr(-4));
    SetThreadDpiAwarenessContext(new IntPtr(-4)); // from source this is PowerShell, which has already chosen for its process
    var json = new System.Web.Script.Serialization.JavaScriptSerializer { MaxJsonLength = int.MaxValue };
    var input = new System.IO.StreamReader(Console.OpenStandardInput(), new UTF8Encoding(false));
    var output = new System.IO.StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false)) { AutoFlush = true };
    string line;
    while ((line = input.ReadLine()) != null) {
      object rows; var ask = line.Split(' ');
      try {
        rows = ask[0] == "do" ? Act(long.Parse(ask[1]), int.Parse(ask[2]), int.Parse(ask[3]), ask[4], ask.Length > 5 ? Encoding.UTF8.GetString(Convert.FromBase64String(ask[5])) : "")
          : ask[0] == "at" ? Spotted(int.Parse(ask[1]), int.Parse(ask[2])) : line == "held" ? Holding()
          : ask.Length == 3 ? (object)Text(long.Parse(ask[1]), ask[0] == "sel", int.Parse(ask[2]))
          : line == "apps" ? Apps() : Window(long.Parse(line));
      } catch { rows = new List<object[]>(); }
      output.WriteLine(json.Serialize(rows));
    }
  }
}
