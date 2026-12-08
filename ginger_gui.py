#!/usr/bin/env python3
"""Ginger camera GUI: live display, raw frame recording and camera controls."""
import os
import re
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

# Embedding the video relies on X11 window handles, including on Wayland desktops (XWayland).
os.environ["QT_QPA_PLATFORM"] = "xcb"
os.environ["GST_GL_WINDOW"] = "x11"

import gi

gi.require_version("Gst", "1.0")
gi.require_version("GstVideo", "1.0")
from gi.repository import Gst, GstVideo  # noqa: E402
from PyQt5.QtCore import QProcess, Qt, QTimer  # noqa: E402
from PyQt5.QtWidgets import (  # noqa: E402
    QApplication, QButtonGroup, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QPushButton, QRadioButton, QSpinBox, QSplitter, QVBoxLayout, QWidget,
)

ROOT = Path(__file__).resolve().parent
SCRIPTS_DIR = ROOT / "ginger_v261124" / "scripts"
CURRENT_FRAME = Path("/dev/shm/ginger_curr_img.bin")
UDP_PORT = 40962
UDP_BUFFER_BYTES = 32 * 1024 * 1024
NO_STREAM_TIMEOUT = 3.0  # seconds without a frame before the camera is considered absent

PIPELINE = f"""
udpsrc port={UDP_PORT} buffer-size={UDP_BUFFER_BYTES}
  caps="application/x-rtp, sampling=(string)YCbCr-4:2:2, depth=(string)8,
        width=(string)2048, height=(string)1536"
! rtpvrawdepay ! tee name=split
split. ! queue max-size-buffers=2 max-size-bytes=0 max-size-time=0 leaky=downstream
       ! glimagesink name=display sync=false
split. ! queue max-size-buffers=2 max-size-bytes=0 max-size-time=0 leaky=downstream
       ! valve name=record_valve drop=true
       ! multifilesink location={CURRENT_FRAME} post-messages=true sync=false async=false
"""

SONDE_ADDR=0x8006
SURFACE_ADDR=0xC006
FIRMWARE_CODE_ADDR=0xC007
TEMP_ADDR=0x8018

EXPOSURE_ADDR=0x8056
FPS_MODE_ADDR=0x8053
FRAME_PERIOD_ADDR=0x8054
IMPACT_DELAY_1_ADDR=0x8052
IMPACT_DELAY_2_ADDR=0x8057
GAIN_ADDR_H=0x3515
GAIN_ADDR_L=0x3514
PWM_PERIOD_ADDR=0x80B1
PWM_CYCLE_ADDR=0x80B2


class VideoSurface(QWidget):
    """Native window that GStreamer draws into, never painted by Qt."""

    def __init__(self):
        super().__init__()
        self.setAttribute(Qt.WA_NativeWindow)
        self.setAttribute(Qt.WA_PaintOnScreen)
        self.setMinimumSize(800, 600)

    def paintEngine(self):
        return None


