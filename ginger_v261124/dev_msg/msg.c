// build as cc msg.c serial.c maj.c -o msg

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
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

/* Parses a whole hexadecimal argument, exits if it is malformed or above max. */
unsigned int parse_hex(const char *arg, unsigned long max)
{
  char *end;
  unsigned long val = strtoul(arg, &end, 16);

  if (!isxdigit((unsigned char)*arg) || *end != '\0' || val > max)
    {printf("Invalid hexadecimal value '%s' (max %lX)\n", arg, max); exit(EXIT_FAILURE);}
  return(val);
}
 
void parse_w(int argc, char * argv[])
{
  unsigned int add, dat;
  int sts;
  
  if (argc < 4) {printf("Missing address & data \n"); exit(EXIT_FAILURE);}
  add = parse_hex(argv[2], 0xFFFF);
  dat = parse_hex(argv[3], (add & 0x8000) ? 0xFFFFFFFF : 0xFF);
  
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
  if (sts == -1) {printf("Error checksum PARSE W\n"); exit(EXIT_FAILURE);} 
}

void parse_r(int argc, char * argv[])
{
  unsigned int add, dat;
  int sts;
  
  if (argc < 3) {printf("Missing address \n"); exit(EXIT_FAILURE);}
  add = parse_hex(argv[2], 0xFFFF);

  sprintf(buf_tx, "%c%c%c", 'R', add>>8, add);
  serial_flush(); 
  serial_tx(3);  
  if (add & 0x8000) 
    {
    usleep(DLY_SHORT);
    sts = serial_rx(7, &dat); 
    if (sts == -1) {printf("Error checksum PARSE R\n"); exit(EXIT_FAILURE);} else printf("Data %08X\n", dat);
    }
  else 
    {
    usleep(DLY_LONG);
    sts = serial_rx(4, &dat);
    if (sts == -1) {printf("Error checksum PARSE R\n"); exit(EXIT_FAILURE);} else printf("Data %02X\n", 255&dat);
    }
}

void parse_p(int argc, char * argv[])
{
  if (argc < 3) {printf("Missing target \n"); exit(EXIT_FAILURE);}
  if (strncmp(argv[2], "sonde", 5) == 0) maj_256_512K(0);
  else if (strncmp(argv[2], "surface", 5) == 0) maj_256_512K(1);
  else {printf("Unknow target \n"); exit(EXIT_FAILURE);}
}

int main(int argc, char * argv[])
{
  if (argc < 2) {printf("Missing arguments \n"); exit(EXIT_FAILURE);}
  if (strlen(argv[1]) != 1 || strchr("WRP", *argv[1]) == NULL) {printf("Unknown command '%s' \n", argv[1]); exit(EXIT_FAILURE);}
  
  serial_open();
  usleep(10000); // 10ms
  if (*argv[1] == 'W') parse_w(argc, argv);
  if (*argv[1] == 'R') parse_r(argc, argv);
  if (*argv[1] == 'P') parse_p(argc, argv);
    
serial_close();
//printf("Completed OK \n");
exit(EXIT_SUCCESS);
}
