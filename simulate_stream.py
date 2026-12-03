#!/usr/bin/env python3
"""Sends a still image as a fake camera stream, using the real camera pixel format.

Each grayscale pixel becomes a 12-bit value stored on 2 big-endian bytes starting with 0x8.
Without IMAGE, a horizontal gradient is sent.
"""
import argparse
import signal
import subprocess

from PIL import Image

WIDTH, HEIGHT = 2048, 1536
HIGH_BYTE = bytes(0x80 | (g >> 4) for g in range(256))
LOW_BYTE = bytes(((g & 0x0F) << 4) | (g >> 4) for g in range(256))  # 12-bit value = g * 257 / 16


def camera_frame(image_path):
    """Returns the raw camera bytes of the image, resized to the sensor size."""
    if image_path:
        gray = Image.open(image_path).convert("L").resize((WIDTH, HEIGHT))
    else:
        gray = Image.linear_gradient("L").rotate(90).resize((WIDTH, HEIGHT))
    gray = gray.tobytes()
    frame = bytearray(WIDTH * HEIGHT * 2)
    frame[0::2] = gray.translate(HIGH_BYTE)
    frame[1::2] = gray.translate(LOW_BYTE)
    return bytes(frame)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("image", nargs="?")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--fps", type=int, default=25)
    parser.add_argument("--port", type=int, default=40962)
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, signal.default_int_handler)

    pipeline = (
        f"fdsrc fd=0 blocksize={WIDTH * HEIGHT * 2} "
        f"! rawvideoparse format=uyvy width={WIDTH} height={HEIGHT} framerate={args.fps}/1 "
        f"! imagefreeze ! video/x-raw,framerate={args.fps}/1 ! identity sync=true "  # no is-live before GStreamer 1.18
        f"! rtpvrawpay mtu=8000 ! udpsink host={args.host} port={args.port}"
    )
    try:
        subprocess.run(["gst-launch-1.0", "-q", *pipeline.split()], input=camera_frame(args.image))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
