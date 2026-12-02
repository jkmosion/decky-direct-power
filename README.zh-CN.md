<p align="center"><a href="README.md">English</a> · <strong>简体中文</strong></p>

# Direct Power

面向 **ArmadaOS Freedom**（联想拯救者 Y700 四代）的 Decky Loader 插件，把两个旧小工具合并成一个：

- **电池养护**——游戏时把电池限制在充电窗口内，回到桌面再充满，并显示实时功率。
- **屏幕翻转**——一个开关把 gamescope 会话上下颠倒（180°），适配平板倒装的支架。

旧的 `battery-care` 与 `decky-flip` 插件已由本插件取代。

## 面板显示什么

两个分区，顺序固定：**旁路供电** 与 **屏幕方向**。前者就是原来的电池养护面板，只是改了名字——它说明 55 / 70 / 80 % 窗口在这台平板上到底做什么：让整机吃 USB-C 输入，而不是反复给电池充放。

| 行 | 含义 |
| --- | --- |
| 充电策略 / 直充阈值 | `auto`、`limit` 或 `full`，以及 55 / 70 / 80 % 的充电窗口 |
| 当前生效 | EC 此刻实际被要求做的事 |
| 供电 | 充电 / 直供 / 电池放电，单位瓦 |
| 整机功率 | 适配器输入减去电池吸收的（或加上电池补的） |
| 电池 | 当前起止阈值、电量与电池温度 |
| 画面翻转 | 180° 翻转开关（会重启游戏会话，约几秒） |

## 充电部分怎么工作

插件本身从不写 sysfs，只记录两个文件：

```
/var/lib/direct-power/state/mode        auto | limit | full
/var/lib/direct-power/state/threshold   55 | 70 | 80
```

由 `battery-care.service` + 5 秒定时器 + udev 规则应用（插件加载时安装，`install.sh` 也会装）：

- `auto`——有 Steam 游戏在跑时窗口为 `阈值 / 阈值-10`；回到桌面则充到 100 %。
- `limit`——始终 `阈值 / 阈值-10`。
- `full`——始终 100 / 95。

**固件硬下限：** Y700 的 EC 会把 `charge_control_end_threshold` 静默夹到不低于 55、`charge_control_start_threshold` 不低于 50，所以 55 % 才是真正的下限，面板不提供 40 %。

## 翻转部分怎么工作

面板够不到 root 专属的 Armada 控制守护进程（`/run/armada/control.sock`），所以开关只写 `/var/lib/direct-power/state/flip-request`，由 `direct-power-flip.path` 以 root 运行 `direct-power-flip`。该助手写 `/etc/armada/display-orientation.conf`（与 *Freedom Control → 覆盖游戏模式显示方向* 用的是同一个文件），请守护进程重启游戏会话，并把结果留在 `flip-result` 里给面板读。因为方向只在 gamescope 启动时读取，所以重启游戏会话是翻转的一部分。

## 安装

插件声明了 `"flags": ["root"]`，Decky 会以 root 启动它，系统侧（5 秒窗口单元、udev 规则、翻转助手）在首次加载时自动装好。可执行文件放在 `/var/lib/direct-power/bin`（root 拥有），面板只写 `/var/lib/direct-power/state` 下的 `mode`、`threshold` 与翻转请求/结果。如果你的 loader 仍以非 root 运行，手动装一次：

```bash
sudo bash install.sh      # 安装单元与修补，保留原有设置
sudo systemctl restart plugin_loader.service
```

`install.sh` 幂等，插件更新后可以再次执行，并会从旧的 `/var/lib/battery-care` 布局迁移设置。没有这些单元时，面板仍能显示实时数据、记住设置，但充电窗口不会跟随（插件会打一条提示说明这一点）。

### 翻转

面板无法直接访问 `/run/armada/control.sock`（root 专属），所以翻转只写 `/var/lib/direct-power/state/flip-request`，由 `direct-power-flip.path` 以 root 运行 `direct-power-flip`：写 `/etc/armada/display-orientation.conf`、重启游戏会话，并把结果留给面板读取。

## 构建

```bash
pnpm install
pnpm build      # rollup -> dist/index.js
```

`dist/` 故意被 git 忽略；但发布 ZIP 里必须包含它。

## 发布资产

标签 `direct-power-v1.0.0`，资产 `direct-power-v1.0.0.zip`，内含唯一的顶层目录 `direct-power/`，其中应有 `plugin.json`、`main.py`、`package.json`、`dist/index.js`、`system/`、`install.sh`、`uninstall.sh`、`README.md` 与 `LICENSE`。

## 许可证

MIT
