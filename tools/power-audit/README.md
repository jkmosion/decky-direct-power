# 电池养护（充电窗口 + 自动直供）— 联想 Y700 四代 / ArmadaOS

把充电窗口锁在设定阈值（80 / 60 / 40 三档，默认 80）：到上限就停充，之后整机吃 USB，
电池既不充也不放；掉到「阈值 − 10%」才补回来。

默认模式是 `auto`：**跑 Steam 游戏时限制在阈值，回主界面充满 100%**。

原生 ZUI 的「充电隔离」是 EC 层断通路，Linux 没这个通道；这里是「停充 + 电源路径直供」，
效果上等价于隔离，但**不产生额外功率**（见下节）。

## 直供电为什么还会掉电

停充只代表「不再给电池充电」，整机功耗仍由 USB 输入 + 电池共同承担。当游戏功耗超过
输入端可供功率时，缺口只能由电池补，表现为「直供状态但电量在掉」。

实测（Steam 游戏《Slay the Spire 2》运行中，接电脑 USB-C 口）：

| 指标 | 值 |
|---|---|
| USB 输入 | 2.49 A × 5.32 V ≈ **13.2 W** |
| 电池电流 | −1.068 A × 4.17 V ≈ **−4.5 W**（放电） |
| 整机 ≈ | **17.7 W** |
| 端口上限 | `input_current_limit` = 3 A、`voltage_max` = 5 V → 约 15 W；`usb_type` = SDP/DCP（电脑口不做 PD 协商） |

即：负载比输入多约 4.5 W，差值从电池抽。想真正不掉电，只有两条路——

1. 换 **20W 以上 PD 充电器**（本机 `usb_type` 支持 PD / PD_PPS，接电脑口只有 5V SDP/DCP）；
2. 降负载（亮度、帧率上限 40 fps、限 TDP；x86 游戏经 FEX-Emu 转译，CPU 开销明显高于原生）。

## 装机后的结构

| 路径 | 作用 |
|---|---|
| `/var/lib/battery-care/battery-care` | 套用阈值（幂等：值已对就不写，避免 uevent 抖动） |
| `/var/lib/battery-care/battery-care-mode` | 命令行：`auto \| limit \| care \| full \| threshold N \| status` |
| `/var/lib/battery-care/mode` | 状态文件：`auto` / `limit` / `full`；属主 armada，插件直接写 |
| `/var/lib/battery-care/threshold` | 阈值文件：`40` / `60` / `80`（默认 80），复充 = 阈值 − 10 |
| `/etc/systemd/system/battery-care.service` | oneshot，开机套用一次；**不能加 RemainAfterExit**（否则 timer 不再排下一次） |
| `/etc/systemd/system/battery-care.timer` | 每 5 秒兜底复算（也是 `auto` 的轮询） |
| `/etc/udev/rules.d/90-battery-care.rules` | 插拔充电器立即套用（直接跑脚本，不经 systemd） |
| `/etc/polkit-1/rules.d/50-battery-care.rules` | 允许 armada 免密重启 `battery-care.service`，只放行这一个 unit |
| `~/homebrew/plugins/battery-care/` | Decky 插件（`plugin.json` + `package.json` + `main.py` + `dist/index.js`） |

插件目录里的文件属主是 **root**（后端进程以 armada 运行），更新时必须
`sudo install -m 644 -o root -g root`，否则 Decky 读到的还是旧文件。

## 三种模式 + 阈值

| 模式 | 行为 |
|---|---|
| `auto`（默认） | 游戏中限制在阈值（floor = 阈值 − 10）；回主界面 `end=100` / `start=95` |
| `limit`（旧名 `care`） | 始终限制在阈值 / 阈值 − 10 |
| `full` | 始终 100 / 95 |

阈值三档 40 / 60 / 80，复充点统一 = 阈值 − 10。

## 游戏检测（v0.3.0）

只看 exe 路径会漏判：Proton/FEX 容器里的进程，exe 可能不再落在 `steamapps/common`。
现在用四路信号，任一命中即算在游戏中：

1. `/proc/<pid>/exe` 落在 `*/steamapps/common/*`；
2. `/proc/<pid>/cmdline` 含 `AppId=`（Steam 的 `reaper SteamLaunch AppId=...` 会陪跑整个会话）；
3. `/proc/<pid>/cmdline` 含 `/steamapps/common/`；
4. `/proc/<pid>/environ` 含 `STEAM_COMPAT_APP_ID=<非0>`（只有 root 读得到，脚本以 root 运行）。

`auto` 另有 **30 秒宽限**（`last-ingame` 时间戳）：容器加载瞬间信号会短暂消失，宽限期内继续按
「游戏中」处理，避免「一进游戏就放开充电」。日志会写 `hint=appid:544567` 这类信号来源，便于排查。

实测命中：`applied mode=auto eff=limit ingame=1 hint=appid:544567 thr=60 end=60 start=50 (100->60, 95->50)`。

## 日常操作（平板终端）

```bash
/var/lib/battery-care/battery-care-mode status        # 模式 / 阈值 / 复充点 / 电量 / 温度
/var/lib/battery-care/battery-care-mode auto          # 游戏限制 / 主界面充满（默认）
/var/lib/battery-care/battery-care-mode limit         # 始终限制
/var/lib/battery-care/battery-care-mode full          # 始终充满
/var/lib/battery-care/battery-care-mode threshold 60  # 阈值 40 / 60 / 80
journalctl -t battery-care -o short                   # 看每次生效/保持不变的原因
```

## 面板（Decky：Armada Control 同屏的电池养护）

- 「充电策略」下拉：自动 / 按阈值 / 始终充满，文案随阈值动态生成；
- 「直充阈值」下拉：80 / 60 / 40；
- 「当前生效」：`限制在 80% · 检测到游戏运行`；
- 「供电」：`充电中 · 电池 X W · 电源 Y W` 或 `直供电（电池悬浮不充不放）· 电源 Y W`，
  电池在放电时显示 `电池放电 X W`（判断是否真的没在充电就看这一行）；
- 「电池」：上限 / 复充 / 电量 / 温度。

## 更新插件 / 脚本

scp 到平板常被 `Connection closed` 打断，改用 base64：

```powershell
$b64 = [Convert]::ToBase64String([IO.File]::ReadAllBytes($local))
[IO.File]::WriteAllText("$env:TEMP\x.b64", $b64)
Get-Content "$env:TEMP\x.b64" -Raw | ssh armada "cat > /tmp/dbc/x.b64"
ssh armada "base64 -d /tmp/dbc/x.b64 > /tmp/dbc/x"
```

装到系统位置：

```bash
printf 'armada\n' | sudo -S install -m 755 -o root -g root /tmp/dbc/x /var/lib/battery-care/battery-care
printf 'armada\n' | sudo -S systemctl restart plugin_loader.service   # 插件改完后
```

## 已知限制

- 没有 `charge_behaviour`，无法让 PMIC 物理断电池；「直供」= 停充 + 整机吃 USB。
- 停充时 `battery/status` 仍可能显示 `Charging`（标签滞后），以 `current_now` 符号为准。
- 阈值写的是**充电**上限（end_threshold），不是「绝不越过」；已在阈值以上时不会放电到阈值。
- Decky 重启 `plugin_loader` 会连带重启 `steamwebhelper`，`decky-watchdog` 8 秒后可能再重启一次（180 秒防抖内会抑制）。
