# 首次部署

目标是让 `r1q-ios` 在盒子本机进入桌面，然后从指定管理电脑通过网页和 TeBox 操作。以下用 `192.168.1.50` 代表盒子，`192.168.1.20` 代表管理电脑。换成你的实际局域网地址。

## 1. 在盒子上核对硬件和磁盘

管理电脑执行 `ssh user@192.168.1.50`，按设备提供的方式完成登录，再用 `su` 进入 root。逐条执行以下检查。

```bash
id -u
uname -m
uname -r
free -h
df -h / /mmc
docker version
python3 --version
command -v bash nsenter iptables curl sha256sum
ls -l /dev/mali0 /dev/dri/card0 /dev/dri/renderD128 /dev/dri/renderD129 /dev/dma_heap/system
ls -l /home/user/tobox_player/tobox_player
docker ps -a --filter name=r1q-ios
```

实测环境是 aarch64、Linux 6.1.141、Python 3.12.14、Docker 27.3.1。五个设备节点均为字符设备。需要 Python 的 `os.setns` 和 `asyncio.TaskGroup`。内核缺少 `/dev/kvm` 的这台 R1Q 使用 iDroid 自带的运行时成功启动。

`prepare.py` 在 ZIP 就位后检查至少 **60 GiB** 可用空间。原版 ZIP 约 10.8 GiB，搬运时还要容纳工作副本。建议初装前给 `/mmc` 留 90 GiB 以上。计划精简时另看[空间预算](slim.md)。已有同名容器或工作目录时，先查[更新办法](operations.md)。

## 2. 取得 TeBox、ROM 和驱动

