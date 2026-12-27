# Commands

Generated from `protocol/commands.json` by `tools/gen.py`. Do not edit.

The robot refuses unknown commands, unknown or missing arguments, and values outside the limits.

| Command | Arguments | What it does |
|---|---|---|
| `sys.hello` | none | Who the robot is. Send it first, and again after 5 s of silence: until then everything else is refused. |
| `sys.status` | none | Uptime, memory, battery, Wi-Fi and firmware slot. |
| `sys.beat` | none | Keep-alive. Any command counts; after 5 s of silence the robot stops sound and relaxes its head. |
| `sys.token` | none | The secret for Wi-Fi access. Also turns on the Wi-Fi server until the next restart. USB only. |
| `sys.reboot` | none | Restart the robot. |
| `sys.off` | none | Switch the robot off. Only its power button or plugging USB power in again starts it. |
| `face.emotion` | `name` (neutral, happy, angry, sad, doubt, sleepy) | Change expression. |
| `face.look` | `x` (-100 to 100)<br>`y` (-100 to 100) | Move the eyes only. 0,0 is straight ahead; positive x is the viewer's right, positive y is down. |
| `face.mouth` | `open` (0 to 100) | Open the mouth. Used for lip sync. |
| `face.say` | `text` (text, up to 240 bytes) | Show text along the bottom of the face, up to five lines. Empty text clears it. |
| `face.alive` | `on` (true or false) | Turn blinking on or off. |
| `face.brightness` | `level` (5 to 100) | Screen brightness. |
| `face.snapshot` | none | A JPEG of what is drawn on the screen, sent as data.chunk events. It proves the drawing, not the panel. |
| `screen.draw` | `y` (0 to 239)<br>`rows` (text, up to 8000 bytes) | Send rows of a 320x240 picture: base64 of whole rows, 16-bit RGB565, low byte first. Nothing changes on the screen until screen.show. Rows stay until replaced or the robot restarts. |
| `screen.show` | `on` (true or false) | Show the picture over the face, or put the face back. The face also comes back when the PC goes quiet. |
| `head.move` | `yaw` (-180 to 180)<br>`pitch` (5 to 85)<br>`speed` (5 to 200; default 80) | Turn the head. Degrees; positive yaw is the robot's right (M5Stack's convention), higher pitch looks up. Speed is the top speed in degrees per second: 80 is natural, 10 is a slow drift. It eases in and out, so a move takes about 3 times angle / speed. It always turns by way of the front. |
| `head.get` | none | Where the head really is. blocked: something was in the way and it stopped. |
| `head.relax` | none | Stop and let the head go limp. |
| `lights.set` | `side` (both, left, right; default both)<br>`r` (0 to 168)<br>`g` (0 to 168)<br>`b` (0 to 168)<br>`ms` (0 to 5000; default 300) | Fade the base lights to a colour. |
| `sound.volume` | `level` (0 to 100) | Speaker volume. Each step is half a decibel; 100 is the most the amplifier gives, 0 is silent. Not saved. |
| `sound.tone` | `hz` (100 to 8000)<br>`ms` (20 to 3000)<br>`level` (1 to 100; default 40) | Play a tone. |
| `sound.write` | `pcm` (text, up to 8000 bytes) | Queue speech: base64 of 16-bit mono PCM at 24000 Hz. The reply says how much is queued; refused when full. |
| `sound.stop` | none | Stop sound now and drop what is queued. |
| `mic.start` | `channels` (1 to 4; default 1)<br>`gain` (0 to 37; default 12)<br>`own_gain` (0 to 37; default 12) | Stream the microphone as mic.audio events. channels 4 is everything the chip hears, interleaved. gain is in dB; 37 is the chip's most. Input 2 is the speaker's own signal, for taking the robot's voice out of what it hears; own_gain is for that one. |
| `mic.stop` | none | Stop the microphone stream. |
| `camera.photo` | `quality` (10 to 95; default 80) | Take a 320x240 JPEG, sent as data.chunk events. |
| `sensors.read` | none | Light, proximity, motion, compass and base battery. A part that did not answer is null. |
| `ir.send` | `address` (0 to 65535)<br>`command` (0 to 65535) | Send a NEC infrared code. |
| `ir.raw` | `pulses` (text, up to 2000 bytes)<br>`hz` (30000 to 60000; default 38000) | Send any infrared signal: microseconds on, off, on and so on, separated by commas. |
| `ir.listen` | `on` (true or false) | Turn ir.received and ir.signal events on or off. |
| `nfc.listen` | `on` (true or false) | Turn nfc.card events on or off. Refused if the reader does not start. |
| `bt.pair` | `name` (text, up to 18 bytes; default Claude remote)<br>`seconds` (5 to 300; default 60) | Be a Bluetooth remote that one new device may pair with, for this many seconds. |
| `bt.on` | `on` (true or false) | Be reachable for devices already paired, or turn the remote off. |
| `bt.press` | `kind` (media, key)<br>`code` (1 to 1023)<br>`ms` (20 to 1000; default 60) | Press one button on the connected device: key is a USB keyboard code, media a USB consumer code. |
| `bt.status` | none | On, pairing, connected, ready for presses, and how many devices are paired (0 until it has been on once since the start). |
| `bt.forget` | none | Forget every paired device. |

## Events

| Event | What it means |
|---|---|
| `data.chunk` | Part of a photo or snapshot: id, seq, last, b64. |
| `mic.audio` | Microphone: seq, b64 of 16-bit mono PCM at 24000 Hz. |
| `touch.head` | Top of the head: press, release, forward or backward. Touches under 0.3 s are ignored as noise. |
| `touch.screen` | Face tapped at x, y. |
| `touch.picture` | Picture tapped at x, y. |
| `motion.shake` | The robot was shaken. |
| `ir.received` | An infrared NEC code: address, command. |
| `ir.signal` | Any infrared signal as heard: pulses, as ir.raw takes them. |
| `nfc.card` | A card or tag was held to the robot: uid, type. Sent once until it is taken away. |
| `bt.state` | A Bluetooth device came or went: connected, ready. |
| `sound.done` | Everything queued has been played. |
