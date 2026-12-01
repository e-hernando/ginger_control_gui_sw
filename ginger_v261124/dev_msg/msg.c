// build as cc msg.c serial.c maj.c -o msg

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include </usr/include/unistd.h>

unsigned char buf_tx[300], buf_rx[10];

void serial_tx(int n);
int serial_rx(int n, unsigned int *dat);
void serial_flush(void);
void serial_open(void);
void serial_close(void);
void maj_256_512K(int trgt);

#define DLY_SHORT 5000
#define DLY_LONG 15000
 
void parse_w(int argc, char * argv[])
{
  unsigned int add, dat;
  int sts;
  
  if (argc < 4) {printf("Missing address & data \n"); exit(0);}
  sscanf(argv[2], "%x", &add);
  sscanf(argv[3], "%x", &dat);
  
  serial_flush();
  if (add & 0x8000) 
    {
    sprintf(buf_tx, "%c%c%c%c%c%c%c", 'W', add>>8, add, dat>>24, dat>>16, dat>>8, dat);
    serial_tx(7);
    }
  else 
    {
    sprintf(buf_tx, "%c%c%c%c", 'W', add>>8, add, dat);
    serial_tx(4);
    }
  usleep(DLY_SHORT);
  sts = serial_rx(3, &dat); 
  if (sts == -1) {printf("Error checksum PARSE W\n"); exit(0);} 
}

void parse_r(int argc, char * argv[])
{
  unsigned int add, dat;
  int sts;
  
  if (argc < 3) {printf("Missing address \n"); exit(0);}
  sscanf(argv[2], "%x", &add);

  sprintf(buf_tx, "%c%c%c", 'R', add>>8, add);
  serial_flush(); 
  serial_tx(3);  
  if (add & 0x8000) 
    {
    usleep(DLY_SHORT);
    sts = serial_rx(7, &dat); 
    if (sts == -1) {printf("Error checksum PARSE R\n"); exit(0);} else printf("Data %08X\n", dat);
    }
  else 
    {
    usleep(DLY_LONG);
    sts = serial_rx(4, &dat);
    if (sts == -1) {printf("Error checksum PARSE R\n"); exit(0);} else printf("Data %02X\n", 255&dat);
    }
}

void parse_p(int argc, char * argv[])
{
  if (argc < 3) {printf("Missing target \n"); exit(0);}
  if (strncmp(argv[2], "sonde", 5) == 0) maj_256_512K(0);
  else if (strncmp(argv[2], "surface", 5) == 0) maj_256_512K(1);
  else {printf("Unknow target \n"); exit(0);}
}

int main(int argc, char * argv[])
{
  if (argc < 2) {printf("Missing arguments \n"); exit(0);}
  
  serial_open();
  usleep(10000); // 10ms
  if (*argv[1] == 'W') parse_w(argc, argv);
  if (*argv[1] == 'R') parse_r(argc, argv);
  if (*argv[1] == 'P') parse_p(argc, argv);
    
serial_close();
//printf("Completed OK \n");
exit(0);
}
