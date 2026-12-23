// Clock and AXI4-Lite master for lab04_shell in Verilator. It reads commands from stdin, so the program that drives the
// board drives the simulation too:
//   W <address> <data>        one bus write            R <address>    one bus read, answers <data>
//   B <n> <word> ...          n writes of BOOT_DATA    G <limit>      clocks until done or the limit, answers <done> <clocks>
//   M                         answers <n>, then for every status write: <own clock count> <cycle of the shell> <word>
// All numbers are hexadecimal except n, limit and the clock counts. The own clock count is taken here, outside the RTL.
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <vector>
#include "Vlab04_shell.h"
#include "verilated.h"

struct Event { uint64_t clock; uint32_t cycle, word; };
static Vlab04_shell *top;
static uint64_t clocks = 0;
static std::vector<Event> events;

static inline void tick() {
    top->clk = 0;
    top->eval();
    if (top->mon_valid) events.push_back({clocks, top->mon_cycle, top->mon_word});     // what the next edge will store
    top->clk = 1;
    top->eval();
    ++clocks;
}

static void bus_write(uint32_t address, uint32_t data) {
    top->s_axi_awaddr = address; top->s_axi_wdata = data;
    top->s_axi_awvalid = top->s_axi_wvalid = top->s_axi_bready = 1;
    tick();                                                   // the slave takes address and data in one cycle
    top->s_axi_awvalid = top->s_axi_wvalid = 0;
    if (!top->s_axi_bvalid) { fprintf(stderr, "no write response\n"); exit(2); }
    tick();
}

static uint32_t bus_read(uint32_t address) {
    top->s_axi_araddr = address;
    top->s_axi_arvalid = top->s_axi_rready = 1;
    tick();
    top->s_axi_arvalid = 0;
    if (!top->s_axi_rvalid) { fprintf(stderr, "no read data\n"); exit(2); }
    uint32_t data = top->s_axi_rdata;
    tick();
    return data;
}

int main(int argc, char **argv) {
    Verilated::commandArgs(argc, argv);
    top = new Vlab04_shell;
    top->resetn = 0;
    top->s_axi_awvalid = top->s_axi_wvalid = top->s_axi_arvalid = top->s_axi_bready = top->s_axi_rready = 0;
    for (int i = 0; i < 5; i++) tick();
    top->resetn = 1;
    tick();
    char command;
    while (scanf(" %c", &command) == 1) {
        unsigned a, d;
        unsigned long long limit;
        if (command == 'W' && scanf("%x %x", &a, &d) == 2) {
            if (a == 0 && (d & 1)) events.clear();
            bus_write(a, d);
        } else if (command == 'R' && scanf("%x", &a) == 1) {
            printf("%x\n", bus_read(a));
        } else if (command == 'B' && scanf("%u", &a) == 1) {
            while (a--) { if (scanf("%x", &d) != 1) return 2; bus_write(0x0C, d); }
        } else if (command == 'G' && scanf("%llu", &limit) == 1) {
            uint64_t start = clocks;
            while (!top->mon_done && clocks - start < limit) tick();
            printf("%d %llu\n", int(top->mon_done), (unsigned long long)(clocks - start));
        } else if (command == 'M') {
            printf("%zu\n", events.size());
            for (auto &e : events) printf("%llu %u %x\n", (unsigned long long)e.clock, e.cycle, e.word);
        } else return 2;
        if (command != 'W' && command != 'B') fflush(stdout);
    }
    top->final();
    delete top;
    return 0;
}
