# 操作、备份和故障排查

## 开机与关机

用 root 登录盒子后进入 `/mmc/tebox/r1q-ios`。以下按需选一条。

| 命令 | 用途 |
| --- | --- |
| `./ios.sh start` | 第一次创建实例，或启动已有实例并恢复两个投屏入口 |
| `./ios.sh status` | 查看运行状态、桌面就绪值、预览响应、客户端列表和网页地址 |
| `./ios.sh stop` | 移除本项目的转发规则、停止投屏和容器，保留实例目录 |
| `./tebox.sh status` | 单独检查桌面客户端接入 |
| `./tebox.sh start` | 重建客户端转发和本机 NAT 规则，已打开的播放器需要重新连接 |
| `./tebox.sh stop` | 关闭客户端接入，让指定电脑的 8088 请求恢复走原服务 |

客户端开关机操作作用于容器内的 iOS 实例。`./ios.sh stop` 会停止整个容器和管理入口。客户端重置、删除产生的备份按[客户端恢复流程](client.md)处理。

盒子重新上电后手动执行 `./ios.sh start`。启动脚本对已经运行的实例会重新启动转发进程。避免同时运行多个启停命令。

## 修改管理电脑或盒子 IP

先用旧配置执行 `./tebox.sh stop`，再改 `network.conf` 中的两个 IPv4 地址。保存后执行 `./ios.sh start`，确认状态输出显示新地址。在浏览器地址栏直接使用盒子 IP 加端口 `19902`。网页服务会验证连接源地址、Host 和 WebSocket Origin。

```bash
cd /mmc/tebox/r1q-ios
./tebox.sh stop
vi network.conf
./ios.sh start
./ios.sh status
```

只在可信局域网使用。这套访问控制按源地址匹配，画面和控制通道使用局域网明文传输。项目只在管理电脑到指定盒子的 8088 连接上增加一条带 `r1q-ios-client` 注释的重定向规则。SDK 访问范围见[端口表](results.md)。

## 备份和更新

使用 root 在同一文件系统内备份。保存前确保当前版本已通过首页、设置页和投屏操作验证。先用 `df -h /mmc` 和 `du -sh base cache instance` 估算空间。

```bash
cd /mmc/tebox/r1q-ios
./ios.sh stop
docker inspect -f '{{.State.Running}}' r1q-ios
```

确认显示 `false`。以下命令使用 GNU cp，只有三项复制均完成时才把备份移入快照目录。

```bash
(
  set -eu
  mkdir -p snapshots
  temp=$(mktemp -d ./backup.XXXXXXXX)
  cp -a --sparse=always base cache instance "$temp/"
  mv "$temp" "snapshots/manual-$(date +%s)"
)
./ios.sh start
```

单独备份 `network.conf`、`client/manifest/config/config.yaml` 和运行脚本。要防止整块硬盘失效，请把备份复制到另一块支持所有者、软链接、扩展属性及稀疏文件的磁盘。恢复步骤见[快照恢复](slim.md)。

### 从旧版单机脚本迁移

1. 在当前工作目录用**旧脚本**执行 `./ios.sh stop`，核实 Docker 已停机。为上述数据和旧脚本做备份。旧版盒子中已有 `original-24B156` 时也请保留。
2. 参照[首次部署](install.md)把包含 `bridge/r1q-bridge` 的发行包传到 `/home/user/r1q-project.tar.gz`。在当前目录执行 `tar -xzf /home/user/r1q-project.tar.gz`。如需开启上传按钮，按[端口检查步骤](client.md)配置。
3. 用 `cp -n network.conf.example network.conf` 创建缺失的配置，填写设备和电脑地址。检查 `gpu/g610.so`、厂商 SDK 和 `runtime.txt`，运行 `./setup.sh`。
4. 已有 `base/` 时运行 `python3 prepare.py --check`，然后 `./ios.sh start` 和 `./ios.sh status`。运行中的 Docker 参数来自首次创建容器时的配置，单纯更新脚本不会刷新旧容器的资源参数。
5. 本项目的精简构建结果与旧实验目录可能同名。若要重新构建，请先核查 `slim-build/`，仅在原版实例上执行构建。

## 排错顺序

```bash
cd /mmc/tebox/r1q-ios
docker logs --tail 40 r1q-ios
curl -fsS http://127.0.0.1:18088/info
./tebox.sh status
docker exec r1q-ios tail -n 20 /tmp/r1q-bridge.log
docker exec r1q-ios /opt/idroid/bin/adb shell getprop sys.boot_completed
tail -n 20 viewer.log tebox.log performance.log
tail -n 20 instance/logs/gpu-host.log instance/logs/tebox-bridge.log
iptables -t nat -S PREROUTING | grep r1q-ios-client
```

| 现象 | 检查与处理 |
| --- | --- |
| `iOS zip digest mismatch` | 核对包名、完整大小和 SHA-256。原版与实测精简包分别有固定摘要。自行构建时走 `slim/switch.py apply`。 |
| `installed image differs from ios.zip` | 目录里已有另一套镜像。查看 `base/.source-sha256`。验证现有部署可用 `prepare.py --check`，切换要连同缓存和实例一起处理。 |
| `SDK ready` 没出现 | 在 root 终端运行 `bash -x setup.sh`，检查 Python、显卡设备节点、G610 文件和原机 SDK 摘要，确认 `BOX_IP` 是本机地址。 |
| `vkCreateInstance` 或 `vkCreateDevice` 失败 | 核对 g29p1 arm64 驱动以及 `card0`、两个 render 节点、`mali0` 和 `dma_heap/system`。查看 GPU 日志。 |
| 出现苹果标志，预览 503 | 看 `sys.boot_completed`。值为 0 时检查解包、索引和剩余空间。变为 1 后可能还需要几十秒才有画面。 |
| 网页连不上 | 核对当前电脑 IP、管理地址、19902 和 `viewer.log`。浏览器用状态输出的完整地址打开。 |
| 客户端列表为空 | 看 `./tebox.sh status`、`tebox.log`、`8088` 重定向和源地址，再刷新客户端。`/info` 成功后还要核对 `/android` 列表。 |
| 有视频但点不动 | 检查 UDP 9905，关闭再打开投屏窗口。浏览器用主页键交叉验证。 |
| 桌面卡顿、画面近乎静止 | 先实际翻页，检查 `performance.log` 是否有多轮调度记录，观察后台索引、CPU、存储和播放器连接数量。 |
| App Store 无法连接 | 本次实测出现过此现象。先核对访网、时间、商店服务和账号状态，单独验证应用兼容性。 |
| 安装工具显示成功但没有图标 | 等待系统完成注册，检查 App 资源库、桌面图标和实际启动。可查看下方 MobileInstallation 日志。 |

```bash
docker exec r1q-ios tail -n 30 /firmware/root/private/var/installd/Library/Logs/MobileInstallation/mobile_installation.log.0
```

日志可能含应用名称和设备标识。提交问题时只摘录和故障直接相关的行。
