#!/usr/bin/env python3
"""
Saves each raw camera frame as a TIFF image under a timestamped name.

Usage: recorder.py CURRENT_FRAME DESTINATION_DIR
"""
import os
import sys
from datetime import datetime
import struct
from pathlib import Path

import numpy as np

FRAME_WIDTH, FRAME_HEIGHT = 2048, 1536
FRAME_BYTES = FRAME_WIDTH * FRAME_HEIGHT * 2


def convert_pixels(raw):
    """
    HH carries the 8 most significant bits and N the 4 least significant ones; the 8 is a marker.
    """
    # Read as little endian (auto reorder)
    words = np.frombuffer(raw, "<u2")
    
    # Take only the stronger byte 
    pixels = words & 0xFF00
    
    # Combine stronger byte (from above line) with lesser quartet x16 (equivalent to shift < by 4)
    pixels |= (words & 0x000F) << 4
    return pixels


def tiff_header(width, height):
    """Little-endian TIFF header for one uncompressed strip of 16-bit grayscale pixels."""
    entries = [  # tag, type (3 = SHORT, 4 = LONG), count, value
        (256, 4, 1, width), (257, 4, 1, height), (258, 3, 1, 16), (259, 3, 1, 1),
        (262, 3, 1, 1), (273, 4, 1, 0), (277, 3, 1, 1), (278, 4, 1, height),
        (279, 4, 1, width * height * 2),
    ]
    entries[5] = (273, 4, 1, 8 + 2 + 12 * len(entries) + 4)
    ifd = struct.pack("<H", len(entries))
    ifd += b"".join(struct.pack("<HHII", *entry) for entry in entries)
    return b"II*\x00" + struct.pack("<I", 8) + ifd + struct.pack("<I", 0)


def save_frame(source, destination, last_id=None):
    """Converts the current frame to TIFF unless it was already saved, and returns its identity."""
    with open(source, "rb") as frame:
        ## Récupérer les attributs du fichier 
        info = os.fstat(frame.fileno())
        frame_id = (info.st_ino, info.st_mtime_ns)
        if frame_id == last_id:
            return last_id
        raw = frame.read()
        if len(raw) != FRAME_BYTES:
            raise ValueError(f"{source}: {len(raw)} bytes, expected {FRAME_BYTES}")
        written_at = datetime.fromtimestamp(info.st_mtime_ns / 1e9)
        target = Path(destination) / f"ginger_{written_at:%Y%m%d_%H%M%S_%f}.tif"
        output = open(target, "xb")
        try:
            with output:
                output.write(tiff_header(FRAME_WIDTH, FRAME_HEIGHT))
                output.write(convert_pixels(raw))
        except OSError:
            target.unlink(missing_ok=True)
            raise
    return frame_id


def main():
    source, destination = sys.argv[1:3]
    last_id = None
    for _ in sys.stdin:
        last_id = save_frame(source, destination, last_id)


if __name__ == "__main__":
    main()
