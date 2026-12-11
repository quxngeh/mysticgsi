#!/system/bin/sh
# USB composition: ensure USB ADB is active if no USB function is bound yet,
# without clobbering user-selected compositions (mtp,adb / ptp,adb / rndis).
cur_usb="$(getprop sys.usb.state 2>/dev/null || echo "")"
if [ -z "$cur_usb" ] || [ "$cur_usb" = "none" ]; then
    setprop sys.usb.config adb
fi
/system/bin/settings put global device_name "Galaxy A52s 5G"
# Provisioning: OplusBootReg (com.coloros.bootreg) is installed, so the setup
# wizard owns device_provisioned / user_setup_complete on first boot. Only
# pre-provision when the wizard is absent (e.g. --no-aperture-style builds).
if ! pm path com.coloros.bootreg >/dev/null 2>&1; then
    /system/bin/settings put global device_provisioned 1
    /system/bin/settings put secure user_setup_complete 1
fi
/system/bin/settings put system key_is_open_prevent_mode 0
/system/bin/settings put system oplus_customize_prevent_misoperation_enabled 0

if [ -b /dev/block/zram0 ] && [ -w /sys/block/zram0/disksize ]; then
    cur_zram="$(cat /sys/block/zram0/disksize 2>/dev/null || echo 0)"
    if [ "$cur_zram" -lt 4000000000 ] 2>/dev/null; then
        if swapoff /dev/block/zram0 2>/dev/null; then
            echo 1 > /sys/block/zram0/reset 2>/dev/null || true
            echo zstd > /sys/block/zram0/comp_algorithm 2>/dev/null || echo lz4 > /sys/block/zram0/comp_algorithm 2>/dev/null || true
            echo 4294967296 > /sys/block/zram0/disksize 2>/dev/null || true
            mkswap /dev/block/zram0 >/dev/null 2>&1 || true
            swapon /dev/block/zram0 -p 32758 2>/dev/null || swapon /dev/block/zram0 2>/dev/null || true
        fi
    fi
fi
echo 100 > /proc/sys/vm/swappiness 2>/dev/null || true
echo 0 > /proc/sys/vm/page-cluster 2>/dev/null || true

# CPU/GPU governor tuning is deliberately absent: measured on this kernel,
# schedutil already runs both ramp limits at zero with QCOM's stock hispeed
# thresholds on all three policies (cpu0/cpu4/cpu7), and msm_performance has
# no touch-boost parameter at all. Rewriting those values would be a no-op, so
# the port leaves the stock governor and the GPU pwrlevels/throttling alone
# and only fixes what is actually misconfigured (README_A52SXQ.md section 5).

# Double-Tap to Wake (Samsung tsp aot_enable) + Egis optical FOD TSP enable/rect
if [ -w /sys/class/sec/tsp/cmd ]; then
    echo "aot_enable,1" > /sys/class/sec/tsp/cmd 2>/dev/null || true
    echo "fod_enable,1,1,0" > /sys/class/sec/tsp/cmd 2>/dev/null || true
    echo "set_fod_rect,421,2018,659,2256" > /sys/class/sec/tsp/cmd 2>/dev/null || true
fi

# /dev/kmsg_debug is mknod'ed during first-stage init, before the policy is
# loaded, so ueventd never applies the file_contexts label to it and crash_dump
# keeps getting denied. Relabel it here so the kmsg_debug_device allows apply.
[ -e /dev/kmsg_debug ] && chcon u:object_r:kmsg_debug_device:s0 /dev/kmsg_debug 2>/dev/null || true

# Minor Mode off: disable only the Minor Mode entry points inside ColorOS
# Digital Wellbeing (com.coloros.digitalwellbeing); the app itself stays.
for comp in \
    com.coloros.digitalwellbeing/com.coloros.minorsmode.ui.LauncherActivity \
    com.coloros.digitalwellbeing/com.coloros.minorsmode.qstile.MinorsModeQSTileService \
    com.coloros.digitalwellbeing/com.coloros.minorsmode.receiver.BootCompleteReceiver; do
    pm disable "$comp" 2>/dev/null || true
done

# Smooth transitions on Adreno 642L: keep ColorOS material blur (dock, panels,
# shade) but skip the full-screen backdrop blur during app open/close, which
# costs ~11ms/frame (p50 21ms/26% janky -> 10ms/4.5% janky on the tap harness).
/system/bin/settings put system system_material_blur_enable 1 2>/dev/null || true
/system/bin/settings put system animationBlurrySwitch 0 2>/dev/null || true

# Crisp COINDC O-Haptics
/system/bin/settings put system haptic_feedback_intensity 1 2>/dev/null || true
/system/bin/settings put system hardware_haptic_feedback_intensity 1 2>/dev/null || true

