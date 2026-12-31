# Jeff Android 17 · R72

把 **Jeff2021 Box 2.0 安卓 9 优化版** 升级到 Jeff2027 Box 3.0。使用外置 CoreELEC U 盘、局域网和一台 Linux 电脑。电脑上的 AI Agent 可以按步骤完成核验、备份、演练、刷写和首启检查。

**仅支持 SN6BEBGJ / PI.4371 / RTL8822BS 的 2 GB + 8 GB 方案 C 优化版。** 原厂安卓 9、其他分区表、已经升级到安卓 17 的设备都会被拒绝。外壳和型号相同仍需通过实机检查。

> **清除数据警告**　会重新分区，清空盒子内部应用、账号、设置和文件。制作启动盘还会清空所选 U 盘。中途断电可能需要硬件救援。请使用稳定电源。不要把固件包写到 U 盘，也不要用 USB Burning Tool 导入。

[下载 R72 和 CE 镜像](https://github.com/Jioyzen/Jeff-Android17/releases/tag/R72) · [Agent 操作入口](AGENTS.md) · [分步手册](docs/FLASH.md) · [版本和验证边界](docs/VALIDATION.md)

## 把这段话交给本地 Agent

> 请读取 https://github.com/Jioyzen/Jeff-Android17 的 README.md、AGENTS.md 和 docs/FLASH.md，使用 R72 标签。我要从 Jeff 安卓 9 优化版升级到安卓 17。先只读核对设备和空间，再一步步指导我。每次告诉我现在要接什么、什么时候能拔盘。制作 U 盘、修改启动环境和清除内部数据前分别等我明确确认。必须备份、演练和核对回执。任何不匹配立即停止，不能改脚本跳过检查。不要公开我的身份数据或备份。

只发项目网址也可以。Agent 应先询问操作意图、安卓 9 的 ADB 地址与机身序列号末四位。需要本地终端和局域网访问能力。网页聊天工具只能讲解步骤。

## 准备什么

- 已运行指定优化版、支持 root ADB shell 的盒子，电视、遥控器、稳定供电。建议全程接网线。
- 可清空的 8 GB 或更大 U 盘。制作 CE 盘只使用下表的第二项。
- 一台 Linux 电脑，建议至少 25 GiB 本地空闲空间，支持大于 8 GB 的文件。准备好这台盒子自己的救援条件。

| R72 Release 附件 | 用途 |
|---|---|
| [Jeff-Android17-R72.tar](https://github.com/Jioyzen/Jeff-Android17/releases/download/R72/Jeff-Android17-R72.tar) | 安卓固件，交给电脑上的工具解包 |
| [CoreELEC-Jiefu-NU-20261129090257.img.gz](https://github.com/Jioyzen/Jeff-Android17/releases/download/R72/CoreELEC-Jiefu-NU-20261129090257.img.gz) | 干净的外置启动盘镜像，内含匹配的设备树 |
| [SHA256SUMS](SHA256SUMS) | 两个附件的校验值 |

刷机工具随 Git 仓库提供。GitHub 自动生成的 Source code 压缩包不含大镜像。

## 会得到什么

- LineageOS 24.0 社区移植，Android 17，Aerial 2.40 默认桌面，Google Play TV 54.8.13、Google Play 服务 25.50.34、GSF 16。不会导入他人的用户数据。
- 17 个物理分区，922 MiB 的 super 内含 7 个逻辑分区。data 分区 6 GiB，实际可用空间取决于初始化结果。
- 保留本机 SN、MAC、UnifyKey 和认证存储。启动环境按每台机器生成。不会整区覆盖 reserved，不刷 boot0/1，不操作 RPMB、eFuse。
- R72 是这套镜像与工具的发布编号。为复用实机验证过的二进制，系统关于页仍显示 R71。**完整 R72 通用工具已做离线演练，尚无整套发行包在新盒子上的首刷验收。** 不承诺 Netflix 正片、Play 认证或特定 DRM 播放等级。

这是非官方项目。第三方程序和固件的权利归各自权利人。请勿在 Issues 上传完整 SN、CID、MAC、密钥、账号、原始日志或工单。
