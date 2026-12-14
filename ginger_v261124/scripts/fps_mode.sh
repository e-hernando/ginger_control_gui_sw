set -e
# Select the FPS mode
# Argument is the mode in decimal: 0 periodic (see fps.sh), 1 one image after impact, 2 two images after impact

hex_mode=$(printf "%X" $1)

./msg W 8053 $hex_mode
