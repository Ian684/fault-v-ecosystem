#include <stdint.h>
#define PARAMETER_CRC 0xb4cff8d3u
#define INPUT_CRC 0x47518d3bu
#define INPUT_COUNT 8192u
#define CLASS_COUNT 10u
#define EXPECTED_CLASS 0u
#define PARAMETER_SCRATCH 3072u
#define WORKSPACE_BYTES 368u
static const int32_t expected_logits[CLASS_COUNT] = { 1926, 1022, -2918, 529, 1733, 1184, -3863, -4182, -1407, -247 };
