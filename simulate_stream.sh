#!/usr/bin/env bash
# Sends a test video stream mimicking the camera.
# Usage: ./simulate_stream.sh [host] [fps]
exec gst-launch-1.0 videotestsrc is-live=true pattern=smpte ! timeoverlay font-desc="Sans 48" \
  ! video/x-raw,format=UYVY,width=2048,height=1536,framerate="${2:-25}"/1 \
  ! rtpvrawpay mtu=8000 ! udpsink host="${1:-127.0.0.1}" port=40962
