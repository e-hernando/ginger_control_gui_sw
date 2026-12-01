#include <stdio.h>
#include <stdlib.h>
#include <fcntl.h> // Contains file controls like O_RDWR
#include <unistd.h>
#include <errno.h>
#include <termios.h>

extern unsigned char buf_tx[], buf_rx[];
int serial_port;
struct termios serial_termios;

void serial_open(void)
{
  serial_port = open("/dev/ttyUSB0", O_RDWR | O_NOCTTY | O_NDELAY | O_NONBLOCK, 0666);
  if (serial_port < 0) {printf("Error opening serial port\n"); exit(0);}
  tcgetattr(serial_port, &serial_termios);
  cfmakeraw(&serial_termios);
  cfsetspeed(&serial_termios, B115200);
  if (tcsetattr(serial_port, TCSANOW, &serial_termios) != 0) {printf("Error setting serial port\n"); exit(0);}
}

void serial_close(void)
{
  int rtn = close(serial_port); 
  if (rtn < 0) {printf("Error closing serial port\n"); exit(0);}
}

void tx_ch(char c)
{
  int nByteXfr = write(serial_port, &c, 1); 
  if (nByteXfr < 0) {printf("Error writing to serial port\n"); exit(0);}
}

void serial_tx(int n)
{
  int i, cs=0;
  
  for (i=0; i<n; i++) cs += buf_tx[i];
  buf_tx[n] = -cs;
  
  i = 0;
  while(i<=n) {tx_ch(buf_tx[i]); i++;}
}

int serial_rx(int n, unsigned *dat)
{
  int n_xfr, i, cs=0;
  unsigned int rd_dat;

  n_xfr = read(serial_port, buf_rx, n); 
//  for (i=0; i<n_xfr; i++) printf("%02X\n", buf_rx[i]);
  if (n_xfr != n) {printf("Error reading from serial port\n"); exit(0);}
    
  if (n == 4) rd_dat = buf_rx[2];
  else rd_dat = (buf_rx[2] << 24) | (buf_rx[3] << 16) | (buf_rx[4] << 8) | buf_rx[5]; 
  for (i=0; i<n; i++) cs += buf_rx[i];
//  for (i=0; i<n; i++) {cs += buf_rx[i]; printf("%02X %02X\n", buf_rx[i], cs);}
  
  *dat = rd_dat;
  if ((255&cs) == 0) return(0); else return(-1);
}

void serial_flush(void)
{
  char rd_ch;
  int n_xfr;

  n_xfr = read(serial_port, &rd_ch, 1);
  while (n_xfr == 1) {n_xfr = read(serial_port, &rd_ch, 1);}
}


