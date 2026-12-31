# R72 版本、范围和证据

## 来源

- 基底为 LineageOS 24.0 的 Jeff 移植版本，Android 17，内部版本 `24.0-20261229-UNOFFICIAL-SN6BEBGJ-R71`。R72 标识本次集中发布的组合。保持已验证镜像字节不变，未单独重编关于页或替换系统指纹。
- 组合使用 NF5 显示与视频内核、R61 Recovery 和早期树、原版 androidtv 静态图、Prime 兼容修改、NF2 安全 HEVC 能力配置和 NF5 片尾修复。默认桌面 Aerial 2.40，系统分区预置 Play TV 54.8.13、Play 服务 25.50.34 和服务框架 16。普通视频沿用 Codec2。没有预置用户账号、Netflix 会员身份或第三方设备凭据。
- CE 是 [Jioyzen/CoreELEC 的 Jiefu-NU 发布](https://github.com/Jioyzen/CoreELEC/releases/tag/poster-46205274530-1)，源代码 [3c4b010](https://github.com/Jioyzen/CoreELEC/tree/3c4b010ed24d9220842abab5e8bb61044e8865b3)，22.0-Piers_devel_20261129090257。使用公开构建原件，未复制使用过的 U 盘。板型 g12a_s905x2_u212_2g_jeff2021_nu，内核 5.15.196。
- [文件与布局清单](../tools/manifest.json) 中布局三元组为起始 MiB、长度 MiB、标志。[super 内七个逻辑分区](logical.json) 中依次为字节偏移、字节数和 SHA-256。所有偏移均从相应镜像起点开始。[发布摘要](../SHA256SUMS) 校验完整附件。

## 唯一支持的来源

安卓 9 **优化版 Scheme C**，21 项，cache 16 MiB、env 在 132 MiB、vendor 在 382 MiB、data 在 1366 MiB 且长 6090 MiB。目标 17 项，前 15 个分区位置和容量不变。原 vendor、odm、system、product、nes_data、data 所在范围重排。旧应用和文件不能保留。工具不提供原厂版、其他硬件批次、跨型号、降级或安卓 17 原地更新。

## 全部写入范围

单位 MiB 按 1,048,576 字节计。偏移相对 eMMC 用户区起点。工具以绝对偏移写入，避免新旧分区节点混用。

| 内容 | 偏移 | 长度 | 来源 |
|---|---:|---:|---|
| super | 382 MiB | 922 MiB | super.raw |
| data | 1312 MiB | 6144 MiB | 本地生成空 ext4 |
| cache | 108 MiB | 16 MiB | 本地生成空 ext4 |
| metadata | 308 MiB | 16 MiB | 本地生成空 ext4 |
| logo | 148 MiB | 8 MiB | logo |
| recovery | 164 MiB | 24 MiB | recovery |
| boot | 268 MiB | 16 MiB | boot |
| 红外唤醒补丁，可选 | LBA 865、964 | 各 512 字节 | 仅已知旧前缀，先在内存重建验证 |
| 启动环境 | 132 MiB | 64 KiB | 从本机环境合并启动与 Recovery 入口，重算 CRC |
| DTB 槽 2 | 40 MiB + 256 KiB | 256 KiB | slot |
| DTB 槽 1 | 40 MiB | 256 KiB | slot |
| MPT | 36 MiB | 4 KiB | mpt，最后提交 |

仅在没有外置入口且用户单独同意时，Android 9 先改一次同一 64 KiB 环境，以便启动 CE。eMMC 的 boot0、boot1 只读。保留 misc、dtbo、cri_data、param、rsv、vbmeta、tee。reserved 64 MiB 仅更新上表三段共 516 KiB，UnifyKey 位于 reserved 内相对偏移 [0x4000, 0x44000)，单独比对。写前记录所有未计划写入区间的摘要，写后直接读回目标并逐段复核保护范围。分区表最后写入仍无法提供掉电原子性。

## 验证记录

| 项目 | 已验证范围 |
|---|---|
| 历史实机 | 同批三台优化版从安卓 9 经 CE 升级到 R71，核对身份和无盘启动。R72 组合中新增的播放修复和新版应用在其中一台分阶段落盘验证。 |
| 发布包 | 校验 boot 和最终 super 的已装机摘要，7 个逻辑镜像分别校验 SHA-256，并用 fsck.erofs 解析提取。CE 镜像摘要与原发布一致，kernel.img、dtb.img、cfgload、cfgload_env、aml_autoscript 与历史实刷盘一致。 |
| 启动环境回放 | 三份本机环境重新生成。两份与历史结果逐字节一致，另一份只有外置启动顺序由 SD 优先统一为 USB 优先。原厂布局样本被拒绝。 |
| 离线写入 | 使用优化版完整磁盘备份的独立副本、发布 tar 和新生成空文件系统。已有红外补丁时 11 个写入范围、10 个保留区间通过。将副本的引导前缀换成同版未补丁样本，再跑 13 个写入范围、12 个保留区间通过。后者是模拟输入。 |
| CE 运行时 | 使用 QEMU 运行发布镜像内的 ARM64 Python 3.14.10，验证模块加载、摘要和空 cache 解压。主机测试见 tests。 |
| 尚待验证 | 新发布的通用主机工具与 CE 后台服务在新机上的完整实刷、冷启、恢复出厂、远程中断及硬件回归。离线演练不覆盖真实 eMMC 掉电、SSH 链路、引导固件和 HDMI 实屏。 |

保护区摘要一致表示原机存储内容得到保留。流媒体会员正片、账号、应用授权和设备认证由各服务独立判断。历史实机 Prime Video 播放和 Netflix 宣传片测试不代表所有服务均可用。
