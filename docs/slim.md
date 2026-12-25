# 构建、部署和恢复精简镜像

有两种安装方式。已有下方 SHA-256 对应的精简包时，使用独立新目录直接安装。已有运行正常的原版实例时，可以本地构建并切换，保留原版和实例快照。

## 直接使用已有精简 ZIP

实测包名为 `R1Q-iOS-27.2.1-24B156-slim.zip`，大小 11,133,334,675 字节。仓库仅提供构建工具。用自己保存的包先核对以下摘要。

| 项目 | SHA-256 |
| --- | --- |
| 实测精简 ZIP | `03db9ce6a3201c65cba8b40030abea7088abf416b2a37860077ed779a8e37d19` |
| 精简 system.img | `056fbe1c49ca4f6866bcb9ec43dd0534d2cbc2f8269949c8508f2c4992645a3a` |

在未创建实例的盒子上按[安装教程](install.md)准备项目。将精简 ZIP 放到工作目录并命名为 `ios.zip`。使用 SSH 转发示例时同步换成上表的精简包摘要。继续执行 `./setup.sh`、`python3 prepare.py`、`./ios.sh start`。首次打开后手动开启“设置 → 辅助功能 → 动态效果 → 减弱动态效果”，按需移除桌面小组件。

ZIP 只包含 `initramfs.img`、`system.img`、`vendor.img`。桌面布局、系统偏好和应用数据保存在实例中。显卡驱动、投屏和调度由盒子脚本管理。

## 本地构建

### 检查空间与工具

先用原版成功启动到桌面。下列命令均在盒子 root 终端执行。

```bash
cd /mmc/tebox/r1q-ios
cat base/.source-sha256
./ios.sh status
df -h /mmc
df -i /mmc
du -sh cache/root instance
tar --version
cp --version
pigz --version
```

原版摘要以 `e1f91189` 开头。构建使用 GNU tar、GNU coreutils、pigz 和 Python 3.12。测试环境使用 GNU tar 1.35 和 coreutils 9.5。Alpine 缺少工具时可由管理员执行 `apk add bash tar coreutils pigz`，再次核对 `tar --version` 和 `cp --version`。

构建会新增压缩镜像、校验用的解包树和 ZIP。切换时还会额外复制一次解包树、缓存磁盘及实例。建议以原版已启动为起点，至少再预留 **90 GiB 加上 `du -sh instance` 的实际占用**，并保证约 120 万个空闲 inode。稀疏磁盘的逻辑大小可达 128 GiB。复制时用支持稀疏文件的工具。

### 执行构建

```bash
cd /mmc/tebox/r1q-ios
bash slim/build.sh
cat slim-build/verified.json
cat slim-build/hashes.json
```

如需断开 SSH，可改用 `nohup bash slim/build.sh >slim-build.log 2>&1 </dev/null &`，之后用 `tail -f slim-build.log` 查看。两种方式选一个。工具会新建 `slim-build/`，已有同名目录时会停止。如果这是上次失败的输出，确认构建进程已结束后可先执行 `mv slim-build "slim-build.saved-$(date +%s)"`，再重试。该目录可能包含数十 GiB 数据。

1. [build.sh](../slim/build.sh) 从原版 `cache/root` 打包，按 [apps.txt](../slim/apps.txt) 排除 26 个应用目录，保留数字 UID/GID、PAX 时间戳和扩展属性。
2. [verify.py](../slim/verify.py) 核对解包后的目录树、文件内容、权限、所有者、修改时间、软链接、硬链接数与扩展属性。任何差异都会中断。
3. [package.py](../slim/package.py) 把新系统镜像和原来的另两个成员装入 ZIP64，并重新读取每个成员验证摘要。完成标志为 `hashes.json` 和 `verified.json` 均已生成。

移除的应用包括 FaceTime、地图、Apple TV、游戏、健康、钱包、音乐、天气、股票、家庭、播客、图书、健身、Watch、提醒事项、预览、iTunes Store、翻译、无边记、语音备忘录、指南针、测距仪、放大器、计算器、快捷指令和密码。原始实测减少 26 个应用、80 个内含扩展，ZIP 减少 448,354,597 字节。系统共享框架、钥匙串和 App Store 保留。

重新打包时目录顺序、时间戳和压缩工具版本会影响摘要。新构建请使用下面的 `apply`，它会保存本次构建的独立摘要。`prepare.py` 直接导入 ZIP 时仅接受实测的两个固定版本。

### 切换到精简版

先确认设备处于空闲状态。切换会停止当前容器，并在复制现有实例后重新启动。大型实例复制可能需要较长时间。请将重要数据另存到独立存储。

```bash
cd /mmc/tebox/r1q-ios
python3 -u slim/switch.py apply
ls -lt snapshots
./ios.sh status
```

记录输出中的 `snapshots/时间戳`。脚本先验证三个镜像与 ZIP 的摘要，准备快照，停机后复制实例，清理副本里的已删除应用图标及相关索引，再整体切换 `base/`、`cache/` 和 `instance/`。调度脚本会等桌面就绪。看见 `Started` 代表容器已启动，仍需等待桌面、预览和触控通过验收。

`slim-build/system.img` 与部署后的 `base/system.img` 使用硬链接。不要原地编辑构建产物。每次冷启动会重新核对本地构建的镜像内容。系统自带实测包已用整包摘要校验，启动时只检查标识和必要成员。

```bash
docker exec r1q-ios python3 -c 'from pathlib import Path; print(len(list(Path("/firmware/root/Applications").glob("*.app"))))'
cat base/.slim.json
tail -n 10 performance.log
```

实测应用数由 260 降至 234。首次索引重建可能要几分钟。若之前使用过地图或天气小组件，请手动检查桌面布局。

## 恢复

### 从本仓库创建的快照恢复

```bash
cd /mmc/tebox/r1q-ios
ls -lt snapshots
python3 -u slim/switch.py restore 20261225T100000Z
./ios.sh status
```

把示例时间换成实际目录名，仅传名称。恢复会先把当前这套目录另存为新的 UTC 时间戳快照，再将选中的快照移回运行位置。两个时间点的应用数据分别保存在各自实例中。执行前可用 `cat snapshots/实际名称/base/.source-sha256` 核对版本。

若旧版部署使用 `original-24B156/`，先安装本项目脚本，确认该目录包含完整的 `base/`、`cache/`、`instance/`，然后执行以下命令。仅在首次导入时移动一次。

```bash
mkdir -p snapshots
test ! -e snapshots/original-24B156 && mv original-24B156 snapshots/original-24B156
python3 -u slim/switch.py restore original-24B156
```

### 切换中断时

脚本会在常规异常时尝试撤销已经执行的目录移动。突然掉电或进程被强制结束时，先看 `docker inspect -f '{{.State.Running}}' r1q-ios`，确认停机后再处理目录。对照 `snapshots/`、`slim-build/next-*/` 与工作目录里的三项。先保存现场，按同一批次恢复完整的 `base`、`cache`、`instance`，再运行 `python3 prepare.py --check` 和 `./ios.sh start`。切勿把不同版本的解包缓存和系统镜像混用。
