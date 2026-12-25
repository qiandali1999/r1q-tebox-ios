# 在 R1Q V3 上运行 TeBox iOS 云机

用一台 RK3588 盒子运行一个 iDroid 实例，在魔云腾桌面客户端或局域网浏览器里查看画面、点击和滑动。本文记录在 **R1Q V3、16 GB 内存、固件 0.8.9、iOS 27.2.1（24B156）** 上完成的适配。厂商教程列出的机型为 P1、R1P，R1Q 的结果来自一台设备的实测。

<p align="center">
  <img src="docs/tebox.png" height="390" alt="魔云腾客户端中运行的原版桌面和投屏工具栏">
  &nbsp;&nbsp;
  <img src="docs/slim.png" height="390" alt="精简 26 个应用后的 iOS 桌面">
</p>

**v1.1.0** 提供适配魔云腾 AI 4.1.4 的 Linux ARM64 管理程序。建议下载 [Release 安装包](https://github.com/qiandali1999/r1q-tebox-ios/releases/tag/v1.1.0)，按[客户端教程](docs/client.md)启用批量上传。

首次部署请先跑通原版，再按需精简。已有这套实例的读者，可以直接看[日常使用和升级](docs/operations.md)或[精简与回滚](docs/slim.md)。

| 要做的事 | 入口 |
| --- | --- |
| 准备盒子、下载依赖、首次创建并连接 | [安装教程](docs/install.md) |
| 客户端管理、文件上传、IPA、重置和恢复 | [客户端教程与验证范围](docs/client.md) |
| 启停、换 IP、备份、更新和排错 | [运维手册](docs/operations.md) |
| 自己构建精简 ZIP、切换、恢复 | [精简镜像教程](docs/slim.md) |
| 理解端口、驱动、资源调度和性能结果 | [适配原理与实测](docs/results.md) |

## 运行前先确认

- 盒子可通过 SSH 登录，具备 root 权限。使用 Docker、Bash、Python 3.12、iptables 和 nsenter。脚本在盒子上运行，使用发行包时，管理电脑可通过 SSH 和文件传输工具部署。从源码构建另需 Go。
- 准备厂商提供的 TeBox 基座镜像、iOS ROM、原机 SDK 19 和 G610 驱动。仓库提供脚本、配置示例、校验值和教程。大文件从原渠道取得。
- 使用独立目录 `/mmc/tebox/r1q-ios`，实例名为 `r1q-ios`。管理电脑与盒子需互通，建议固定两个地址。
- 单实例支持列表、预览、投屏、触控、主页键、镜像识别和文件上传。启停、创建与修改通过客户端管理接口接入，盒子断电后需先启动容器。App Store 在测试环境中曾显示“无法连接”。第三方应用能否运行需要逐个验证。

## 完成安装后的常用命令

以下命令分别在盒子 root 终端执行。第一次启动前请完成安装教程中的依赖检查与解包。

```bash
cd /mmc/tebox/r1q-ios
./ios.sh start
./ios.sh status
```

当 `sys.boot_completed` 为 `1` 且预览显示 `200 image/png` 时，打开状态输出中的 Viewer 地址。也可以在魔云腾客户端进入 **tebox → 云机**，选择盒子后打开 `r1q-ios`。停止整个容器使用 `./ios.sh stop`。

## 版本和数据

启动脚本只读挂载基础镜像。解包缓存、实例数据和快照分别保存在 `cache/`、`instance/`、`snapshots/`。仓库忽略设备地址配置、镜像、安装包、日志、快照、驱动和 SDK 可执行文件。

2026 年 12 月 25 日的实测中，精简版重建索引约需 6 分 13 秒，再启动约需 1 分 48 秒。三轮验证翻页的投屏平均约 23.1 fps。这个数值反映接收端的视频流，受缓存、负载和客户端影响。详见[测量条件](docs/results.md)。

原厂资料见[魔云腾 iOS 云机教程](https://doc.opencecs.com/support/t/ios-cloud-phone)。
