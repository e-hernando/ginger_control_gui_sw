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
    QApplication, QButtonGroup, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QRadioButton, QSpinBox, QVBoxLayout, QWidget,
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

SURFACE_ID_ADDR, SURFACE_ID = 0xC006, 0xCAFE0401  # project code of the surface board
SONDE_ID_ADDR, SONDE_ID = 0x8006, 0xCAFE0215  # project code of the sonde board
SURFACE_FIRMWARE_ADDR = 0xC007
SONDE_FIRMWARE_ADDR = 0x8007
TEMPERATURE_ADDR = 0x8018
IMPACT_THRESHOLD_ADDR = 0x8051
IMPACT_DELAY_1_ADDR = 0x8052
FPS_MODE_ADDR = 0x8053  # 0: periodic, 1: one image after impact, 2: two images after impact
FRAME_PERIOD_ADDR = 0x8054  # in µs
EXPOSURE_ADDR = 0x8056  # in µs
IMPACT_DELAY_2_ADDR = 0x8057
GAIN_ADDR_H = 0x3515
GAIN_ADDR_L = 0x3514
PWM_PERIOD_ADDR = 0x80B1  # LED set 1, in FPGA clock counts
PWM_CYCLE_ADDR = 0x80B2
PWM_CLOCK_HZ = 46_037_946  # the pwm scripts convert nanoseconds to clock counts with this clock