# Ensure GMS / GSF / Play Store stay enabled (fixes CN GMS lock on boot/dirty flash)
pm enable com.google.android.gms 2>/dev/null || true
pm enable com.google.android.gsf 2>/dev/null || true
pm enable com.android.vending 2>/dev/null || true
/system/bin/settings delete system disable_gms_apps_settings 2>/dev/null || true

# Preinstalled Google apps: enable + make Gboard the default IME
pm enable com.google.android.inputmethod.latin 2>/dev/null || true
pm enable com.android.chrome 2>/dev/null || true
if pm path com.google.android.inputmethod.latin >/dev/null 2>&1; then
    ime enable com.google.android.inputmethod.latin/com.android.inputmethod.latin.LatinIME 2>/dev/null || true
    ime set com.google.android.inputmethod.latin/com.android.inputmethod.latin.LatinIME 2>/dev/null || true
fi

# Google Quick Share receive surface + QS tile
pm enable com.google.android.gms/com.google.android.gms.nearby.sharing.ReceiveSurfaceService 2>/dev/null || true
pm enable com.google.android.gms/com.google.android.gms.nearby.sharing.SharingTileService 2>/dev/null || true
pm enable com.google.android.gms/com.google.android.gms.nearby.sharing.main.MainActivity 2>/dev/null || true
pm enable com.google.android.gms/com.google.android.gms.nearby.sharing.main.SettingsMainActivity 2>/dev/null || true
cur_tiles="$(/system/bin/settings get secure oplus_sysui_qs_tiles 2>/dev/null || echo "")"
case "$cur_tiles" in
    ""|"null"|*SharingTileService*) ;;
    *) /system/bin/settings put secure oplus_sysui_qs_tiles "${cur_tiles},custom(com.google.android.gms/.nearby.sharing.SharingTileService)" 2>/dev/null || true ;;
esac

# GMS push reliability: doze whitelist + background ops + no_frozen
for pkg in com.google.android.gms com.google.android.gsf com.android.vending com.google.android.inputmethod.latin com.android.chrome; do
    dumpsys deviceidle whitelist +$pkg 2>/dev/null | grep -v '^$' >/dev/null || true
    cmd appops set $pkg RUN_IN_BACKGROUND allow 2>/dev/null || true
    cmd appops set $pkg RUN_ANY_IN_BACKGROUND allow 2>/dev/null || true
done
cur_nf="$(/system/bin/settings get secure no_frozen 2>/dev/null || echo "")"
[ "$cur_nf" = "null" ] && cur_nf=""
for pkg in com.google.android.gms com.google.android.gsf com.android.vending com.google.android.inputmethod.latin com.android.chrome; do
    case ",$cur_nf," in
        *",$pkg,"*) ;;
        *) cur_nf="${cur_nf:+$cur_nf,}$pkg" ;;
    esac
done
/system/bin/settings put secure no_frozen "$cur_nf" 2>/dev/null || true

# Reversible CN-only service debloat (re-enable any time with pm enable)
for pkg in com.coloros.assistantscreen com.baidu.input_oppo com.heytap.mcs com.nearme.instant.card com.oppo.instant.local.service com.coloros.regservice com.oppo.ctautoregist com.heytap.quicksearchbox com.oplus.metis com.oplus.deepthinker com.heytap.health com.finshell.wallet com.oplus.keyboard andes.oplus.documentsreader com.heytap.reader com.sohu.inputmethod.sogouoem com.oplus.consumerIRApp; do
    pm disable-user --user 0 $pkg 2>/dev/null || true
done

# UMS (com.oplus.pantanal.ums) must stay enabled: it serves Live Alerts and
# the lock screen "Add widget" card list. Older builds disabled it here, and
# that state survives reflashing in /data, so turn it back on.
pm enable com.oplus.pantanal.ums 2>/dev/null || true

