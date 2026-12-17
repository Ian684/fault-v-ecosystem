#include <stdint.h>
#define PARAMETER_CRC 0x2875572cu
#define INPUT_CRC 0xc853ee77u
#define INPUT_COUNT 1024u
#define CLASS_COUNT 3u
#define EXPECTED_CLASS 0u
#define PARAMETER_SCRATCH 1024u
#define WORKSPACE_BYTES 120u
static const int32_t expected_logits[CLASS_COUNT] = { 789, -3094, 291 };
