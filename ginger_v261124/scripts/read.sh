set -e
# Read a register
# Argument is the register address in hexadecimal
# Prints "Data XX" (8 bits) or "Data XXXXXXXX" (32 bits, addresses 8000 and above), value in hexadecimal

./msg R $1