# Software update (com.oplus.ota) cannot update this port. Removing the app
# also removes the ColorOS version card in About device, because Settings only
# shows that card while com.oplus.ota is installed and enabled. So the package
# stays enabled and every one of its components is disabled: the card stays,
# tapping it does nothing, and the updater never runs. The marker keeps this
# to one pass per install; bump its value if the component list changes.
if [ "$(settings get global a52sxq_ota_components_off 2>/dev/null)" != "1" ] \
    && pm path com.oplus.ota >/dev/null 2>&1; then
    ota_failed=0
    for comp in \
        androidx.core.content.FileProvider \
        androidx.startup.InitializationProvider \
        com.customer.feedback.sdk.activity.FeedbackActivity \
        com.google.android.datatransport.runtime.backends.TransportBackendDiscovery \
        com.google.android.datatransport.runtime.scheduling.jobscheduling.AlarmManagerSchedulerBroadcastReceiver \
        com.google.android.datatransport.runtime.scheduling.jobscheduling.JobInfoSchedulerService \
        com.google.android.gms.common.api.GoogleApiActivity \
        com.heytap.usercenter.accountsdk.utils.UCAccountSDKInitProvider \
        com.heytap.usercenter.accountsdk.utils.app.UserCenterOperateReceiver \
        com.oplus.drs.core.component.DrsChannelProvider \
        com.oplus.drs.core.component.DrsChannelService \
        com.oplus.drs.core.schduler.UploadJobService \
        com.oplus.drs.rom.sdk.comm.provider.StandaloneTrackProvider \
        com.oplus.ota.amapi.OtaAmapiNotificationReceiverService \
        com.oplus.ota.backuprestore.OtaBRPluginService \
        com.oplus.ota.compatibility.CompatibilityService \
        com.oplus.ota.db.OTAExportUiProvider \
        com.oplus.ota.db.OTAProvider \
        com.oplus.ota.download.AutoDownloadJobService \
        com.oplus.ota.enterprise.EnterpriseJobService \
        com.oplus.ota.enterprise.EnterpriseOTAService \
        com.oplus.ota.enterprise.db.EnterpriseContentProvider \
        com.oplus.ota.enterprise.download.EnterpriseDownloadService \
        com.oplus.ota.push.OtaPushService \
        com.oplus.ota.receiver.OtaNotificationReceiver \
        com.oplus.ota.service.OTAService \
        com.oplus.ota.strategy.ConnectivityJobService \
        com.oplus.ota.strategy.StrategyReceiver \
        com.oplus.ota.strategy.UpgradeInviteReceiver \
        com.oplus.ota.util.OTAEnhancedSwitchProvider \
        com.oplus.ota.util.OTASearchIndexablesProvider \
        com.oplus.ota.util.OTASettingsEnhancedNightSwitchVisibilityProvider \
        com.oplus.ota.util.OTASettingsEnhancedSwitchVisibilityProvider \
        com.oplus.otaui.activity.AgreementActivity \
        com.oplus.otaui.activity.AppointmentActivity \
        com.oplus.otaui.activity.ContributorsListActivity \
        com.oplus.otaui.activity.DescriptionActivity \
        com.oplus.otaui.activity.EntryActivity \
        com.oplus.otaui.activity.OpexUpdateActivity \
        com.oplus.otaui.activity.OtaFeatureSelectActivity \
        com.oplus.otaui.activity.OtaFeedbackActivity \
        com.oplus.otaui.activity.OtaInstallCheckActivity \
        com.oplus.otaui.activity.RouterActivity \
        com.oplus.otaui.activity.UpgradeInviteActivity \
        com.oplus.otaui.enterprise.ui.EnterpriseDownloadActivity \
        com.oplus.otaui.enterprise.ui.EnterpriseEntryActivity \
        com.oplus.otaui.enterprise.ui.LegalActivity \
        com.oplus.otaui.enterprise.ui.PackageInfoActivity \
        com.oplus.otaui.questionnaire.QuestionnaireEntryActivity \
        com.platform.usercenter.account.ams.provider.AcAccountBaseSdkInitProvider \
        com.platform.usercenter.account.ams.provider.AcAccountSdkInitProvider; do
        pm disable "com.oplus.ota/$comp" >/dev/null 2>&1 || ota_failed=1
    done
    am force-stop com.oplus.ota 2>/dev/null || true
    # Retry next boot if PackageManager refused any of them.
    [ "$ota_failed" = 0 ] && settings put global a52sxq_ota_components_off 1
fi

# Keep foreground uclamp uncapped, allow all 8 cores in foreground cpuset,
# and move HWC display composer off LITTLE cores (0-2 -> 0-7).
echo max > /dev/cpuctl/foreground/cpu.uclamp.max 2>/dev/null || true
echo 0-7 > /dev/cpuset/foreground/cpus 2>/dev/null || true
cpuset_dst="/dev/cpuset/sf/tasks"
[ -w "$cpuset_dst" ] || cpuset_dst="/dev/cpuset/display/tasks"
cpid="$(pidof vendor.qti.hardware.display.composer-service 2>/dev/null || echo "")"
if [ -n "$cpid" ] && [ -w "$cpuset_dst" ]; then
    for tid in /proc/$cpid/task/*; do
        [ -e "$tid" ] && echo "${tid##*/}" > "$cpuset_dst" 2>/dev/null || true
    done
fi
