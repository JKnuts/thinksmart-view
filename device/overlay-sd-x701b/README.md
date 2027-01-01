# SD-X701B 适配 overlay

Lenovo Smart Display 10（SD-X701B，BOE NT51021 1200x1920，apq8053）不在上游
thinksmart-view 适配名单（M8 CD-18781Y / M10 SD-X501F，均为 1280x800 几何）内。
本目录与 sd-x701b 分支的主题提交共同维护该机型适配，合并上游新版后部署到设备。

## 硬件标注

`etc/thinksmart-hardware.json`：借用 sd-x501f 覆盖层（功放/背光/传感器），
以 `variant: sd-x701b`、`board: apq8053-lenovo-sd-x701b-boe` 标注本机。
内核/DTB/面板驱动（NT51021、TAS5825M）不在本仓库内，见设备构建存档。

## 目录映射（部署时复制到设备根目录对应路径）

- `etc/thinksmart-display/local/sitecustomize.py` — UI 1.5x 缩放（OTA 受保护）
- `etc/systemd/system/thinksmart-kiosk.service.d/local.conf` — kiosk drop-in（OTA 受保护）
- `etc/fonts/conf.d/75-thinksmart-source-han-sans.conf` — 字体固定 SC（部署后 fc-cache -f）
- `etc/fstab.xiaozhi-models.snippet` — ASR 模型 bind mount（追加到 /etc/fstab）
- `etc/thinksmart-hardware.json` — 硬件标注

## 分支主题提交

- AirPlay 适配（1760x1100 画布/BGRx/sync=false/帧线程/autocrop）：改 device/system/bin/thinksmart-airplay.py
- 设备名称自定义设置：改 admin/xiaozhi-client
- 本 overlay 三组 + 本文档

## OTA 注意

上游 OTA 源在 thinksmart_ota.py 中写死为 fubin0478/thinksmart-view，
配置文件改 repo 不生效；auto_update 开启时凌晨 03:30 自动更新会覆盖
脚本类改动（overlay 受保护路径除外）。fork 维护期间应关闭 auto_update
或在 fork 中改 DEFAULT_CONFIG 指向 fork 仓库并自建 Release。
