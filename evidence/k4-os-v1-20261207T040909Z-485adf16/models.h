const uint32_t input_0[][2] = {
    { 0x2209fe03u, 0x29082a2du },
    { 0xfdf3fbf9u, 0xfefd1219u },
    { 0xecd7e4f6u, 0xeeeaf4feu },
    { 0x06f90922u, 0xfbdee00eu },
    { 0xfc0705fbu, 0x020cfc14u },
    { 0xffececfdu, 0xebdff604u },
    { 0xe904f824u, 0xd4d2cbfcu },
    { 0xeefdf722u, 0xd5d1d2fbu },
};
const uint32_t weight_0[][2] = {
    { 0x3a812defu, 0x03ef120cu },
    { 0xc67fd311u, 0xfd11eef4u },
};
static const int32_t bias_0[] = { 2937, 2937 };
static const int32_t expected_0[] = { 4908, 966, 4977, 897, 5974, -100, 4156, 1718, 2096, 3778, 4936, 938, -229, 6103, 1073, 4801 };
static const uint8_t winner_0[] = { 0, 0, 0, 0, 1, 0, 1, 1 };
const uint32_t input_1[][2] = {
    { 0xc2dce0dbu, 0xe1eaeadfu },
    { 0xbcd6e3e0u, 0xddd8e2e2u },
    { 0xc2dddeddu, 0xdde0dce1u },
    { 0xc7dbdfddu, 0xd9d6e0e9u },
    { 0x22091433u, 0xfef114edu },
    { 0x1810193au, 0xfff717f9u },
    { 0x19141c3au, 0xfefe08f9u },
    { 0x1a12183au, 0x09010dfcu },
    { 0x1af6ff00u, 0xedfe0ff0u },
    { 0x1d000a0du, 0xf40c08f1u },
    { 0x18f9fcfdu, 0xf90a08f9u },
    { 0x17020910u, 0xee08fcf1u },
};
const uint32_t weight_1[][2] = {
    { 0x892649fau, 0x2309ee2au },
    { 0x35013615u, 0xcd0de99eu },
    { 0x42d881f0u, 0x10ea2938u },
};
static const int32_t bias_1[] = { 2319, 1539, 1545 };
static const int32_t expected_1[] = { 3942, 747, 787, 4585, 550, 342, 3928, 882, 663, 3364, 397, 1714, -1594, 6810, 127, 724, 5486, -881, 1274, 6192, -2141, 1235, 5096, -1004, -2853, 5019, 3247, -1566, 5943, 1013, -1670, 3514, 3569, -897, 6166, 116 };
static const uint8_t winner_1[] = { 0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 2, 1 };
static const model_spec models[MODEL_COUNT] = {
    { input_0, weight_0, bias_0, expected_0, winner_0, 8, 2 },
    { input_1, weight_1, bias_1, expected_1, winner_1, 12, 3 },
};
