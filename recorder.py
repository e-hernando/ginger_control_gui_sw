#!/usr/bin/env python3
"""
Usage: recorder.py CURRENT_FRAME DESTINATION_DIR
"""
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path


def save_frame(source, destination, last_id=None):
    with open(source, "rb") as frame:
        ## Récupérer les attributs du fichier 
        info = os.fstat(frame.fileno())
        frame_id = (info.st_ino, info.st_mtime_ns)
        if frame_id == last_id:
            return last_id
        written_at = datetime.fromtimestamp(info.st_mtime_ns / 1e9)
        target = Path(destination) / f"ginger_{written_at:%Y%m%d_%H%M%S_%f}.bin"
        output = open(target, "xb")
        try:
            with output:
                # TODO: frame transformation 
                shutil.copyfileobj(frame, output, 1 << 20)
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
