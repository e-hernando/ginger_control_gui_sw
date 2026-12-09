set -e
# Set the impact detection threshold
# Argument is the threshold in decimal, range 0 to 65535

hex_threshold=$(printf "%X" $1)

./msg W 8051 $hex_threshold
