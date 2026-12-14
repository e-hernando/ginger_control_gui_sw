
LEDs must blink slowly on both sonde and surface boards
Make sure baud rate is 115.2KBd. Use minicom to set it if problems.

--------
Scripts:
--------

./fps.sh XXX       Set FPS to XXX in microseconds, decimal
./exp.sh XXX       Set exposure to XXX in microseconds, decimal
./gain.sh XXX      Set gain to XXX range 0 to 480, decimal
./pwm1.sh XXX YYY  Set PWM for 1st LEDs: XXX is period, YYY is cycle, in nanoseconds, decimal
./pwm2.sh XXX YYY  Set PWM for 2nd LEDs: XXX is period, YYY is cycle, in nanoseconds, decimal
./pwm.sh XXX YYY   Set PWM for all LEDs: XXX is period, YYY is cycle, in nanoseconds, decimal
./fps_mode.sh X    Select FPS mode: 0 periodic, 1 one image after impact, 2 two images after impact
./frame_delay_1.sh XXX  Delay of the 1st image after impact, microseconds, decimal
./frame_delay_2.sh XXX  Delay of the 2nd image after impact, microseconds, decimal
./impact_threshold.sh XXX  Impact threshold, range 0 to 65535, decimal
./read.sh ADDR     Read register ADDR (hexadecimal), prints "Data XX"
./as.sh            Display stream statistics
./maj_sonde.sh     Perform firmware update for sonde board
./maj_surface.sh   Perform firmware update for surface board

--------------
Display video:
--------------

Put the PC in 192.168.5.27 and start the video stream with:

gst-launch-1.0 udpsrc port=40962 caps="application/x-rtp, sampling=(string)YCbCr-4:2:2, width=(string)2048, height=(string)1536" ! rtpvrawdepay ! videoconvert ! xvimagesink
gst-launch-1.0 udpsrc port=40962 caps="application/x-rtp, sampling=(string)YCbCr-4:2:2, width=(string)2048, height=(string)1536" ! rtpvrawdepay ! videoconvert ! fpsdisplaysink

-----------------
Low level access:
-----------------

Read from surface:
./msg R C007 (example date code register)

Write & Read from surface (FPGA test register):
./msg W C009 87654321
./msg R C009

Read from sonde (FPGA):
./msg R 8007 (example date code register)

Write & Read from sonde (FPGA test register):
./msg W 8009 12345678
./msg R 8009

Mise à jour:
./msg P sonde
./msg P surface

Reboot:
./msg W 8011 12345678 (sonde)
./msg W C011 12345678 (surface)

Stats sensor mipi (on sonde bd):
./msg R 8060
./msg R 8061
./msg R 8062
./msg R 8063
./msg R 8064
./msg R 8065
./msg R 8066
./msg R 8067

Sensor registers:
./msg W 3014 13
./msg R 3014



