# 本地 Agent 刷机手册 · R72

全流程由 Linux 主机执行。每段命令独立核对前置条件。不要合并成一个自动运行的脚本。用户没有授权写入时，最多执行到安卓 9 只读检查。出现 STOP、Traceback、退出码异常、用户未明确确认或输出不符，暂停下一步。唯一需要反复执行的远端命令是刷写后的 status。

## 0　准备和边界

- 确认用户有这台机器的处置权限，记录用户提供的 SN 末四位。只接一台，优先网线，全程稳定供电，拔掉无关 USB 存储和 SD 卡。首次使用留好这台机器的恢复方案。工单含敏感数据，不得放入 Git、网盘、公共日志或交给别的盒子使用。
- 只适用 Jeff2021 Box 2.0，SN6BEBGJ，PI.4371 release-keys，优化版 21 项 Scheme C 布局。原厂版也是 21 项，**项数不能判机**。工具检查完整 4096 字节 MPT 和 boot、DTBO、vbmeta 等摘要。只支持见过的两种引导前缀。
- Linux Bash、Python 3.11 或更新、Git、curl、adb、OpenSSH、pigz、gzip、e2fsprogs、coreutils。密码登录可选 sshpass。推荐 Ubuntu 24.04。Windows 用户可以用原生 Linux 主机，本文未验证 WSL 的 USB 透传。主机至少 25 GiB 空闲，本地私有文件系统需支持 8 GB 单文件。CE 扩容后的 /storage 空闲量必须超过 2 GiB。
- 按主机环境安装缺少的依赖。Ubuntu 示例为 `sudo apt install git curl adb openssh-client sshpass python3 pigz gzip e2fsprogs coreutils`。不要给整个 Agent 或刷机工具授予主机 root 权限。

## 1　固定工具与固件版本

如已检出 R72，可复用干净工作树。下文假定同一 Bash 环境，路径不能有空格或百分号。运行多个独立 shell 时，逐次恢复变量，不能从聊天记录猜工作目录或 IP。不要启用 shell 跟踪。

```bash
set -o pipefail
umask 077
git clone --depth 1 --branch R72 https://github.com/Jioyzen/Jeff-Android17.git
cd Jeff-Android17
git describe --tags --exact-match
git status --porcelain
python3 -c 'import sys;sys.exit(sys.version_info < (3,11))'
python3 -m unittest discover -s tests -v
work=$(mktemp -d "$HOME/jeff-r72.XXXXXXXX")
job="$work/job"
printf 'Local work directory %s\n' "$work"
df -h "$work"
base=https://github.com/Jioyzen/Jeff-Android17/releases/download/R72
for asset in CoreELEC-Jiefu-NU-20261129090257.img.gz Jeff-Android17-R72.tar; do
  curl -fL --retry 3 -C - -o "$work/$asset" "$base/$asset" || break
done
sha256sum -c --strict <(sed "s|  |  $work/|" SHA256SUMS)
python3 tools/prepare.py "$work" "$work/payload"
```

只有标签为 R72、工作树无修改、测试全绿、两个文件均 OK、出现 `PASS downloads` 才能继续。下载不完整时仅补下载。不要把 tar、super.raw 或任何安卓分区当作制盘镜像。不要使用 latest 混搭不同版本。

## 2　保持安卓 9 运行，只读判机

让用户从盒子网络设置读取当前 IP 和机身 SN 末四位，使用实际值替换引号内占位。输入法可保留前导零。无需把完整 SN 发到聊天。仅在已授权的本地网络连接。

```bash
a9='安卓9地址:5555'
tail4='四位数字'
adb connect "$a9"
adb -s "$a9" get-state
python3 tools/android.py inventory "$a9" "$job" --tail "$tail4"
```

应为 device 和 `PASS Android 9 Scheme C`。这一步在电脑保存本机身份以及原始 64 KiB 环境，不写 eMMC。记录末尾提示。遇到设备离线、未授权、非 root、无无线接口、未知布局或摘要不符，留在安卓 9。不要自行刷入前置固件或改系统调试权限。

## 3　制作和启动 CE

**确认点一**　让用户确认即将清空的 U 盘型号、容量和内容。U 盘至少 8 GB。若已有本版本专用 CE 盘，可以跳过制盘。不能使用带个人 Wi-Fi、自动刷机脚本、更新文件的未知镜像。

