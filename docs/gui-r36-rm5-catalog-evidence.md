# r36 对 ILCE-7RM5 备份编录的核查

**现有证据：r36 的离线追加预案保留了 SD 编录中的 7RM5 原生条目。
没有验证 7RM5 初始化的卷，也没有在 7RM5 机身上测试生成片段。**

从工作区 `backup` 读取 72 份 `MEDIAPRO.XML`，其编录级
`Properties/System/@systemKind` 均为 `ILCE-7M4`。这些是备份文件数，
不是 72 张卡。单片的机型来自校验过的旁车 `Device/@modelName`；
它和卷编录头、同号文件名不能互相替代。

| 快照与片段 | 旁车机型 | 旁车声明 |
| --- | --- | --- |
| SD `C6347`、`C6348` | ILCE-7RM5 | UHD AVC High 4:2:2，29.97p |
| SD `C6505` | ILCE-7RM5 | UHD HEVC 4:2:2 10-bit，59.94p |
| SD `C6506` | ILCE-7RM5 | 1080p AVC High，119.88p |
| CFexpress `C6505`、`C6506` | ILCE-7M4 | 1080p AVC High 4:2:2，59.94p |

以上片段都在各自快照的 MP4 清单与两份编录中找到。源旁车和编录
均匹配备份清单的哈希；MEDIAPRO 内的 UMID 与对应旁车一致。
以固定 r36 4K 样本在内存中预演追加时，SD 129 条、CFexpress
624 条原活动数据库记录逐字节保持不变，原有 MEDIAPRO 的全部
`Material` 元素也保持不变（不计同级元素之间的空白）。只读
媒体清单未复制或解码原 MP4，不证明其实际编码或机身表现。

证据：`output/r36-paired-camera-candidate/rm5-snapshot-audit-v2.json`
（SHA-256 `e48051dd6db0a54a6612583b21b427808f820068c91c4f4034beec2a110044d6`）。
复核入口为 `output/r36-audit-rm5-catalogs.py`；没有生成可回写编录，
也没有访问实体卡。应用和发行 ZIP 未改。

下一步需要 7RM5 自己初始化并原生录制过的备份，分别读取两种卡的
实际编录，再在获授权后追加并用该机身测试。现有合成的
`systemKind=ILCE-7RM5` 单元测试不是该实物证据。
