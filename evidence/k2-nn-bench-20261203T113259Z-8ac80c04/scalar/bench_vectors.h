static const int8_t input_values[] = {-36, 8, 69, 23, -53, 67, 86, 0, 99, -53, 98, -127, -36, 108, 89, -34, -6, -64, 119, 15, 74, 67, 119, -59, 127, 127, -8, 125, -127, 126, -38, -97, 13, -127, -68, 42, -116, 73, -85, -55, 72, 5, 110, 7, 14, -105, -2, -76, 27, 71, -35, 80, 59, -88, -17, -60, 5, -41, 106, 33, 11, 123, -82, -50, -19, 98, -32, 49, -86, -60, 15, 14, -114, 55, -12, -112, -29, -111, 8, 101, 107};
static const int8_t weights[] = {-74, -76, 74, 114, -76, 29, 121, -75, -75, -60, 9, 102, 68, -105, 41, 26, -52, 33, 86, 20, 116, 1, -113, 110, 2, 126, -47, -47, -46, 124, -23, -99, -113, -70, -112, -19, -44, -20, -58, -84, -84, -109, -20, 61, -48, 84, 26, -3, 27, 5, 28, 108, 63, -91, 22, -31, -20, -99, -61, -83, 77, -125, -60, -125, 64, -11, 67, 117, 50, 39, -18, 84, 2, -19, 39, 28, 49, 82, 75, -104, -98, 126, 49, -98, 38, 49, 77, -94, -99, -45, -14, 44};
static const int32_t bias[] = {-49, 31, -87, 22};
static const fv_nn_q8 q = {11, 11, -3};
static const bench_case cases[] = {
    {DOT, 3, 1, 3, 1, 1, 0, 0, 7113, {0}},
    {DOT, 16, 1, 16, 1, 1, 0, 0, -1228, {0}},
    {DOT, 37, 1, 37, 1, 1, 0, 0, 58263, {0}},
    {DENSE, 5, 1, 5, 2, 1, 0, 2, 0, {71, -23}},
    {DENSE, 12, 1, 12, 3, 1, 0, 3, 0, {50, -9, -61}},
    {DENSE, 23, 1, 23, 4, 1, 0, 4, 0, {12, 90, 127, -54}},
    {CONV, 5, 3, 2, 2, 1, 1, 10, 0, {-18, 47, 81, -31, 104, 33, -90, -35, -125, 40}},
    {CONV, 8, 4, 3, 2, 2, 0, 6, 0, {50, -9, 80, 66, 127, 127}},
    {CONV, 9, 9, 3, 3, 1, 1, 27, 0, {72, -6, 11, 35, -65, 123, 66, 127, 98, -60, -128, -63, -72, -128, -128, -128, 127, 127, -39, 3, 127, -93, -128, -51, -103, -128, -128}},
};
#ifdef FAULT_NN_V1_PACKED
static int check_sdk_isa(void)
{
    if ((uint32_t)fv_isa_dot4(0x8af200b5u, 0x20b61763u) != 0xffffd84bu)
        return 0;
    if ((uint32_t)fv_isa_dot4(0x6328b23cu, 0x09fa07b0u) != 0xffffeda9u)
        return 0;
    if ((uint32_t)fv_isa_mul16(0x63fc182fu, 0x68e1bb65u) != 0xf984df8bu)
        return 0;
    if ((uint32_t)fv_isa_mul16(0x3aac5fa3u, 0x8f7066b1u) != 0x265d11b3u)
        return 0;
    if ((uint32_t)fv_isa_addsat(0xd78a5e0fu, 0xddb6f35eu) != 0xb541516du)
        return 0;
    if ((uint32_t)fv_isa_addsat(0xe060cf7au, 0xe66e74d4u) != 0xc6cf444eu)
        return 0;
    if ((uint32_t)fv_isa_qnt8(0xfdf41e9du, 0x8453aa95u) != 0xffffffefu)
        return 0;
    if ((uint32_t)fv_isa_qnt8(0xacd2fefcu, 0x4f7642dbu) != 0xfffffff5u)
        return 0;
    if ((uint32_t)fv_isa_dot4acc(0x5c25a21fu, 0x3bf5f870u, 0xd22b7fb6u) != 0x5c257154u)
        return 0;
    if ((uint32_t)fv_isa_dot4acc(0x9ebb946fu, 0xa9fa98c1u, 0xd69d6f8fu) != 0x9ebb93beu)
        return 0;
    if ((uint32_t)fv_isa_mac16(0x5ebcd927u, 0x35a0d52fu, 0xbc12b078u) != 0x6c0a172fu)
        return 0;
    if ((uint32_t)fv_isa_mac16(0x8b1bc9cdu, 0xa9d2e90eu, 0xa954f104u) != 0x8c739c05u)
        return 0;
    if ((uint32_t)fv_isa_add8sat(0xf8e30500u, 0xb4923a0du) != 0xac803f0du)
        return 0;
    if ((uint32_t)fv_isa_add8sat(0x3ceaa5b0u, 0xa3babfb9u) != 0xdfa48080u)
        return 0;
    if ((uint32_t)fv_isa_sub8sat(0x78accbfcu, 0x793e13b6u) != 0xff80b846u)
        return 0;
    if ((uint32_t)fv_isa_sub8sat(0xfe26f374u, 0x0e9f27f9u) != 0xf07fcc7bu)
        return 0;
    if ((uint32_t)fv_isa_rqnt8(0xd563df24u, 0x8e98454bu) != 0xffffff80u)
        return 0;
    if ((uint32_t)fv_isa_rqnt8(0x6763d9b1u, 0x5d32849au) != 0xffffff80u)
        return 0;
    if ((uint32_t)fv_isa_dot2sat(0x7aa33133u, 0x1a34ddbcu) != 0x05f79f90u)
        return 0;
    if ((uint32_t)fv_isa_dot2sat(0x81dd655eu, 0xfaecd2e1u) != 0xf0a2bd5au)
        return 0;
    if ((uint32_t)fv_isa_dot8(0x8763d22eu, 0x7213b4d5u) != 0xffffffecu)
        return 0;
    if ((uint32_t)fv_isa_dot8(0x62b1abb3u, 0x4987a4fau) != 0x0000003cu)
        return 0;
    if ((uint32_t)fv_isa_dot4su(0xf6724de4u, 0x66ef7516u) != 0x0000873bu)
        return 0;
    if ((uint32_t)fv_isa_dot4su(0xfec010d1u, 0x87196e4eu) != 0xfffff140u)
        return 0;
    return 1;
}
#endif