1. 在魔云腾客户端找到 **本地(V3) → 主机 → 设备列表**，选中自己的设备，查看右键菜单中的 tebox 插件和安装状态。已带 SDK 的盒子可以直接检查上一步的 SDK 路径。
2. 在 **tebox → ROM → 在线镜像 → iOS** 查看有权使用的基础包。实测文件为 `idroid-ios27.2.1-tebox.zip`，版本 1.0.0，大小 11,581,689,272 字节。[厂商图文说明](https://doc.opencecs.com/support/t/ios-cloud-phone)
3. R1Q 的插件或 ROM 选项可能不可用。此时需要通过已有的厂商交付文件或厂商支持取得相同版本。若下载到了盒子，可用 `find /mmc -type f -name '*ios*zip'` 核对位置。ZIP 在电脑上时，按第 3 步上传。
4. 固定版本的基座镜像引用保存在 [runtime.txt](../runtime.txt)。第 4 步通过 Docker 拉取。若仓库要求登录，使用你已有的厂商授权。原机 SDK 19 的路径与摘要见 [setup.sh](../setup.sh)。

| 文件 | SHA-256 |
| --- | --- |
| 原版 iOS ZIP | `e1f911898f69c49c7f85c76871a0c11edf87b744c05e101d708833eeb631a9e3` |
| G610 g29p1 arm64 | `3501ba550f3e6f1fda8d2a703f3820259bf433c900b085844ac625fb1e3f7aa6` |
| 原机 tobox_player | `fbb4d2c111fdd631fbfa7b41f06ebcc422d28f1ae6dfdea1e3ea482287334b4f` |

## 3. 从管理电脑传入项目

从 [v1.1.0 发行页](https://github.com/qiandali1999/r1q-tebox-ios/releases/tag/v1.1.0) 下载附件 `r1q-project.tar.gz`，对照发行说明里的 SHA-256。附件带有 Linux ARM64 程序。先在盒子检查 `df -h /home/user`，再从管理电脑执行。

```bash
shasum -a 256 r1q-project.tar.gz
scp -O r1q-project.tar.gz user@192.168.1.50:/home/user/
```

### 可选的源码构建

使用 Git 或 GitHub 自动生成的源码压缩包时，需要 Go 1.23 或更高版本。源码 ZIP 解压后直接从构建命令开始。`-O` 兼容只提供传统 SCP 的盒子。

```bash
git clone --branch v1.1.0 https://github.com/qiandali1999/r1q-tebox-ios.git
cd r1q-tebox-ios
CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go -C bridge build -trimpath -ldflags='-s -w' -o r1q-bridge .
test -x bridge/r1q-bridge
COPYFILE_DISABLE=1 tar -czf ../r1q-project.tar.gz *.sh *.py runtime.txt network.conf.example client/manifest slim bridge
scp -O ../r1q-project.tar.gz user@192.168.1.50:/home/user/
```

回到盒子 **root** 终端，执行以下命令创建独立目录。若创建失败，请核对已有目录再继续。

```bash
mkdir -p /mmc/tebox
mkdir -m 700 /mmc/tebox/r1q-ios
cd /mmc/tebox/r1q-ios
tar -xzf /home/user/r1q-project.tar.gz
chown -R root:root /mmc/tebox/r1q-ios
chmod 755 ios.sh setup.sh tebox.sh slim/build.sh bridge/r1q-bridge
mkdir -p gpu
cp network.conf.example network.conf
vi network.conf
```

文件里只需填写两行。`CLIENT_IP` 是运行浏览器或魔云腾客户端的电脑。用 Mac 时可在“系统设置 → 网络”查当前连接的 IPv4 地址。

```ini
BOX_IP=192.168.1.50
CLIENT_IP=192.168.1.20
```

如要使用客户端的上传按钮，请按[端口检查步骤](client.md)核实 30001 端口，启动前在项目目录创建 `client-upload.enabled`。

若 ROM 已在盒子上，以 root 执行 `cp /实际路径/idroid-ios27.2.1-tebox.zip ios.zip`。若 ROM 在电脑上，先由盒子 root 创建临时收件目录，使用独立路径，避免写满系统分区。

```bash
mkdir -m 700 /mmc/r1q-incoming
chown user /mmc/r1q-incoming
su user -c 'test -w /mmc/r1q-incoming && echo writable'
```

有些固件限制 user 穿过 `/mmc`。仅在显示 `writable` 时从电脑执行以下命令。

```bash
scp -O ./idroid-ios27.2.1-tebox.zip user@192.168.1.50:/mmc/r1q-incoming/ios.zip
```

然后在盒子 root 终端执行 `mv /mmc/r1q-incoming/ios.zip /mmc/tebox/r1q-ios/ios.zip`。若权限检查失败，使用盒子已挂载的外置盘，或使用下方的 SSH 转发方法。

### 可选的 SSH 转发传输

在电脑新建一个专用空目录，放入原版文件并命名为 `ios.zip`。在该目录启动本机 HTTP 服务。

```bash
python3 -m http.server 18765 --bind 127.0.0.1
```

在电脑另开终端建立反向转发。如果服务器禁用该功能，可直接使用外置盘。

```bash
ssh -o ExitOnForwardFailure=yes -R 127.0.0.1:18766:127.0.0.1:18765 user@192.168.1.50
su
cd /mmc/tebox/r1q-ios
curl -fL --retry 2 -o ios.zip.part http://127.0.0.1:18766/ios.zip
echo 'e1f911898f69c49c7f85c76871a0c11edf87b744c05e101d708833eeb631a9e3  ios.zip.part' | sha256sum -c -
mv ios.zip.part ios.zip
```

校验通过再改名。传输完成即可在电脑的第一个终端按 Ctrl+C 结束服务。

## 4. 取得运行时并检查依赖

在盒子 root 终端执行。驱动路径固定到实测提交，下载后先核对 SHA-256。

```bash
cd /mmc/tebox/r1q-ios
docker pull "$(cat runtime.txt)"
curl -fL --retry 3 -o gpu/g610.so.part \
  https://raw.githubusercontent.com/JeffyCN/mirrors/ee6aceafce74ff48cb8d3c8c57e70904fca6fb41/lib/aarch64-linux-gnu/libmali-valhall-g610-g29p1.so
echo '3501ba550f3e6f1fda8d2a703f3820259bf433c900b085844ac625fb1e3f7aa6  gpu/g610.so.part' | sha256sum -c -
mv gpu/g610.so.part gpu/g610.so
./setup.sh
python3 prepare.py
```

如果盒子已缓存相同 digest 的运行时，`docker image inspect "$(cat runtime.txt)"` 成功后可省略拉取。驱动只挂入本项目容器。`setup.sh` 会核对依赖，将盒子原有 SDK 复制到 `client/` 并设置运行目录权限。看到 `SDK ready` 后再解包。

`prepare.py` 校验 ZIP、三个成员和 runtime，全部成功后将 `base-unpacking/` 重命名为 `base/`。已有相同版本时可以重复运行。若 `ios.zip` 和已安装镜像摘要不同，脚本会停止。已有本项目实测精简包的读者参阅[精简包安装](slim.md)。

## 5. 启动和验收

```bash
./ios.sh start
docker logs --tail 30 r1q-ios
./ios.sh status
```

首次完整启动实测约 14 分钟。可在等待期间查看 `docker logs -f r1q-ios`，按 Ctrl+C 退出查看。启动初期 `status` 可能因 SDK 尚未就绪而提前返回，稍后再试。

| 检查 | 通过标准 |
| --- | --- |
| 容器与管理服务 | 状态为 running，`teboxStatus` 为 connected，`instanceCount` 为 1 |
| iOS 桌面 | `sys.boot_completed` 下一行显示 `1` |
| 预览 | `Preview HTTP 200 image/png` |
| TeBox | `instances` 里有 `r1q-ios`，状态为 running |
| 浏览器 | 管理电脑访问 `http://192.168.1.50:19902/`，换成实际地址，看到桌面 |
| 实际操作 | 左滑到第二页，按主页键返回，打开设置并进入通用 |

最后在魔云腾客户端选择 **tebox → 云机 → 盒子地址 → 刷新**，打开缩略图。若需要添加主机，填写盒子 IP 和端口 `8088`。完整的预览和触控链路见[适配原理](results.md)。
