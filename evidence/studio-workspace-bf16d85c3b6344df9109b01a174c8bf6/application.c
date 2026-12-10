#include "fault_v_isa.h"
#include "mmio.h"

int main(void)
{
    int32_t score = fv_isa_dot4(0x04fd0201u, 0x02020202u);
    if (score != 8)
        return 2;
    REG32(GPIO_OUT) = (uint32_t)score;
    REG32(UART_DATA) = 'W';
    return 1;
}
