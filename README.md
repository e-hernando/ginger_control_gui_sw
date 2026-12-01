# ginger_control_gui_sw

GUI for Ginger camera display and control.

## How recording works

1. While recording, the video pipeline overwrites `/dev/shm/ginger_curr_img.bin` with each frame and
   posts a message on its bus.
2. The GUI receives the message and wakes up `recorder.py`, a separate process.
3. The recorder copies the frame under a timestamped name. The frame transformation is still a TODO.

At 25 FPS a recording takes about 157 MB/s (566 GB per hour).

## Setup (Ubuntu 24.04)

```bash
sudo apt install build-essential python3-gi python3-pyqt5 gir1.2-gst-plugins-base-1.0 \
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
./simulate_stream.sh              # local machine, 25 FPS
./simulate_stream.sh 127.0.0.1 10 # host and FPS
```

Display a recorded frame:

```bash
gst-launch-1.0 filesrc location=FRAME.bin blocksize=6291456 \
    ! video/x-raw,format=UYVY,width=2048,height=1536,framerate=25/1 \
    ! videoconvert ! imagefreeze ! xvimagesink
```
