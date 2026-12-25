# 用魔云腾 AI 管理 R1Q iOS 云机

本文对应魔云腾 AI 4.1.4、R1Q V3 和项目 v1.1.0。先按[安装教程](install.md)部署，或按[升级步骤](operations.md)从旧版迁移。示例盒子为 `192.168.1.50`，请换成实际地址。

## 接入与日常操作

1. 在盒子执行 `cd /mmc/tebox/r1q-ios` 和 `./ios.sh status`。容器停着时执行 `./ios.sh start`。首次启动需等待解包和建立索引。
2. 在管理电脑打开 **魔云腾 AI → tebox → 云机**，添加盒子 IP，端口填 `8088`。选中设备并点右上角刷新。已有 `r1q-ios` 时直接点击缩略图。播放器下方的圆形按钮可返回主页。
3. 在 **tebox → ROM → 本地镜像** 确认 `ios` 显示就绪。该行读取本机 `/base` 下的 system、vendor 和 initramfs 三个文件。更换基础镜像按[镜像切换与回滚](slim.md)操作。
4. 若要关机或重启，先保存云机内的工作。在云机页选中实例后操作。等列表状态更新再发下一条命令。关机后仍可通过盒子的转发服务访问管理接口。盒子断电重启后要重新执行 `./ios.sh start`。

### 创建和编辑

仅在实例列表确实为空时点击盒子旁的 **＋**。后端选 `idroid`，镜像选 `ios`。下图是客户端默认值。实测的运行配置为 4 核、8192 MB 内存、16384 MB 磁盘。首次使用建议取消“注入内核参数”和“创建后立即开机”，待列表出现后再开机。适配程序使用盒子已部署的启动配置。

![客户端识别 iDroid 后端和 ios 镜像](create.png)

同一运行时只管理一台 iOS 云机。显示名称可修改，内部 ID 固定为 `r1q-ios`。已有实例再次创建会收到 409。修改名称、CPU 和内存需要先关机。若客户端没有编辑入口，可从配置的管理电脑提交以下请求，按需填写参数。

```bash
curl -fsS http://192.168.1.50:8088/android
curl -fsS -H 'Content-Type: application/json' \
  -d '{"id":"r1q-ios","name":"iOS","cpu_cores":4,"memory_mb":8192}' \
  http://192.168.1.50:8088/android/update
```

## 启用文件上传

4.1.4 的“批量上传”会向第一个实例的 TCP 30001 发送 `POST /upload`，表单只有文件。这个端口也可能分配给安卓实例。先在盒子上检查端口占用和 Docker 映射，确认已停机的安卓云机也没有计划使用该端口。

```bash
cd /mmc/tebox/r1q-ios
netstat -lnt | grep ':30001 '
docker ps -a --format '{{.Names}} {{.Ports}}'
iptables -t nat -S | grep 30001
```

端口空闲时执行下列命令。首次启动前只需创建开关文件，随后执行 `./ios.sh start`。服务启用后仅接受 `network.conf` 指定电脑的连接。

```bash
touch client-upload.enabled
./tebox.sh start
netstat -lnt | grep ':30001 '
```

选中 `r1q-ios`，点击 **上传**，一次选择一个文件，目标目录留空，点击提交后查看右上角任务队列。普通文件统一保存到 iOS 的 `/private/var/mobile/Media/Downloads/`。同名文件请改名重传。客户端填写的安卓目录在这里无效。盒子上可用以下命令核对。

```bash
docker exec r1q-ios ls -lh /firmware/root/private/var/mobile/Media/Downloads/
```

如需把 30001 留给安卓设备，在项目目录执行 `rm -f client-upload.enabled` 和 `./tebox.sh start`。可随时使用下列 8088 接口，检查返回的 `data.results[0].ok` 和 `detail`，失败时查看 `error`。

```bash
curl -fsS -F 'instance_ids=["r1q-ios"]' -F 'file=@./example.txt' \
  http://192.168.1.50:8088/android/file/push
```

### IPA 安装

选择有权安装且与运行时兼容的 `.ipa`，可使用同一上传按钮，或在管理电脑执行下面的命令。IPA 会进入厂商安装器。适配程序关闭该安装器的自动剪贴板授权步骤。

```bash
curl -fsS -F 'instance_ids=["r1q-ios"]' -F 'file=@./MyApp.ipa' \
  http://192.168.1.50:8088/android/apk/install
```

请求总大小上限 4 GiB，IPA 解压上限 8 GiB，要求一个主应用、有效的 Info.plist 和对应的入口文件。含软链接的包、安卓安装包及厂商安装器无法处理的包会报错。提交成功后等待桌面注册，以图标出现且能够实际打开为准。故障日志见[安装排错](operations.md)。

## 重置、删除和恢复

清数据重置与删除要求实例处于 `stopped` 状态。适配程序先将实例元数据、数据层、磁盘及位置配置备份到 `instance/client-backups/`。备份失败会中止操作。删除后列表为空，清数据重置会保留实例。备份保存在同一块磁盘，完整迁移需另做[整机快照](operations.md)。

恢复时先停止整个容器，确保基础镜像与备份时一致。选择带 `.complete` 标记的备份，将示例日期目录替换为实际目录名。

```bash
cd /mmc/tebox/r1q-ios
./ios.sh stop
ls -la instance/client-backups/*/.complete
python3 restore_client.py 20261225T120000Z-123456789
./ios.sh start
./ios.sh status
```

脚本核对镜像来源摘要和实例 ID，保留原始备份及恢复前的数据目录 `instance/before-restore-*`。若中途断电，保持容器关闭，先核对恢复前目录和完整备份，再执行恢复。

## 验证范围

| 功能 | 验证结果 |
| --- | --- |
| 列表、刷新、截图、事件、投屏、触控及主页键 | 真实设备通过，客户端转发重启后重新收到实例快照 |
| 创建窗口与本地 ROM 列表 | 真实客户端显示 idroid 和 ios，识别三个文件 |
| 文件上传 | 真实客户端任务成功，文件 SHA-256 与管理电脑一致 |
| 开机、关机、重启 | 隔离环境中厂商接口接受命令。测试容器缺少完整 ROM，仍需验证客户端发起的整轮开关机和桌面恢复 |
| 改名、资源设置、创建、重复创建保护、清数据、删除 | 隔离实例的状态和数据检查通过 |
| 备份恢复 | 盒子独立目录恢复样本数据通过，模拟停机条件 |
| IPA | 测试包在隔离环境进入安装收件目录，模拟取件。真实应用从客户端上传至桌面启动仍待验证 |
| 网络、剪贴板、按键、文本和显示 | 已读取网络状态并建立剪贴板 WebSocket。双向同步、各按键及写入效果待逐项验收 |
| 音频 | 播放器连接成功，实际声音待验证 |
| 多实例、安卓 ADB 终端、APK、ROM 在线刷写、基座升级 | 当前适配范围为单实例 iOS 管理，以上功能未接入 |

若客户端显示在线但截图报 503，先比较管理电脑上的 `curl -fsS http://192.168.1.50:8088/android` 和盒子上的 `./tebox.sh status`。两边正常时，退出并重新打开魔云腾客户端，清除旧服务遗留的连接。刷新转发服务请直接用 `./tebox.sh start`，该操作在重连时保留同一管理电脑的端口规则。
