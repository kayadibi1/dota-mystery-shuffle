# Changelog

## 0.9.1

- Sharper prize pictures on large screens: a picture is never drawn bigger than 1.4x its own
  size, so it is no longer blown up past its source on 1440p and 4K.

## 0.9.0 (first public version)

- Tracks the seven shuffle waves of Mystery Shuffle and labels all 24 boxes (Life, Tome, 500, 150).
- Draws a picture of each prize on its box after the shuffle. Clicks pass through, so you can Alt+click a box to ping it. The pictures hide while the camera is moved away.
- Reads the top row only from frames after the REMEMBER banner has gone.
- The panel lets the mouse through while Dota is in front, so edge panning works.
- Settings, log and saved rounds live in `%LOCALAPPDATA%\Midway`. Hotkeys can be changed in `settings.json`.
- Save bug report button.
