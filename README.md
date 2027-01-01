<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/mark-light.svg"><img src="docs/img/mark.svg" alt="" width="72"></picture>

# Pinchlight

<a href="https://devesh1905.github.io/pinchlight/"><img src="docs/img/film.webp" alt="Pinchlight on a real Windows desktop: a picture is clicked with a pinch. The glass circle follows the hand, a small bar at the top shows that the camera is on." width="100%"></a>

Control Windows with one hand and the webcam you already have. Point at something, pinch, and it is clicked. Keep the pinch and pull, and the page scrolls. Flick your hand like turning a page in a book, and the page turns.

Everything runs on your own PC. No picture is saved, and nothing is sent.

**[Watch the film on the website](https://devesh1905.github.io/pinchlight/)** (21 seconds, no sound)

| Pinch to click | Pull to scroll | Flick to turn the page |
| --- | --- | --- |
| <img src="docs/img/click.webp" alt="Seven times eight on the Windows calculator, typed by pinching"> | <img src="docs/img/scroll.webp" alt="A page of space pictures while it scrolls"> | <img src="docs/img/page.webp" alt="The page after a flick"> |

*A real browser and the real Windows calculator, really clicked by Pinchlight. The hand in the corner is scripted for the recording.*

## Install

**[Download Pinchlight for Windows](https://github.com/devesh1905/pinchlight/releases/latest/download/Pinchlight-Setup.exe)**, open the file and press Install. Everything it needs comes along; you need neither Python nor administrator rights.

Windows may say it does not know this program yet, because the setup is not signed. Press "More info", then "Run anyway".

A small bar appears at the top of the screen. Rest the mouse on it and press play: only then does the camera go on. Hold one hand up, palm to the screen, about where you would wave.

<sub>Needs 64-bit Windows 10 or 11, graphics with OpenGL 3.3, a webcam with 30 pictures a second, and about 250 MB of free space. One hand needs no separate graphics card. Runs smoothly on an Intel Core 5 210H with 16 GB of memory; slower PCs have not been tried.</sub>

<details>
<summary>Run it from the code instead</summary>

You need [Python 3.11 or newer](https://www.python.org/downloads/) and [Git](https://git-scm.com/downloads/win). In PowerShell:

```powershell
git clone https://github.com/devesh1905/pinchlight
cd pinchlight
python -m pip install .
python -m pinchlight
```

To practise first, where nothing real can be clicked:

```powershell
python -m pinchlight.practice board
```

The setup program is made by `python setup/build.py`, with [NSIS](https://nsis.sourceforge.io).

</details>

## What your hand can do

| Your hand | Windows gets |
| --- | --- |
| Points | The glass circle follows, and grows on what can be clicked |
| Thumb and finger touch | A click on what is beneath the circle |
| Pinched, moves up or down | Scrolling, which runs on a little when you let go |
| Flicks sideways | Page Down, or Page Up the other way |

The thing you chose is clicked, so it does not matter if your hand drifts a little while you pinch.

Not there yet on the real desktop: double click, right click and dragging.

## The bar and the settings

<img src="docs/img/settings.png" alt="The settings" width="300" align="right">

The bar says what was understood, and opens when the mouse rests on it. It comes in four looks.

| Look | Camera on | After a pinch |
| --- | --- | --- |
| Island | <img src="docs/img/bar-island-on.png" alt="" height="45"> | <img src="docs/img/bar-island-click.png" alt="Click" height="45"> |
| Glass | <img src="docs/img/bar-glass-on.png" alt="" height="45"> | <img src="docs/img/bar-glass-click.png" alt="Click" height="45"> |
| Notch | <img src="docs/img/bar-notch-on.png" alt="" height="45"> | <img src="docs/img/bar-notch-click.png" alt="Click" height="45"> |
| Dot | <img src="docs/img/bar-dot-on.png" alt="" height="45"> | <img src="docs/img/bar-dot-click.png" alt="Click" height="45"> |

Click the icon beside the clock for the settings: look of the bar, speed, pinch size, cursor size, and whether a pinch clicks or only shows what it would click.

Something else already sits at the top of your screen? Close Pinchlight, set `"bar"` in `.pinchlight\feel.json` to a number from 0 (left) to 1 (right), and start it again.

If your fingers have to open too far, choose a smaller pinch size. If things are clicked that you did not mean, choose a larger one.

<br clear="both">

## What it leaves alone

<img src="docs/img/bar-island-mouse.png" alt="Use the mouse for this" height="45">

- **Serious buttons.** Send, pay, buy, delete, allow, install, log out and similar words, buttons without a name, and the cross that closes a window stay with the mouse.
- **Terminals, code editors and remote desktops.** A pinch can scroll there, not click.
- **Banks, payment pages, password managers, sign-in codes and government ID.** Nothing is picked there. The list is [`pinchlight/denylist.txt`](pinchlight/denylist.txt). To add your own windows, install with `python -m pip install -e .` and edit that file.
- **You at work.** When you move the mouse or type, the hand pauses.

Pinchlight goes by the names of buttons, and a name can mislead. Keep it away from anything you could not undo.

## The camera

- It is off until you press play, and a green light in the bar shows while it is on.
- It goes off by itself after three minutes without a hand.
- Each picture is turned into a few points on your hand and dropped at once. It is never written to disk.
- The program opens no network connection.
- Your settings are in `.pinchlight` in your user folder, and so are the numbers learned about your eyes if you use them. Delete that folder and all of it is gone.

With more than one camera, set `PINCHLIGHT_CAMERA` to part of the name of the one you want.

## How good is it?

Measured on one laptop, with one person. Nobody else has been measured yet.

| | Measured |
| --- | --- |
| Small pinches that counted | 94 of 100 |
| Things a pinch would click on three pages of YouTube, GitHub and Wikipedia | 252 of 261 |
| From an understood pinch to the click, on a web page | 50 to 55 ms |
| Pinches nobody meant, in ten minutes of work in front of the camera | 36, with a large pinch size 27 |
| Processor use with the camera on | 12.8 to 14.5 %, the aim is below 10 % |
| The same with a real hand on the real desktop | not measured |

The unwanted pinches were counted without the pause while you type or use the mouse.

## Eyes and hand

You look at a thing and the hand only pinches. It works, but it is an experiment, and one hand alone is more accurate today. It needs an NVIDIA graphics card, and [BullsEye](https://github.com/bigspinai/bullseye), which is not part of this project:

```powershell
python -m pip install ".[eyes]"
git clone --branch v0.4.1 https://github.com/bigspinai/bullseye "$HOME\.pinchlight\bullseye"
python -m pinchlight.learn
```

`pip` may fetch PyTorch without graphics card support. If so, follow [pytorch.org](https://pytorch.org/get-started/locally/) for the CUDA build. The last line shows dots to look at for about a minute, once. Then choose "Eyes + hand" in the bar.

## For developers

```powershell
python -m pip install -e ".[test]"
python -m pytest
```

Most tests play scripted hands to the real code. The one test that truly moves the mouse runs only with `EYES_CLICK=1`.

| File | Does |
| --- | --- |
| `camera.py`, `track.py`, `hands.py` | Camera pictures to 21 points on a hand |
| `gestures.py`, `aim.py` | Points to a pinch, a pull, a flick, and the thing that is meant |
| `desk.py` | Finds the buttons and links on the screen, through Windows UI Automation |
| `risky.py`, `allowed.py` | What stays with the mouse |
| `press.py` | The click, the scroll, the page |
| `glass.py`, `bar.py`, `panel.py` | The glass circle, the bar and the settings, drawn with OpenGL |
| `desktop.py` | Puts it all together |

The film is made by `tools/film.py`, the pictures of the bar and the settings by `tools/pictures.py`. The website is plain HTML in [`docs`](docs).

## Licences

Pinchlight is free for everyone under the [MIT licence](LICENSE). What it uses from others keeps its own licence, listed in [THIRD_PARTY.md](THIRD_PARTY.md). Space pictures: ESA/Webb, NASA and CSA, CC BY 4.0. Lake: Kathrine Coonjohn, Unsplash.
