#include "extension.h"

// h2t_arch ?9: model only the storage bit. Spike still takes normal traps.
class halt_bit : public basic_csr_t {
 public:
  halt_bit(processor_t* p) : basic_csr_t(p, 0x7c0, 1) {}
 protected:
  bool unlogged_write(reg_t v) noexcept override {
    return basic_csr_t::unlogged_write(v & 1);
  }
};

class trace_halt : public extension_t {
 public:
  const char* name() const override { return "tracehalt"; }
  std::vector<insn_desc_t> get_instructions(const processor_t& proc) override {
    // --extension registers after initial reset on this Spike build.
    auto& p = const_cast<processor_t&>(proc);
    p.get_state()->add_csr(0x7c0, std::make_shared<halt_bit>(&p));
    return {};
  }
  std::vector<disasm_insn_t*> get_disasms(const processor_t*) override { return {}; }
  std::vector<csr_t_p> get_csrs(processor_t& p) const override {
    return {std::make_shared<halt_bit>(&p)};
  }
};
REGISTER_EXTENSION(tracehalt, [](){ return new trace_halt; })
