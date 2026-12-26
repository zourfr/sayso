# Changelog

Newest first.

## 1.4.1

- Choose the model for each connector: open one in Settings > Connectors and press **Model**. The list fills itself and has only
  models you can use. Google's and Groq's are each tried with one word first, because they also list models that a free key can't
  use. For the others, only the one you pick is tried.
- **Automatic** stays the default and shows which model it uses now.
- A chosen ChatGPT or paid model is asked alone, so a bigger one never steps in. When it's busy, your next connector does.
- ChatGPT on Fast now stays with small models, also when the first one is busy.
- Fixed: the message that a key wasn't accepted could vanish, and an opened connector could end up out of view.

## 1.4.0

Finishes what it starts:

- Sayso no longer clicks the same spot over and over. After three tries it stops and asks.
- In games and apps whose buttons it can't read, it takes a closer look before it clicks. That is one more small AI request.
- When it waits, a card says why, with Continue, Wait for me and Stop. If you only bumped the mouse, it goes on by itself after 5
  seconds. If you clicked or typed, it waits for you.
- "Open Brave" brings the open window to the front instead of starting another. Say "open a new Brave window" for a second one.
  When a task goes on to write something, Notepad, Word and similar apps still get a new window, so your open text is left alone.
- More everyday requests need no AI: "search for shoes in Brave", "open YouTube and search for lofi", "open Brave in private",
  "find budget on this page".

New:

- Line up tasks: "After this, message Sam: I'm on my way."
- "Same again, but for Mira" or "do the same with Spotify".
- Before and after: see what a task changed on the screen. The pictures stay in memory and are never saved.
- How it's going (Settings > General): how many tasks were finished, stopped or didn't work, and what slowed them down. Numbers
  only, on your PC.
- Quick actions in a second language: Spanish, French, German or Vietnamese (Settings > Voice).

## 1.3.0

Updates itself:

- When a new version is out, press "Update now". Sayso downloads it while you go on working, checks that it is exactly the file
  published on GitHub, and opens again as the new version. Nothing is downloaded or installed until you press the button.
- Look yourself with "Check for Sayso updates" or in Settings > General, which now also shows your version. "What version of
  Sayso do I have?" works too.
- If an update does not finish, the old version stays and offers it again.

Fixed:

- The card for a new version shows what is new. Before, it showed how to install it.
- A new version that was found while Sayso was busy is shown afterwards, not a day later.

## 1.2.0

Learns how you speak:

- Correct a misheard name once, or press Enter on "Did you mean Claude?", and Sayso stops asking. It keeps the pair in My words
  as `glow = Claude`, where you can change or remove it. Ordinary sentences and dictated text keep their words.
- "Message Meera" finds Mira. A friend's name is compared by its sound with the people in My words and in the list of chats. A
  guess is asked first, and sending still asks. Friends you wrote to are added to My words when past tasks are kept.
- "No, I meant Brave" right after a task does it again with Brave. It also works for numbers and times ("I meant 7 pm"), names of
  people, and a new order ("I said close Claude"). The wrong step is taken back first when it can be undone. An app that was
  opened stays open.
- Check my voice, in Settings > Voice: read ten sentences aloud. Sayso learns the names it hears wrong and tells you when another
  microphone hears you more clearly.

## 1.1.1

Hears you better:

- Apps that were taken for ordinary words are put right: "close clause" closes Claude, "close the braille" closes Brave. When
  a name is only a guess, Sayso asks "Did you mean Claude?" before it starts.
- "Me to call mom" becomes "Remind me to call mom", and "lose Discord" becomes "Close Discord", when the first sound was lost.
- "Listening" shows only once sound really arrives, so you know when to start. Letting go of the key a little early no longer
  cuts the last word.
- New in Settings > Voice, off by default: "Keep the microphone ready" also catches what you say the moment you press the key.
- Gemini is told that you speak to your PC, and which apps are open.

Fixed:

- Dictated text is no longer read as an order: "close cloud" in a letter stays as you said it.

## 1.1.0

New:

- "Message Sam on Discord: I'm on my way" opens the chat and types your words, without AI. It checks that the right chat is
  open and asks before it sends. Discord, Telegram and Slack are searched; in other chat apps it looks in the visible list.
  "... in Spanish" translates it first.
