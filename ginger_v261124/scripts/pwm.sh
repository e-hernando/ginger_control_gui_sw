set -e
# Control PWM for both set of LEDs
# First argument is period
# Second argument is cycle
# Units are nanoseconds in decimal

./pwm1.sh $1 $2
./pwm2.sh $1 $2


