#!/bin/bash
# 安装或更新 Direct Power 的系统侧文件。
# 插件声明了 flags: ["root"]，Decky 会以 root 运行它并在加载时自动装好；
# 这个脚本用于手动修复（例如插件曾被非 root 加载）或换设备时一次性安装：
#   sudo bash install.sh
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
BASE=/var/lib/direct-power
BIN=$BASE/bin
STATE=$BASE/state
OLD=/var/lib/battery-care

if [ "$(id -u)" != 0 ]; then
    echo "需要 root：sudo bash $0" >&2
    exit 1
fi

# bin 目录只有 root 能写：systemd / udev 以 root 执行里面的脚本，
# 目录可写就等于让那一组用户替换 root 程序。
install -d -m 755 -o root -g root "$BIN"
# state 目录给插件所在的组写：面板只在这里放 mode / threshold / flip-request
PLUGIN_GROUP=$(stat -c %G /var/home/armada 2>/dev/null || echo root)
install -d -m 2775 -o root -g "$PLUGIN_GROUP" "$STATE"

install -m 755 -o root -g root "$HERE/system/battery-care"      "$BIN/battery-care"
install -m 755 -o root -g root "$HERE/system/battery-care-mode" "$BIN/battery-care-mode"
install -m 755 -o root -g root "$HERE/system/direct-power-flip" "$BIN/direct-power-flip"

install -m 644 -o root -g root "$HERE/system/battery-care.service" /etc/systemd/system/battery-care.service
install -m 644 -o root -g root "$HERE/system/battery-care.timer"   /etc/systemd/system/battery-care.timer
install -m 644 -o root -g root "$HERE/system/direct-power-flip.service" /etc/systemd/system/direct-power-flip.service
install -m 644 -o root -g root "$HERE/system/direct-power-flip.path"    /etc/systemd/system/direct-power-flip.path
install -m 644 -o root -g root "$HERE/system/90-battery-care.rules" /etc/udev/rules.d/90-battery-care.rules

install -d -m 755 /etc/polkit-1/rules.d
install -m 644 -o root -g root \
    "$HERE/system/polkit-1/rules.d/50-battery-care.rules" \
    /etc/polkit-1/rules.d/50-battery-care.rules

# 从旧布局迁移设置，首次安装给默认值
for f in mode threshold; do
    if [ ! -s "$STATE/$f" ] && [ -s "$OLD/$f" ]; then
        cp "$OLD/$f" "$STATE/$f"
    fi
done
[ -s "$STATE/mode" ]      || echo auto > "$STATE/mode"
[ -s "$STATE/threshold" ] || echo 80   > "$STATE/threshold"
chown root:"$PLUGIN_GROUP" "$STATE/mode" "$STATE/threshold"
chmod 664 "$STATE/mode" "$STATE/threshold"

systemctl daemon-reload
udevadm control --reload
systemctl enable --now battery-care.timer
systemctl enable --now direct-power-flip.path
systemctl restart battery-care.service

echo "installed into $BASE: $(cat "$STATE/mode") / $(cat "$STATE/threshold")%"
"$BIN/battery-care-mode" status
