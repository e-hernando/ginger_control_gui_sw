set -e
# Set the delay between the impact and the first image (modes 1 and 2)
# Argument is the delay in microseconds in decimal

hex_delay=$(printf "%X" $1)

./msg W 8052 $hex_delay