- Draw a box on the screen with the new button in the bar, or say "snip". Copy its text, explain it, translate it or ask about it.
- The bar shows the rest of your sentence in grey. Tab adds it.
- "Allow the rest of this task" on the question card in Always ask. Sending, deleting, buying and signing in still ask.
- "Good morning" tells you the weather, today's plans and what you missed. "What did I do today?" sums up your day.

Fixed:

- A step that Sayso skipped because the screen changed could be reported as done in quick actions.
- "Set light mode at 10:10 PM" and "dark mode at 8 pm" are planned at once, without AI.

Removed:

- "Hey Sayso". It was not reliable enough. Hold F9 or press the microphone instead.

## 1.0.0

Quicker and more reliable:

- "Click Send" and "type "on my way" and send it" work without AI. When a name fits more than one thing, the AI decides.
- In a longer sentence, the clear first parts start at once and the AI does the rest.
- The AI no longer clicks the same button twice when the first click already worked.
- Greetings, sums and other short answers are instant in every mode.
- More phrases work without AI: "volume to 15.69%", "minimize all tabs", "search in TikTok ...".

New:

- "Hey Sayso" (off by default). Windows listens for the two words on your PC.
- Makes Word, Excel and PowerPoint files, and reads them without opening them.
- Tidies a folder, zips and unzips, renames many files, changes pictures, and finds big files and duplicates.
- "Remember that ...", "what do you know about me?" and "forget ...".
- "When I say work time, ..." gives your own words a meaning.
- Offers to plan what you often do at the same time.
- "Why is my PC slow?" and closing an app completely, also one that is only beside the clock.
- "Read this aloud."
- Short answers about people and things without opening a browser.
- "Save my setup" and "load my setup" for another PC, without your keys.
- "What can I say?" with examples for the app in front.

## 0.9.0

- Ten cursor looks, so you can see what Sayso is doing.
- Ways of working: Hands-on, Alongside and Show me.
- Plan is now called Rehearse.
- Notes for each app and site.
- Click by number, and "click this".
- A dictation key that types into any text box.
- Fixed the Spotify play button.
- Plans in plain words: times, repeats, events and several steps. Change, skip or cancel them by talking. A heads-up before
  they start, a card for missed ones, and "What did I miss?"
- "While I'm away" lists.
- "Tell me when" a page changes.
- Drawing on the screen and in Paint.
- Learn from a page.
- "Watch me do this" turns what you do into a routine.
- Clipboard history (off by default), find my file, window layouts and focus time.
- "Quiz me" and "explain this simply".
- New connectors: OpenAI, Claude, DeepSeek, LM Studio and your own address. Speech through your own server.
- A notice when a new version is out.
- A practice window, and a benchmark for developers.
- Not there yet: videos without a visible transcript, before-and-after pictures, a wake word and a phone remote.

## 0.8.9

- A `.msi` installer for your account only. It updates, repairs and downgrades.

## 0.8.8

- Changed how the setup file is packed, because some virus scanners flagged it.

## 0.8.7

- A new, separate setup and uninstall program, for the same reason.

## 0.8.6

- Much less memory and processor use.
- Finds open apps by part of their name.
- Better handling when OpenRouter's free models are full.

## 0.8.5

- Names and brands are corrected on your PC.
- Shows what it heard first for other languages.
- Shut down, restart, hibernate and sign out always ask.
- Listening ends after a second of silence.
- An opening screen.

## 0.8.2

- "Busy" now says who is busy and why.

## 0.8.1

- What you say during a task now counts properly.
- No more sending or editing the same text again and again.

## 0.8

- Undo for whole tasks, without AI.
- Share routines as text.

## 0.7.1

- "AI keys" is now "Connectors".
- ChatGPT Subscription and Ollama.

## 0.7

- Four permission modes, and Teach me as its own switch.
- Turbo, on by hand only, for one hour.
- "Always allow" for some harmless steps.
- Routines with blanks, past tasks and settings in tabs.

## 0.6

- Many requests are done without AI.
- Sayso remembers how a task was done.
- Change selected text.

## 0.5

- Opens an app while you are still speaking.
- Reminders, weather and money rates.
- Reading pages and PDFs.

## 0.4

- Several keys for each service, with jobs and an order.

## 0.3

- OpenRouter and Groq.
- A never-touch list.
- Better microphone choice.
