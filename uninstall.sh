#!/bin/bash
# 彻底移除 Direct Power：停掉定时器、删掉系统文件、把充电窗口恢复成 100/95。
# 卸载插件前先跑这个；只删插件目录不会恢复充电上限。
# 屏幕翻转不写系统文件，走的是 /etc/armada/display-orientation.conf，
# 如需恢复正立：/var/lib/battery-care 已删除时用 Freedom Control 里「覆盖游戏模式显示方向」改成正立。
set -eu

if [ "$(id -u)" != 0 ]; then
    echo "需要 root：sudo bash $0" >&2
    exit 1
fi

systemctl disable --now battery-care.timer 2>/dev/null || true
systemctl disable --now direct-power-flip.path 2>/dev/null || true
systemctl stop battery-care.service 2>/dev/null || true
systemctl stop direct-power-flip.service 2>/dev/null || true

# 恢复默认充电窗口，避免拔掉插件后电池一直被卡在 80%
BAT=""
for d in /sys/class/power_supply/*; do
    [ "$(cat "$d/type" 2>/dev/null)" = "Battery" ] && BAT="$d" && break
done
[ -n "$BAT" ] || BAT=/sys/class/power_supply/battery
[ -w "$BAT/charge_control_end_threshold" ] && echo 100 > "$BAT/charge_control_end_threshold" || true
[ -w "$BAT/charge_control_start_threshold" ] && echo 95 > "$BAT/charge_control_start_threshold" || true

rm -f /etc/systemd/system/battery-care.service \
      /etc/systemd/system/battery-care.timer \
      /etc/systemd/system/direct-power-flip.service \
      /etc/systemd/system/direct-power-flip.path \
      /etc/udev/rules.d/90-battery-care.rules \
      /etc/polkit-1/rules.d/50-battery-care.rules

systemctl daemon-reload
udevadm control --reload

rm -rf /var/lib/battery-care

echo "removed. 当前充电窗口: $(cat "$BAT/charge_control_start_threshold" 2>/dev/null)/$(cat "$BAT/charge_control_end_threshold" 2>/dev/null)"
echo "Decky 里的插件目录请另行删除，或从 Decky 商店卸载。"
