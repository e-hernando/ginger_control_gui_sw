set -e
# Set FPS for periodic mode
# Argument is period in microseconds in decimal

hex_fps=$(printf "%X" $1)

./msg W 8053 0 # force FPS mode
./msg W 8054 $hex_fps # set the period value in hex

