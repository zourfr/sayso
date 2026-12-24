// "Hey Sayso": Windows' own speech recognizer listens for these two words, on this PC, and only while the setting is on.
using System;
using System.Globalization;
using System.Linq;
using System.Speech.Recognition;

public static class Ear {
  const double Sure = 0.70;
  static readonly string[] Calls = { "hey say so", "hey sayso" };
  // What sounds close, so that the recognizer has something better to choose.
  static readonly string[] Others = { "hey", "say so", "hey so", "hey siri", "hey there", "hey google", "he said so", "they say so", "if you say so", "hey sis", "hey say", "hey sam", "okay so", "okay google", "say",
    "play say so", "a say so", "essay so", "essay", "they say", "day so", "okay say so", "hey say something", "hey say sorry", "hey stay so", "i say so", "hey see so", "and so", "so", "yes so", "hey sorry", "hey sarah", "hey guys so" };
  static SpeechRecognitionEngine engine;
  static readonly object turn = new object();
  static volatile bool wanted;

  static RecognizerInfo Which() {
    return SpeechRecognitionEngine.InstalledRecognizers().FirstOrDefault(r => r.Culture.TwoLetterISOLanguageName == "en");
  }
  // The engine with its words, for the microphone or, in the tests, for a sound file.
  public static SpeechRecognitionEngine Make(Action heard) {
    var info = Which();
    if (info == null) return null;
    var e = new SpeechRecognitionEngine(info);
    e.LoadGrammar(Words(Calls, info.Culture, "call"));
    e.LoadGrammar(Words(Others, info.Culture, "other"));
    e.EndSilenceTimeout = TimeSpan.FromMilliseconds(150);
    e.EndSilenceTimeoutAmbiguous = TimeSpan.FromMilliseconds(250);
    e.SpeechRecognized += (s, a) => { if (Meant(a.Result)) heard(); };
    return e;
  }
  static bool Meant(RecognitionResult r) { // "play say so" fits as a whole too, but its first word does not
    return r.Grammar.Name == "call" && r.Confidence >= Sure && r.Words[0].Confidence >= 0.4;
  }
  // Starting takes a moment, so it does not hold up the window. The newest wish counts.
  public static void Want(bool on, Action heard, Action<string> problem) {
    if (on == wanted) return;
    wanted = on;
    System.Threading.ThreadPool.QueueUserWorkItem(delegate {
      lock (turn) { string bad = Listen(wanted, heard); if (bad != "") { wanted = false; problem(bad); } }
    });
  }
  static Grammar Words(string[] words, CultureInfo language, string name) {
    return new Grammar(new GrammarBuilder(new Choices(words)) { Culture = language }) { Name = name };
  }
  // On and off again and again, as Sayso listens itself. "" or why it can't.
  static string Listen(bool on, Action heard) {
    try {
      if (!on) { if (engine != null) { var old = engine; engine = null; old.RecognizeAsyncCancel(); old.Dispose(); } return ""; }
      if (engine != null) return "";
      var e = Make(heard);
      if (e == null) return "Windows has no English speech recognizer on this PC. Add English under Windows Settings > Time & language > Speech.";
      e.SetInputToDefaultAudioDevice();
      e.RecognizeAsync(RecognizeMode.Multiple);
      engine = e;
      return "";
    } catch (Exception) { engine = null; return "I can't use the microphone for this. Check that one is plugged in."; }
  }
}
