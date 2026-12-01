set -e
# Firmware update of SONDE board
# Binary file sonde.bit must be present in local folder

./msg P sonde # update process
sleep 1
./msg W 8011 12345678 # reboot

