set -e
# Set sensor gain 
# Argument is gain value in decimal
# Valid range is 0 to 480 (unchecked)

val_high=$(($1/256))
val_low=$(($1%256))

hex_h=$(printf "%X" $val_high)
hex_l=$(printf "%X" $val_low)

./msg W 3515 $hex_h 
./msg W 3514 $hex_l

