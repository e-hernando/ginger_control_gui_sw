set -e
# Set exposure time 
# Argument is duration in microseconds in decimal

hex_exp=$(printf "%X" $1)

./msg W 8056 $hex_exp # set the duration value in hex

