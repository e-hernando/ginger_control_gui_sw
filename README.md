# ginger_control_gui_sw

GUI for Ginger camera display and control.

## Camera detection

At startup, and each time **Find camera** is pressed, the GUI reads the surface project code (`0xC006`,
expected `CAFE0401`) then the sonde one (`0x8006`, expected `CAFE0215`). If one of them is missing, the
problem is displayed, every control is greyed out and the video button becomes **Find camera**.
The sensor temperature is read every 2 seconds; two failed reads in a row, or a lost stream with no
answer from the boards, put the GUI back in this disconnected state.

Once the camera is found, the current camera values (FPS mode, delays, threshold, exposure, gain, PWM)
are read back into the controls, and the firmware codes (`0xC007`, `0x8007`) and the sensor temperature
(`REG_18 / 1.2439 - 50`) are displayed.

## Frame modes

`FPS` is periodic (period in ms, 40 to 1000). `1 after impact` and `2 after impact` take one or two
images after the impact threshold (0 to 65535) is reached, each after its delay in µs.
The PWM period and duty are in µs (0 to 1000).

## How video works

The GUI starts without video. **Start video** opens the UDP listener; the first frame switches
Streaming to ON, which means the camera is present. If no frame arrives within 3 seconds (or if the
stream stops for 3 seconds later on), the listener is closed and Streaming goes back to OFF.
Recording is only available while Streaming is ON.

## How recording works

1. While recording, the video pipeline overwrites `/dev/shm/ginger_curr_img.bin` with each frame and
   posts a message on its bus.
2. The GUI receives the message and wakes up `recorder.py`, a separate process.
3. The recorder converts the frame to a 16-bit grayscale TIFF and saves it under a timestamped name.
   Each recording goes to its own `YYYY-MM-DD-HH:MM:SS` folder inside the selected destination
   (`records/` by default).

The camera sends each 12-bit pixel on 2 bytes `8N HH`: a marker 8 and the 4 least significant bits N,
then the 8 most significant bits HH. The conversion drops the marker and multiplies the value by 16 so that
the image uses the full 16-bit range (`8A 12` becomes the value 0x12A0). Dividing by 16 gives back the exact
camera value.

At 25 FPS a recording takes about 157 MB/s (566 GB per hour).

## Setup (Ubuntu 24.04)

```bash
sudo apt install build-essential python3-gi python3-pyqt5 gir1.2-gst-plugins-base-1.0 python3-pil python3-numpy \
    gstreamer1.0-tools gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-gl
cd ginger_v261124/dev_msg && cc msg.c serial.c maj.c -o ../scripts/msg
```

Enlarge the kernel UDP receive buffer, otherwise packets are dropped and frames are incomplete:

```bash
echo "net.core.rmem_max=33554432" | sudo tee /etc/sysctl.d/90-ginger.conf
sudo sysctl --system
```

The PC address must be 192.168.5.27. The serial port is `/dev/ttyUSB0` ; set `GINGER_PORT` to use another one.

## Usage

```bash
./ginger_gui.py
```

Without a camera, send a test stream from another terminal:

```bash
./simulate_stream.py                         # gradient, local machine, 25 FPS
./simulate_stream.py picture.png             # any still image, sent as grayscale
./simulate_stream.py --host 127.0.0.1 --fps 10 --port 40962
```

