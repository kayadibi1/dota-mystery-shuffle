# Midway: Mystery Shuffle helper for Dota 2

A small Windows app for the **Mystery Shuffle** round of Dota 2's Midway of Madness mode
(Dark Carnival event). It watches the 24 prizes during the reveal, follows the boxes through
all seven shuffle waves, and then puts a picture of each prize on its box, so you can see
where everything is and ping it for your team.

**The reveal:**

![The board during the reveal, with all 24 prizes showing](docs/reveal.jpg)

**After the shuffle, every box shows its prize:**

![The closed boxes after the shuffle, each with a picture of its prize](docs/after.jpg)

*A recorded round at 3840x2160. The second image is the frame just after the shuffle, with the
pictures drawn where the app placed them during that live round, using the app's own drawing
code. [Close-up at full resolution](docs/detail.jpg).*

## What it does and does not do

- It reads **screen pixels only**, the same way a screen recorder does, and only after you
  press the start key. It never reads or changes the Dota 2 process or its files, never
  presses keys or clicks for you, and sends nothing over the network.
- It draws a transparent window over the game. Clicks pass through it.
- It writes only to `%LOCALAPPDATA%\Midway` (settings, log, and rounds you choose to save).

**Not affiliated with or approved by Valve. Use at your own risk.** Valve has banned accounts
for tools that read data from the Dota client while playing ([PC Gamer, 2023](https://www.pcgamer.com/valve-lured-40000-dota-cheaters-into-a-trap-before-banning-them-in-one-day)).
This app does not do that, but Valve decides what it allows, and that can change.

## Requirements

- Windows 10 (version 2004 or later) or Windows 11
- Dota 2 in **Borderless Window** mode (Settings > Video), on your **main** monitor
- A **16:9** or **16:10** resolution such as 1920x1080, 2560x1440, 3840x2160 or 1920x1200.
  Other shapes need the corners marked by hand and are untested.
- Normal or low graphics settings both work.

## Install

**Option 1, the exe:** download the latest zip from [Releases](../../releases), unzip it,
and run `Midway.exe`. Windows may warn that the publisher is unknown, because the exe is not
code-signed. Choose "More info", then "Run anyway", or build it yourself from source.

**Option 2, from source:** install Python 3.12 or later (tested with 3.14), then in this
folder run

```
python -m pip install -r requirements.txt
```

and double-click `Start.cmd`.

## How to use it

1. Start the app. A small panel appears in the top left. You can drag it anywhere. While Dota
   is in front, the mouse passes through the panel, so edge panning still works. To click its
   buttons, Alt+Tab out of Dota first.
2. In Mystery Shuffle, wait until all 24 prizes are showing, then press **F8** once, early in
   the reveal. You have about six seconds. The REMEMBER banner can still be up.
3. **Do not move the camera** until the shuffle ends.
4. After the seventh wave every box shows its prize: heart = Life, book = Tome, and a sack
   marked 500 or 150. The panel also shows the full 6x4 layout. Alt+click a box to ping it.
5. Moving the camera hides the pictures until it is back where it was. They clear after
   10 seconds away, after 2 minutes, or when you press F8 again.

| Key | Action |
|---|---|
| F8 | Start on the reveal, or start a new round |
| F7 | Stop tracking early, or hide and show the panel and pictures |
| F6 | Mark the four corner prizes by hand, if the grid is not found |
| F5 | Learn the closed boxes by hand, if tracking never starts |

The app takes these keys from Dota while it runs. To change them, edit
`%LOCALAPPDATA%\Midway\settings.json`, for example `"start": "Ctrl+Shift+F8"`, and restart.

## Settings

`%LOCALAPPDATA%\Midway\settings.json` is created on first run:

```json
{
  "hotkeys": {"start": "F8", "mark_corner": "F6", "learn_boxes": "F5", "stop_hide": "F7"},
  "pictures_in_recordings": false
}
```

Keys can use Ctrl, Shift, Alt and Win with F1-F24, letters, digits, Insert, Delete, Home, End,
PageUp, PageDown, Pause, ScrollLock or Numpad0-9.

By default the prize pictures are hidden from screen capture, so the tracker never reads its
own drawings. Set `"pictures_in_recordings": true` if you want them in a recording or stream.

## How accurate is it?

Measured against hand-checked rounds:

- **YouTube footage, 32 rounds at 16:9 on normal graphics settings:** 746 of 768 prizes right
  (97.1%), boxes followed to the right spot 764 of 768 times, and the Life found in all 32 rounds.
- **YouTube footage, 4 rounds at 16:10 on low graphics settings (one channel):** 89 of 96 prizes
  right (92.7%), boxes followed 94 of 96 times, and the Life found in all 4. Versions before 0.9.2
  could not track these rounds at all.
- Some of these rounds were used while building the app, so treat these numbers as a best case.
- **Live play at 3840x2160, one recorded round so far:** all 24 prizes read correctly. The 12
  boxes still closed at the end held what the app said, and the gold from the 12 opened boxes
  matched its prediction.

Most remaining mistakes come from heroes, health bars or spell effects covering a box during
the reveal, and from Tomes seen edge-on. Prizes it cannot read show as `?`, and boxes whose
tracking is uncertain get an amber border on the panel.

## Known limits

- The camera must stay still from the reveal until the end of the shuffle.
- Only the main monitor is read. Exclusive fullscreen hides the pictures.
- Ultrawide (21:9) and 4:3 screens are untested. 16:10 is tested on one player's recorded rounds
  (low graphics settings) and on 16:9 footage reshaped to 16:10 (normal settings).
- Below about 20 captured frames per second the result is marked uncertain.

## Problems

Click **Save bug report** on the panel. It zips the log, your settings and any round you saved
this session into `%LOCALAPPDATA%\Midway` and opens that folder. Attach the zip to a
[GitHub issue](../../issues). Tick **Save board frames locally** before the round if you want
the report to include the board images.

## Development

```
python -m pip install -r requirements.txt
python -m unittest
```

`tracker.py` finds the board and follows the boxes, `overlay.py` draws the prize pictures,
`midway.py` is the app, and `patterns.py` generates the demo used by the panel's Run demo button.

## License

MIT, see [LICENSE](LICENSE). Dota 2 and its artwork belong to Valve Corporation. The prize
pictures in `icons/` are cropped from Dota 2 gameplay.
