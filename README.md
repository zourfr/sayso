<div align="center">

<img src="brand/icon.svg" width="128" height="128" alt="Sayso logo: a yellow speech bubble with two eyes">

# Sayso

**Say it, and your Windows PC does it.**

A free, open-source AI assistant for Windows 10 and 11, by Zour.

[**Download**](https://github.com/zourfr/sayso/releases/latest) · [Guide](docs/GUIDE.md) · [Privacy](docs/PRIVACY.md) · [Changelog](CHANGELOG.md)

https://github.com/user-attachments/assets/b9896353-ea8b-4ad1-a473-31a6c4ce36f3

52 seconds, with music. The scenes are made for the film, and shortened. Won't play? Reload the page and press play again, or [download it](https://github.com/zourfr/sayso/raw/main/docs/intro.mp4).

</div>

Type a task, or hold F9 and say it. Sayso looks at your screen, uses your apps with the mouse and keyboard, and checks the
result.

- **Does the whole job:** opens apps, clicks, types, messages people, makes documents, tidies files and runs plans on time.
- **Asks first:** before things that are hard to undo, such as sending, deleting, buying or signing in. Only Turbo mode skips
  most of these questions, and you turn that on yourself.
- **Quick:** many small requests (open an app, set the volume, start a timer) need no AI at all.
- **In your language:** quick actions also work in Spanish, French, German or Vietnamese.
- **Learns how you speak:** correct a misheard name once and it remembers. Say “No, I meant Brave” when it got you wrong.
- **Your choice of AI:** a free key from Gemini or Groq, a service you already pay for, or a model on your own PC.

![The Sayso bar at the top of the screen](docs/pictures/pill.png)

![The home card with things you can ask](docs/pictures/home.png)

![The list of plans, and the cards that ask before a plan starts](docs/pictures/plans.png)

![The Sayso cursor showing what it is doing](docs/pictures/cursor.png)

![The Connectors settings with the AI services](docs/pictures/connectors.png)

## Install

For Windows 10 or 11. No administrator rights are needed.

1. Download `Sayso-1.4.1.msi` or `Sayso-1.4.1.exe` from [Releases](https://github.com/zourfr/sayso/releases/latest). Both
   install the same app.
2. Run it. It installs for your account only, adds Sayso to the Start menu and opens it.

Later versions come by themselves: Sayso tells you when one is out, and **Update now** downloads, checks and installs it.

**Windows may warn you about an unknown publisher.** That is because the app is not signed: a certificate costs money. Some
virus scanners are also wary of new, unsigned files. To check that your download is the file from the release, run this in
PowerShell, in the folder where the file is:

```powershell
Get-FileHash .\Sayso-1.4.1.msi -Algorithm SHA256
```

The long code must be the same as the SHA-256 shown on the release page (capital or small letters don't matter). If it is
not, don't run the file. A matching code shows that the file is the one published, not that it is signed.

## Get a free key in 2 minutes

Pick one:

- **Gemini** (does every job): go to https://aistudio.google.com/apikey, sign in, create a key and copy it.
- **Groq** (quick, good at writing down speech): go to https://console.groq.com/keys, create a key and copy it.

Paste the key into Sayso. It tries the key, then saves it in Windows Credential Manager. Then try: `open Notepad and write a
short poem about rain`.

Free plans have limits, and these services may use what you send to improve their products. Close anything private first.

**Other services:** OpenRouter, your ChatGPT subscription, OpenAI API, Claude API, DeepSeek, Ollama, LM Studio, or any
server that works like OpenAI's. You can choose the model for each of them. See [Connectors](docs/GUIDE.md#connectors).

## Things to say

| Group | Examples |
| --- | --- |
| Apps and windows | `open Claude and Brave` · `close everything except Brave` · `side by side: Brave and Word` |
| PC controls | `volume 40` · `brightness 30` · `dark mode` · `next song` · `restart in 30 minutes` |
| Quick answers | `18% of 2450` · `100 euros in dollars` · `weather in Hanoi` · `days until christmas` |
| Clicking and typing | `click Send` · `type "on my way" and send it` · `show numbers` |
| Messages | `message Sam on Discord: I'm on my way` · `dm Mira in Spanish "see you tomorrow"` |
| A part of the screen | the box button in the bar, or `snip`: copy its text, explain it, translate it, ask about it |
| Your day | `good morning` · `what did I do today?` |
| Files | `tidy my downloads` · `find duplicate photos` · `open the newest pdf I downloaded` |
| Documents | `make a budget sheet for a trip` · `write a letter to my landlord in Word` |
| Plans and reminders | `remind me at 6pm to call mom` · `every weekday at 7:30 am open Claude` · `what did I miss?` |
| Waiting for you | `tell me when this page changes` · `tell me when the download is finished` |
| On the screen | `note: buy milk` · `start a 10 minute timer` · `circle the total` |
| Reading and study | `sum up this page` · `read this aloud` · `quiz me on this page` · `explain this simply` |
| Teaching Sayso | `remember that my dog is called Mochi` · `when I say work time, open Claude and mute` · `watch me do this` · `save this layout as work` · `set up my work layout` |
| Focus | `focus for 25 minutes and close Discord` |
| Your PC | `why is my PC slow?` · `close Lively completely` · `save my setup` |
| One after another | `after this, message Sam: I'm on my way` · `same again, but for Mira` |
| Any other task | `reply to the last message that I'll be late` · `make the selected text shorter` |

More in the [guide](docs/GUIDE.md).

## Ways of working and permission modes

Both are behind the mode button in the bar.

| Way of working | What happens |
| --- | --- |
| **Hands-on** | Sayso uses your mouse and keyboard. Move the mouse and it waits, then goes on when you leave it still. |
| **Alongside** | Sayso works in one window while you use another, and leaves your mouse alone. It asks when a step needs your mouse. |
| **Show me** | Sayso points and explains, one step at a time. You do the clicking. |

| Permission mode | What happens |
| --- | --- |
| **Always ask** | Asks before anything that changes something. |
| **Rehearse** | Points at its first steps without touching anything. **Do it for real** then does them. |
| **Auto** (default) | Does the task. Asks before sending, deleting, buying or signing in. |
| **Turbo** | Never asks, so it also sends, deletes and buys. One hour at most. |

Turbo is turned on by hand only, never by voice.

## Safety

- **Stop at any time:** press Esc twice, or the Stop button. Move the mouse and Sayso waits. If you click or type, it waits until you press Continue.
- Some things are refused outright, such as commands that wipe files, and acting in password managers or Windows Security.
- List apps and sites under **Never touch these apps or sites**. Sayso does nothing there and blacks them out of its pictures.
- Even in Turbo, shutting down, restarting, hibernating and signing out ask first.
- In Turbo, password fields and card numbers can be filled in without asking, except on bank and payment pages.
- `undo that` puts back what the last task changed to files, windows, volume, brightness and reminders. It cannot take back
  what was clicked or typed inside apps.
- AI makes mistakes. Watch what it does, and use **Rehearse** or **Always ask** when in doubt.

What is sent and what stays on your PC: [Privacy](docs/PRIVACY.md).

## Build from source

You need Windows, Python 3.11 or newer, `httpx` and `pillow`. To run from this folder:

```powershell
python -m sayso
```

To build the installer you need Python 3.12 with `httpx` and `pillow`, and the C# compiler that comes with Windows:

```powershell
python packaging/build.py
```

It writes `dist/Sayso.msi` and `dist/Sayso.exe`.

## Limits

- It works on one screen at a time: the one with the app in front.
- It cannot control apps that run as administrator.
- AI tasks need the internet, unless you use Ollama or LM Studio. Speaking needs a service that can write down speech.
- Free plans limit how much you can ask.
- Plans, reminders and watching only work while Sayso is running.
- Quick actions without AI understand English only.
- Not there yet: learning from videos that show no transcript, before-and-after pictures, and a remote on your phone.

## License and credits

[MIT](LICENSE), Copyright (c) 2026 Zour. Code and data from others are listed in [THIRD_PARTY.md](THIRD_PARTY.md).
What changed in each version: [CHANGELOG.md](CHANGELOG.md).