class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Camera control")
        self.recorder = None
        self.command = None
        self.pipeline = None
        self.valve = None
        self.streaming = False
        self.listen_started = 0.0
        self.last_frame = None
        self.frame_count = 0
        self.last_tick = time.monotonic()

        self.video = VideoSurface()

        panel = QVBoxLayout()
        panel.addWidget(self._build_status())
        panel.addWidget(self._build_record())
        panel.addWidget(self._build_controls())
        panel.addStretch()
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setTextInteractionFlags(Qt.TextSelectableByMouse)
        panel.addWidget(self.message)
        side = QWidget()
        side.setLayout(panel)
        side.setFixedWidth(470)

        layout = QHBoxLayout(self)
        layout.addWidget(self.video, 1)
        layout.addWidget(side)

        timer = QTimer(self)
        timer.timeout.connect(self._refresh_status)
        timer.start(1000)
        watchdog = QTimer(self)
        watchdog.timeout.connect(self._watch_stream)
        watchdog.start(100)

    def _build_status(self):
        box = QGroupBox("Status")
        form = QFormLayout(box)
        self.stream_status = QLabel("OFF")
        self.record_status = QLabel("OFF")
        self.fps_status = QLabel("0.0")
        form.addRow("Streaming:", self.stream_status)
        form.addRow("Recording:", self.record_status)
        form.addRow("Received FPS:", self.fps_status)
        self.video_button = QPushButton("Start video")
        self.video_button.clicked.connect(self._toggle_video)
        form.addRow(self.video_button)
        return box

    def _build_record(self):
        box = QGroupBox("Recording")
        layout = QVBoxLayout(box)
        row = QHBoxLayout()
        self.destination = QLineEdit(str(ROOT / "records"))
        self.destination.setReadOnly(True)
        self.browse_button = QPushButton("Browse…")
        self.browse_button.clicked.connect(self._choose_destination)
        row.addWidget(self.destination)
        row.addWidget(self.browse_button)
        layout.addLayout(row)
        self.record_button = QPushButton("Start recording")
        self.record_button.clicked.connect(self._toggle_recording)
        self.record_button.setEnabled(False)
        layout.addWidget(self.record_button)
        return box

    def _build_controls(self):
        self.controls = QGroupBox("Camera controls")
        form = QFormLayout(self.controls)

        def spin(low, high, value, suffix=""):
            box = QSpinBox()
            box.setRange(low, high)
            box.setValue(value)
            box.setSuffix(suffix)
            return box

        def apply_row(label, widget, script) -> list[QWidget]:
            button = QPushButton("Set")
            button.clicked.connect(lambda: self._run_script(script, widget.value()))
            row = QHBoxLayout()
            row.addWidget(widget, 1)
            row.addWidget(button)
            form.addRow(label, row)
            return [widget,button]

        # The FPS mode radiobuttons
        fps_mode_row = QHBoxLayout()
        self.fps_mode_group = QButtonGroup(self)
        for label in ("FPS", "1 after impact", "2 after impact"):
            button = QRadioButton(label)
            button.setProperty("script", "fps_mode.sh")
            self.fps_mode_group.addButton(button)
            fps_mode_row.addWidget(button)
        self.fps_mode_group.buttons()[0].setChecked(True)
        form.addRow("FPS Mode:", fps_mode_row)
        self.frame_period_spin = spin(1, 10_000_000, 40_000, " µs")
        self.delay_1_spin= spin(1, 10_000_000, 40_000, " µs")
        self.delay_2_spin= spin(1, 10_000_000, 40_000, " µs")
        form.addRow("Frame period:", self.frame_period_spin)
        form.addRow("Delay 1 after impact:", self.delay_1_spin)
        form.addRow("Delay 2 after impact:", self.delay_2_spin)
        fps_mode_button = QPushButton("Set Frame Controls")
        fps_mode_button.clicked.connect()


        self.exposure_spin, self.exposure_button = apply_row("Exposure:", spin(1, 10_000_000, 10_000, " µs"), "exp.sh")
        self.gain_spin, self.gain_button = apply_row("Gain:", spin(0, 480, 0), "gain.sh")

        # The PWM Mode radiobuttons
        led_row = QHBoxLayout()
        self.led_group = QButtonGroup(self)
        for label, script in (("All", "pwm.sh"), ("Set 1", "pwm1.sh"), ("Set 2", "pwm2.sh")):
            button = QRadioButton(label)
            button.setProperty("script", script)
            self.led_group.addButton(button)
            led_row.addWidget(button)
        self.led_group.buttons()[0].setChecked(True)
        form.addRow("LEDs:", led_row)
        self.pwm_period = spin(0, 1_000_000_000, 1_000_000, " ns")
        self.pwm_duty = spin(0, 1_000_000_000, 0, " ns")
        form.addRow("PWM period:", self.pwm_period)
        form.addRow("PWM duty:", self.pwm_duty)
        pwm_button = QPushButton("Set PWM")
        pwm_button.clicked.connect(self._apply_pwm)
        form.addRow(pwm_button)
        return self.controls

    def _apply_pwm(self):
        period, duty = self.pwm_period.value(), self.pwm_duty.value()
        if duty > period:
            self._show_message("PWM duty cannot exceed the period.", error=True)
            return
        self._run_script(self.led_group.checkedButton().property("script"), period, duty)

    def _run_script(self, script, *values, on_success=None):
        """Runs one camera script at a time, since they all share the serial port.

        on_success, if given, is called with the script output once it exits with code 0.
        """
        args = [str(v) for v in values]
        label = " ".join([script, *args])
        self.controls.setEnabled(False)
        self._show_message(f"Running {label}…")
        self.command = QProcess(self)
        self.command.setWorkingDirectory(str(SCRIPTS_DIR))
        self.command.setProcessChannelMode(QProcess.MergedChannels)

        def done(code, exit_status):
            output = bytes(self.command.readAll()).decode(errors="replace").strip()
            self.controls.setEnabled(True)
            if code == 0 and exit_status == QProcess.NormalExit:
                self._show_message(f"{label}: OK")
                if on_success:
                    on_success(output)
            else:
                self._show_message(f"{label} failed: {output}", error=True)

        def failed(error):
            if error == QProcess.FailedToStart:
                self.controls.setEnabled(True)
                self._show_message(f"Cannot start {label}", error=True)

        self.command.finished.connect(done)
        self.command.errorOccurred.connect(failed)
        self.command.start("bash", [script, *args])

    def _read_register(self, address):
        """Reads a register (hexadecimal address); returns its integer value.

        Blocks until the script ends. Raises subprocess.SubprocessError or ValueError on failure.
        """
        result = subprocess.run(["bash", "read.sh", f"{address:X}"], cwd=SCRIPTS_DIR,
                                capture_output=True, text=True, check=True, timeout=3)
        match = re.search(r"Data ([0-9A-Fa-f]+)", result.stdout)
        if not match:
            raise ValueError(f"read.sh {address:X}: unexpected output: {result.stdout.strip()}")
        return int(match.group(1), 16)

    def _on_camera_disconnected(self):
        """ Triggers when the camera is considered to be disconnected ; disable all controls except for start camera """
        self.browse_button.setEnabled(False)
        self.record_button.setEnabled(False)
        self.pwm_duty.setEnabled(False)
        self.pwm_period.setEnabled(False)
        self.frame_period_spin.setEnabled(False)
        self.exposure_spin.setEnabled(False)
        self.exposure_button.setEnabled(False)
        self.gain_spin.setEnabled(False)
        self.gain_button.setEnabled(False)

        self.video_button = QPushButton("Find Camera")
        self.video_button.clicked.connect(self._find_camera)


    def _on_camera_connected(self):
        self.browse_button.setEnabled(False)
        self.record_button.setEnabled(True)
        self.pwm_duty.setEnabled(True)
        self.pwm_period.setEnabled(True)
        self.frame_period_spin.setEnabled(True)
        self.exposure_spin.setEnabled(True)
        self.exposure_button.setEnabled(True)
        self.gain_spin.setEnabled(True)
        self.gain_button.setEnabled(True)

        self.video_button = QPushButton("Start video")
        self.video_button.clicked.connect(self._start_video)

    def _find_camera(self):
        if self.readSurface:
            self._show_message("Camera reconnected.", error=False)
            
            self._on_camera_connected()
        else:
            self._show_message("Could not find the camera", error=True)


    def _choose_destination(self):
        folder = QFileDialog.getExistingDirectory(self, "Recording folder", self.destination.text())
        if folder:
            self.destination.setText(folder)

    def _toggle_recording(self):
        if self.recorder:
            self._stop_recording()
        else:
            self._start_recording()

    def _start_recording(self):
        folder = Path(self.destination.text()) / datetime.now().strftime("%Y-%m-%d-%H:%M:%S")
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            self._show_message(f"Cannot create {folder}: {error}", error=True)
            return
        recorder = QProcess(self)
        recorder.setProcessChannelMode(QProcess.ForwardedOutputChannel)
        recorder.finished.connect(lambda *_: self._on_recorder_exit(recorder))
        recorder.start(sys.executable, [str(ROOT / "recorder.py"), str(CURRENT_FRAME), str(folder)])
        if not recorder.waitForStarted(3000):
            self._show_message("Cannot start the recorder process.", error=True)
            return
        self.recorder = recorder
        self.valve.set_property("drop", False)
        self._set_recording_widgets(True)
        self._show_message(f"Recording to {folder}")

    def _stop_recording(self):
        """Closes the recorder input; it exits once the pending frames are saved."""
        self.valve.set_property("drop", True)
        recorder, self.recorder = self.recorder, None
        recorder.closeWriteChannel()
        self._set_recording_widgets(False)
        self._show_message("Recording stopped.")

    def _on_recorder_exit(self, recorder):
        crashed = recorder.exitStatus() != QProcess.NormalExit or recorder.exitCode() != 0
        error = bytes(recorder.readAllStandardError()).decode(errors="replace").strip()
        if recorder is self.recorder:
            self._stop_recording()
            crashed = True
        if crashed:
            last_line = error.splitlines()[-1] if error else "unknown error"
            self._show_message(f"Recorder failed: {last_line}", error=True)

    def _set_recording_widgets(self, recording):
        self.record_button.setText("Stop recording" if recording else "Start recording")
        self.record_status.setText("ON" if recording else "OFF")
        self.record_status.setStyleSheet("color: red; font-weight: bold" if recording else "")
        self.browse_button.setEnabled(not recording)

    def _toggle_video(self):
        if self.pipeline:
            self._stop_video()
        else:
            self._start_video()

    def _start_video(self):
        self.pipeline = Gst.parse_launch(PIPELINE)
        self.valve = self.pipeline.get_by_name("record_valve")
        display = self.pipeline.get_by_name("display")
        GstVideo.VideoOverlay.set_window_handle(display, int(self.video.winId()))
        split_pad = self.pipeline.get_by_name("split").get_static_pad("sink")
        split_pad.add_probe(Gst.PadProbeType.BUFFER, self._count_frame)

        # Qt runs on the GLib main loop on Linux, so bus signals are delivered on the GUI thread.
        bus = self.pipeline.get_bus()
        bus.add_signal_watch()
        bus.connect("message::element", self._on_element_message)
        bus.connect("message::error", self._on_pipeline_error)
        self.last_frame = None
        self.listen_started = time.monotonic()
        if self.pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            self._stop_video()
            self._show_message("The video pipeline failed to start.", error=True)
            return
        self.video_button.setText("Stop video")
        self._show_message("Waiting for the camera stream…")

    def _stop_video(self):
        if self.recorder:
            self._stop_recording()
        self.pipeline.get_bus().remove_signal_watch()
        self.pipeline.set_state(Gst.State.NULL)
        self.pipeline = self.valve = None
        self._set_streaming(False)
        self.video_button.setText("Start video")

    def _set_streaming(self, streaming):
        self.streaming = streaming
        self.stream_status.setText("ON" if streaming else "OFF")
        self.stream_status.setStyleSheet("color: green; font-weight: bold" if streaming else "")
        self.record_button.setEnabled(streaming)
        if streaming:
            self._on_camera_connected()

    def _on_camera_connected(self):
        """Called each time the stream starts, meaning the camera is present.

        The camera registers may differ from the GUI defaults, this is where they will be read back.
        """
        self._show_message("Camera connected.")

    def _watch_stream(self):
        """Switches the status to ON on the first frame, and stops the video if frames stop coming."""
        if not self.pipeline:
            return
        if self.last_frame is not None and not self.streaming:
            self._set_streaming(True)
        reference = self.last_frame if self.last_frame is not None else self.listen_started
        if time.monotonic() - reference > NO_STREAM_TIMEOUT:
            was_streaming = self.streaming
            self._stop_video()
            self._show_message(
                "Stream lost." if was_streaming else "No stream received, is the camera connected?",
                error=True)

    def _count_frame(self, _pad, _info):
        self.frame_count += 1
        self.last_frame = time.monotonic()
        return Gst.PadProbeReturn.OK

    def _on_element_message(self, _bus, message):
        if self.recorder and message.get_structure().get_name() == "GstMultiFileSink":
            self.recorder.write(b"\n")

    def _on_pipeline_error(self, _bus, message):
        error, _debug = message.parse_error()
        self._stop_video()
        self._show_message(f"Pipeline error: {error.message}", error=True)

    def _refresh_status(self):
        now = time.monotonic()
        frames, self.frame_count = self.frame_count, 0
        fps = frames / (now - self.last_tick)
        self.last_tick = now
        self.fps_status.setText(f"{fps:.1f}")

    def _show_message(self, text, error=False):
        self.message.setStyleSheet("color: red" if error else "")
        self.message.setText(text)

    def closeEvent(self, event):
        if self.command and self.command.state() != QProcess.NotRunning:
            if not self.command.waitForFinished(3000):
                QMessageBox.warning(self, "Ginger", "A camera command is still running.")
                event.ignore()
                return
        recorder = self.recorder
        if recorder:
            self._stop_recording()
            recorder.waitForFinished(3000)
        if self.pipeline:
            self._stop_video()
        CURRENT_FRAME.unlink(missing_ok=True)
        event.accept()

    def readSurface(self):
        
        surface = self._read_register(SURFACE_ADDR)
        if surface == 0xCAFE0401:
            return True
        return False

    def readSonde(self):
        
        sonde = self._read_register(SONDE_ADDR)
        if sonde == 0xCAFE0215:
            return True
        return False

    def readFps(self):

        fps = self._read_register(FRAME_PERIOD_ADDR)

        return fps

    def readGain(self):
        gain_h = self._read_register(GAIN_ADDR_H)
        gain_l = self._read_register(GAIN_ADDR_L)

        gain = gain_h << 8 + gain_l
        return gain

    def readExposure(self):
        exposure = self._read_register(EXPOSURE_ADDR)
        return exposure

    def readPwmPeriod(self):
        pwmPeriod = self._read_register(PWM_PERIOD_ADDR)
        return pwmPeriod

    def readPwmCycle(self):
        pwmCycle = self._read_register(PWM_CYCLE_ADDR)
        return pwmCycle
        

def main():
    Gst.init(None)
    app = QApplication(sys.argv)
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    window = MainWindow()
    window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
