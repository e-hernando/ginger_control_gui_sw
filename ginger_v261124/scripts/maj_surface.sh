set -e
# Firmware update of SURFACE board
# Binary file surface.bit must be present in local folder

./msg P surface # update process
sleep 1
./msg W C011 12345678 # reboot

