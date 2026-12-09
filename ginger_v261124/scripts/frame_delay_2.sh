set -e
# Set the delay between the impact and the second image (mode 2)
# Argument is the delay in microseconds in decimal

hex_delay=$(printf "%X" $1)

./msg W 8057 $hex_delay
