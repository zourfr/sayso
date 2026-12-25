# Privacy

Sayso has no account, no server of its own and no telemetry. What you ask goes from your PC to the services you connect.

## What is sent to the AI service, and when

Only when a request needs AI:

| What | When |
| --- | --- |
| What you typed or said | With each AI task |
| Pictures of your screen, and the names of buttons and fields | At each step of a task and in Show me. Before a click on something without a name, also a close-up of that part |
| Your standing instructions, what you asked Sayso to remember, notes for apps, saved texts, reminders, plans and how-tos | Along with tasks |
| Recording of your voice, plus likely names (your words, names on screen, open and installed apps) | When you speak, dictate or check your voice |
| The text of a page | When you ask about it, study it or ask Sayso to learn from it |
| Selected text | When you use Fix, Shorter, Translate or Explain (no picture) |
| The step it is about to take | For the safety check |

Pressing **Test**, or adding a key, sends a small request to that service.

## To whom

| Connector | Who receives it | Note |
| --- | --- | --- |
| Gemini | Google | Free plans may use it to improve products |
| Groq | Groq | Free plans may use it to improve products |
| OpenRouter | OpenRouter and the provider of the model | Free models may use it to improve products |
| ChatGPT Subscription | OpenAI, under your ChatGPT account | Your account's data settings apply |
| OpenAI API | OpenAI | Paid |
| Claude API | Anthropic | Paid |
| DeepSeek | DeepSeek | Paid |
| Ollama | Nobody: it runs on your PC | |
| LM Studio | Nobody: it runs on your PC | |
| Your own address | Whoever runs that address | |

Each service has its own privacy terms. Read the ones you use. If you connect several, the next one may get your request when
one is busy. To keep tasks on your PC, connect only Ollama or LM Studio. Speaking then does not work.

## Other things that go out

- **A box you draw on the screen:** only that picture goes to the AI service, and only when you ask something about it. It is
  never saved. Password managers and your never-touch list are blacked out in it too.
- **Weather:** the place you name goes to open-meteo.com. So does the town you told Sayso you live in, when you say "good
  morning".
- **Money rates:** the two currencies go to frankfurter.dev.
- **Short answers** about people and things: the words you look up go to duckduckgo.com.
- **Searches, maps and pages:** your web browser opens them, and those sites see them as usual.
- **Update check:** once a day Sayso asks GitHub for the latest release. GitHub sees your IP address and the name "Sayso".
  A new version is downloaded from GitHub only after you press **Update now**. It waits in `%LOCALAPPDATA%\Sayso\update` and is
  removed after the update.

## What is blacked out or left out

- Desktop password managers that Sayso knows, and apps and sites you list under **Never touch**, are blacked out of pictures.
- Sayso's own windows are left out.
- Password managers inside a browser are not blacked out, and other private things on screen are sent. Close them first.

## What stays on your PC

Settings and history are in `%LOCALAPPDATA%\Sayso`:

| File | What is in it |
| --- | --- |
| `settings.json` | Settings, instructions, app notes, routines, recent tasks, reminders, plans, what you asked it to remember, how-tos, saved texts, screen notes, your words (names you gave or corrected, friends you wrote to, and what is heard instead of them), window layouts, never-touch and always-allowed lists, known task steps (with words typed), key use counts |
| `log.txt`, `log.txt.1` | Time, your task, each step, the model used and errors. No keys and no screen pictures. Text Sayso types is noted only by length. About 200 KB at most |
| `history.json` | Past tasks with answers and steps. You can turn this off or clear it |
| `crash.txt` | Details if Sayso had to close |

- **Keys and the ChatGPT sign-in** are in Windows Credential Manager, not in these files.
- **The microphone** is only on while you hold a key, after you press the microphone button, or during the check-up and the
  voice check. The voice check also listens to your other microphones during the first sentence, to compare them on your PC.
  With "Keep the microphone ready" (off by default) it stays on. The last half second is kept in memory only, and is sent only
  when you press the key.
- **The setup file** from `save my setup` is a plain file in Documents. It holds routines, plans, saved texts, app notes, your
  instructions and what you asked Sayso to remember. It holds no keys.
- **Before and after pictures** of the last task are kept in memory only. They are never saved or sent, and go when the next task
  starts or Sayso closes. What is blacked out for the AI is blacked out here too.
- **How it's going** counts tasks in `settings.json`: the day, the version, how it ended and how long it took. It holds no words of
  yours. It is off when past tasks are not kept.
- **Clipboard history** is off by default and kept only in memory, until Sayso closes.
- **Watching windows** and **watch me do this** work on your PC without AI. A routine you save from it is later used like any
  other task.

## Delete everything

1. In **Settings > Connectors**, remove each key and sign out of ChatGPT.
2. Turn off **Start with Windows** and quit Sayso.
3. Uninstall it in Windows Settings > Apps.
4. Delete the folder `%LOCALAPPDATA%\Sayso`.
5. Open Credential Manager > Windows Credentials and remove anything whose name starts with `Sayso`.

What a service already received is handled by that service's rules.
