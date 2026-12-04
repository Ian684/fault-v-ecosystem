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
