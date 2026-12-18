# Changelog

## 0.9.2

- Works on low graphics settings and on 16:10 screens. Low settings draw the boxes with pale lids
  and the coins with smaller highlights; both are now recognised. On four recorded 16:10 rounds
  that 0.9.1 could not track at all, 89 of 96 prizes are now right. Results on normal settings
  are unchanged on all 32 other test rounds.
- The grid no longer slips a row down while the REMEMBER banner hides the top row.
- F8 tries fresh frames for about a second before reporting that it cannot find the grid.
- The "not 16:9" warning no longer shows on 16:10 screens.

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