1. 在电脑上使用镜像写入工具，例如 balenaEtcher。选择下载并校验过的 `CoreELEC-Jiefu-NU-20261129090257.img.gz`。若工具只接受 img，用下面的命令解压到普通文件。
2. 选择**整只可移除 U 盘**。使用 `lsblk -o NAME,PATH,TRAN,MODEL,SERIAL,SIZE,TYPE,MOUNTPOINTS` 在插拔前后对照。系统盘、备份盘、带挂载点的工作盘一律排除。无法唯一辨认时停止。写入后运行制盘工具的验证，再安全弹出。不要手动复制文件、替换 dtb.img 或同意系统对第二分区的格式化提示。
3. 把 U 盘插到仍在安卓 9 的盒子。若 inventory 提示 `USB already configured`，无需修改环境。用安卓电源菜单正常重启。若已有 CE 外置启动入口但未识别盘，先检查 U 盘和接口，禁止重置或盲写启动区。

```bash
gzip -dc "$work/CoreELEC-Jiefu-NU-20261129090257.img.gz" > "$work/ce.img"
echo "fc9e3b9fc05db75f7e34c2e89f92b4bc85710bdb5d3d90b404ab0d435dc83773  $work/ce.img" | sha256sum -c -
```

**确认点二，仅限 USB entry required**　说明本操作先于 CE 全盘备份，会修改当前机 env 开头 64 KiB，使其优先启动 USB，原始环境已保存在电脑。取得用户对此项单独授权后执行。脚本要求单一 FAT 卷 2911-2558 和已知文件摘要，不满足便停止。不要用别台机器的 env 或执行恢复出厂。

```bash
python3 tools/android.py enable-usb "$a9" "$job" --tail "$tail4" --confirm "USB-$tail4"
```

仅收到 `PASS 64 KiB USB env` 后执行 `adb -s "$a9" reboot`。没有此提示时不得重启。

## 4　CE 首次开机与 SSH

等待扩容和可能的一次自动重启。引导用户完成 CoreELEC 初始设置，接入局域网，开启 SSH，使用用户自己设置的密码。看系统信息里的 IP。不能假定 CE 的地址等于安卓 9。若仍显示安卓或盘未扩容，不要继续。

先与用户核对目标，只连接给定地址。首次登录在受信任的局域网核对主机指纹后把主机密钥记录到本工单。出现主机密钥冲突时停止核实。密码只在本机交互终端输入，禁止通过聊天发送。

```bash
ce='实际CE的IPv4地址'
ssh -o UserKnownHostsFile="$job/known_hosts" -o GlobalKnownHostsFile=/dev/null -o StrictHostKeyChecking=ask "root@$ce" 'cat /etc/os-release; python3 --version; df -h /storage'
```

后续脚本支持 SSH 密钥。若用密码，在同一个本地可信终端可用 `read -rsp 'CE SSH password: ' SSHPASS; echo; export SSHPASS`，结束后立即 `unset SSHPASS`。没有安全输入通道时由用户在本机配置登录，不在命令参数、脚本或日志保存密码。

```bash
python3 tools/ce.py probe "$ce" "$job"
```

只接受 `PASS Scheme C, external CE`。工具检查安卓与 CE 的 SN、CID、两张网卡地址、启动 ID、CE 文件、USB 的两个挂载点、eMMC 容量、21 个分区、引导区、BCB、挂载、交换和设备占用。会在 CE 盘 /storage 创建独立暂存目录。此时未写 eMMC。探测失败不要重用不完整工单。

## 5　备份、计算并演练

获得本地备份授权。依次单独执行，上一条成功再执行下一条。

```bash
python3 tools/ce.py backup "$ce" "$job"
```

需要 `PASS local backup`。下载完整 eMMC 用户区 7,818,182,656 字节与 boot0、boot1 各 4 MiB，生成 backup.json。它们不含 RPMB 或熔丝。如执行过第 3 节的 USB 入口修改，整盘备份中是修改后的环境，另存的 env.original 是修改前的。刷写器会在第一次 eMMC 写入前逐字节计算来源盘摘要与主机备份比对。

```bash
python3 tools/ce.py stage "$ce" "$job" --payload "$work/payload"
```

