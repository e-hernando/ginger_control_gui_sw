#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <fcntl.h> // Contains file controls like O_RDWR
#include <unistd.h>
#include <errno.h>
#include <termios.h>
#include <poll.h>
#include <sys/file.h>

#define RX_TIMEOUT_MS 500

extern unsigned char buf_tx[], buf_rx[];
int serial_port;
struct termios serial_termios;

/* Opens $GINGER_PORT (default /dev/ttyUSB0) and locks it against concurrent msg calls. */
void serial_open(void)
{
  const char *port = getenv("GINGER_PORT");
  if (port == NULL) port = "/dev/ttyUSB0";
  serial_port = open(port, O_RDWR | O_NOCTTY | O_NDELAY | O_NONBLOCK, 0666);
  if (serial_port < 0) {printf("Error opening serial port %s: %s\n", port, strerror(errno)); exit(EXIT_FAILURE);}
  if (flock(serial_port, LOCK_EX | LOCK_NB) != 0) {printf("Error: serial port %s is busy\n", port); exit(EXIT_FAILURE);}
  tcgetattr(serial_port, &serial_termios);
  cfmakeraw(&serial_termios);
  cfsetspeed(&serial_termios, B115200);
  if (tcsetattr(serial_port, TCSANOW, &serial_termios) != 0) {printf("Error setting serial port\n"); exit(EXIT_FAILURE);}
}

void serial_close(void)
{
  int rtn = close(serial_port); 
  if (rtn < 0) {printf("Error closing serial port\n"); exit(EXIT_FAILURE);}
}

void tx_ch(char c)
{
  int nByteXfr = write(serial_port, &c, 1); 
  if (nByteXfr != 1) {printf("Error writing to serial port\n"); exit(EXIT_FAILURE);}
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
  int n_xfr = 0, i, r, cs=0;
  unsigned int rd_dat;
  struct pollfd pfd = {serial_port, POLLIN, 0};

  while (n_xfr < n)
    {
    if (poll(&pfd, 1, RX_TIMEOUT_MS) <= 0) break;
    r = read(serial_port, buf_rx + n_xfr, n - n_xfr);
    if (r <= 0) break;
    n_xfr += r;
    }
//  for (i=0; i<n_xfr; i++) printf("%02X\n", buf_rx[i]);
  if (n_xfr != n) {printf("Error reading from serial port\n"); exit(EXIT_FAILURE);}
    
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


