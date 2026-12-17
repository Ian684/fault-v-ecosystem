#include <stdint.h>
#define PARAMETER_CRC 0x8649b067u
#define INPUT_CRC 0x47518d3bu
#define INPUT_COUNT 8192u
#define CLASS_COUNT 10u
#define EXPECTED_CLASS 0u
#define PARAMETER_SCRATCH 3072u
#define WORKSPACE_BYTES 368u
static const int32_t expected_logits[CLASS_COUNT] = { 2955, 2366, -4197, 1637, 1713, 1606, -1705, -3465, -1638, 1283 };
