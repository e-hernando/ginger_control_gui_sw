#include <stdio.h>
#include <stdlib.h>
#include </usr/include/unistd.h>

extern unsigned char buf_tx[], buf_rx[];
unsigned char target, spi_pyld[300];

void serial_tx(int n);
int serial_rx(int n, unsigned int *dat);
void serial_flush(void);

#define FLASH_PAGE_256 256 // in bytes
#define FLASH_SECTOR_512K 512*1024/8 // convert into bytes; specified as 512kb
#define ERASE_MAX_POLLS 5000 // at least 4ms per poll, i.e. 20s
#define FLASH_PAGE_PROG 20000 // time in us to program a page; worst case specified as 10ms added to TX time. To be adjusted with scope

#define OPCODE_WREN       0x06
#define OPCODE_RDST       0x05
#define OPCODE_RDID       0x9F
#define OPCODE_ERASE_SECT 0xD8 // 64KB sectors
#define OPCODE_PROG_PAGE  0x02

void spi_print_id(void)
{
  unsigned int flash_id;
  int sts;
    
  serial_flush();
  buf_tx[0] = 'P'; buf_tx[1] = target; buf_tx[2] = 4;
  buf_tx[3] = OPCODE_RDID; buf_tx[4] = buf_tx[5] = buf_tx[6] = 0;
  serial_tx(7);
  usleep(4000);
  sts = serial_rx(7, &flash_id); 
  if (sts == -1) {printf("Error checksum OPCODE_RDID\n"); exit(EXIT_FAILURE);} 
  else printf("Detected flash with ID 0x%06X\n", 0xffffff & flash_id);
}

void spi_wr_en(void)
{
  unsigned int dat;
  int sts;
    
  serial_flush();
  buf_tx[0] = 'P'; buf_tx[1] = target; buf_tx[2] = 1; buf_tx[3] = OPCODE_WREN; 
  serial_tx(4);
  usleep(4000);
  sts = serial_rx(7, &dat); 
  if (sts == -1) {printf("Error checksum OPCODE_WREN\n"); exit(EXIT_FAILURE);} 
}

unsigned int spi_rd_stat(void)
{
  unsigned int dat;
  int sts;
    
  serial_flush();
  buf_tx[0] = 'P'; buf_tx[1] = target; buf_tx[2] = 2;
  buf_tx[3] = OPCODE_RDST; buf_tx[4] = 0;
  serial_tx(5);
  usleep(4000);
  sts = serial_rx(7, &dat); 
  if (sts == -1) {printf("Error checksum OPCODE_RDST\n"); exit(EXIT_FAILURE);} 
  return(dat);
}

void spi_erase_sect(unsigned int add)
{
  unsigned int dat;
  int sts, polls = 0;
    
  spi_wr_en(); 
  serial_flush();
  buf_tx[0] = 'P'; buf_tx[1] = target; buf_tx[2] = 4;
  buf_tx[3] = OPCODE_ERASE_SECT; buf_tx[4] = add>>16; buf_tx[5] = add>>8; buf_tx[6] = add;
  serial_tx(7);
  usleep(4000);
  sts = serial_rx(7, &dat); 
  if (sts == -1) {printf("Error checksum OPCODE_ERASE_SECT\n"); exit(EXIT_FAILURE);} 
  while(0x10000 & spi_rd_stat())
    if (++polls > ERASE_MAX_POLLS) {printf("Timeout while erasing sector\n"); exit(EXIT_FAILURE);}
}

void spi_page_prog(int add)
{
  unsigned int dat;
  int sts, i;

  spi_wr_en();
  serial_flush();
  buf_tx[0] = 'P'; buf_tx[1] = target + 1; buf_tx[2] = 4;
  buf_tx[3] = OPCODE_PROG_PAGE; buf_tx[4] = add>>16; buf_tx[5] = add>>8; buf_tx[6] = add;
  for(i=0; i<FLASH_PAGE_256; i++) buf_tx[i+7] = spi_pyld[i];
  serial_tx(FLASH_PAGE_256 + 7);
  usleep(36000);
  sts = serial_rx(7, &dat); 
  if (sts == -1) {printf("Error checksum OPCODE_PAGE_PROG\n"); exit(EXIT_FAILURE);} 
  usleep(FLASH_PAGE_PROG); // Wait for page write as specified in flash DS after RS422 end of communication
}

void maj_256_512K(int trgt)
{
  int i, bitstream_dat, page_add, sect_num;
  FILE *fptr;
  char filename[50];

  if (trgt) {target = 0x80; sprintf(filename, "surface.bit");}
  else {target = 0; sprintf(filename, "sonde.bit");}
  
  if ((fptr = fopen(filename, "rb")) == NULL) {printf("Can't open bitstream file %s\n", filename), exit(EXIT_FAILURE);}    
  spi_print_id();
  bitstream_dat = 0;
  sect_num = 0; 
  printf("Erasing flash"); fflush(stdout);
  while (bitstream_dat != EOF)
    {
    for(i=0; i<FLASH_SECTOR_512K; i++) bitstream_dat = fgetc(fptr);
    spi_erase_sect(sect_num*FLASH_SECTOR_512K); printf("."); fflush(stdout);
    sect_num++;
    }
  printf("\n");
  fclose(fptr);

  if ((fptr = fopen(filename, "rb")) == NULL) {printf("Can't open bitstream file %s\n", filename), exit(EXIT_FAILURE);}
  bitstream_dat = 0;
  page_add = 0;
  printf("Programming flash\n"); 
  while (bitstream_dat != EOF)
    {
    for(i=0; i<FLASH_PAGE_256; i++)
      {
      bitstream_dat = fgetc(fptr);
      spi_pyld[i] = bitstream_dat;
      }
    spi_page_prog(page_add); printf("."); fflush(stdout);
    page_add += FLASH_PAGE_256;
    }
  printf("\n");
  fclose(fptr);
  printf("Programmed to end address 0x%06X\n", page_add); 
}