脚本每台生成空白 ext4、运行 e2fsck、准备本机写入计划、上传并在 CE 重算。应看到 `PASS staged plan` 和 `READY`。核对 [写入清单](VALIDATION.md)，只允许 11 或 13 项。先做本机整盘演练，保留原始备份不动。

```bash
python3 tools/rehearse.py "$job"
```

要求 `PASS offline rehearsal`。工具只写本机临时副本，验证回读、分区表、双设备树、身份与所有计划外区间，并保存与 task.json 绑定的 rehearsal.sha256。任一不符停止。正在进行的长操作保持主机唤醒，不能只按耗时判断失败。

## 6　明确确认后只提交一次

**确认点三**　向用户展示目标 SN 末四位、CID 末六位、备份目录、演练结果、是否有两处红外补丁。说明会清除盒子内部全部用户数据、存在断电损坏风险、整套 R72 尚待新机验证。请用户明确回复是否同意在这台设备执行。不得代答。若不同意，保持现状。只有获得明确同意，才把 READY 给出的 CID 末六位填入下面变量。

```bash
cid6='实际末六位'
python3 tools/ce.py install "$ce" "$job" --confirm "ERASE-$tail4-$cid6"
```

出现 Submitted 只说明已交给 CE 后台服务。禁止再次 install。保持供电、U 盘和网络连接，禁止重启。单独执行下一条，每 20～30 秒查看，绝不能把 install 放进循环。

```bash
python3 tools/ce.py status "$ce" "$job"
```

- 退出码 2 表示没有成功回执。若服务仍在运行，继续监控。Failed、Traceback、STOP 或服务消失且无回执时转第 8 节。SSH 中断也要先查同一工单的 status。
- 必须看到 `PASS FINAL R72`、`PASS CE offline verification` 且本地 receipt.json 已落盘。工具核对身份、任务摘要及所有写入项。此时只说明离线核验通过。
- 检查成功后执行下面的关机命令。它清理本工单暂存的大镜像，CE 盘仍保留少量含设备标识的私有状态文件，勿分享使用过的盘。

```bash
python3 tools/ce.py poweroff "$ce" "$job"
unset SSHPASS
```

## 7　拔盘启动与验收

请用户确认 CE 已关机，再断开盒子电源，拔掉 U 盘，等 5 秒重新上电。首次初始化预留 2～3 分钟。进入 Aerial 后连接网络，重新获取安卓 IP。不要登录账号或更新应用，先验收。

```bash
a17='安卓17实际地址:5555'
adb connect "$a17"
adb -s "$a17" get-state
python3 tools/android.py verify "$a17" "$job" --tail "$tail4"
```

分别确认 Android 17、17 个分区、原机 SN/CID、有线 MAC、出厂 Wi-Fi MAC、Aerial 和 Play 系统路径。Wi-Fi 连接可能使用随机地址，日志过期时只能记为待核对。无法使用 ADB 时由用户用屏幕验证并明确列出未检查项。请用户检查方向、返回、设置、声音、HDMI 颜色和无线。经用户同意后普通重启一次复验。不要用恢复出厂作例行验收。

向用户反馈成功项、待测项、故障及私有备份位置。保留原始备份和工单，避免自动清理。未确认首启前不能报告刷机成功。

## 8　中断处理

1. 没有执行 install 且仅完成只读流程时，安卓内置系统未被刷写。若另做过 enable-usb，必须披露启动顺序已经变化。备份、上传失败后保留原工单，核清原因；禁止用零字节占位文件或跳过一致性检查。
2. 提交后 SSH 断线先按同一工单查询状态。用 `python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["token"])' "$job/session.json"` 查本工单编号。核对 CE 身份后只读查看 `systemctl status jeff72-工单编号` 以及 `/storage/.jeff72-工单编号/run.log`。不得删除锁文件或另开工单重复刷。
3. 已出现 BEGIN、started 或无法判定是否写过时，必须维持供电和 CE，保存脱敏日志，停止自动操作。不要拔盘、重启或在旧分区节点上手动写入。按本机 CID、备份和实际已写范围单独制定救援方案。没有自动恢复命令。
4. 闪退、反复 Logo、长时间无画面时先记录现象和启动日志。禁止导入其他机的 reserved、env、密钥或整机备份。提交问题只附脱敏后的版本、失败阶段、异常类型与最后通过项。
