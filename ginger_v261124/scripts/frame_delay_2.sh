set -e

hex_fps=$(printf "%X" $1)

./msg W 8057 $hex_fps # set the period value in hex

