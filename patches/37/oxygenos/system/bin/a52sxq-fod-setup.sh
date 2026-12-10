#!/system/bin/sh
# a52sxq optical FOD: bind-mount the hooked libdrm over the vendor copy so the
# fingerprint spot plane carries FOD_PRESSED_LAYER_ZORDER and the kernel takes
# its native FOD path (see tools/a52sxq_fodhook/README.md).
#
# Runs from post-fs-data, before the display composer starts. The hook is a
# binary patch of one exact libdrm build, so it is only used when the vendor
# file matches that build byte for byte.
# Disable with: setprop persist.sys.a52sxq.fodhook 0 (then reboot).
LIB=/vendor/lib64/libdrm.so
HOOK=/system/etc/a52sxq/libdrm_fod.so
WANT=9015fa473f0dacb629897c1ef5280c081c59d970240676a8b8cf1dcdf60ecf41

if [ "$(getprop persist.sys.a52sxq.fodhook)" = "0" ]; then
    log -t a52sxq_fod "disabled by persist.sys.a52sxq.fodhook"
    exit 0
fi
[ -f "$HOOK" ] && [ -f "$LIB" ] || exit 0
HAVE=$(sha256sum "$LIB" 2>/dev/null)
HAVE=${HAVE%% *}
if [ "$HAVE" != "$WANT" ]; then
    log -t a52sxq_fod "vendor libdrm $HAVE is not the hooked build; skipping"
    exit 0
fi
if mount -o bind "$HOOK" "$LIB"; then
    log -t a52sxq_fod "libdrm FOD hook mounted"
else
    log -t a52sxq_fod "bind mount failed"
fi
