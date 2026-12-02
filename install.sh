#!/bin/bash
# 安装或更新 Direct Power 的系统侧文件。
# Decky 加载插件时会自动调用它；也可以手动执行：sudo bash install.sh
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
STATE=/var/lib/battery-care

if [ "$(id -u)" != 0 ]; then
    echo "需要 root：sudo bash $0" >&2
    exit 1
fi

# Decky 以普通用户加载插件，需要能在这个目录里创建/删掉请求文件
PLUGIN_OWNER=$(stat -c %U /var/home/armada 2>/dev/null || echo root)
PLUGIN_GROUP=$(stat -c %G /var/home/armada 2>/dev/null || echo root)

install -d -m 2775 -o root -g "$PLUGIN_GROUP" "$STATE"
install -m 755 -o root -g root "$HERE/system/battery-care"       "$STATE/battery-care"
install -m 755 -o root -g root "$HERE/system/battery-care-mode"  "$STATE/battery-care-mode"
install -m 755 -o root -g root "$HERE/system/direct-power-flip"  "$STATE/direct-power-flip"

install -m 644 -o root -g root "$HERE/system/battery-care.service" /etc/systemd/system/battery-care.service
install -m 644 -o root -g root "$HERE/system/battery-care.timer"   /etc/systemd/system/battery-care.timer
install -m 644 -o root -g root "$HERE/system/direct-power-flip.service" /etc/systemd/system/direct-power-flip.service
install -m 644 -o root -g root "$HERE/system/direct-power-flip.path"    /etc/systemd/system/direct-power-flip.path
install -m 644 -o root -g root "$HERE/system/90-battery-care.rules" /etc/udev/rules.d/90-battery-care.rules

install -d -m 755 /etc/polkit-1/rules.d
install -m 644 -o root -g root \
    "$HERE/system/polkit-1/rules.d/50-battery-care.rules" \
    /etc/polkit-1/rules.d/50-battery-care.rules

# 首次安装时给一个合理默认值，已有设置不覆盖
[ -s "$STATE/mode" ]      || echo auto > "$STATE/mode"
[ -s "$STATE/threshold" ] || echo 80   > "$STATE/threshold"
chmod 644 "$STATE/mode" "$STATE/threshold"

# Decky 以普通用户（steam/armada）加载插件，这两个文件必须让它能写
if [ "$PLUGIN_OWNER" != "root" ]; then
    chown "$PLUGIN_OWNER:$PLUGIN_GROUP" "$STATE/mode" "$STATE/threshold"
fi

systemctl daemon-reload
udevadm control --reload
systemctl enable --now battery-care.timer
systemctl enable --now direct-power-flip.path
systemctl restart battery-care.service

echo "installed: $(cat "$STATE/mode") / $(cat "$STATE/threshold")%"
/var/lib/battery-care/battery-care-mode status
