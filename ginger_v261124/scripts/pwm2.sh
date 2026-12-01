set -e
# Control PWM for second set of LEDs
# First argument is period
# Second argument is cycle
# Units are nanoseconds in decimal

num_clock_period=$(($1*46037946/1000000000))
num_clock_cycle=$(($2*46037946/1000000000))
hex_period=$(printf "%X" $num_clock_period)
hex_cycle=$(printf "%X" $num_clock_cycle)

./msg W 80B3 $hex_period
./msg W 80B4 $hex_cycle