READ_TIMEOUT = 3.0  # seconds before a register read is considered failed
NOT_AVAILABLE = "—"
TEMPERATURE_REFRESH_MS = 2000
MAX_READ_FAILURES = 2  # consecutive failed temperature reads before the camera is declared lost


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
        self.camera_present = False
        self.read_failures = 0

        self.video = VideoSurface()

        panel = QVBoxLayout()
        panel.addWidget(self._build_date_status())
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

        date_timer = QTimer(self)
        date_timer.timeout.connect(self._refresh_datetime)
        date_timer.start(100)

        fps_timer = QTimer(self)
        fps_timer.timeout.connect(self._refresh_status)
        fps_timer.start(1000)
        watchdog = QTimer(self)
        watchdog.timeout.connect(self._watch_stream)
        watchdog.start(100)
        temperature_timer = QTimer(self)
        temperature_timer.timeout.connect(self._refresh_temperature)
        temperature_timer.start(TEMPERATURE_REFRESH_MS)

        self._set_camera_present(False)
        self._show_message("Looking for the camera…")

    def _build_date_status(self):
        box = QGroupBox()
        form = QHBoxLayout(box)
        
        dateBox = QHBoxLayout()
        dateBox.setSpacing(0)
        hourBox = QHBoxLayout()
        hourBox.setSpacing(0)
        date_title = QLabel("Date : ")
        self.date_label = QLabel("CURRENT DATE")
        self.date_label.setStyleSheet("color: red; font-weight: bold")
        dateBox.addWidget(date_title)
        dateBox.addWidget(self.date_label)
        dateBox.addStretch()

        hour_title = QLabel("Hour : ")
        self.hour_label = QLabel("CURRENT HOUR")
        self.hour_label.setStyleSheet("color: red; font-weight: bold")
        hourBox.addWidget(hour_title)
        hourBox.addWidget(self.hour_label)
        hourBox.addStretch()
        form.addLayout(dateBox)
        form.addLayout(hourBox)
        return box

    def _build_status(self):
        box = QGroupBox("Status")
        form = QFormLayout(box)
        self.stream_status = QLabel("OFF")
        self.record_status = QLabel("OFF")
        self.fps_status = QLabel("0.0")
        self.surface_firmware = QLabel(NOT_AVAILABLE)
        self.sonde_firmware = QLabel(NOT_AVAILABLE)
        self.temperature = QLabel(NOT_AVAILABLE)
        form.addRow("Streaming:", self.stream_status)
        form.addRow("Recording:", self.record_status)
        form.addRow("Received FPS:", self.fps_status)
        form.addRow("Surface firmware:", self.surface_firmware)
        form.addRow("Sonde firmware:", self.sonde_firmware)
        form.addRow("Sensor temperature:", self.temperature)
        self.video_button = QPushButton("Find camera")
        self.video_button.clicked.connect(self._toggle_video)
        form.addRow(self.video_button)
        return box

    def _build_record(self):
        self.record_box = box = QGroupBox("Recording")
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

        def float_spin(low, high, value, suffix):
            box = QDoubleSpinBox()
            box.setDecimals(3)
            box.setRange(low, high)
            box.setValue(value)
            box.setSuffix(suffix)
            return box

        def apply_row(label, widget, script):
            button = QPushButton("Set")
            button.clicked.connect(lambda: self._run_script(script, widget.value()))
            row = QHBoxLayout()
            row.addWidget(widget, 1)
            row.addWidget(button)
            form.addRow(label, row)
            return widget, button

        fps_mode_row = QHBoxLayout()
        self.fps_mode_group = QButtonGroup(self)
        for mode, label in enumerate(("FPS", "1 after impact", "2 after impact")):
            button = QRadioButton(label)
            self.fps_mode_group.addButton(button, mode)
            fps_mode_row.addWidget(button)
        form.addRow("FPS mode:", fps_mode_row)
        self.frame_period_spin = float_spin(40, 1000, 40, " ms")
        self.delay_1_spin = spin(0, 10_000_000, 0, " µs")
        self.delay_2_spin = spin(0, 10_000_000, 0, " µs")
        form.addRow("Frame period:", self.frame_period_spin)
        self.threshold_spin = spin(0, 65535, 0)
        form.addRow("Impact threshold:", self.threshold_spin)
        form.addRow("Delay 1 after impact:", self.delay_1_spin)
        form.addRow("Delay 2 after impact:", self.delay_2_spin)
        frame_button = QPushButton("Set frame controls")
        frame_button.clicked.connect(self._apply_frame_controls)
        form.addRow(frame_button)
        self.fps_mode_group.buttonToggled.connect(lambda *_: self._update_mode_widgets())
        self.fps_mode_group.button(0).setChecked(True)

        self.exposure_spin, _ = apply_row("Exposure:", spin(1, 10_000_000, 10_000, " µs"), "exp.sh")
        self.gain_spin, _ = apply_row("Gain:", spin(0, 480, 0), "gain.sh")

        led_row = QHBoxLayout()
        self.led_group = QButtonGroup(self)
        for label, script in (("All", "pwm.sh"), ("Set 1", "pwm1.sh"), ("Set 2", "pwm2.sh")):
            button = QRadioButton(label)
            button.setProperty("script", script)
            self.led_group.addButton(button)
            led_row.addWidget(button)
        self.led_group.buttons()[0].setChecked(True)
        form.addRow("LEDs:", led_row)
        self.pwm_period = float_spin(0, 1000, 1000, " µs")
        self.pwm_duty = float_spin(0, 1000, 0, " µs")
        form.addRow("PWM period:", self.pwm_period)
        form.addRow("PWM duty:", self.pwm_duty)
        pwm_button = QPushButton("Set PWM")
        pwm_button.clicked.connect(self._apply_pwm)
        form.addRow(pwm_button)
        return self.controls

    def _update_mode_widgets(self):
        """Enables only the settings used by the selected FPS mode."""
        mode = self.fps_mode_group.checkedId()
        self.frame_period_spin.setEnabled(mode == 0)
        self.delay_1_spin.setEnabled(mode >= 1)
        self.delay_2_spin.setEnabled(mode == 2)
        self.threshold_spin.setEnabled(mode >= 1)

    def _apply_frame_controls(self):
        """Sets the FPS mode, then the values this mode uses (fps.sh itself selects mode 0)."""
        mode = self.fps_mode_group.checkedId()
        if mode == 0:
            steps = [("fps.sh", round(self.frame_period_spin.value() * 1000))]
        else:
            steps = [("fps_mode.sh", mode),
                     ("impact_threshold.sh", self.threshold_spin.value()),
                     ("frame_delay_1.sh", self.delay_1_spin.value())]
            if mode == 2:
                steps.append(("frame_delay_2.sh", self.delay_2_spin.value()))
        self._run_sequence(steps)

    def _apply_pwm(self):
        period, duty = self.pwm_period.value(), self.pwm_duty.value()
        if duty > period:
            self._show_message("PWM duty cannot exceed the period.", error=True)
            return
        # The pwm scripts take nanoseconds.
        script = self.led_group.checkedButton().property("script")
        self._run_script(script, round(period * 1000), round(duty * 1000))

    def _run_sequence(self, steps):
        """Runs (script, *values) steps one after the other, stopping at the first failure."""
        script, *values = steps[0]
        rest = steps[1:]
        self._run_script(script, *values,
                         on_success=(lambda _output: self._run_sequence(rest)) if rest else None)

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
            self.controls.setEnabled(self.camera_present)
            if code == 0 and exit_status == QProcess.NormalExit:
                self._show_message(f"{label}: OK")
                if on_success:
                    on_success(output)
            else:
                self._show_message(f"{label} failed: {output}", error=True)

        def failed(error):
            if error == QProcess.FailedToStart:
                self.controls.setEnabled(self.camera_present)
                self._show_message(f"Cannot start {label}", error=True)

        self.command.finished.connect(done)
        self.command.errorOccurred.connect(failed)
        self.command.start("bash", [script, *args])

    def _command_running(self):
        return self.command is not None and self.command.state() != QProcess.NotRunning

    def _read_register(self, address):
        """Reads a register; returns its integer value.

        Blocks until the script ends, so it must not run while a command uses the serial port.
        Raises RuntimeError on failure.
        """
        try:
            result = subprocess.run(["bash", "read.sh", f"{address:X}"], cwd=SCRIPTS_DIR,
                                    capture_output=True, text=True, timeout=READ_TIMEOUT)
        except (subprocess.TimeoutExpired, OSError) as error:
            raise RuntimeError(f"read {address:X}: {error}") from error
        output = (result.stdout + result.stderr).strip()
        if result.returncode != 0:
            raise RuntimeError(f"read {address:X}: {output or f'exit code {result.returncode}'}")
        match = re.search(r"Data ([0-9A-Fa-f]+)", output)
        if not match:
            raise RuntimeError(f"read {address:X}: unexpected output: {output}")
        return int(match.group(1), 16)

    def _probe_camera(self):
        """Checks the surface board, then the sonde board. Returns the problem found, or None."""
        for name, address, expected in (("Surface", SURFACE_ID_ADDR, SURFACE_ID),
                                        ("Sonde", SONDE_ID_ADDR, SONDE_ID)):
            try:
                code = self._read_register(address)
            except RuntimeError as error:
                return f"{name} not available ({error})"
            if code != expected:
                return f"{name} not available: project code {code:08X} instead of {expected:08X}"
        return None

    def _connect_camera(self):
        """Looks for the camera; when it answers, reads its current settings into the controls."""
        if self._command_running():
            return
        problem = self._probe_camera()
        if not problem:
            try:
                self._read_settings()
            except RuntimeError as error:
                problem = f"Cannot read the camera settings ({error})"
        if problem:
            self._set_camera_present(False, problem)
        else:
            self._set_camera_present(True, "Camera connected.")

    def _read_settings(self):
        """Reads the settings currently in the camera. Raises RuntimeError if a read fails."""
        read = self._read_register
        surface_firmware = read(SURFACE_FIRMWARE_ADDR)
        sonde_firmware = read(SONDE_FIRMWARE_ADDR)
        temperature = read(TEMPERATURE_ADDR)
        mode = read(FPS_MODE_ADDR)
        period = read(FRAME_PERIOD_ADDR)
        delay_1 = read(IMPACT_DELAY_1_ADDR)
        delay_2 = read(IMPACT_DELAY_2_ADDR)
        threshold = read(IMPACT_THRESHOLD_ADDR)
        exposure = read(EXPOSURE_ADDR)
        gain = (read(GAIN_ADDR_H) << 8) + read(GAIN_ADDR_L)
        pwm_period = read(PWM_PERIOD_ADDR)
        pwm_cycle = read(PWM_CYCLE_ADDR)

        self.surface_firmware.setText(f"{surface_firmware:08X}")
        self.sonde_firmware.setText(f"{sonde_firmware:08X}")
        self._show_temperature(temperature)
        button = self.fps_mode_group.button(mode)
        if button:
            button.setChecked(True)
        self.frame_period_spin.setValue(period / 1000)
        self.delay_1_spin.setValue(delay_1)
        self.delay_2_spin.setValue(delay_2)
        self.threshold_spin.setValue(threshold)
        self.exposure_spin.setValue(exposure)
        self.gain_spin.setValue(gain)
        self.pwm_period.setValue(pwm_period * 1e6 / PWM_CLOCK_HZ)
        self.pwm_duty.setValue(pwm_cycle * 1e6 / PWM_CLOCK_HZ)

    def _show_temperature(self, register):
        self.temperature.setText(f"{register / 1.2439 - 50:.1f} °C")

    def _refresh_temperature(self):
        """Shows the sensor temperature; repeated read failures mean the camera is gone."""
        if not self.camera_present or self._command_running():
            return
        try:
            self._show_temperature(self._read_register(TEMPERATURE_ADDR))
            self.read_failures = 0
        except RuntimeError as error:
            self.read_failures += 1
            if self.read_failures >= MAX_READ_FAILURES:
                self._set_camera_present(False, f"Camera lost ({error})")

    def _set_camera_present(self, present, message=None):
        """Switches between the connected IHM and the disconnected one (everything greyed out)."""
        self.camera_present = present
        self.read_failures = 0
        if not present:
            if self.pipeline:
                self._stop_video()
            for label in (self.surface_firmware, self.sonde_firmware, self.temperature):
                label.setText(NOT_AVAILABLE)
        self.controls.setEnabled(present)
        self.record_box.setEnabled(present)
        self._update_video_button()
        if message:
            self._show_message(message, error=not present)

    def _update_video_button(self):
        if not self.camera_present:
            self.video_button.setText("Find camera")
        else:
            self.video_button.setText("Stop video" if self.pipeline else "Start video")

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
        if not self.camera_present:
            self._connect_camera()
        elif self.pipeline:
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
        self._update_video_button()
        self._show_message("Waiting for the camera stream…")

    def _stop_video(self):
        if self.recorder:
            self._stop_recording()
        self.pipeline.get_bus().remove_signal_watch()
        self.pipeline.set_state(Gst.State.NULL)
        self.pipeline = self.valve = None
        self._set_streaming(False)
        self._update_video_button()

    def _set_streaming(self, streaming):
        self.streaming = streaming
        self.stream_status.setText("ON" if streaming else "OFF")
        self.stream_status.setStyleSheet("color: green; font-weight: bold" if streaming else "")
        self.record_button.setEnabled(streaming)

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
            message = "Stream lost." if was_streaming else "No stream received."
            # Without a stream, check whether the camera still answers on the serial port.
            problem = self._probe_camera()
            if problem:
                self._set_camera_present(False, f"{message} {problem}")
            else:
                self._show_message(message, error=True)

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

    def _refresh_datetime(self):
        now = datetime.now()
        date = now.date()
        hours = now.time()
        rounded_hours = hours.replace(hours.hour, hours.minute, hours.second, 0)
        self.date_label.setText(str(date))
        self.hour_label.setText(str(rounded_hours))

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


def main():
    Gst.init(None)
    app = QApplication(sys.argv)
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    window = MainWindow()
    window.show()
    QTimer.singleShot(0, window._connect_camera)  # once the window is up, look for the camera
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
