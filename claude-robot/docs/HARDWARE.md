# Hardware

M5Stack StackChan K151: CoreS3 (ESP32-S3, 16 MB flash, 8 MB PSRAM) on a two-servo base.

| Part | Where | Source of the fact |
|---|---|---|
| Screen ILI9342E 320x240 | SPI3 | boot log |
| Touch FT6336 | I2C 0x38 | answered at boot |
| Camera GC0308 | I2C 0x21 | answered at boot |
| Light and proximity LTR553 | I2C 0x23 | answered at boot |
| Power AXP2101 | I2C 0x34 | answered at boot |
| Speaker AW88298, mics ES7210 | I2C 0x36, 0x40 | answered at boot |
| Battery monitor INA226 | I2C 0x41, 0.01 ohm shunt | boot; shunt from M5Stack's Arduino library |
| NFC ST25R3916 | I2C 0x50 | answered at boot |
| Clock | I2C 0x51 | answered at boot |
| Port expander AW9523 | I2C 0x58 | answered at boot |
| Head touch Si12T | I2C 0x68 | answered at boot |
| Motion BMI270 | I2C 0x69 | answered at boot |
| Base expander PY32 (12 lights, servo power) | I2C 0x6F | answered at boot |
| Compass BMM150 | behind the BMI270 | identified itself (0x32); its field turns with the head |
| Infrared | send G5, receive G10 | M5Stack docs |
| Servos | UART1 TX6 RX7, 1 Mbaud, id 1 yaw, id 2 pitch | factory source |

I2C is port 1, SDA 12, SCL 11.

## What the official pages say (read 2026-12-26)
From https://docs.m5stack.com/en/StackChan and https://docs.m5stack.com/en/core/CoreS3.
- Turning: "360-degree continuous rotation", "No angle restriction is required for the X-axis". M5Stack's firmware stops at 128 degrees to each
  side; ours turns the full circle, -180 to 180 (see `neck.cpp`).
- Tilting: keep to 5 to 85 degrees; the ends can stall and damage the servo.
- USB: both ports carry power and data, but "it is recommended to use the port on the base to avoid accidents caused by motor movement". With the
  cable in the head port the robot pulled itself off a table.
- Microphones: two, on the ES7210. Speaker 1 W. Battery 550 mAh in the body; the CoreS3 page says 500.
- Camera GC0308, 640x480. No field of view is given. M5Stack's other GC0308 camera has 57.6 degrees, direction not said; if that is the diagonal,
  a photo is 47 wide and 37 high, close to the 50 used here. Not measured.
- Infrared: receiver IRM56384. The sender's part, place, angle and range are not given.

## Read from data sheets or measured (2026-12-26)
- Neck motors SCS0009 ([data sheet](https://files.seeedstudio.com/products/Feetech/SCS0009-Specifications.pdf)): 300 degrees over 1024 steps, 100 turns a
  minute at 6 V, 1.0 A when stalled, switches off after 2 s at 80 % load. Measured with the gyro: 0.308 degrees a step, 285 degrees a second at most. The
  position sensor covers about 315 of 360 degrees; behind the robot the gyro measures.
- Camera GC0308: 640x480, 16 pictures a second. Register 0x14 = 0x10 is the right way round.
- Microphone chip ES7210: 37.5 dB at most. Input 1 and 3 are microphones, input 2 is the speaker's own signal, input 4 is not connected. The speaker's
  signal overloads its input above about 24 dB; at 12 dB a tone read -28 dB.
- Battery: 550 mAh, charged at 300 mA (0.55 C). M5Stack charged at 700 mA (1.3 C).

## How each is proven
- By the robot itself: head (servo position plus motion sensor), speaker into microphone, camera image, sensor values.
- By eye: the screen and the colour of the lights. A render of the face proves the drawing, not the panel.
- With a prop: NFC needs a tag or card. Infrared has heard its own codes bounce back; a remote or appliance is
  the full test. The sender is in the back of the head: a TV seen at yaw 64 took
  volume codes with the head at yaw -90, pitch 45 and 80, and at none of the 14 other angles tried (2026-12-26).
  Where the receiver looks is not measured; it is assumed to sit beside the sender.
