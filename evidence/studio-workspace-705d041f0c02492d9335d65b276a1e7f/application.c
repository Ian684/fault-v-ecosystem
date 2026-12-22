#include "fault_v_isa.h"
#include "mmio.h"

int main(void)
{
    REG32(UART_DATA) = 'B';
    return 1;
}
