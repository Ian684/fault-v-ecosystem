# Fault-V 相關工作索引

2026-12-04 核對 Claude 硬體提交 `1a5fb2f3e08eb6656a807c0a27aec3938c488689` 的相關工作。納入直接涉及串流狀態、提早終止、運算元供應或整數量化的論文，以及本專案實際使用的外部核心官方文件。文獻中的量測數字、部署條件與重跑證據各自保留原範圍。這份索引用於選擇比較基準與查核重合範圍。

| 來源及核對位置 | 對應方法 | 比較範圍 |
| --- | --- | --- |
| Kechris、Dan、Miranda、Atienza，StreamiNNC，AAAI 2025，arXiv `2408.03223v1`，§III-A 至 III-C、表 I | 利用卷積平移不變性重用重疊視窗的中間結果。對齊 pooling，另以訊號填補處理邊界。 | CNN 重疊視窗重用已有先例。表 I 仍報告重訓後串流與完整推論的差異。Fault-V 的整數比對需固定權重、輸入、初始狀態與輸出契約。 [原論文](https://arxiv.org/html/2408.03223v1) |
| Huang、Baccelli，TinyDéjàVu，ISIoT 2026，arXiv `2512.09786v2`，§IV、VI、VII-C | 將時間算子改寫為有狀態的逐步運算，並在 Cortex-M7 測試型態與記憶體取捨。 | MCU 串流軟體比較。較大的完整模型有些無法放入測試 MCU，因此該段 MCU 評估沒有完整模型對照。 [原論文](https://arxiv.org/html/2512.09786v2) |
| Yin、Mei、Guntoro、Verhelst，ACCO，ICCD 2023，DOI `10.1109/ICCD58817.2023.00065`，§III-B、V-A | 以因果網路轉換、深度優先層融合和搬移成本模型搜尋排程。 | 供排程與記憶體比較。論文將全連接層留待後續工作。 [原論文](https://arxiv.org/html/2406.07161v1) |
| Schuiki、Zaruba、Hoefler、Benini，Stream Semantic Registers，arXiv `1911.08356v3`，§II-C、II-E | 使用地址產生器與 FIFO，將資料供應映射到暫存器介面。 | 硬體運算元串流已有先例。比較時應記錄核心、記憶體埠、存取模式與片上容量。 [原論文](https://arxiv.org/html/1911.08356v3) |
| Akhlaghi、Yazdanbakhsh、Samadi、Gupta、Esmaeilzadeh，SnaPEA，ISCA 2018，DOI `10.1109/ISCA.2018.00061`，§II-A、III | 精確模式先加正權重的貢獻。在後續負權重階段，部分和為負就可提前得出 ReLU 輸出零。 | 先例的保證對象是單一激活值。跨類別 argmax、平手規則與未累加項的界限仍需獨立驗證。 [作者原文](https://cseweb.ucsd.edu/~hadi/doc/paper/2018-isca-snapea.pdf) |
| Rybakov、Kononenko、Subrahmanya、Visontai、Laurenzo，Interspeech 2020，arXiv `2005.06720v2`，摘要 | 以 TensorFlow/Keras 將關鍵字模型轉成增量輸入模式，並比較手機上的延遲與準確率。 | 語音應用及串流轉換參照。手機資料供情境比較。 [作者摘要](https://arxiv.org/abs/2005.06720v2) |
| Jacob、Kligys、Chen、Zhu、Tang、Howard、Adam、Kalenichenko，CVPR 2018，arXiv `1712.05877v1`，摘要 | 以量化與訓練流程支援整數運算推論。 | 量化的數值契約參照。故障案例仍須依 Fault-V 實際捨入、飽和與輸出型別比對。 [作者摘要](https://arxiv.org/abs/1712.05877v1) |
| PicoRV32，提交 `ef203c2b0a3fb793280f5114941416c425c5b461`，ISC | 可配置的 RV32 核心。原始碼提供乘除法、位移器與 ALU 時序選項。 | B4 的核心與配置由本機收據固定。原專案的 FPGA 數字只供背景。 [官方儲存庫](https://github.com/YosysHQ/picorv32) |
| CV32E40P，提交 `360d272898d81806be3377193870dbf83a3ea79f`，Solderpad Hardware License 0.51 | 四級循序 RV32 核心，官方文件描述 OBI 指令與資料介面。 | B5 以本機釘選原始碼和組態為準。FPGA 合成使用 Xilinx 時脈緩衝器。 [官方手冊](https://docs.openhwgroup.org/projects/cv32e40p-user-manual/en/latest/intro.html) |

後續比較應控制重疊與 hop、對齊與 padding、重設和缺樣、資料時基、數值精度、每一個標量的輸出契約，以及量測邊界。上述索引提供方法與對照組的依據。實際研究判定仍以凍結模型、原始收據、共同基準與完整硬體驗證為準。

## `fv v2 prove` 的相關工作

查詢日期為 2026-12-23。查詢、閱讀與撰寫都由 AI（Claude）完成，沒有經過人類專家審查。

**結論：這個方法已經有人做過，不是新的。** 翻譯驗證、固定長度全部展開的符號執行、用正規形比對取代求解器，都有公開先例。2025 至 2026 年也已有工具用同樣的骨架檢查編譯後的機器學習核心。這次查詢沒有找到與本工具組合完全相同的公開工具，但查詢範圍有限，不能當作首創的證據。

### 本工具做什麼

`fv v2 prove`（[ADR 0051](../adr/0051-proof-for-every-input.md)）檢查一份編譯好的 2.0 映像，對某一個固定長度的所有輸入串流，輸出是否都等於整數參考模型 `stream_v2.py`。它不證明編譯器，只檢查這一次的編譯結果，這種做法稱為翻譯驗證（translation validation）。

工具在 FaultSim 執行一次真正的韌體機器碼和加速器命令表。控制流程與地址使用實際值。和輸入有關的暫存器與位元組另外保存精確的符號項，也就是模 2^32 的整數線性和，以及具名的捨入函數。參考模型用同一組符號執行。兩邊的正規形相同，就代表所有輸入的輸出都相同，過程不用 SMT 求解器。

韌體用軟體做 64 位元捨入時，分支會依輸入而定。工具走完兩邊再合併，然後對該總和能取的每一個值核對捨入規則。類別則對 logit 的所有大小順序檢查，包含平手。依輸入而定的地址、命令和沒有精確規則的運算一律拒絕，結果是 `NOT_PROVEN`。

### 方法最接近的著作

| 來源及核對位置 | 重疊 | 差異、層級與信任範圍 |
| --- | --- | --- |
| Currie、Hu、Rajan、Fujita，DAC 2000，DOI `10.1145/337292.337339`，全文 | 對 16 位元定點 DSP 的組合語言做符號模擬。固定次數的迴圈全部展開，再比較兩段程式的正規形。 | 比較兩段相似的組語，共四組、37 至 190 行。需要決策程序和未解釋函數。作者忽略捨入與精度，並說明結果不能當作正確性認證。本工具比對的是整數參考模型，捨入與溢位都算在內。 [作者頁面](https://www.cs.ubc.ca/labs/isd/Docs/2000CHRF/) |
| Smith、Dill，FMCAD 2008，DOI `10.1109/FMCAD.2008.ECP.10`，作者投影片；Smith，Axe 博士論文，Stanford 2011，第 1 至 2 章部分段落。FMCAD 論文本文未讀 | 對 JVM 位元組碼做符號執行，迴圈全部展開，產生共用子項的 DAG，再與規格逐位元比對。涵蓋固定長度的所有輸入與金鑰。部分案例只靠正規化和位元展開就能完成。 | 對象是區塊加密，沒有神經網路、加速器或串流狀態。其他案例要用 STP 或 SAT 求解器。信任 JVM 模型、改寫規則與求解器。 [投影片](https://cs.utexas.edu/~hunt/FMCAD/FMCAD08/presentations/talk_smith_dill.pdf)、[論文](https://www.kestrel.edu/people/eric.smith/dissertation.pdf) |
| Collingbourne、Cadar、Kelly，KLEE-FP，EuroSys 2011，DOI `10.1145/1966445.1966475`，摘要及 §2、4 至 6 的部分段落 | 以符號執行加正規化比對純量與 SIMD 版本，把分支合併成 select。每次只涵蓋固定大小。§6 已把「符號執行加正規化」列為驗證程式等價的既有做法。 | 層級是 LLVM bitcode。OpenCV 影像最大到 16×16，51 組中 41 組得到有界等價，10 組不一致。整數部分用 STP 求解。沒有整個網路，也沒有加速器。 [作者版](https://srg.doc.ic.ac.uk/files/papers/kleefp-eurosys-11.pdf) |
| Pouchet、Tucker、Zhang N.、Chen、Pal、Rodríguez、Zhang Z.，FPGA 2024，DOI `10.1145/3626202.3637563`，全文；後續 PEQC-MLIR，Tucker、Pouchet、Hunhoff、Neuendorffer、Wang，arXiv `2605.01124v1`，摘要、§1 及 §2、4 至 6 的部分段落 | **骨架相同**：控制流程與索引用實際值，資料保持符號，每個輸出格產生一個計算圖，再比對圖是否相同。涵蓋固定問題大小下的所有輸入。2024 年版驗證過一個 BERT 層。後續版本支援一類依輸入而定的條件，也涵蓋 AMD AI Engine 的工具鏈。 | 2024 年版比較 HLS 之前的 C/C++ 原始碼，符號值進入分支或索引就停止，並信任 HLS 工具。後續版本比較 MLIR 程式，讀過的段落沒有提到處理器核心的機器碼。使用者要自己確認加入的改寫規則適用。 [2024 論文](https://www.csl.cornell.edu/~zhiruz/pdfs/hls-verify-fpga2024.pdf)、[2026 預印本](https://arxiv.org/abs/2605.01124v1) |
| Driscoll、Dubey、Wei、Kayal、Sharma、Aiken，Volta，PACMPL 10（OOPSLA2），2026，DOI `10.1145/3839470`，arXiv `2511.12638v2` 的 §1、3.2、5、7 至 8 及 §4、6 部分段落；v3 只核對適用範圍的段落 | 對編譯後的 PTX 執行一次符號執行，再用正規化比較最佳化版與參考版。大小、地址與分支目標必須是靜態的。涵蓋所有合法輸入，另證明沒有資料競爭。 | 張量元素當作實數，不處理捨入，也不保證逐位元相同。對象是單一 GPU 核心。信任 PTX 語意、模擬器與決策程序，PTX 之後的編譯不在範圍內。 [預印本](https://arxiv.org/abs/2511.12638v3) |
| Costa、Chen、Vassallo、Kozyrakis、Bourgeat、Aiken、Castes、Mirhoseini，Revolta，arXiv `2612.14258v1`，摘要、§3.3 至 3.5、4.4、5、7.4、8 至 9 | 檢查 PTX、AMD 與 Trainium 的核心。兩邊只有暫存器運算、之後又會合的輸入相依分支，會合併成 select 項，和本工具合併捨入分支的想法相同。地址不得依輸入而定。 | 使用精確實數，省略捨入，並把降低精度的量化列為未來工作。無法化簡的情形交給 Lean。對象是單一核心，沒有整份韌體或串流狀態。 [預印本](https://arxiv.org/abs/2612.14258v1) |
| Vu、Zhang、Wu H.、Wu J.、Tan，RACER2，arXiv `2612.32508v1`，§1、3 至 5、8 至 9 及 §7.3 部分段落 | 實際值與符號同時執行（concolic），產生共用節點的正規計算圖。本工具也用一條實際串流核對每個符號項。 | 輸入為 PTX、AMDGPU LLVM IR 與 Trainium MLIR。使用精確實數，不檢查捨入與資料競爭，每個實際種子只涵蓋一個控制流程區域。 [預印本](https://arxiv.org/abs/2612.32508v1) |
| Chern、Hong、Shao、Cheung，SALTyRN，arXiv `2612.01113v1`，摘要、§1、2.2、5、7.1 至 7.3 及附錄表 1 至 2 | **逐位元驗證量化核心**。35 個 XNNPACK 核心包含 int8 的加法、乘法與重新量化，輸入涵蓋完整的 int8 範圍，計入捨入與飽和。 | 層級是帶 intrinsic 的 C，不是編譯後的機器碼。每個核心用 SMT 在 10 分鐘內逐步加大長度，例如 VLEN 128 時 `qs8-vadd` 第一階段到 430 個元素。沒有整個網路與串流狀態。信任 intrinsic 與記憶體模型、測試框架和求解器。 [預印本](https://arxiv.org/abs/2612.01113v1) |
| Yang、Riasanovsky、Deng、Sarkar，arXiv `2609.11356v1`，摘要、§1 部分段落、§6、8 | 直接讀編譯後的 PTX 與 AMDGCN，把每個輸出整理成正規的運算樹，以雜湊判斷兩個核心是否**逐位元相同**。 | 對象是浮點的歸約與矩陣乘法，比較兩個編譯結果，不是比對整數參考模型。作者說明保證只到組語，之後的 GPU 機器碼不在內。 [預印本](https://arxiv.org/abs/2609.11356v1) |

### 編譯器、加速器與有狀態程式

| 來源及核對位置 | 重疊 | 差異、層級與信任範圍 |
| --- | --- | --- |
| Bang、Nam、Chun、Jhoo、Lee，mlir-tv，CAV 2022，DOI `10.1007/978-3-031-13188-2_19`，§1 至 4.1 及 §5 至 7 部分段落 | 對機器學習編譯器做翻譯驗證，涵蓋所有輸入。 | 層級是 MLIR，只含與目標無關的高階轉換，用 SMT 並把浮點抽象化。模型先切成小函數。沒有機器碼。 [論文](https://link.springer.com/chapter/10.1007/978-3-031-13188-2_19) |
| Clément、Cohen，PACMPL 6（OOPSLA1），2022，DOI `10.1145/3527328`，摘要、§1 及 §7.2 至 7.3 | 驗證 Halide 產生的低階程式符合張量規格。大小可以是參數，這一點比固定長度更廣。 | 編譯器要加註解，並使用 isl 與 Z3。驗證器用無界整數，索引溢位未處理。沒有機器碼。 [論文](https://doi.org/10.1145/3527328) |
| Gaonkar、He、Li、Huang、Cheung、Canumalla、Smith、Tatlock、Fedyukovich、Malik、Gupta，Bolt，arXiv `2609.30651v1`，§1 至 3、8 至 9 及其他部分段落 | 以加速器的形式模型檢查 MMIO 命令是否實作 IR 運算。本工具的命令表檢查屬於同一類問題。 | 每次檢查單一運算，需要人工提供資訊，並用 Z3 與迴圈不變量。自訂數值格式當作未解釋函數。沒有主機端機器碼。 [預印本](https://arxiv.org/abs/2609.30651v1) |
| Melchert、Terrill、Perez-Lopez、Barrett、Raina，FMCAD 2025，DOI `10.34727/2025/isbn.978-3-85448-084-6_26`，摘要、§I 及 §IV 至 VIII 部分段落 | 對加速器編譯器的每一階段做翻譯驗證，數值採位元向量。 | **一路驗到設定完成的 CGRA RTL，本工具沒有做到這一步。** 共 20 個應用。信任 Halide 編譯器、Yosys、SMT 求解器與轉換程式。不是 CPU 韌體。 [論文](https://doi.org/10.34727/2025/isbn.978-3-85448-084-6_26) |
| Park、Pajic、Lee、Sokolsky，TACAS 2016，DOI `10.1007/978-3-662-49674-9_43`，摘要、§1 至 2 及 §4 至 8 部分段落 | 對控制器的逐步函數做符號執行，輸入與**狀態**都是符號，再和規格比對。 | 結論適用於所有時間步，本工具只到固定長度。對象是線性控制器的 C 程式，採實數運算並容許有界誤差。 [論文](https://doi.org/10.1007/978-3-662-49674-9_43) |
| Qin、Du、Zhang、Lentz、Zhuo，Vosti，arXiv `2609.38981v1`，摘要及部分段落 | 證明批次、分段 prefill 與 KV cache 重用不改變 logit 的每一位元，屬於有狀態推論的等價證明。 | 比較同一系統的兩種執行方式，不和數值參考比對。使用 Verus 與 Z3，核心合約的轉換仍需信任。 [預印本](https://arxiv.org/abs/2609.38981v1) |

標為「預印本」的著作，沒有查核是否已通過同儕審查。

### 只看過摘要、前言或書目的著作

下列著作不能用來支持細部比較。

- **只讀摘要**：
  - Ryabtsev、Strichman，Simulink 到 C 的翻譯驗證，CAV 2009，DOI `10.1007/978-3-642-02658-4_57`。
  - Schwarz 等，ACCESS，韌體與周邊 RTL 的共同等價檢查，DAC 2019，DOI `10.1145/3316781.3317756`。
  - Biberstein、Devietti、Naik，逐一輸出位置檢查所有輸入，arXiv `2609.19611v1`。
  - Palmskog 等，HolBA 的 RISC-V 執行檔符號執行，arXiv `2503.14135v1`。
  - Huang 等，量化網路的性質驗證，arXiv `2312.12679v2`。它檢查網路本身的性質，不檢查編譯結果。
- **只讀摘要與前言，或零星段落**：
  - Vu、Tan，Racer，arXiv `2610.28429v1`。
  - Wu 等，SentryWard，arXiv `2611.33817v1`。
  - Li 等，VeriTile，arXiv `2612.23724v1`。
  - Qiang 等，TensorLean，arXiv `2612.05654v1`。
  - Feng、Hu，以切點比較 TI C6x 組語，EMSOFT 2005，DOI `10.1145/1086228.1086284`。
- **只核對書目，內容未讀**：
  - Necula，PLDI 2000，DOI `10.1145/349299.349314`。
  - Sewell、Myreen、Klein，seL4 執行檔的翻譯驗證，PLDI 2013，DOI `10.1145/2491956.2462183`。
  - Currie 等，DAC 2000 的後續期刊版，IJPP 2006，DOI `10.1007/s10766-005-0004-8`。
  - Park 等，有限精度的線性控制器，TACAS 2017，DOI `10.1007/978-3-662-54577-5_9`。
  - Liu 等，張量語言的已驗證編譯器，PLDI 2024，DOI `10.1145/3656390`。
  - Huang 等，3LA，TODAES 2024，DOI `10.1145/3639051`。

### 可以寫與不可以寫的說法

可以寫：本專案把已知的翻譯驗證與符號執行方法，用在自己的韌體機器碼、加速器命令表和整數串流模型上。對 ADR 0051 列出的映像，在各自的固定長度下，每一條輸入串流的輸出都等於 `stream_v2.py`。這句話必須同時寫出信任的部分：`core.py`、`seq_v2.py`、`stream_v2.py` 和證明工具本身。其中 `seq_v2.py`、`stream_v2.py` 與證明工具都由本專案撰寫，如果它們對規格有同樣的誤解，證明不會發現。也可以寫：在下列查詢中，沒有找到同時涵蓋整個網路的韌體機器碼、加速器命令表、含捨入與溢位的整數語意、串流狀態和平手規則的公開工具。寫這句時要附上查詢日期與範圍。

不可以寫：首創、第一個、新的證明技術、已驗證的編譯器、晶片或 RTL 已獲證明、適用於任意長度的串流。也不可以寫比上列工具更強或更快，因為這裡沒有執行過其中任何一個。「對所有輸入」一定要和長度一起寫。換版前的韌體就是例子：它用 32 位元計數取樣，同一串流超過 2^32 個取樣後，`fast_gap` 版本會無聲地給錯類別（[ADR 0050](../adr/0050-gate-tests-and-sequencer-model.md)）。這種錯誤在固定長度的證明範圍之外，`fv v2 prove` 不會發現。韌體已在 [ADR 0058](../adr/0058-repin-fixed-firmware.md) 換成修正版，`fast_gap` 映像因此改變，要重新證明才能引用證明結果。

### 查詢紀錄

以下查詢都在 2026-12-23 執行。搜尋服務的結果會隨時間改變。結果先以標題與摘要篩選，沒有逐筆留下排除理由。

沒有涵蓋的範圍：

- Semantic Scholar 在 6 條查詢中只回應 1 條，之後沒有再用，視為沒有涵蓋。
- OpenAlex 第三組 6 條查詢中有 4 條失敗，只有 Crossref 的結果。
- 沒有查專利、商用工具文件和非英文文獻，也沒有取得付費論文的全文。
- 書目以 Crossref、OpenAlex、OpenAIRE 或 arXiv 的紀錄核對過。這只確認著作存在，以及標題、作者與年份相符。

網頁搜尋（Claude Code 的 WebSearch，第 10、11、17、21 條用 extended 模式，其餘用 standard）：

```text
translation validation of neural network compiler output machine code equivalence proof for all inputs quantized model
formal verification bit-exact equivalence TinyML quantized kernel implementation reference model microcontroller assembly proof
formal verification source-to-source transformations equivalence concrete control flow symbolic data computation DAG Pouchet HLS
SALTyRN verified Neon to RVV kernel translation XNNPACK equivalence symbolic
formal software/hardware interface instruction-level abstraction deep learning accelerator compiler verified mapping application-level validation 3LA
verified compilation of neural networks Coq OR Isabelle OR Lean certified code generator inference semantics preserving
streaming inference equivalence proof stateful neural network incremental computation verified equal to batch inference formal verification
formal verification of requantization rounding int8 kernels CMSIS-NN TensorFlow Lite Micro bit-precise equivalence CBMC OR SMT OR SAW
Smith Dill automatic formal verification block cipher implementations bytecode symbolic execution unroll loops DAG equivalence Axe
translation validation NPU command stream compiled neural network accelerator program equivalence to model graph formal proof symbolic
end-to-end formal verification quantized neural network firmware RISC-V binary equals integer reference model for all inputs
Currie Hu Rajan Fujita "Automatic formal verification of DSP software" pdf symbolic simulation uninterpreted functions assembly equivalence
automatic verification of linear controller software implementation equivalence to model symbolic execution code Park Pajic Lee Sokolsky fixed-point
Clément Cohen "End-to-end translation validation for the Halide language" OOPSLA 2022 pdf
Melchert Halide CGRA compiler translation validation formal verification coarse-grained reconfigurable array accelerator end-to-end verified compilation
"Translation Validation: From Simulink to C" Ryabtsev Strichman CAV 2009 uninterpreted functions verification condition step function
translation validation binary RISC-V OR ARM object code symbolic execution against reference specification "deep learning" OR "neural network" inference library verified machine code bit-vector
Volta equivalence checking optimized ML GPU kernels PTX reference implementation formal verification data race free real arithmetic symbolic
formal equivalence RTL quantized neural network accelerator against bit-accurate software model streaming inference hls4ml OR FINN formal proof all inputs
bit-exact verification deployed TinyML integer inference against reference kernels microcontroller all outputs test vectors formal guarantee "bit-exact" compiler RISC-V accelerator deployment framework
formally verified integer neural network inference implementation Coq OR Dafny OR Verus OR HOL quantized fixed-point functional correctness C OR Rust OR assembly
```

OpenAlex（`search`，前 12 筆）與 Crossref（`query.bibliographic`，前 10 筆），空行分隔三組：

```text
translation validation neural network compiler
translation validation machine learning compiler
verified compiler neural network
formally verified tensor compiler
equivalence checking quantized neural network machine code
symbolic execution neural network binary

equivalence checking symbolic simulation uninterpreted functions assembly DSP software
software hardware interface formal verification deep learning accelerator compiler mapping
verified neural network inference C code generation semantics preservation
fixed-point neural network implementation formal proof equivalence
SIMD kernel translation verified neural network library
machine code translation validation binary symbolic execution
tensor graph rewrite verification equivalence neural network
formally verified compiler dataflow synchronous language neural network

automatic verification of linear controller software equivalence model code
translation validation tensor compiler Halide
verification of GPU kernels Lean machine learning production
symbolic verification of machine learning library SIMD kernels fixed-point rounding
binary verification symbolic execution fixed-point digital filter implementation equivalence
formal verification compiled neural network code airborne semantics preservation ONNX
```

arXiv API（`search_query`，依相關度取前 15 筆）。另試過把第一組 OpenAlex 查詢的所有字詞以 AND 連接，大多沒有結果，因此改用下列欄位查詢：

```text
abs:"translation validation" AND (abs:"neural network" OR abs:"machine learning" OR abs:tensor)
abs:"equivalence checking" AND (abs:"neural network" OR abs:tensor OR abs:"deep learning") AND abs:compiler
abs:"formal verification" AND abs:quantized AND (abs:kernel OR abs:assembly OR abs:"machine code")
abs:"formally verified" AND abs:"neural network" AND (abs:compiler OR abs:"code generation")
abs:"symbolic execution" AND abs:"neural network" AND (abs:binary OR abs:executable OR abs:kernels)
abs:"formal verification" AND (abs:TinyML OR abs:"CMSIS-NN" OR abs:microcontroller) AND abs:"neural network"
abs:accelerator AND abs:"formal verification" AND abs:compiler AND (abs:"machine learning" OR abs:"deep learning")
abs:"bit-exact" AND abs:inference AND (abs:proof OR abs:verified OR abs:verification) AND abs:quantized
(abs:streaming OR abs:stateful) AND abs:"formal verification" AND abs:"neural network" AND abs:equivalence
abs:"refinement" AND abs:verified AND abs:"LLM inference" AND abs:kernels
ti:verified AND ti:tensor AND ti:compiler
abs:"translation validation" AND (abs:MLIR OR abs:Halide OR abs:TVM OR abs:accelerator)
abs:"semantic equivalence" AND abs:symbolic AND abs:tensor AND (abs:"machine learning" OR abs:"deep learning")
abs:"formally verified" AND (abs:"matrix multiplication" OR abs:kernels) AND (abs:assembly OR abs:"machine code")
abs:"neural network" AND abs:"embedded code" AND abs:verification AND abs:equivalence
abs:"equivalence" AND abs:kernels AND abs:PTX
abs:"formal verification" AND abs:GPU AND abs:kernels AND abs:"machine learning"
abs:"translation validation" AND abs:"hardware accelerators"
abs:"equivalence checking" AND abs:"machine learning" AND abs:kernels
abs:"symbolic execution" AND abs:"RISC-V" AND abs:equivalence
abs:"verified" AND abs:"integer-only" AND abs:"neural network"
abs:"proof" AND abs:"compiled" AND abs:"neural network" AND abs:"bit-exact"
abs:"formal" AND abs:"fixed-point" AND abs:"neural network" AND abs:"implementation" AND abs:"correctness"
abs:"quantized" AND abs:"equivalence checking" AND abs:"neural network"
abs:"verified" AND abs:"inference" AND abs:"RISC-V" AND abs:"neural network" AND abs:formal
abs:"translation validation" AND abs:"RISC-V"
abs:"streaming" AND abs:"equivalence" AND abs:"proof" AND abs:"convolution" AND abs:"stateful"
abs:"firmware" AND abs:"formal verification" AND abs:"accelerator" AND abs:"neural"
abs:"argmax" AND abs:"symbolic execution" AND abs:"equivalence"
```

引用關係（OpenAlex，被引用的著作取前 25 或 30 筆）：`10.1145/3626202.3637563`、`10.1007/978-3-031-13188-2_19`、`10.1007/s10766-005-0004-8`、`10.1007/978-3-642-02658-4_57`、`10.1145/3839470`。
