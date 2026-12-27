# Our own Claude robot

The M5Stack StackChan is only the hardware. Don't copy how StackChan behaves; design what suits our robot. The folder and
`.stackchan` names are left over from the start.

Commit after each working step.

## Layout
- `protocol/commands.json`: the one list of commands and events. Everything else about them is generated.
- `firmware/main/`: our code on the robot, all of it (since 12-26). `board.cpp` starts the hardware; each other file is one part of
  the body. Never take a setting or limit from M5Stack without checking it against the chip's data sheet or a measurement.
- `firmware/managed_components/`: libraries, fetched by the build at the exact versions in `idf_component.yml`. Never edit them.
- `brain/`: runs on the PC. `screen.py` draws what is shown, `tv.py` is the only way to the TVs, `line.py` and `tell.py`
  are the direct command. `tools/`: build, flash, generate. `tests/`: no robot needed. `tests/live/`: needs the robot.

## Adding a feature
First ask whether it needs one: the laptop agent (`brain/laptop.py`) should manage any request without code for it.

A new kind of screen needs no firmware: add a drawing function in `brain/screen.py` and a tool in `brain/tools.py`.

For anything the robot's body does:
1. Add the command to `protocol/commands.json`, with limits for every number.
2. Run `python tools/gen.py`.
3. Write the handler in `firmware/main/body/`.
4. Add a live test in `tests/live/`.
5. `python -m unittest discover -s tests`, then build, flash, and run the live test.

## Commands
- Build: `tools\idf.cmd body build`
- Flash: `python tools/flash.py --port COM10 body C:\esp\build\body\stackchan-body.bin`
- Back to M5Stack's firmware: `python tools/flash.py --port COM10 factory`

- Build after changing `firmware/main/idf_component.yml`: check `git diff firmware/dependencies.lock`. The package
  manager also bumps packages nobody asked about; pin those in `idf_component.yml`.

## Rules
- Any reset in the first 20 s after flashing sends the robot back to 1.6.2, on purpose. `flash.py status` resets it.
- Flash only with `tools/flash.py`. Never `idf.py flash` or `erase-flash`: they overwrite the fallback.
- Limits live in the robot, not the brain. The brain can write its own skills, so it can't be the safety layer.
- Pitch stays between 5 and 85 degrees. A light is never brighter than 168 of 255.
- Say "works" only after seeing it on the robot, and say how it was seen.
- Never print, copy or commit anything from the robot backup: it holds the Wi-Fi password and cloud tokens.
