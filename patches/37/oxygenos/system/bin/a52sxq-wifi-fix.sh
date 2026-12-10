#!/system/bin/sh
# a52sxq 5 GHz Wi-Fi DFS scan fix: kernel source audit (wlan_scan_manager.c)
# proved these 4 INI keys control DFS channel probing dwell behaviour.
SRC=/vendor/etc/wifi/WCNSS_qcom_cfg.ini
DST=/data/local/tmp/WCNSS_qcom_cfg.ini

[ -f "$SRC" ] || exit 0
cp "$SRC" "$DST" 2>/dev/null || exit 0

set_or_append() {
    key="$1"
    value="$2"
    if grep -q "^${key}=" "$DST" 2>/dev/null; then
        sed -i "s|^${key}=.*|${key}=${value}|" "$DST" 2>/dev/null || true
    else
        echo "${key}=${value}" >> "$DST"
    fi
}

set_or_append gEnableDFSChnlScan 1
set_or_append hostscan_adaptive_dwell_mode 4
set_or_append gPassiveMaxChannelTime 200
set_or_append gPassiveMaxChannelTimeConc 150

chmod 0644 "$DST" 2>/dev/null || true
chcon u:object_r:vendor_configs_file:s0 "$DST" 2>/dev/null || true
mount --bind "$DST" "$SRC" 2>/dev/null || true
