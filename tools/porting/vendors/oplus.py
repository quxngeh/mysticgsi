import glob
import io
import os
import re
import shutil
import tempfile
import zipfile
from collections.abc import Iterable

import fsops
from tools.fs import unpack_filesystem
from tools.fs.ext4 import Ext4Error, Ext4Filesystem

from ..binary import hexpatch, patch_elf_symbol
from ..context import PatchContext
from ..framework import edit_framework

# OnePlus 15 (24863) hardware-specific overlays and feature flags that break
# display geometry, haptics, or VRR on generic GSI target devices.
_OP15_DISPLAY_OVERLAYS = (
    "android_framework_res_overlay.display.product.24863.apk",
    "oplus_framework_res_overlay.display.product.24863.apk",
)

_DISABLE_FEATURES_BY_FILE = {
    "etc/permissions/oplus.product.display_features.xml": (
        "oplus.software.display.origin_roundcorner_support",
        "oplus.software.display.screen_select",
        "oplus.software.display.screen_heteromorphism",
        "oplus.software.display.oha_support",
    ),
    "etc/permissions/oplus.feature.android.xml": (
        "oplus.software.vibrator_qcom_lmvibrator",
        "oplus.software.vibrator_lmvibrator",
        "oplus.software.vibrator_richctap",
        "oplus.hardware.vibrator_oplus_v1",
        "oplus.software.vibration_keyboard_convert",
        "oplus.hardware.vibrator_xlinear_type",
        "oplus.hardware.vibrator_style_switch",
        "oplus.software.vibrator_luxunvibrator",
    ),
    "etc/permissions/com.oppo.features_allnet_android.xml": (
        "oplus.software.vibrator_qcom_lmvibrator",
    ),
    "etc/permissions/oplus.product.feature_multimedia_unique.xml": (
        "oplus.software.audio.haptic_channel_support",
        "oplus.software.haptic_vibrator_v1.support",
        "oplus.software.video.sr_support",
        "oplus.software.video.osie_support",
    ),
}

_DISABLE_STD_FEATURES_BY_FILE = {
    "etc/permissions/oplus.product.feature_video_unique.xml": (
        "oplus.software.video.sr_support",
        "oplus.software.video.osie_support",
    ),
}

_OPLUS_PERF_INIT_HAL_SYM = (
    "_ZN6vendor5oplus8hardware11performance"
    "26OplusPerformanceController7initHalEv"
)

_STRIP_PROP_PREFIXES = (
    "persist.sys.force_sw_gles=",
    "dalvik.vm.heapsize=",
    "ro.sf.lcd_density=",
    "ro.oplus.sys.unirender.composeuni.enable=",
    "persist.sys.unirender.composeuni.enable=",
    "persist.sys.altair.composeuni.enable=",
    "ro.display.underscreen.lightsensor.",
    "ro.oplus.haptic.lra_",
    "ro.audio.spatializer_type=",
    "ro.audio.ihaladaptervendorextension_enabled=",
    "ro.oplus.audio.effect.type=",
    "ro.oplus.audio.product.para=",
    "ro.oplus.audio.holo_audio_version=",
    "ro.oplus.audio.support.stepless_volume=",
    "ro.oplus.audio.aidl_volume=",
    "ro.product.vendor.",
    "ro.product.odm.",
    "ro.vendor.build.",
    "ro.odm.build.",
)

_COLOR_MODE_THROW_RE = re.compile(
    r"^(    :cond_\d+\n)"
    r"    new-instance v0, Ljava/lang/IllegalArgumentException;\n"
    r".*?"
    r'    const-string v2, "Invalid colorMode: "\n'
    r".*?"
    r"    throw v0\n"
    r"(\.end method)",
    re.M | re.S,
)

_WAIT_FOR_SERVICE = (
    "Landroid/os/ServiceManager;->waitForService"
    "(Ljava/lang/String;)Landroid/os/IBinder;"
)
_WAIT_FOR_DECLARED_SERVICE = (
    "Landroid/os/ServiceManager;->waitForDeclaredService"
    "(Ljava/lang/String;)Landroid/os/IBinder;"
)
_CHECK_SERVICE = (
    "Landroid/os/ServiceManager;->checkService"
    "(Ljava/lang/String;)Landroid/os/IBinder;"
)
_KEEP_WAIT_SERVICES = {"installd", "cotaservice"}


def get_display_name(ctx: PatchContext) -> str | None:
    version = ctx.partition_prop("system").get_value(
        "ro.build.version.oplusrom"
    )
    if not version:
        return None
    version = version.split("V")[1]
    names = {
        "coloros": "ColorOS",
        "realmeui": "RealmeUI",
        "oxygenos": "OxygenOS",
    }
    return f"{names[ctx.rom_type]} [{version}]"


def patch_binder_monitor(ctx: PatchContext) -> None:
    system_ext = ctx.partition_dirs.get("system_ext")
    if not system_ext:
        ctx.log("Skipping oplus binder monitor patch: no system_ext")
        return

    path = os.path.join(system_ext, "lib64", "liboplusbindermonitor.so")

    # cbnz x20, #0x18; mov w0, #0x40  ->  mov w0, #0x38
    # (purpose of the patch is no longer known)

    hexpatch(ctx, path, "D40000B500088052", "D40000B500078052")


def _patch_surfaceflinger_hwc(ctx: PatchContext) -> None:
    # OxygenOS 17 surfaceflinger sends an OPPO-specific HIDL HWC command
    # (0x8000000) that standard composer@2.4 HALs reject with BAD_PARAMETER,
    # leaving the display stuck on splash. Return early from that helper.
    sf = os.path.join(ctx.system_root(), "bin", "surfaceflinger")
    hexpatch(
        ctx,
        sf,
        "3F2303D5FD7BBEA9F44F01A9FD030091F303012A41008052F40300AAEB170094",
        "C0035FD6FD7BBEA9F44F01A9FD030091F303012A41008052F40300AAEB170094",
    )
    # It also writes composer 2.4 SET_LAYER_GENERIC_METADATA (0x40e0000) for
    # wide-colour/HDR content (e.g. Facebook). The a52sxq (PixelOS) SDM can't
    # parse it ("failed to parse command 0x40e0000, length 19"), every later
    # present fails NOT_VALIDATED and the whole screen freezes. Return from the
    # command writer (its only caller ignores the result).
    hexpatch(
        ctx,
        sf,
        "3F2303D5FD7BBCA9F70B00F9F65702A9F44F03A9FD030091F30300AAE00301AA",
        "C0035FD6FD7BBCA9F70B00F9F65702A9F44F03A9FD030091F30300AAE00301AA",
    )


def _patch_inputflinger_powerkey(ctx: PatchContext) -> None:
    # android::saupwkProcessKey in lib_inputflingerEx.so blocks InputReader
    # for ~75s on every KEY_POWER press calling AServiceManager_getService for
    # OPPO's absent IOplusProject HAL, triggering Watchdog soft-reboots.
    system_ext = ctx.partition_dirs.get("system_ext")
    if not system_ext:
        return
    path = os.path.join(system_ext, "lib64", "lib_inputflingerEx.so")
    process_patched = patch_elf_symbol(
        ctx, path, "_ZN7android16saupwkProcessKeyEib", "C0035FD6"
    )
    patch_elf_symbol(ctx, path, "_ZN7android12saupwkIMInitEv", "C0035FD6")
    if not process_patched:
        hexpatch(
            ctx,
            path,
            "3F2303D5FF8301D1FD7B03A9F52300F9F44F05A9FDC30091",
            "C0035FD6FF8301D1FD7B03A9F52300F9F44F05A9FDC30091",
        )


def _ensure_zygote_and_mediaserver(ctx: PatchContext) -> None:
    system = ctx.system_root()
    init_hw = os.path.join(system, "etc", "init", "hw")
    z64 = os.path.join(init_hw, "init.zygote64.rc")
    z64_32 = os.path.join(init_hw, "init.zygote64_32.rc")
    if os.path.isfile(z64) and not os.path.exists(z64_32):
        fsops.copy_file(z64, z64_32)

    ms64 = os.path.join(system, "bin", "mediaserver64")
    ms = os.path.join(system, "bin", "mediaserver")
    if os.path.isfile(ms64) and not os.path.lexists(ms):
        fsops.symlink("/system/bin/mediaserver64", ms)


def _patch_oplus_performance_hal(ctx: PatchContext) -> None:
    # OplusPerformanceController::initHal() calls blocking
    # AServiceManager_getService("vendor.oplus.hardware.performance.IPerformance/default")
    # without caching failure, stalling mediaserver/audioserver/livepicker by
    # 5-15s on every ringtone, audio track, or video codec start on non-Oplus
    # vendors. Patch initHal() to immediately return false (mov w0, #0; ret).
    system = ctx.system_root()
    targets = [
        os.path.join(system, "lib64", "liboplusvideoboostservice.so"),
        os.path.join(system, "lib64", "oplus_performance_shared.so"),
    ]
    system_ext = ctx.partition_dirs.get("system_ext")
    if system_ext:
        targets.append(
            os.path.join(system_ext, "lib64", "libaudioclientextimpl.so")
        )
    lib_dirs = [os.path.join(system, "lib64")]
    if system_ext:
        lib_dirs.append(os.path.join(system_ext, "lib64"))
    symbol_bytes = _OPLUS_PERF_INIT_HAL_SYM.encode("ascii")
    for lib_dir in lib_dirs:
        for path in glob.glob(os.path.join(lib_dir, "*.so")):
            if path in targets:
                continue
            try:
                with open(path, "rb") as f:
                    if symbol_bytes not in f.read():
                        continue
            except OSError:
                continue
            targets.append(path)

    for path in targets:
        patch_elf_symbol(
            ctx, path, _OPLUS_PERF_INIT_HAL_SYM, "00008052C0035FD6"
        )


# Kernel 4.14 (Xiaomi Mi A3 / laurel_sprout) compatibility patches for Android 17
# com.android.tethering APEX binaries. Generated at build time from the ROM's own
# tethering APEX and bind-mounted only on ro.product.vendor.device=laurel_sprout
# via init.laurel_sprout.rc so newer-kernel GSI targets remain untouched.
_LAUREL_BPF_HEXPATCHES = {
    "bin/netbpfload": (
        "bin/netbpfload_laurel",
        0o755,
        (
            # Skip fstat().st_dev check ("file %s is on device %llu, while we are on
            # device %llu") which fails only because netbpfload is bind-mounted from
            # /system rather than residing on the /apex/com.android.tethering block dev.
            (
                "258340f99f0005eb41210054e11b40f93ffc00f1",
                "258340f99f0005eb1f2003d5e11b40f93ffc00f1",
            ),
            # Bypass hardcoded Android V+/25Q2/25Q4/26Q3 minimum kernel & LTS version
            # checks (4.19/5.4/5.10/5.15) while keeping all real BPF/BTF checks intact.
            (
                "bf2303d5c0035fd6690800d01f4910712971443948010054",
                "bf2303d5c0035fd6730800d0cb0000142971443948010054",
            ),
        ),
        None,
    ),
    "lib64/libnetd_updatable.so": (
        "lib64/libnetd_updatable_laurel.so",
        0o644,
        (
            # Bypass kernel < 4.19 and < 5.4 version gates in libnetd_updatable
            (
                "780000f01f491071c808005408b3403988080036",
                "780000f01f4910714600001408b3403988080036",
            ),
            (
                "687e12531f010571e81c0054680000f008714039",
                "687e12531f010571e7000014680000f008714039",
            ),
            # Skip 4.19+ cgroup_skb (prog_netd_{egress,ingress}_stats) attach & self-test;
            # 4.14 uses the loaded xtbpf, schedact_ingress_account, and cgroupsock progs.
            (
                "e0030391e60a009400e4006fc0ffffb000e43291",
                "e0030391e60a009438050014c0ffffb000e43291",
            ),
        ),
        None,
    ),
    "lib64/libservice-connectivity.so": (
        "lib64/libservice-connectivity_laurel.so",
        0o644,
        (
            # Ignore missing 5.8+ map_netd_local_net_note_op_ringbuf in
            # LocalNetEventHandler::GetRingbuf() instead of aborting system_server.
            (
                "e0000094e82340b9e8010035480000b008fd42f9",
                "e0000094e82340b91f2003d5480000b008fd42f9",
            ),
        ),
        # Stub LoopbackEventHandler::Start() -> return 0 (no 5.8+ netd ringbuf map)
        "_ZN7android3net12eventpolling20LoopbackEventHandler5StartEv",
    ),
}


# Kernel 5.4 (Samsung Galaxy A52s 5G / a52sxq) compatibility patches for
# Android 17 com.android.tethering APEX binaries. They retain all real BPF/BTF
# feature checks while bypassing only hardcoded newer-kernel version gates and
# the bind-mount st_dev rejection.
_A52SXQ_BPF_HEXPATCHES = {
    "bin/netbpfload": (
        "bin/netbpfload_a52sxq",
        0o755,
        (
            # Skip fstat().st_dev check (bind-mounted from /system).
            (
                "258340f99f0005eb41210054e11b40f93ffc00f1",
                "258340f99f0005eb1f2003d5e11b40f93ffc00f1",
            ),
            # Override parsed uname kver to 0x050a00ef (5.10.239) so netbpfload
            # loads the 5.8/5.10 BPF maps & progs backported in a52sxq's 5.4.302 kernel.
            (
                "081d08530841092ba2280054e90b40b90801092b62280054",
                "081d08530841092ba2280054e81d805248a1a0721f2003d5",
            ),
        ),
        None,
    ),
    "lib64/libnetd_updatable.so": (
        "lib64/libnetd_updatable_a52sxq.so",
        0o644,
        (
            # Override both uname kver sites to 0x050a00ef (5.10.239) so netd1shot
            # matches netbpfload and attaches all loaded BPF programs cleanly.
            (
                "083d10530861090be90b40b960c2843c608201ad0801090b",
                "e81d805248a1a072e90b40b960c2843c608201ad1f2003d5",
            ),
            (
                "083d10530861090be90740b90801090b",
                "e81d805248a1a072e90740b91f2003d5",
            ),
        ),
        None,
    ),
    "lib64/libservice-connectivity.so": (
        "lib64/libservice-connectivity_a52sxq.so",
        0o644,
        (
            # Override all uname kver sites to 0x050a00ef (5.10.239).
            (
                "083d10530861090be90b40b9a0c2843ca08201ad0801090b",
                "e81d805248a1a072e90b40b9a0c2843ca08201ad1f2003d5",
            ),
            (
                "083d10530861090be90b40b960c2843c608201ad0801090b",
                "e81d805248a1a072e90b40b960c2843c608201ad1f2003d5",
            ),
            (
                "083d10530861090be90740b90801090b",
                "e81d805248a1a072e90740b91f2003d5",
            ),
        ),
        None,
    ),
}


def _extract_files_from_apex_payload(
    payload_img: str, rel_paths: Iterable[str], out_dir: str
) -> dict[str, str]:
    rel_paths = tuple(rel_paths)
    extracted: dict[str, str] = {}

    def copy_out(src_path: str, rel_path: str) -> None:
        dst_path = os.path.join(out_dir, rel_path)
        os.makedirs(os.path.dirname(dst_path), exist_ok=True)
        fsops.copy_file(src_path, dst_path)
        extracted[rel_path] = dst_path

    try:
        with Ext4Filesystem(payload_img) as ext4:
            for rel_path in rel_paths:
                inode = ext4.lookup(rel_path)
                if not inode or not inode.is_file:
                    continue
                dst_path = os.path.join(out_dir, rel_path)
                os.makedirs(os.path.dirname(dst_path), exist_ok=True)
                with open(dst_path, "wb") as out_f:
                    ext4.write_file(inode, out_f)
                extracted[rel_path] = dst_path
        if len(extracted) == len(rel_paths):
            return extracted
    except (OSError, Ext4Error):
        extracted.clear()

    unpack_dir = os.path.join(out_dir, "_apex_payload_unpack")
    if (
        unpack_filesystem(payload_img, unpack_dir, logger=lambda message: None)
        != 0
    ):
        return extracted

    for rel_path in rel_paths:
        if rel_path in extracted:
            continue
        for root in (unpack_dir, os.path.join(unpack_dir, "apex_payload")):
            src_path = os.path.join(root, rel_path)
            if os.path.isfile(src_path):
                copy_out(src_path, rel_path)
                break
    return extracted


def _extract_tethering_apex_payload(apex_path: str, out_img: str) -> bool:
    try:
        with zipfile.ZipFile(apex_path, "r") as zf:
            names = set(zf.namelist())
            if "apex_payload.img" in names:
                with (
                    zf.open("apex_payload.img") as src,
                    open(out_img, "wb") as dst,
                ):
                    dst.write(src.read())
                return True
            if "original_apex" in names:
                with zipfile.ZipFile(
                    io.BytesIO(zf.read("original_apex")), "r"
                ) as inner:
                    if "apex_payload.img" not in inner.namelist():
                        return False
                    with (
                        inner.open("apex_payload.img") as src,
                        open(out_img, "wb") as dst,
                    ):
                        dst.write(src.read())
                    return True
    except (OSError, zipfile.BadZipFile):
        return False
    return False


def _set_prop_clean(path: str, key: str, value: str) -> None:
    if not os.path.isfile(path):
        return
    fsops.drop_lines(path, rf"^{re.escape(key)}=")
    fsops.append_text(path, f"{key}={value}")


def _partition_build_prop(ctx: PatchContext, partition: str) -> str | None:
    partition_dir = ctx.partition_dirs.get(partition)
    if not partition_dir:
        return None
    for rel_path in ("build.prop", os.path.join("etc", "build.prop")):
        path = os.path.join(partition_dir, rel_path)
        if os.path.isfile(path):
            return path
    return None


def _apply_a52sxq_device_info(ctx: PatchContext) -> None:
    system_prop = os.path.join(ctx.system_root(), "build.prop")
    my_product_prop = _partition_build_prop(ctx, "my_product")
    my_manifest_prop = _partition_build_prop(ctx, "my_manifest")

    screenhole_paths = [system_prop]
    if my_product_prop:
        screenhole_paths.append(my_product_prop)
    display_props = {
        "ro.oplus.display.screenhole.positon": "512,32:568,88",
        "persist.oplus.display.vrr": "0",
        "persist.oplus.display.vrr.adfr": "0",
        "persist.oplus.display.vrr.adfr.ept": "false",
        "persist.oplus.display.vrr.pdfr": "0",
        "debug.sf.oplus_display_trace.enable": "0",
        # Fixed 120 Hz: content-detection frame-rate overrides caused constant
        # 60<->120 mode switches and missed HWC frames on the S6E3FC3 panel.
        "ro.surface_flinger.enable_frame_rate_override": "false",
        "ro.surface_flinger.use_content_detection_for_refresh_rate": "false",
        "ro.surface_flinger.use_adpf_cpu_hint": "true",
        "vendor.fingerprint.aidl.support": "1",
        "persist.sys.block.fingerprint": "false",
        "persist.vendor.fingerprint.sensor_type": "optical",
        "persist.vendor.fingerprint.optical.iconlocation": "263",
        "persist.vendor.fingerprint.optical.iconsize": "238",
        # Centre + radius of the ET713 sensor; A52sxqUdfpsHelper reads this to
        # place the optical spot and to size its touch hit-test.
        "ro.vendor.fingerprint.sensor_location": "540|2137|119",
    }
    for path in dict.fromkeys(screenhole_paths):
        for key, value in display_props.items():
            _set_prop_clean(path, key, value)

    market_specs = {
        "ro.vendor.oplus.market.name": "Galaxy A52s 5G",
        "ro.vendor.oplus.market.enname": "Galaxy A52s 5G",
        "ro.product.marketname": "Galaxy A52s 5G",
        # Keep brand/manufacturer as OnePlus so ColorOS BrandEnvSdk (OPPO Account /
        # HeyTap services) passes its MD5(Build.BRAND) check while About Phone
        # still displays Galaxy A52s 5G / SM-A528B.
        "ro.product.brand": "OnePlus",
        "ro.product.manufacturer": "OnePlus",
        "ro.product.model": "SM-A528B",
        "ro.product.oplus.cpuinfo": "Snapdragon 778G 5G",
        "ro.product.cpuinfo": "Snapdragon 778G 5G",
        "ro.product.batterycapacity": "4500",
        "ro.product.screensize": "6.5",
        "ro.oplus.display.screenSizeInches.primary": "6.5",
        "ro.product.frontcamera": "32MP",
        "ro.product.backcamera": "64MP + 12MP + 5MP + 5MP",
        "ro.vendor.oplus.camera.frontCamSize": "32MP",
        "ro.vendor.oplus.camera.backCamSize": "64MP + 12MP + 5MP + 5MP",
    }
    spec_paths = [system_prop]
    if my_manifest_prop:
        spec_paths.append(my_manifest_prop)
    for path in dict.fromkeys(spec_paths):
        for key, value in market_specs.items():
            _set_prop_clean(path, key, value)

    my_product_dir = ctx.partition_dirs.get("my_product")
    if my_product_dir:
        features_xml = os.path.join(
            my_product_dir,
            "etc",
            "permissions",
            "com.oppo.features_allnet_android.xml",
        )
        if os.path.isfile(features_xml):
            fsops.drop_lines(
                features_xml, "oppo.back.touch.fingerprint.sensor"
            )
        # Dynamic fps switching forces 60<->120 mode flips on this panel;
        # fixed 120 Hz keeps SurfaceFlinger's frame timeline stable.
        multimedia_xml = os.path.join(
            my_product_dir,
            "etc",
            "permissions",
            "oplus.product.feature_multimedia_unique.xml",
        )
        if os.path.isfile(multimedia_xml):
            fsops.drop_lines(
                multimedia_xml, "oplus.software.display.dynamic_fps_switch"
            )

    # vendor.oplus.hardware.oplusSensor/ISensorFeature has no provider on
    # this device; declaring it makes servicemanager+init log an error
    # lookup every second.
    vintf_manifest = os.path.join(
        ctx.system_root(), "etc", "vintf", "manifest.xml"
    )
    if os.path.isfile(vintf_manifest):
        with open(vintf_manifest, "r", errors="surrogateescape") as f:
            manifest = f.read()
        new_manifest = re.sub(
            r"[ \t]*<hal format=\"aidl\">\s*"
            r"<name>vendor\.oplus\.hardware\.oplusSensor</name>.*?</hal>\n",
            "",
            manifest,
            flags=re.S,
        )
        if new_manifest != manifest:
            with open(vintf_manifest, "w", errors="surrogateescape") as f:
                f.write(new_manifest)
            ctx.log("vintf manifest: dropped oplusSensor HAL declaration")


def _patch_bluetooth_ldac(ctx: PatchContext) -> None:
    path = os.path.join(ctx.system_root(), "lib64", "libbluetooth_jni.so")
    if not os.path.isfile(path):
        return
    original = "e8334039680000340804403968021837"
    patched = "e8334039150000140804403968021837"
    try:
        with open(path, "rb") as f:
            if bytes.fromhex(original) not in f.read():
                return
    except OSError:
        return
    hexpatch(ctx, path, original, patched)
    ctx.log("Patched libbluetooth_jni.so to enable LDAC support")


def _prepare_laurel_bpf_compat(ctx: PatchContext) -> None:
    system = ctx.system_root()
    apex_dir = os.path.join(system, "apex")
    candidates = sorted(
        glob.glob(os.path.join(apex_dir, "*android.tethering*.apex"))
    )
    if not candidates:
        return

    with tempfile.TemporaryDirectory(prefix="tethering_bpf_") as tmp:
        payload_img = os.path.join(tmp, "apex_payload.img")
        if not _extract_tethering_apex_payload(candidates[0], payload_img):
            return

        staged: list[tuple[str, str, int]] = []
        try:
            with Ext4Filesystem(payload_img) as ext4:
                for apex_rel, (
                    sys_rel,
                    mode,
                    patches,
                    stub_sym,
                ) in _LAUREL_BPF_HEXPATCHES.items():
                    inode = ext4.lookup(apex_rel)
                    if not inode or not inode.is_file:
                        return
                    tmp_bin = os.path.join(tmp, os.path.basename(sys_rel))
                    with open(tmp_bin, "wb") as out_f:
                        ext4.write_file(inode, out_f)
                    with open(tmp_bin, "rb") as chk_f:
                        raw = chk_f.read()
                    for old_hex, _ in patches:
                        if bytes.fromhex(old_hex) not in raw:
                            return
                    for old_hex, new_hex in patches:
                        hexpatch(ctx, tmp_bin, old_hex, new_hex)
                    if stub_sym and not patch_elf_symbol(
                        ctx, tmp_bin, stub_sym, "00008052c0035fd6"
                    ):
                        return
                    staged.append(
                        (tmp_bin, os.path.join(system, sys_rel), mode)
                    )
        except (OSError, Ext4Error):
            return

        for src_path, dst_path, mode in staged:
            os.makedirs(os.path.dirname(dst_path), exist_ok=True)
            fsops.copy_file(src_path, dst_path)
            os.chmod(dst_path, mode)


def _prepare_a52sxq_bpf_compat(ctx: PatchContext) -> None:
    system = ctx.system_root()
    apex_dir = os.path.join(system, "apex")
    candidates = sorted(
        glob.glob(os.path.join(apex_dir, "*android.tethering*.apex"))
    )
    if not candidates:
        return

    with tempfile.TemporaryDirectory(prefix="a52sxq_bpf_") as tmp:
        payload_img = os.path.join(tmp, "apex_payload.img")
        if not _extract_tethering_apex_payload(candidates[0], payload_img):
            ctx.log("a52sxq BPF: unable to extract tethering apex_payload.img")
            return

        extract_dir = os.path.join(tmp, "extracted")
        extracted = _extract_files_from_apex_payload(
            payload_img, _A52SXQ_BPF_HEXPATCHES.keys(), extract_dir
        )
        for apex_rel, (
            sys_rel,
            mode,
            patches,
            stub_sym,
        ) in _A52SXQ_BPF_HEXPATCHES.items():
            src_path = extracted.get(apex_rel)
            if not src_path:
                ctx.log(
                    f"a52sxq BPF: {apex_rel} not found in tethering payload"
                )
                continue

            with open(src_path, "rb") as f:
                raw = f.read()
            missing = [
                old_hex
                for old_hex, _ in patches
                if bytes.fromhex(old_hex) not in raw
            ]
            if missing:
                ctx.log(
                    f"a52sxq BPF: {apex_rel} pattern did not match; "
                    f"leaving {sys_rel} unstaged"
                )
                continue

            for old_hex, new_hex in patches:
                hexpatch(ctx, src_path, old_hex, new_hex)
            if stub_sym and not patch_elf_symbol(
                ctx, src_path, stub_sym, "00008052c0035fd6"
            ):
                ctx.log(
                    f"a52sxq BPF: {stub_sym} not found in {apex_rel}; "
                    f"leaving {sys_rel} unstaged"
                )
                continue

            dst_path = os.path.join(system, sys_rel)
            os.makedirs(os.path.dirname(dst_path), exist_ok=True)
            fsops.copy_file(src_path, dst_path)
            os.chmod(dst_path, mode)
            ctx.log(f"a52sxq BPF: staged {sys_rel}")


def _clean_multimedia_daemon_list(ctx: PatchContext) -> None:
    system_ext = ctx.partition_dirs.get("system_ext")
    if not system_ext:
        return
    xml_path = os.path.join(system_ext, "etc", "Multimedia_Daemon_List.xml")
    if not os.path.isfile(xml_path):
        return
    with open(xml_path, "r") as f:
        text = f.read()
    text = re.sub(
        r"(<name>vendor\.media\.vpp\.(?:sr|osie)\.internal\.enable</name>\s*"
        r"<attribute>)1(</attribute>)",
        r"\g<1>0\g<2>",
        text,
    )
    text = re.sub(
        r"(<name>audioBoostEnable</name>\s*<attribute>)true(</attribute>)",
        r"\g<1>false\g<2>",
        text,
    )
    text = re.sub(
        r"<mediaserver-boost>.*?</mediaserver-boost>",
        "<mediaserver-boost>\n    </mediaserver-boost>",
        text,
        flags=re.S,
    )
    text = re.sub(
        r"<media-sched-boost>.*?</media-sched-boost>",
        "<media-sched-boost>\n    </media-sched-boost>",
        text,
        flags=re.S,
    )
    with open(xml_path, "w") as f:
        f.write(text)


def _clean_op15_overlays_and_features(ctx: PatchContext) -> None:
    my_product = ctx.partition_dirs.get("my_product")
    if not my_product:
        return

    overlay_dir = os.path.join(my_product, "overlay")
    for apk in _OP15_DISPLAY_OVERLAYS:
        fsops.rmrf(os.path.join(overlay_dir, apk))
    display_overlay_patterns = (
        "*framework_res_overlay.display.product*.apk",
        "*SystemUIResOverlay*.apk",
        "aon_framework_res_overlay.display.product.apk",
    )
    for pattern in display_overlay_patterns:
        for apk in glob.glob(os.path.join(overlay_dir, pattern)):
            ctx.log(
                f"Removing device-specific display overlay {os.path.basename(apk)}"
            )
            fsops.rmrf(apk)

    for rel_path, features in _DISABLE_FEATURES_BY_FILE.items():
        xml_path = os.path.join(my_product, rel_path)
        if not os.path.isfile(xml_path):
            continue
        for feat in features:
            pattern = rf'<oplus-feature name="{re.escape(feat)}"\s*/>'
            fsops.sub_lines(xml_path, pattern, f"<!-- disabled: {feat} -->")

    for rel_path, features in _DISABLE_STD_FEATURES_BY_FILE.items():
        xml_path = os.path.join(my_product, rel_path)
        if not os.path.isfile(xml_path):
            continue
        for feat in features:
            pattern = rf'<feature name="{re.escape(feat)}"\s*/>'
            fsops.sub_lines(xml_path, pattern, f"<!-- disabled: {feat} -->")

    uni_xml = os.path.join(my_product, "etc", "sys_global_uni_render_list.xml")
    if os.path.isfile(uni_xml):
        fsops.sub_lines(
            uni_xml, r'<func_switch value="1"\s*/>', '<func_switch value="0"/>'
        )
        fsops.sub_lines(uni_xml, r'enable="1"', 'enable="0"')


def _ensure_llndk_camera_metadata(ctx: PatchContext) -> None:
    llndk = os.path.join(ctx.system_root(), "etc", "llndk.libraries.txt")
    if not os.path.isfile(llndk):
        return
    try:
        with open(llndk, "r", encoding="utf-8", errors="ignore") as f:
            lines = [line.strip() for line in f]
    except OSError:
        return
    if "libcamera_metadata.so" not in lines:
        ctx.log("Adding libcamera_metadata.so to llndk.libraries.txt")
        fsops.append_text(llndk, "libcamera_metadata.so")


def _strip_conflicting_props(prop_path: str) -> None:
    if not os.path.isfile(prop_path):
        return
    for prefix in _STRIP_PROP_PREFIXES:
        fsops.drop_lines(prop_path, f"^{re.escape(prefix)}")


def _clean_stock_system_props(ctx: PatchContext) -> None:
    system_prop = ctx.partition_prop("system")
    if system_prop and os.path.isfile(system_prop.path):
        bad_stock_lines = (
            r"^persist\.sys\.force_sw_gles=1$",
            r"^dalvik\.vm\.heapsize=36m$",
            r"^ro\.sf\.lcd_density=560$",
        )
        for pat in bad_stock_lines:
            fsops.drop_lines(system_prop.path, pat)

    # traced crashloops on vsock://-1:2010 (no vsock on this kernel).
    product_prop = ctx.partition_prop("product")
    if product_prop and os.path.isfile(product_prop.path):
        fsops.drop_lines(product_prop.path, r"^traced\.relay_producer_port=")

    system_ext_prop = ctx.partition_prop("system_ext")
    if system_ext_prop and os.path.isfile(system_ext_prop.path):
        fsops.set_props(
            system_ext_prop.path,
            "ro.audio.ihaladaptervendorextension_enabled",
            "false",
        )
        # ColorOS profiling/diag daemons with no backend on this device:
        # horae + midasd spam logcat, ostatsd/ostats_pullerd/ostats_tpd poll
        # stats sockets that never appear, and the A2DP snooplog filter
        # costs CPU on every BT packet.
        for key, value in (
            ("persist.sys.horae.enable", "0"),
            ("persist.sys.midasd.enable", "0"),
            ("persist.sys.ostatsd.enable", "0"),
            ("persist.sys.ostats_pullerd.enable", "0"),
            ("persist.sys.ostats_tpd.enable", "0"),
            (
                "persist.bluetooth.snooplogfilter.profiles.a2dp.enabled",
                "false",
            ),
        ):
            if not fsops.set_props(system_ext_prop.path, key, value):
                fsops.append_text(system_ext_prop.path, f"{key}={value}")


def _find_smali(root: str, suffix: str) -> str | None:
    for dirpath, _, filenames in os.walk(root):
        for name in filenames:
            full = os.path.join(dirpath, name)
            if full.endswith(suffix):
                return full
    return None


def _stub_void_method(text: str, signature: str) -> tuple[str, bool]:
    pat = re.compile(
        rf"^(\.method [^\n]*{re.escape(signature)}\n)"
        r".*?"
        r"(\.end method)",
        re.M | re.S,
    )

    def repl(match: re.Match[str]) -> str:
        return (
            f"{match.group(1)}"
            "    .locals 0\n\n"
            "    return-void\n"
            f"{match.group(2)}"
        )

    new_text, count = pat.subn(repl, text, count=1)
    return new_text, count > 0


def _replace_wait_for_service(root: str) -> bool:
    changed = False
    call_re = re.compile(
        r'(const-string [vp]\d+, "([^"]+)"\n(?:\s*\n)*'
        r"\s*invoke-static \{[vp]\d+\}, )" + re.escape(_WAIT_FOR_SERVICE)
    )
    wait_calls = (_WAIT_FOR_SERVICE, _WAIT_FOR_DECLARED_SERVICE)
    for dirpath, _, filenames in os.walk(root):
        for name in filenames:
            if not name.endswith(".smali"):
                continue
            path = os.path.join(dirpath, name)
            with open(path, "r") as f:
                text = f.read()
            if not any(call in text for call in wait_calls):
                continue

            if any(f'"{svc}"' in text for svc in _KEEP_WAIT_SERVICES):

                def repl(match: re.Match[str]) -> str:
                    if match.group(2) in _KEEP_WAIT_SERVICES:
                        return match.group(0)
                    return match.group(1) + _CHECK_SERVICE

                new_text = call_re.sub(repl, text)
            else:
                new_text = text.replace(_WAIT_FOR_SERVICE, _CHECK_SERVICE)
                new_text = new_text.replace(
                    _WAIT_FOR_DECLARED_SERVICE, _CHECK_SERVICE
                )

            if new_text != text:
                with open(path, "w") as f:
                    f.write(new_text)
                changed = True
    return changed


def _method_block(
    text: str, signature: str
) -> tuple[re.Match[str] | None, re.Pattern[str]]:
    pat = re.compile(
        rf"^(\.method [^\n]*{re.escape(signature)}\n)"
        r".*?"
        r"^\.end method",
        re.M | re.S,
    )
    return pat.search(text), pat


def _replace_method_body(
    text: str, signature: str, body: str
) -> tuple[str, bool]:
    match, pat = _method_block(text, signature)
    if not match:
        return text, False

    def repl(m: re.Match[str]) -> str:
        return m.group(1) + body + "\n.end method"

    return pat.sub(repl, text, count=1), True


def _stub_void_method_overloads(
    text: str, method_name: str
) -> tuple[str, bool]:
    pat = re.compile(
        rf"^(\.method [^\n]*\b{re.escape(method_name)}\([^)\n]*\)V\n)"
        r".*?"
        r"^\.end method",
        re.M | re.S,
    )

    def repl(match: re.Match[str]) -> str:
        return f"{match.group(1)}    .locals 0\n\n    return-void\n.end method"

    new_text, count = pat.subn(repl, text)
    return new_text, count > 0


def _replace_constants_in_method(
    text: str, method_name: str, old_value: str, new_value: str
) -> tuple[str, bool]:
    pat = re.compile(
        rf"^\.method [^\n]*{re.escape(method_name)}\([^)\n]*\)[^\n]*\n"
        r".*?"
        r"^\.end method",
        re.M | re.S,
    )
    match = pat.search(text)
    if not match:
        return text, False
    block = match.group(0)
    new_block, count = re.subn(
        rf"(const/(?:4|16) v\d+, ){re.escape(old_value)}\b",
        rf"\g<1>{new_value}",
        block,
    )
    if not count:
        return text, False
    return text[: match.start()] + new_block + text[match.end() :], True


def _smali_field_type(text: str, field_name: str, default: str) -> str:
    match = re.search(
        rf"^\.field [^\n]*{re.escape(field_name)}:([^\s=]+)",
        text,
        re.M,
    )
    return match.group(1) if match else default


def _battery_helpers_smali(class_type: str, fields: dict[str, str]) -> str:
    def field(name: str) -> str:
        return f"{class_type}->{name}:{fields[name]}"

    def put_op(name: str) -> str:
        return "iput-boolean" if fields[name] == "Z" else "iput"

    notify = field("mBatteryNotifyCode")
    voltage = field("mChargerVoltage")
    fast_charger = field("mChargeFastCharger")
    technology = field("mChargerTechnology")
    fast_type = field("mFastChgType")
    wattage = field("mChargeWattage")
    cpa_wattage = field("mCPAChargeWattage")
    pps_ing = field("mPPSChgIng")
    pps_wattage = field("mPPSChgPowerWattage")
    fast_charger_put = put_op("mChargeFastCharger")
    pps_ing_put = put_op("mPPSChgIng")
    return f"""
.field private static sLastChargeCap:I = -0x1

.method private static readSysfsTrimmed(Ljava/lang/String;)Ljava/lang/String;
    .locals 3

    const-string v0, ""

    :try_start_0
    const/4 v1, 0x0

    new-array v1, v1, [Ljava/lang/String;

    invoke-static {{p0, v1}}, Ljava/nio/file/Paths;->get(Ljava/lang/String;[Ljava/lang/String;)Ljava/nio/file/Path;

    move-result-object v1

    invoke-static {{v1}}, Ljava/nio/file/Files;->readAllBytes(Ljava/nio/file/Path;)[B

    move-result-object v1

    new-instance v2, Ljava/lang/String;

    invoke-direct {{v2, v1}}, Ljava/lang/String;-><init>([B)V

    invoke-virtual {{v2}}, Ljava/lang/String;->trim()Ljava/lang/String;

    move-result-object v0
    :try_end_0
    .catch Ljava/lang/Throwable; {{:try_start_0 .. :try_end_0}} :catch_0

    :catch_0
    return-object v0
.end method

.method private static getSamsungChargeTier()I
    .locals 2

    const-string v0, "/sys/class/power_supply/battery/hv_charger_status"

    invoke-static {{v0}}, {class_type}->readSysfsTrimmed(Ljava/lang/String;)Ljava/lang/String;

    move-result-object v0

    const-string v1, "3"

    invoke-virtual {{v1, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v1

    if-nez v1, :cond_tier2

    const-string v1, "4"

    invoke-virtual {{v1, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v1

    if-nez v1, :cond_tier2

    const-string v0, "/sys/class/power_supply/battery/online"

    invoke-static {{v0}}, {class_type}->readSysfsTrimmed(Ljava/lang/String;)Ljava/lang/String;

    move-result-object v0

    const-string v1, "27"

    invoke-virtual {{v1, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v1

    if-nez v1, :cond_tier2

    const-string v1, "35"

    invoke-virtual {{v1, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v1

    if-nez v1, :cond_tier2

    const-string v0, "/sys/class/power_supply/battery/hv_charger_status"

    invoke-static {{v0}}, {class_type}->readSysfsTrimmed(Ljava/lang/String;)Ljava/lang/String;

    move-result-object v0

    const-string v1, "1"

    invoke-virtual {{v1, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v1

    if-nez v1, :cond_tier1

    const-string v1, "2"

    invoke-virtual {{v1, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v1

    if-nez v1, :cond_tier1

    const/4 v0, 0x0

    return v0

    :cond_tier2
    const/4 v0, 0x2

    return v0

    :cond_tier1
    const/4 v0, 0x1

    return v0
.end method

.method private mysticPatchBatteryStateLocked(I)V
    .locals 2

    const/4 v0, 0x0

    iput v0, p0, {notify}

    if-nez p1, :cond_plugged

    iput v0, p0, {voltage}

    goto :cond_clear_fast

    :cond_plugged
    const/16 v0, 0x1388

    iput v0, p0, {voltage}

    invoke-static {{}}, {class_type}->getSamsungChargeTier()I

    move-result v0

    const/4 v1, 0x2

    if-eq v0, v1, :cond_tier2

    const/4 v1, 0x1

    if-eq v0, v1, :cond_tier1

    :cond_clear_fast
    const/4 v0, 0x0

    {fast_charger_put} v0, p0, {fast_charger}

    iput v0, p0, {technology}

    iput v0, p0, {fast_type}

    iput v0, p0, {wattage}

    iput v0, p0, {cpa_wattage}

    {pps_ing_put} v0, p0, {pps_ing}

    iput v0, p0, {pps_wattage}

    goto :cond_mystic_sync

    :cond_tier2
    const/4 v0, 0x1

    {fast_charger_put} v0, p0, {fast_charger}

    const/4 v0, 0x3

    iput v0, p0, {technology}

    const/4 v0, 0x2

    iput v0, p0, {fast_type}

    const/16 v0, 0x19

    iput v0, p0, {wattage}

    iput v0, p0, {cpa_wattage}

    const/4 v1, 0x1

    {pps_ing_put} v1, p0, {pps_ing}

    iput v0, p0, {pps_wattage}

    goto :cond_mystic_sync

    :cond_tier1
    const/4 v0, 0x1

    {fast_charger_put} v0, p0, {fast_charger}

    iput v0, p0, {technology}

    iput v0, p0, {fast_type}

    const/16 v0, 0xf

    iput v0, p0, {wattage}

    iput v0, p0, {cpa_wattage}

    const/4 v1, 0x0

    {pps_ing_put} v1, p0, {pps_ing}

    iput v1, p0, {pps_wattage}

    goto :cond_mystic_sync

    :cond_mystic_sync
    invoke-direct {{p0}}, {class_type}->mysticSyncSamsungChargeLimitLocked()V

    return-void
.end method

.method private static mysticWriteChargeCap(Ljava/lang/String;)V
    .locals 3

    :try_start_0
    new-instance v0, Ljava/io/FileOutputStream;

    const-string v1, "/sys/class/power_supply/battery/batt_full_capacity"

    invoke-direct {{v0, v1}}, Ljava/io/FileOutputStream;-><init>(Ljava/lang/String;)V

    invoke-virtual {{p0}}, Ljava/lang/String;->getBytes()[B

    move-result-object v1

    invoke-virtual {{v0, v1}}, Ljava/io/FileOutputStream;->write([B)V

    invoke-virtual {{v0}}, Ljava/io/FileOutputStream;->close()V
    :try_end_0
    .catch Ljava/lang/Throwable; {{:try_start_0 .. :try_end_0}} :catch_0

    :catch_0
    return-void
.end method

.method private mysticSyncSamsungChargeLimitLocked()V
    .locals 4

    :try_start_0
    iget-object v0, p0, {class_type}->mContext:Landroid/content/Context;

    if-eqz v0, :cond_ret

    invoke-virtual {{v0}}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;

    move-result-object v0

    const-string v1, "regular_charge_protection_switch"

    const/4 v2, 0x0

    invoke-static {{v0, v1, v2}}, Landroid/provider/Settings$System;->getInt(Landroid/content/ContentResolver;Ljava/lang/String;I)I

    move-result v1

    if-nez v1, :cond_have_enabled

    const-string v1, "charge_protection_switch"

    invoke-static {{v0, v1, v2}}, Landroid/provider/Settings$System;->getInt(Landroid/content/ContentResolver;Ljava/lang/String;I)I

    move-result v1

    :cond_have_enabled
    if-nez v1, :cond_enabled

    const/4 v0, 0x0

    goto :cond_sync_cap

    :cond_enabled
    const-string v1, "regular_charge_battery_level"

    const/16 v2, 0x50

    invoke-static {{v0, v1, v2}}, Landroid/provider/Settings$System;->getInt(Landroid/content/ContentResolver;Ljava/lang/String;I)I

    move-result v0

    const/16 v1, 0x3c

    if-ge v0, v1, :cond_cap_done

    const/16 v0, 0x50

    :cond_cap_done
    :cond_sync_cap
    sget v1, {class_type}->sLastChargeCap:I

    if-eq v1, v0, :cond_ret

    sput v0, {class_type}->sLastChargeCap:I

    invoke-static {{v0}}, Ljava/lang/String;->valueOf(I)Ljava/lang/String;

    move-result-object v1

    invoke-static {{v1}}, {class_type}->mysticWriteChargeCap(Ljava/lang/String;)V

    :cond_ret
    :try_end_0
    .catchall {{:try_start_0 .. :try_end_0}} :catch_all

    return-void

    :catch_all
    return-void
.end method
"""


def _remove_icharger_log_spam(text: str) -> tuple[str, bool]:
    lines = text.splitlines(keepends=True)
    remove: set[int] = set()
    replacements: dict[int, str] = {}
    for i, line in enumerate(lines):
        if '"failed to get ICharger service"' not in line:
            continue
        reg_match = re.search(r"const-string(?:/jumbo)?\s+(v\d+),", line)
        if not reg_match:
            continue
        reg = reg_match.group(1)
        for j in range(i + 1, min(i + 7, len(lines))):
            invoke = lines[j]
            if invoke.startswith(".end method"):
                break
            if (
                "Landroid/util/Slog;->" not in invoke
                or "invoke-static" not in invoke
            ):
                continue
            regs_match = re.search(r"\{([^}]*)\}", invoke)
            if not regs_match:
                continue
            regs = [part.strip() for part in regs_match.group(1).split(",")]
            if reg not in regs:
                continue
            remove.add(i)
            remove.add(j)
            k = j + 1
            while k < len(lines) and not lines[k].strip():
                k += 1
            if k < len(lines) and lines[k].lstrip().startswith("move-result"):
                move_match = re.match(r"(\s*)move-result\s+(v\d+)", lines[k])
                if move_match:
                    replacements[k] = (
                        f"{move_match.group(1)}const/4 {move_match.group(2)}, 0x0\n"
                    )
            break
    if not remove:
        return text, False
    return "".join(
        replacements.get(i, line)
        for i, line in enumerate(lines)
        if i not in remove
    ), True


def _patch_battery_service_feature(out_dir: str, log) -> bool:
    target = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "oplus",
            "battery",
            "OplusBatteryServiceFeature.smali",
        ),
    ) or _find_smali(out_dir, "OplusBatteryServiceFeature.smali")
    if not target:
        log(
            "OplusBatteryServiceFeature.smali not found; skipping battery feature patch"
        )
        return False

    with open(target, "r") as f:
        text = f.read()
    original = text

    body = "    .locals 1\n\n    const/4 v0, 0x0\n\n    return v0"
    text, did = _replace_method_body(text, "ensureConnect()Z", body)
    if not did:
        log("ensureConnect()Z not found in OplusBatteryServiceFeature")

    for method in (
        "getPsyBatteryNotify",
        "getPsyUsbStatus",
        "getBattShortIcOtpStatus",
        "getPsyOtgOnline",
        "getBmsHeatingStatus",
    ):
        text, did = _replace_constants_in_method(text, method, "-0x1", "0x0")
        if not did:
            log(f"{method} fallback not found in OplusBatteryServiceFeature")
    text, did = _replace_constants_in_method(
        text, "getPsyBatteryShortStatus", "-0x1", "0x1"
    )
    if not did:
        log(
            "getPsyBatteryShortStatus fallback not found in OplusBatteryServiceFeature"
        )

    text, _ = _remove_icharger_log_spam(text)

    if text != original:
        with open(target, "w") as f:
            f.write(text)
        return True
    return False


def _insert_battery_patch_call(
    block: str, class_type: str
) -> tuple[str, bool]:
    call = (
        f"    invoke-direct {{p0, p2}}, {class_type}"
        "->mysticPatchBatteryStateLocked(I)V\n"
    )
    if "mysticPatchBatteryStateLocked(I)V" in block:
        return block, True

    for parameter, field_name in (
        ("p4", "mBatteryStatus"),
        ("p2", "mPlugType"),
    ):
        pattern = re.compile(
            rf"^[ \t]*iput\s+{parameter},\s*p0,\s*[^\n]*->{field_name}:I[^\n]*\n",
            re.M,
        )
        match = pattern.search(block)
        if match:
            return block[: match.end()] + call + block[match.end() :], True

    send_match = re.search(
        r"^[ \t]*invoke-[^\n]*sendAdditionalIntentLocked\(\)V[^\n]*\n",
        block,
        re.M,
    )
    if send_match:
        return block[: send_match.start()] + call + block[
            send_match.start() :
        ], True

    locals_match = re.search(r"^[ \t]*\.locals\s+\d+[^\n]*\n", block, re.M)
    if locals_match:
        return block[: locals_match.end()] + call + block[
            locals_match.end() :
        ], True

    return block, False


def _patch_oplus_battery_service(out_dir: str, log=print) -> bool:
    changed = _patch_battery_service_feature(out_dir, log)

    target = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "oplus",
            "battery",
            "OplusBatteryService.smali",
        ),
    ) or _find_smali(out_dir, "OplusBatteryService.smali")
    if not target:
        log(
            "OplusBatteryService.smali not found; skipping battery state patch"
        )
        return changed

    with open(target, "r") as f:
        text = f.read()
    original = text

    class_match = re.search(r"^\.class [^\n]* (L[^\s;]+;)", text, re.M)
    if not class_match:
        log("Could not determine OplusBatteryService class type")
        return changed
    class_type = class_match.group(1)

    field_defaults = {
        "mBatteryNotifyCode": "I",
        "mChargerVoltage": "I",
        "mChargeFastCharger": "Z",
        "mChargerTechnology": "I",
        "mFastChgType": "I",
        "mChargeWattage": "I",
        "mCPAChargeWattage": "I",
        "mPPSChgIng": "Z",
        "mPPSChgPowerWattage": "I",
    }
    missing = [
        name
        for name in field_defaults
        if not re.search(rf"^\.field [^\n]*{re.escape(name)}:", text, re.M)
    ]
    if missing:
        log(
            "OplusBatteryService fields missing; skipping state patch: "
            + ", ".join(missing)
        )
        return changed
    fields = {
        name: _smali_field_type(text, name, default)
        for name, default in field_defaults.items()
    }

    signature = "processAdditionalValuesLocked(IIII)V"
    match, _ = _method_block(text, signature)
    if not match:
        log(
            "processAdditionalValuesLocked(IIII)V not found in OplusBatteryService"
        )
        return changed

    if "mysticPatchBatteryStateLocked" not in text:
        helpers = _battery_helpers_smali(class_type, fields)
        end = text.rfind(".end class")
        if end != -1:
            text = (
                text[:end]
                + helpers
                + "\n.end class"
                + text[end + len(".end class") :]
            )
        else:
            text = text.rstrip() + "\n" + helpers

    if "mysticPatchBatteryStateLocked" not in match.group(0):
        block = match.group(0)
        new_block, inserted = _insert_battery_patch_call(block, class_type)
        if not inserted:
            log(
                "processAdditionalValuesLocked has no battery patch insertion point"
            )
        else:
            text = text[: match.start()] + new_block + text[match.end() :]

    if text != original:
        with open(target, "w") as f:
            f.write(text)
        changed = True
    return changed


def _patch_nfc_crash(ctx: PatchContext) -> None:
    apk_path = None
    for partition in ("system", "system_ext"):
        root = ctx.partition_dirs.get(partition)
        if not root:
            continue
        if partition == "system":
            root = ctx.system_root()
        candidate = os.path.join(root, "priv-app", "NfcNci", "NfcNci.apk")
        if os.path.isfile(candidate):
            apk_path = candidate
            break
    if not apk_path:
        return

    incompatible = False
    try:
        with zipfile.ZipFile(apk_path, "r") as zf:
            for info in zf.infolist():
                if info.is_dir() or info.file_size > 32 * 1024 * 1024:
                    continue
                data = zf.read(info)
                if b"IOplusNfc" in data or b"NfcChipManager" in data:
                    incompatible = True
                    break
    except (OSError, zipfile.BadZipFile):
        return

    if incompatible:
        ctx.log("Removing incompatible Oplus NfcNci to prevent crash loop")
        fsops.rmrf(os.path.dirname(apk_path))


def _remove_stale_profiles(jar_path: str) -> None:
    fsops.rmrf(f"{jar_path}.prof")


_OPLUS_OPEX_VENDOR_KEY = b"/vendor/etc/oplus_avb.pubkey"
_OPLUS_OPEX_SYSTEM_KEY = b"/system/etc/oplus_avb.pubkey"


def _fix_oplus_opex_avbkey(ctx: PatchContext) -> None:
    system = ctx.system_root()
    vendor = ctx.partition_dirs.get("vendor")

    vendor_key = (
        os.path.join(vendor, "etc", "oplus_avb.pubkey") if vendor else None
    )
    if not vendor_key or not os.path.isfile(vendor_key):
        return
    system_key = os.path.join(system, "etc", "oplus_avb.pubkey")
    fsops.copy_file(vendor_key, system_key)
    os.chmod(system_key, 0o644)
    ctx.log("Staged oplus_avb.pubkey in /system/etc for OPEX")

    targets = [os.path.join(system, "bin", "init")]
    system_ext = ctx.partition_dirs.get("system_ext")
    if system_ext:
        targets += [
            os.path.join(system_ext, "lib64", "libopex.so"),
            os.path.join(system_ext, "bin", "cotad"),
        ]
    for target in targets:
        if not os.path.isfile(target) or os.path.islink(target):
            continue
        with open(target, "rb") as f:
            data = f.read()
        if _OPLUS_OPEX_VENDOR_KEY not in data:
            continue
        data = data.replace(_OPLUS_OPEX_VENDOR_KEY, _OPLUS_OPEX_SYSTEM_KEY)
        with open(target, "wb") as f:
            f.write(data)
        ctx.log(
            "Redirected OPEX avbkey to /system/etc/oplus_avb.pubkey"
            f" in {os.path.basename(target)}"
        )


_SIGNATURE_ALLOWLIST_PACKAGES = (
    "com.android.nfc",
    "com.android.imsstack",
    "com.android.telephony.imsmedia",
    "com.google.android.iwlan",
    "co.aospa.sense",
)


def _patch_signature_permission_allowlist(out_dir: str) -> bool:
    policy = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "permission",
            "access",
            "permission",
            "AppIdPermissionPolicy.smali",
        ),
    )
    if not policy:
        return False
    with open(policy, "r") as f:
        text = f.read()
    if ":cond_a52_sig_allow" in text:
        return False

    method_re = re.compile(
        r"(\.method private final shouldGrantPermissionBySignature\("
        r"Lcom/android/server/permission/access/MutateStateScope;"
        r"Lcom/android/server/pm/pkg/PackageState;"
        r"Lcom/android/server/permission/access/permission/Permission;\)Z\n"
        r"    \.locals \d+\n)"
    )
    match = method_re.search(text)
    if not match:
        return False

    lines = [
        "",
        "    invoke-interface/range {p2 .. p2}, Lcom/android/server/pm/pkg/PackageState;->isSystem()Z",
        "",
        "    move-result v1",
        "",
        "    if-eqz v1, :cond_a52_sig_orig",
        "",
        "    invoke-interface/range {p2 .. p2}, Lcom/android/server/pm/pkg/PackageState;->getPackageName()Ljava/lang/String;",
        "",
        "    move-result-object v1",
        "",
    ]
    for package in _SIGNATURE_ALLOWLIST_PACKAGES:
        lines += [
            f'    const-string v2, "{package}"',
            "",
            "    invoke-virtual {v2, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z",
            "",
            "    move-result v2",
            "",
            "    if-nez v2, :cond_a52_sig_allow",
            "",
        ]
    lines += [
        "    goto :cond_a52_sig_orig",
        "",
        "    :cond_a52_sig_allow",
        "    const/4 v1, 0x1",
        "",
        "    return v1",
        "",
        "    :cond_a52_sig_orig",
    ]
    injection = "\n".join(lines) + "\n"

    new_text = text[: match.end(1)] + injection + text[match.end(1) :]
    with open(policy, "w") as f:
        f.write(new_text)
    return True


def _install_a52sxq_ims_and_nfc(
    ctx: PatchContext, stock_root: str | None = None
) -> None:
    if stock_root is None:
        stock_root = os.path.abspath(
            os.path.join(
                os.path.dirname(__file__), "..", "..", "..", "a52sxq_stock"
            )
        )
    system = ctx.system_root()

    def stage(source: str, target: str) -> None:
        fsops.copy_file(source, target)
        os.chmod(target, 0o644)

    ims_root = os.path.join(stock_root, "ims", "system_ext")
    system_ext = ctx.partition_dirs.get("system_ext")
    if os.path.isdir(ims_root) and system_ext:
        for dirpath, _dirnames, filenames in os.walk(ims_root):
            rel_dir = os.path.relpath(dirpath, ims_root)
            for filename in filenames:
                source = os.path.join(dirpath, filename)
                target = os.path.normpath(
                    os.path.join(system_ext, rel_dir, filename)
                )
                stage(source, target)
        ctx.log(
            "Installed a52sxq IMS stack (ImsStack, ImsMediaService, Iwlan)"
        )

    nfc_apk = os.path.join(
        stock_root, "nfc", "priv-app", "NfcNci", "NfcNci.apk"
    )
    if os.path.isfile(nfc_apk):
        for root in {system, system_ext} - {None}:
            fsops.rmrf(os.path.join(root, "priv-app", "NfcNci"))

        nfc_root = os.path.join(stock_root, "nfc")
        target_dir = os.path.join(system, "priv-app", "NfcNci")
        stage(nfc_apk, os.path.join(target_dir, "NfcNci.apk"))

        for lib in ("libnfc_nci_jni.so", "libnfc-nci.so"):
            source = os.path.join(nfc_root, "lib64", lib)
            if os.path.isfile(source):
                stage(
                    source,
                    os.path.join(target_dir, "lib", "arm64", lib),
                )
                stage(source, os.path.join(system, "lib64", lib))

        for rel in (
            os.path.join("etc", "permissions", "com.android.nfc.xml"),
            os.path.join(
                "etc",
                "sysconfig",
                "preinstalled-packages-com.android.nfc.xml",
            ),
        ):
            source = os.path.join(nfc_root, rel)
            if os.path.isfile(source):
                stage(source, os.path.join(system, rel))

        ctx.log("Installed AOSP Android 17 NfcNci for a52sxq")


_MEGVII_SETPRIO_PROLOGUE = bytes.fromhex("f44fbea9fd7b01a9fd430091f303002a")
_ARM64_MOV_W0_MINUS_10 = bytes.fromhex("20018012")
_ARM64_MOV_W0_ZERO = bytes.fromhex("00008052")


def _patch_megvii_thread_priority(data: bytes) -> bytes:
    """Run the Megvii face workers at nice 0 instead of -10.

    libMegviiUnlock passes -10 to its set-priority helper (gettid +
    setpriority) for every mgu_detect / mgu_extract / mgu_compare worker. At
    -10 the nine workers preempt SystemUI and the launcher, and because face
    auth starts the moment the screen wakes they land right on top of the
    AOD -> lock screen -> home animation. Face auth still starts immediately;
    only its priority drops to that of a normal app thread.
    """
    out = bytearray(data)
    matches = []
    pos = data.find(_ARM64_MOV_W0_MINUS_10)
    while pos != -1:
        if pos % 4 == 0 and pos + 8 <= len(data):
            insn = int.from_bytes(data[pos + 4 : pos + 8], "little")
            # BL imm26, or B imm26 where the compiler made it a tail call
            if insn >> 26 in (0b100101, 0b000101):
                imm = insn & 0x3FFFFFF
                if imm & 0x2000000:
                    imm -= 1 << 26
                target = pos + 4 + imm * 4
                if data[target : target + 16] == _MEGVII_SETPRIO_PROLOGUE:
                    matches.append(pos)
        pos = data.find(_ARM64_MOV_W0_MINUS_10, pos + 1)
    for pos in matches:
        out[pos : pos + 4] = _ARM64_MOV_W0_ZERO
    return bytes(out)


def _install_a52sxq_face_unlock(
    ctx: PatchContext, stock_root: str | None = None
) -> None:
    if stock_root is None:
        stock_root = os.path.abspath(
            os.path.join(
                os.path.dirname(__file__), "..", "..", "..", "a52sxq_stock"
            )
        )
    face_root = os.path.join(stock_root, "face")
    system_ext = ctx.partition_dirs.get("system_ext")
    if not os.path.isdir(face_root) or not system_ext:
        return

    def stage(source: str, target: str) -> None:
        fsops.copy_file(source, target)
        os.chmod(target, 0o644)

    apk = os.path.join(face_root, "ParanoidSense.apk")
    if not os.path.isfile(apk):
        return
    priv_dir = os.path.join(system_ext, "priv-app", "ParanoidSense")
    stage(apk, os.path.join(priv_dir, "ParanoidSense.apk"))

    for lib in (
        "libmegface.so",
        "libFaceDetectCA.so",
        "libMegviiUnlock.so",
        "libMegviiUnlock-jni-1.2.so",
    ):
        source = os.path.join(face_root, lib)
        if os.path.isfile(source):
            targets = (
                os.path.join(system_ext, "lib64", lib),
                os.path.join(priv_dir, "lib", "arm64", lib),
            )
            for target in targets:
                stage(source, target)
                if lib == "libMegviiUnlock.so":
                    with open(target, "rb") as f:
                        original = f.read()
                    patched = _patch_megvii_thread_priority(original)
                    if patched != original:
                        with open(target, "wb") as f:
                            f.write(patched)

    whitelist = os.path.join(face_root, "privapp_whitelist_co.aospa.sense.xml")
    if os.path.isfile(whitelist):
        stage(
            whitelist,
            os.path.join(
                system_ext,
                "etc",
                "permissions",
                "privapp_whitelist_co.aospa.sense.xml",
            ),
        )

    hiddenapi = os.path.join(
        face_root, "hiddenapi-whitelist-co.aospa.sense.xml"
    )
    if os.path.isfile(hiddenapi):
        stage(
            hiddenapi,
            os.path.join(
                system_ext,
                "etc",
                "sysconfig",
                "hiddenapi-whitelist-co.aospa.sense.xml",
            ),
        )

    ctx.log("Installed ParanoidSense face unlock for a52sxq")


_SHARED_UID_ALLOWLIST = (
    ("com.android.telephony.imsmedia", "android.uid.phone"),
    ("com.google.android.iwlan", "android.uid.system"),
    ("co.aospa.sense", "android.uid.system"),
)


def _patch_shared_uid_allowlist(out_dir: str) -> bool:
    utils = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "pm",
            "PackageManagerServiceUtils.smali",
        ),
    )
    if not utils:
        return False
    with open(utils, "r") as f:
        text = f.read()
    if ":cond_a52_uid_allow" in text:
        return False

    method_re = re.compile(
        r"(\.method public static canJoinSharedUserId\("
        r"Ljava/lang/String;Landroid/content/pm/SigningDetails;"
        r"Lcom/android/server/pm/SharedUserSetting;I\)Z\n"
        r"    \.locals \d+\n)"
    )
    match = method_re.search(text)
    if not match:
        return False

    lines = [
        "",
        "    if-eqz p2, :cond_a52_uid_orig",
        "",
        "    if-eqz p0, :cond_a52_uid_orig",
        "",
        "    iget-object v0, p2, Lcom/android/server/pm/SharedUserSetting;->name:Ljava/lang/String;",
        "",
    ]
    for index, (package, suid) in enumerate(_SHARED_UID_ALLOWLIST):
        lines += [
            f'    const-string v1, "{package}"',
            "",
            "    invoke-virtual {v1, p0}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z",
            "",
            "    move-result v1",
            "",
            f"    if-eqz v1, :cond_a52_uid_next{index}",
            "",
            f'    const-string v1, "{suid}"',
            "",
            "    invoke-virtual {v1, v0}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z",
            "",
            "    move-result v1",
            "",
            "    if-nez v1, :cond_a52_uid_allow",
            "",
            f"    :cond_a52_uid_next{index}",
            "",
        ]
    lines += [
        "    goto :cond_a52_uid_orig",
        "",
        "    :cond_a52_uid_allow",
        "    const/4 v0, 0x1",
        "",
        "    return v0",
        "",
        "    :cond_a52_uid_orig",
    ]
    injection = "\n".join(lines) + "\n"
    new_text = text[: match.end(1)] + injection + text[match.end(1) :]
    with open(utils, "w") as f:
        f.write(new_text)
    changed = True

    reconcile = _find_smali(
        out_dir,
        os.path.join(
            "com", "android", "server", "pm", "ReconcilePackageUtils.smali"
        ),
    )
    if reconcile:
        with open(reconcile, "r") as f:
            rtext = f.read()
        if ":cond_a52_keep_sig" not in rtext:
            cond_re = re.compile(
                r"(    :cond_23\n)"
                r"(?=    const/4 v1, 0x1\n\n"
                r"    iget-object v2, v10, "
                r"Lcom/android/server/pm/SharedUserSetting;->signatures)"
            )
            rmatch = cond_re.search(rtext)
            if rmatch:
                rlines = [
                    "",
                    "    invoke-interface {v6}, Lcom/android/internal/pm/parsing/pkg/ParsedPackage;->getPackageName()Ljava/lang/String;",
                    "",
                    "    move-result-object v1",
                    "",
                ]
                for package, _suid in _SHARED_UID_ALLOWLIST:
                    rlines += [
                        f'    const-string v2, "{package}"',
                        "",
                        "    invoke-virtual {v2, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z",
                        "",
                        "    move-result v2",
                        "",
                        "    if-nez v2, :goto_15",
                        "",
                    ]
                rlines.append("    :cond_a52_keep_sig")
                rinjection = "\n".join(rlines) + "\n"
                insert_at = rmatch.end(1)
                rtext = rtext[:insert_at] + rinjection + rtext[insert_at:]
                with open(reconcile, "w") as f:
                    f.write(rtext)
    return changed


_CARRIER_CONFIG_ENTRIES = (
    (
        '<int name="carrier_ussd_method_int" value="1"/>',
        "carrier_ussd_method_int",
    ),
    (
        '<boolean name="carrier_volte_available_bool" value="true"/>',
        "carrier_volte_available_bool",
    ),
    (
        '<boolean name="carrier_wfc_ims_available_bool" value="true"/>',
        "carrier_wfc_ims_available_bool",
    ),
    (
        '<boolean name="ims.support_sdp_precondition_bool" value="true"/>',
        "ims.support_sdp_precondition_bool",
    ),
    (
        '<boolean name="imsvoice.voice_qos_precondition_supported_bool" value="true"/>',
        "imsvoice.voice_qos_precondition_supported_bool",
    ),
    (
        '<boolean name="imsvoice.voice_on_default_bearer_supported_bool" value="true"/>',
        "imsvoice.voice_on_default_bearer_supported_bool",
    ),
    (
        '<int name="imsvoice.dedicated_bearer_wait_timer_millis_int" value="0"/>',
        "imsvoice.dedicated_bearer_wait_timer_millis_int",
    ),
    (
        '<boolean name="imsvoice.release_call_on_qos_lost_during_setup_bool" value="false"/>',
        "imsvoice.release_call_on_qos_lost_during_setup_bool",
    ),
    (
        '<boolean name="imsvoice.wait_qos_for_incoming_invite_without_precondition_bool" value="false"/>',
        "imsvoice.wait_qos_for_incoming_invite_without_precondition_bool",
    ),
    (
        '<boolean name="imsvoice.wait_qos_when_local_precondition_not_supported_bool" value="false"/>',
        "imsvoice.wait_qos_when_local_precondition_not_supported_bool",
    ),
    (
        '<int name="imsvoice.policy_on_audio_qos_deactivation_int" value="0"/>',
        "imsvoice.policy_on_audio_qos_deactivation_int",
    ),
    (
        '<int-array name="imsvoice.rat_condition_for_not_waiting_dedicated_bearer_before_established_int_array" num="4"><item value="13"/><item value="14"/><item value="18"/><item value="20"/></int-array>',
        "imsvoice.rat_condition_for_not_waiting_dedicated_bearer_before_established_int_array",
    ),
)


def _patch_a52sxq_carrier_config(ctx: PatchContext) -> None:
    my_region = ctx.partition_dirs.get("my_region")
    if not my_region:
        return
    config_path = os.path.join(
        my_region, "etc", "extension", "oplus_carrier_config.xml"
    )
    if not os.path.isfile(config_path):
        return
    with open(config_path, "r") as f:
        text = f.read()
    if "</carrier_config>" not in text:
        return

    additions = []
    for entry, name in _CARRIER_CONFIG_ENTRIES:
        if f'name="{name}"' not in text:
            additions.append(f"    {entry}")
    if not additions:
        return
    insertion = "\n" + "\n".join(additions) + "\n"
    text = text.replace(
        "</carrier_config>", insertion + "</carrier_config>", 1
    )
    with open(config_path, "w") as f:
        f.write(text)
    ctx.log("Enabled USSD over IMS + VoLTE/WFC in oplus_carrier_config.xml")


# Optical UDFPS bridge for the Galaxy A52s 5G (Egis ET713).
#
# Enrollment + unlock verified live on ColorOS 17 + kernel 5.4.302-coloros
# (PixelOS 17 vendor) on 2026-12-10. All of these are needed together:
#   * the 238x238 spot (421,2018) is drawn into an ImageReader buffer with
#     Samsung FOD usage 0x400000933 (bit 34 is allowed in libui.so by
#     _patch_a52sxq_libui_fod_usage).
#   * the kernel's native FOD path must see the spot plane: its DRM zpos has to
#     carry FOD_PRESSED_LAYER_ZORDER (0x20000000). LineageOS SurfaceFlinger
#     sets that on PixelOS; ColorOS SurfaceFlinger never does. The ROM's
#     vendor libdrm.so hook (system/etc/a52sxq/libdrm_fod.so, sources in
#     tools/a52sxq_fodhook/) tags the plane while the finger mask is on. The
#     kernel then adds its own FOD dim layer, skips CSC/PCC on the spot and
#     syncs HBM with the frame. Without it every capture fails with
#     BAD_QUALITY (TA code 39).
#   * the finger mask is armed at 331 (~547 cd), the kernel/PixelOS FOD level,
#     through /sys/class/lcd/panel/mask_brightness. There is no SurfaceFlinger
#     dim layer (the kernel provides one).
#   * both ColorOS OnScreenFingerprint* icon windows are faded to alpha 0
#     (hideFpIcon/restoreFpIcon via WindowManagerService.mWindowMap) so the
#     spot is the top plane. A 25 ms wait then lets the alpha land before
#     capture.
#   * illumination is pre-lit at enrollPreOperation() (onEnrollStart), stays up
#     between taps, and is torn down on remaining==0 / client change.
# The Samsung library reports enroll progress as a percentage (rem 98 -> 0), so
# ColorOS's own step counter says "last tap" before the sensor is done.
_A52SXQ_UDFPS_HELPER_SMALI = r""".class public Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;
.super Ljava/lang/Object;
.source "A52sxqUdfpsHelper.java"

# interfaces
.implements Landroid/view/WindowManagerPolicyConstants$PointerEventListener;


# static fields
.field private static final ACTUAL_MASK_PATH:Ljava/lang/String; = "/sys/class/lcd/panel/actual_mask_brightness"

.field private static final AUTH_RADIUS:F = 80.0f

.field private static final BACKLIGHT_PATH:Ljava/lang/String; = "/sys/class/backlight/panel0-backlight/brightness"

.field private static final ENROLL_RADIUS:F = 119.0f

.field private static final MASK_PATH:Ljava/lang/String; = "/sys/class/lcd/panel/mask_brightness"

.field private static final SPOT_SIZE:I = 0xee

.field private static final SPOT_USAGE:J = 0x400000933L

.field private static final SPOT_X:F = 421.0f

.field private static final SPOT_Y:F = 2018.0f

.field private static final TAG:Ljava/lang/String; = "A52sxqUdfps"

.field static sContext:Landroid/content/Context;

.field static sCx:F

.field static sCy:F

.field private static sDimSc:Landroid/view/SurfaceControl;

.field static sHandler:Landroid/os/Handler;

.field static sHitRadiusSq:F

.field private static sImage:Landroid/media/Image;

.field private static sLit:Z

.field private static sLitEnroll:Z

.field private static final sLock:Ljava/lang/Object;

.field static sRadius:F

.field private static sReader:Landroid/media/ImageReader;

.field static sRegistered:Z

.field static sReleaseRadiusSq:F

.field private static sSpotSc:Landroid/view/SurfaceControl;


# instance fields
.field private final mExt:Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;

.field private final mHandler:Landroid/os/Handler;

.field private final mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

.field private mTouching:Z


# direct methods
.method static constructor <clinit>()V
    .locals 1

    .line 48
    new-instance v0, Ljava/lang/Object;

    invoke-direct {v0}, Ljava/lang/Object;-><init>()V

    sput-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLock:Ljava/lang/Object;

    .line 54
    const/high16 v0, 0x44070000    # 540.0f

    sput v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sCx:F

    .line 55
    const v0, 0x45059000    # 2137.0f

    sput v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sCy:F

    .line 56
    const/high16 v0, 0x42ee0000    # 119.0f

    sput v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sRadius:F

    .line 57
    const v0, 0x465d4400    # 14161.0f

    sput v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sHitRadiusSq:F

    .line 58
    const v0, 0x4696f200    # 19321.0f

    sput v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sReleaseRadiusSq:F

    return-void
.end method

.method public constructor <init>(Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;Landroid/os/Handler;Lcom/android/server/biometrics/sensors/BiometricScheduler;)V
    .locals 0

    .line 73
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V

    .line 74
    iput-object p1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mExt:Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;

    .line 75
    iput-object p2, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mHandler:Landroid/os/Handler;

    .line 76
    iput-object p3, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    .line 77
    return-void
.end method

.method private static computeDimAlpha()F
    .locals 4

    .line 119
    const-string v0, "/sys/class/backlight/panel0-backlight/brightness"

    const/16 v1, 0x78

    invoke-static {v0, v1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->readIntFile(Ljava/lang/String;I)I

    move-result v0

    .line 120
    if-gez v0, :cond_0

    .line 121
    const/4 v0, 0x0

    .line 123
    :cond_0
    const/16 v1, 0x1e6

    if-le v0, v1, :cond_1

    .line 124
    move v0, v1

    .line 126
    :cond_1
    int-to-double v0, v0

    const-wide v2, 0x407e600000000000L    # 486.0

    div-double/2addr v0, v2

    const-wide v2, 0x3fdccccccccccccdL    # 0.45

    invoke-static {v0, v1, v2, v3}, Ljava/lang/Math;->pow(DD)D

    move-result-wide v0

    const-wide/high16 v2, 0x3ff0000000000000L    # 1.0

    sub-double/2addr v2, v0

    double-to-float v0, v2

    .line 127
    const v1, 0x3e19999a    # 0.15f

    cmpg-float v2, v0, v1

    if-gez v2, :cond_2

    .line 128
    move v0, v1

    .line 130
    :cond_2
    const v1, 0x3f3851ec    # 0.72f

    cmpl-float v2, v0, v1

    if-lez v2, :cond_3

    .line 131
    move v0, v1

    .line 133
    :cond_3
    return v0
.end method

.method public static ensureRegistered(Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;Landroid/content/Context;Landroid/os/Handler;Lcom/android/server/biometrics/sensors/BiometricScheduler;)V
    .locals 5

    .line 354
    const-string v0, "A52sxqUdfps"

    :try_start_0
    sput-object p1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sContext:Landroid/content/Context;

    .line 355
    sput-object p2, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sHandler:Landroid/os/Handler;

    .line 356
    sget-boolean p1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sRegistered:Z

    if-eqz p1, :cond_0

    .line 357
    return-void

    .line 359
    :cond_0
    new-instance p1, Ljava/io/File;

    const-string v1, "/sys/class/lcd/panel/mask_brightness"

    invoke-direct {p1, v1}, Ljava/io/File;-><init>(Ljava/lang/String;)V

    invoke-virtual {p1}, Ljava/io/File;->exists()Z

    move-result p1

    if-nez p1, :cond_1

    .line 360
    return-void

    .line 362
    :cond_1
    const-string p1, "ro.vendor.fingerprint.sensor_location"

    const-string v1, "540|2137|119"

    invoke-static {p1, v1}, Landroid/os/SystemProperties;->get(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;

    move-result-object p1
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_2

    .line 364
    const/4 v1, 0x0

    const/4 v2, 0x1

    :try_start_1
    const-string v3, "\\|"

    invoke-virtual {p1, v3}, Ljava/lang/String;->split(Ljava/lang/String;)[Ljava/lang/String;

    move-result-object p1

    .line 365
    aget-object v3, p1, v1

    invoke-static {v3}, Ljava/lang/Float;->parseFloat(Ljava/lang/String;)F

    move-result v3

    sput v3, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sCx:F

    .line 366
    aget-object v3, p1, v2

    invoke-static {v3}, Ljava/lang/Float;->parseFloat(Ljava/lang/String;)F

    move-result v3

    sput v3, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sCy:F

    .line 367
    const/4 v3, 0x2

    aget-object p1, p1, v3

    invoke-static {p1}, Ljava/lang/Float;->parseFloat(Ljava/lang/String;)F

    move-result p1

    sput p1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sRadius:F
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_0

    .line 372
    goto :goto_0

    .line 368
    :catchall_0
    move-exception p1

    .line 369
    const/high16 p1, 0x44070000    # 540.0f

    :try_start_2
    sput p1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sCx:F

    .line 370
    const p1, 0x45059000    # 2137.0f

    sput p1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sCy:F

    .line 371
    const/high16 p1, 0x42ee0000    # 119.0f

    sput p1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sRadius:F

    .line 373
    :goto_0
    sget p1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sRadius:F

    sget v3, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sRadius:F

    mul-float/2addr p1, v3

    sput p1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sHitRadiusSq:F

    .line 374
    sget p1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sRadius:F

    const/high16 v3, 0x41a00000    # 20.0f

    add-float/2addr p1, v3

    .line 375
    mul-float/2addr p1, p1

    sput p1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sReleaseRadiusSq:F

    .line 377
    nop

    .line 378
    const-class p1, Lcom/android/server/wm/WindowManagerInternal;

    invoke-static {p1}, Lcom/android/server/LocalServices;->getService(Ljava/lang/Class;)Ljava/lang/Object;

    move-result-object p1
    :try_end_2
    .catchall {:try_start_2 .. :try_end_2} :catchall_2

    .line 379
    if-eqz p1, :cond_2

    .line 381
    :try_start_3
    invoke-virtual {p1}, Ljava/lang/Object;->getClass()Ljava/lang/Class;

    move-result-object v3

    const-string v4, "this$0"

    invoke-virtual {v3, v4}, Ljava/lang/Class;->getDeclaredField(Ljava/lang/String;)Ljava/lang/reflect/Field;

    move-result-object v3

    .line 382
    invoke-virtual {v3, v2}, Ljava/lang/reflect/Field;->setAccessible(Z)V

    .line 383
    invoke-virtual {v3, p1}, Ljava/lang/reflect/Field;->get(Ljava/lang/Object;)Ljava/lang/Object;

    move-result-object p1
    :try_end_3
    .catchall {:try_start_3 .. :try_end_3} :catchall_1

    .line 386
    goto :goto_1

    .line 384
    :catchall_1
    move-exception p1

    .line 385
    :try_start_4
    const-string v3, "wm reflect failed"

    invoke-static {v0, v3, p1}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    .line 388
    :cond_2
    const/4 p1, 0x0

    :goto_1
    instance-of v3, p1, Lcom/android/server/policy/WindowManagerPolicy$WindowManagerFuncs;

    if-nez v3, :cond_3

    .line 389
    const-string p1, "window"

    invoke-static {p1}, Landroid/os/ServiceManager;->getService(Ljava/lang/String;)Landroid/os/IBinder;

    move-result-object p1

    .line 391
    :cond_3
    instance-of v3, p1, Lcom/android/server/policy/WindowManagerPolicy$WindowManagerFuncs;

    if-eqz v3, :cond_4

    .line 392
    new-instance v3, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;

    invoke-direct {v3, p0, p2, p3}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;-><init>(Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;Landroid/os/Handler;Lcom/android/server/biometrics/sensors/BiometricScheduler;)V

    .line 393
    check-cast p1, Lcom/android/server/policy/WindowManagerPolicy$WindowManagerFuncs;

    invoke-interface {p1, v3, v1}, Lcom/android/server/policy/WindowManagerPolicy$WindowManagerFuncs;->registerPointerEventListener(Landroid/view/WindowManagerPolicyConstants$PointerEventListener;I)V

    .line 394
    sput-boolean v2, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sRegistered:Z

    .line 395
    const-string p0, "Registered optical UDFPS pointer listener"

    invoke-static {v0, p0}, Landroid/util/Slog;->i(Ljava/lang/String;Ljava/lang/String;)I

    .line 396
    goto :goto_2

    .line 397
    :cond_4
    const-string p0, "ensureRegistered: no WindowManagerFuncs"

    invoke-static {v0, p0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;)I
    :try_end_4
    .catchall {:try_start_4 .. :try_end_4} :catchall_2

    .line 401
    :goto_2
    goto :goto_3

    .line 399
    :catchall_2
    move-exception p0

    .line 400
    const-string p1, "ensureRegistered failed"

    invoke-static {v0, p1, p0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    .line 402
    :goto_3
    return-void
.end method

.method public static forceCleanup()V
    .locals 0

    .line 348
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->hideIllumination()V

    .line 349
    return-void
.end method

.method static hideIllumination()V
    .locals 4

    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->restoreFpIcon()V

    .line 261
    sget-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLock:Ljava/lang/Object;

    monitor-enter v0

    .line 263
    :try_start_0
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->hideIlluminationLocked()V

    .line 264
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->readActualMaskBrightness()I

    move-result v1
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_0

    if-lez v1, :cond_0

    .line 265
    const-wide/16 v1, 0x28

    :try_start_1
    invoke-static {v1, v2}, Ljava/lang/Thread;->sleep(J)V
    :try_end_1
    .catch Ljava/lang/InterruptedException; {:try_start_1 .. :try_end_1} :catch_0
    .catchall {:try_start_1 .. :try_end_1} :catchall_0

    goto :goto_0

    :catch_0
    move-exception v1

    .line 266
    :goto_0
    :try_start_2
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->readActualMaskBrightness()I

    move-result v1

    if-lez v1, :cond_0

    .line 267
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->writeMaskBrightnessZero()V

    .line 268
    const-string v1, "A52sxqUdfps"

    const-string v2, "hideIllumination: forced mask_brightness 0 fallback"

    invoke-static {v1, v2}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;)I
    :try_end_2
    .catchall {:try_start_2 .. :try_end_2} :catchall_0

    .line 273
    :cond_0
    goto :goto_1

    .line 271
    :catchall_0
    move-exception v1

    .line 272
    :try_start_3
    const-string v2, "A52sxqUdfps"

    const-string v3, "hideIllumination failed"

    invoke-static {v2, v3, v1}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    .line 274
    :goto_1
    monitor-exit v0

    .line 275
    return-void

    .line 274
    :catchall_1
    move-exception v1

    monitor-exit v0
    :try_end_3
    .catchall {:try_start_3 .. :try_end_3} :catchall_1

    throw v1
.end method

.method private static hideIlluminationLocked()V
    .locals 5

    .line 227
    new-instance v0, Landroid/view/SurfaceControl$Transaction;

    invoke-direct {v0}, Landroid/view/SurfaceControl$Transaction;-><init>()V

    .line 228
    nop

    .line 229
    sget-object v1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sSpotSc:Landroid/view/SurfaceControl;

    const/4 v2, 0x1

    const/4 v3, 0x0

    if-eqz v1, :cond_0

    .line 230
    sget-object v1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sSpotSc:Landroid/view/SurfaceControl;

    invoke-virtual {v0, v1}, Landroid/view/SurfaceControl$Transaction;->remove(Landroid/view/SurfaceControl;)Landroid/view/SurfaceControl$Transaction;

    .line 231
    move v1, v2

    goto :goto_0

    .line 229
    :cond_0
    move v1, v3

    .line 233
    :goto_0
    sget-object v4, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sDimSc:Landroid/view/SurfaceControl;

    if-eqz v4, :cond_1

    .line 234
    sget-object v1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sDimSc:Landroid/view/SurfaceControl;

    invoke-virtual {v0, v1}, Landroid/view/SurfaceControl$Transaction;->remove(Landroid/view/SurfaceControl;)Landroid/view/SurfaceControl$Transaction;

    .line 235
    goto :goto_1

    .line 233
    :cond_1
    move v2, v1

    .line 237
    :goto_1
    if-eqz v2, :cond_2

    .line 238
    invoke-virtual {v0}, Landroid/view/SurfaceControl$Transaction;->apply()V

    .line 240
    :cond_2
    invoke-virtual {v0}, Landroid/view/SurfaceControl$Transaction;->close()V

    .line 241
    sget-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sSpotSc:Landroid/view/SurfaceControl;

    if-eqz v0, :cond_3

    .line 242
    :try_start_0
    sget-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sSpotSc:Landroid/view/SurfaceControl;

    invoke-virtual {v0}, Landroid/view/SurfaceControl;->release()V
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_0

    goto :goto_2

    :catchall_0
    move-exception v0

    .line 244
    :cond_3
    :goto_2
    sget-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sDimSc:Landroid/view/SurfaceControl;

    if-eqz v0, :cond_4

    .line 245
    :try_start_1
    sget-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sDimSc:Landroid/view/SurfaceControl;

    invoke-virtual {v0}, Landroid/view/SurfaceControl;->release()V
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_1

    goto :goto_3

    :catchall_1
    move-exception v0

    .line 247
    :cond_4
    :goto_3
    sget-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sImage:Landroid/media/Image;

    if-eqz v0, :cond_5

    .line 248
    :try_start_2
    sget-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sImage:Landroid/media/Image;

    invoke-virtual {v0}, Landroid/media/Image;->close()V
    :try_end_2
    .catchall {:try_start_2 .. :try_end_2} :catchall_2

    goto :goto_4

    :catchall_2
    move-exception v0

    .line 250
    :cond_5
    :goto_4
    sget-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sReader:Landroid/media/ImageReader;

    if-eqz v0, :cond_6

    .line 251
    :try_start_3
    sget-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sReader:Landroid/media/ImageReader;

    invoke-virtual {v0}, Landroid/media/ImageReader;->close()V
    :try_end_3
    .catchall {:try_start_3 .. :try_end_3} :catchall_3

    goto :goto_5

    :catchall_3
    move-exception v0

    .line 253
    :cond_6
    :goto_5
    const/4 v0, 0x0

    sput-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sSpotSc:Landroid/view/SurfaceControl;

    .line 254
    sput-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sDimSc:Landroid/view/SurfaceControl;

    .line 255
    sput-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sImage:Landroid/media/Image;

    .line 256
    sput-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sReader:Landroid/media/ImageReader;

    .line 257
    sget-boolean v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLit:Z

    sput-boolean v3, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLit:Z

    if-eqz v0, :cond_skip_mask_zero

    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->writeMaskBrightnessZero()V

    :cond_skip_mask_zero
    .line 258
    return-void
.end method

.method private static isEnrollClient(Lcom/android/server/biometrics/sensors/BaseClientMonitor;)Z
    .locals 1

    .line 278
    if-eqz p0, :cond_0

    invoke-virtual {p0}, Ljava/lang/Object;->getClass()Ljava/lang/Class;

    move-result-object p0

    invoke-virtual {p0}, Ljava/lang/Class;->getName()Ljava/lang/String;

    move-result-object p0

    const-string v0, "Enroll"

    invoke-virtual {p0, v0}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z

    move-result p0

    if-eqz p0, :cond_0

    const/4 p0, 0x1

    goto :goto_0

    :cond_0
    const/4 p0, 0x0

    :goto_0
    return p0
.end method

.method public static onHalPointerDown(Lcom/android/server/biometrics/sensors/BaseClientMonitor;)V
    .locals 7

    .line 283
    :try_start_0
    new-instance v0, Ljava/io/File;

    const-string v1, "/sys/class/lcd/panel/mask_brightness"

    invoke-direct {v0, v1}, Ljava/io/File;-><init>(Ljava/lang/String;)V

    invoke-virtual {v0}, Ljava/io/File;->exists()Z

    move-result v0

    if-nez v0, :cond_0

    .line 284
    return-void

    .line 286
    :cond_0
    instance-of v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/Udfps;

    if-nez v0, :cond_1

    .line 287
    return-void

    .line 289
    :cond_1
    invoke-static {p0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->isEnrollClient(Lcom/android/server/biometrics/sensors/BaseClientMonitor;)Z

    move-result v0

    .line 291
    sget-object v1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLock:Ljava/lang/Object;

    monitor-enter v1
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_1

    .line 292
    :try_start_1
    sget-boolean v2, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLit:Z

    const/4 v3, 0x0

    if-eqz v2, :cond_2

    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->readActualMaskBrightness()I

    move-result v2

    if-lez v2, :cond_2

    const/4 v2, 0x1

    goto :goto_0

    :cond_2
    move v2, v3

    .line 293
    :goto_0
    monitor-exit v1
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_0

    .line 294
    :try_start_2
    invoke-static {v0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->showIllumination(Z)V

    .line 295
    nop

    .line 296
    move v1, v3

    move v4, v1

    :goto_1
    const/16 v5, 0x14

    if-ge v1, v5, :cond_4

    .line 297
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->readActualMaskBrightness()I

    move-result v4
    :try_end_2
    .catchall {:try_start_2 .. :try_end_2} :catchall_1

    .line 298
    if-lez v4, :cond_3

    .line 299
    goto :goto_3

    .line 301
    :cond_3
    const-wide/16 v5, 0xf

    :try_start_3
    invoke-static {v5, v6}, Ljava/lang/Thread;->sleep(J)V
    :try_end_3
    .catch Ljava/lang/InterruptedException; {:try_start_3 .. :try_end_3} :catch_0
    .catchall {:try_start_3 .. :try_end_3} :catchall_1

    goto :goto_2

    :catch_0
    move-exception v5

    .line 296
    :goto_2
    add-int/lit8 v1, v1, 0x1

    goto :goto_1

    .line 303
    :cond_4
    :goto_3
    if-nez v2, :cond_5

    .line 304
    const-wide/16 v5, 0x23

    :try_start_4
    invoke-static {v5, v6}, Ljava/lang/Thread;->sleep(J)V
    :try_end_4
    .catch Ljava/lang/InterruptedException; {:try_start_4 .. :try_end_4} :catch_1
    .catchall {:try_start_4 .. :try_end_4} :catchall_1

    goto :goto_4

    :catch_1
    move-exception v1

    .line 306
    :cond_5
    :goto_4
    if-gtz v4, :cond_6

    .line 307
    :try_start_5
    const-string v1, "A52sxqUdfps"

    const-string v5, "HBM never lit (actual=0); dropping stuck illumination"

    invoke-static {v1, v5}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;)I

    .line 308
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->hideIllumination()V

    goto :goto_5

    .line 310
    :cond_6
    const-string v1, "A52sxqUdfps"

    new-instance v5, Ljava/lang/StringBuilder;

    invoke-direct {v5}, Ljava/lang/StringBuilder;-><init>()V

    const-string v6, "HBM ready actual="

    invoke-virtual {v5, v6}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v5

    invoke-virtual {v5, v4}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    move-result-object v4

    const-string v5, " wasLit="

    invoke-virtual {v4, v5}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v4

    invoke-virtual {v4, v2}, Ljava/lang/StringBuilder;->append(Z)Ljava/lang/StringBuilder;

    move-result-object v2

    const-string v4, " isEnroll="

    invoke-virtual {v2, v4}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v2

    invoke-virtual {v2, v0}, Ljava/lang/StringBuilder;->append(Z)Ljava/lang/StringBuilder;

    move-result-object v0

    invoke-virtual {v0}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object v0

    invoke-static {v1, v0}, Landroid/util/Slog;->d(Ljava/lang/String;Ljava/lang/String;)I

    .line 311
    new-instance v0, Landroid/hardware/biometrics/fingerprint/PointerContext;

    invoke-direct {v0}, Landroid/hardware/biometrics/fingerprint/PointerContext;-><init>()V

    .line 312
    iput v3, v0, Landroid/hardware/biometrics/fingerprint/PointerContext;->pointerId:I

    .line 313
    sget v1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sCx:F

    iput v1, v0, Landroid/hardware/biometrics/fingerprint/PointerContext;->x:F

    .line 314
    sget v1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sCy:F

    iput v1, v0, Landroid/hardware/biometrics/fingerprint/PointerContext;->y:F

    .line 315
    const/high16 v1, 0x41400000    # 12.0f

    iput v1, v0, Landroid/hardware/biometrics/fingerprint/PointerContext;->minor:F

    .line 316
    iput v1, v0, Landroid/hardware/biometrics/fingerprint/PointerContext;->major:F

    .line 317
    iput-boolean v3, v0, Landroid/hardware/biometrics/fingerprint/PointerContext;->isAod:Z

    .line 318
    check-cast p0, Lcom/android/server/biometrics/sensors/fingerprint/Udfps;

    .line 319
    invoke-interface {p0, v0}, Lcom/android/server/biometrics/sensors/fingerprint/Udfps;->onPointerDown(Landroid/hardware/biometrics/fingerprint/PointerContext;)V

    .line 320
    const/4 v0, 0x2

    invoke-interface {p0, v0}, Lcom/android/server/biometrics/sensors/fingerprint/Udfps;->onUdfpsUiEvent(I)V
    :try_end_5
    .catchall {:try_start_5 .. :try_end_5} :catchall_1

    .line 323
    goto :goto_5

    .line 293
    :catchall_0
    move-exception p0

    :try_start_6
    monitor-exit v1
    :try_end_6
    .catchall {:try_start_6 .. :try_end_6} :catchall_0

    :try_start_7
    throw p0
    :try_end_7
    .catchall {:try_start_7 .. :try_end_7} :catchall_1

    .line 321
    :catchall_1
    move-exception p0

    .line 322
    const-string v0, "A52sxqUdfps"

    const-string v1, "onHalPointerDown failed"

    invoke-static {v0, v1, p0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    .line 324
    :goto_5
    return-void
.end method

.method public static onHalPointerUp(Lcom/android/server/biometrics/sensors/BaseClientMonitor;)V
    .locals 3

    .line 328
    :try_start_0
    instance-of v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/Udfps;

    if-eqz v0, :cond_0

    .line 329
    new-instance v0, Landroid/hardware/biometrics/fingerprint/PointerContext;

    invoke-direct {v0}, Landroid/hardware/biometrics/fingerprint/PointerContext;-><init>()V

    .line 330
    const/4 v1, 0x0

    iput v1, v0, Landroid/hardware/biometrics/fingerprint/PointerContext;->pointerId:I

    .line 331
    sget v2, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sCx:F

    iput v2, v0, Landroid/hardware/biometrics/fingerprint/PointerContext;->x:F

    .line 332
    sget v2, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sCy:F

    iput v2, v0, Landroid/hardware/biometrics/fingerprint/PointerContext;->y:F

    .line 333
    const/4 v2, 0x0

    iput v2, v0, Landroid/hardware/biometrics/fingerprint/PointerContext;->minor:F

    .line 334
    iput v2, v0, Landroid/hardware/biometrics/fingerprint/PointerContext;->major:F

    .line 335
    iput-boolean v1, v0, Landroid/hardware/biometrics/fingerprint/PointerContext;->isAod:Z

    .line 336
    move-object v1, p0

    check-cast v1, Lcom/android/server/biometrics/sensors/fingerprint/Udfps;

    invoke-interface {v1, v0}, Lcom/android/server/biometrics/sensors/fingerprint/Udfps;->onPointerUp(Landroid/hardware/biometrics/fingerprint/PointerContext;)V

    .line 338
    :cond_0
    invoke-static {p0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->isEnrollClient(Lcom/android/server/biometrics/sensors/BaseClientMonitor;)Z

    move-result p0

    if-eqz p0, :cond_1

    .line 339
    return-void

    .line 341
    :cond_1
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->hideIllumination()V
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_0

    .line 344
    goto :goto_0

    .line 342
    :catchall_0
    move-exception p0

    .line 343
    const-string v0, "A52sxqUdfps"

    const-string v1, "onHalPointerUp failed"

    invoke-static {v0, v1, p0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    .line 345
    :goto_0
    return-void
.end method

.method private postDispatch(Z)V
    .locals 3

    .line 405
    sget-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sHandler:Landroid/os/Handler;

    if-eqz v0, :cond_0

    sget-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sHandler:Landroid/os/Handler;

    goto :goto_0

    :cond_0
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mHandler:Landroid/os/Handler;

    .line 406
    :goto_0
    if-nez v0, :cond_1

    .line 407
    return-void

    .line 409
    :cond_1
    iget-object v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mExt:Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;

    .line 410
    new-instance v2, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper$1;

    invoke-direct {v2, p0, p1, v1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper$1;-><init>(Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;ZLcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;)V

    invoke-virtual {v0, v2}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z

    .line 423
    return-void
.end method

.method static readActualMaskBrightness()I
    .locals 2

    .line 102
    const-string v0, "/sys/class/lcd/panel/actual_mask_brightness"

    const/4 v1, 0x0

    invoke-static {v0, v1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->readIntFile(Ljava/lang/String;I)I

    move-result v0

    return v0
.end method

.method private static readIntFile(Ljava/lang/String;I)I
    .locals 4

    .line 80
    nop

    .line 82
    const/4 v0, 0x0

    :try_start_0
    new-instance v1, Ljava/io/File;

    invoke-direct {v1, p0}, Ljava/io/File;-><init>(Ljava/lang/String;)V

    .line 83
    invoke-virtual {v1}, Ljava/io/File;->exists()Z

    move-result p0

    if-nez p0, :cond_0

    .line 84
    nop

    .line 94
    nop

    .line 84
    return p1

    .line 86
    :cond_0
    new-instance p0, Ljava/io/FileInputStream;

    invoke-direct {p0, v1}, Ljava/io/FileInputStream;-><init>(Ljava/io/File;)V
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_3

    .line 87
    const/16 v0, 0x20

    :try_start_1
    new-array v0, v0, [B

    .line 88
    invoke-virtual {p0, v0}, Ljava/io/FileInputStream;->read([B)I

    move-result v1

    .line 89
    if-lez v1, :cond_1

    .line 90
    new-instance v2, Ljava/lang/String;

    const/4 v3, 0x0

    invoke-direct {v2, v0, v3, v1}, Ljava/lang/String;-><init>([BII)V

    invoke-virtual {v2}, Ljava/lang/String;->trim()Ljava/lang/String;

    move-result-object v0

    invoke-static {v0}, Ljava/lang/Integer;->parseInt(Ljava/lang/String;)I

    move-result p1
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_2

    .line 94
    nop

    .line 95
    :try_start_2
    invoke-virtual {p0}, Ljava/io/FileInputStream;->close()V
    :try_end_2
    .catchall {:try_start_2 .. :try_end_2} :catchall_0

    goto :goto_0

    :catchall_0
    move-exception p0

    .line 90
    :goto_0
    return p1

    .line 94
    :cond_1
    nop

    .line 95
    :try_start_3
    invoke-virtual {p0}, Ljava/io/FileInputStream;->close()V

    goto :goto_2

    :catchall_1
    move-exception p0

    goto :goto_2

    .line 92
    :catchall_2
    move-exception v0

    move-object v0, p0

    goto :goto_1

    :catchall_3
    move-exception p0

    .line 94
    :goto_1
    if-eqz v0, :cond_2

    .line 95
    invoke-virtual {v0}, Ljava/io/FileInputStream;->close()V
    :try_end_3
    .catchall {:try_start_3 .. :try_end_3} :catchall_1

    .line 98
    :cond_2
    :goto_2
    return p1
.end method

.method static showIllumination(Z)V
    .locals 13

    .line 137
    sget-object v1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLock:Ljava/lang/Object;

    monitor-enter v1

    .line 139
    :try_start_0
    sget-boolean v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLit:Z

    if-eqz v0, :cond_0

    sget-boolean v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLitEnroll:Z

    if-ne v0, p0, :cond_0

    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->readActualMaskBrightness()I

    move-result v0
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_8

    if-lez v0, :cond_0

    .line 140
    :try_start_1
    monitor-exit v1
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_9

    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->hideFpIcon()V

    return-void

    .line 142
    :cond_0
    :try_start_2
    sget-boolean v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLit:Z

    if-eqz v0, :cond_1

    .line 143
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->hideIlluminationLocked()V
    :try_end_2
    .catchall {:try_start_2 .. :try_end_2} :catchall_8

    .line 145
    :cond_1
    nop

    .line 146
    nop

    .line 147
    nop

    .line 148
    nop

    .line 150
    const/4 v5, 0x2

    const-wide v6, 0x400000933L

    const/4 v8, 0x0

    const/16 v2, 0xee

    const/16 v3, 0xee

    const/4 v4, 0x1

    :try_start_3
    invoke-static/range {v2 .. v7}, Landroid/media/ImageReader;->newInstance(IIIIJ)Landroid/media/ImageReader;

    move-result-object v2
    :try_end_3
    .catchall {:try_start_3 .. :try_end_3} :catchall_3

    .line 152
    :try_start_4
    invoke-virtual {v2}, Landroid/media/ImageReader;->getSurface()Landroid/view/Surface;

    move-result-object v0

    invoke-virtual {v0, v8}, Landroid/view/Surface;->lockCanvas(Landroid/graphics/Rect;)Landroid/graphics/Canvas;

    move-result-object v0

    .line 153
    sget-object v3, Landroid/graphics/PorterDuff$Mode;->CLEAR:Landroid/graphics/PorterDuff$Mode;

    const/4 v4, 0x0

    invoke-virtual {v0, v4, v3}, Landroid/graphics/Canvas;->drawColor(ILandroid/graphics/PorterDuff$Mode;)V

    .line 154
    new-instance v3, Landroid/graphics/Paint;

    const/4 v5, 0x1

    invoke-direct {v3, v5}, Landroid/graphics/Paint;-><init>(I)V

    .line 155
    const/4 v6, -0x1

    invoke-virtual {v3, v6}, Landroid/graphics/Paint;->setColor(I)V

    .line 156
    const/high16 v6, 0x42ee0000    # 119.0f

    if-eqz p0, :cond_2

    move v7, v6

    goto :goto_0

    :cond_2
    const/high16 v7, 0x42a00000    # 80.0f

    :goto_0
    invoke-virtual {v0, v6, v6, v7, v3}, Landroid/graphics/Canvas;->drawCircle(FFFLandroid/graphics/Paint;)V

    .line 157
    invoke-virtual {v2}, Landroid/media/ImageReader;->getSurface()Landroid/view/Surface;

    move-result-object v3

    invoke-virtual {v3, v0}, Landroid/view/Surface;->unlockCanvasAndPost(Landroid/graphics/Canvas;)V
    :try_end_4
    .catchall {:try_start_4 .. :try_end_4} :catchall_2

    .line 158
    move v3, v4

    move-object v6, v8

    :goto_1
    const/16 v0, 0x32

    if-ge v3, v0, :cond_4

    if-nez v6, :cond_4

    .line 159
    :try_start_5
    invoke-virtual {v2}, Landroid/media/ImageReader;->acquireLatestImage()Landroid/media/Image;

    move-result-object v6
    :try_end_5
    .catchall {:try_start_5 .. :try_end_5} :catchall_1

    .line 160
    if-nez v6, :cond_3

    .line 161
    const-wide/16 v9, 0xa

    :try_start_6
    invoke-static {v9, v10}, Ljava/lang/Thread;->sleep(J)V
    :try_end_6
    .catch Ljava/lang/InterruptedException; {:try_start_6 .. :try_end_6} :catch_0
    .catchall {:try_start_6 .. :try_end_6} :catchall_1

    goto :goto_2

    :catch_0
    move-exception v0

    .line 158
    :cond_3
    :goto_2
    add-int/lit8 v3, v3, 0x1

    goto :goto_1

    .line 164
    :cond_4
    if-nez v6, :cond_5

    .line 165
    :try_start_7
    const-string p0, "A52sxqUdfps"

    const-string v0, "showIllumination: no illumination buffer"

    invoke-static {p0, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;)I
    :try_end_7
    .catchall {:try_start_7 .. :try_end_7} :catchall_1

    :try_start_a52_r0
    invoke-virtual {v2}, Landroid/media/ImageReader;->close()V
    :try_end_a52_r0
    .catch Ljava/lang/Throwable; {:try_start_a52_r0 .. :try_end_a52_r0} :catchall_a52_r0

    goto :goto_a52_r0

    :catchall_a52_r0
    move-exception v0

    :goto_a52_r0
    .line 166
    :try_start_8
    monitor-exit v1
    :try_end_8
    .catchall {:try_start_8 .. :try_end_8} :catchall_9

    return-void

    .line 168
    :cond_5
    :try_start_9
    invoke-virtual {v6}, Landroid/media/Image;->getHardwareBuffer()Landroid/hardware/HardwareBuffer;

    move-result-object v0

    .line 169
    if-nez v0, :cond_6

    .line 170
    const-string p0, "A52sxqUdfps"

    const-string v0, "showIllumination: null HardwareBuffer"

    invoke-static {p0, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;)I
    :try_end_9
    .catchall {:try_start_9 .. :try_end_9} :catchall_1

    :try_start_a52_i1
    invoke-virtual {v6}, Landroid/media/Image;->close()V
    :try_end_a52_i1
    .catch Ljava/lang/Throwable; {:try_start_a52_i1 .. :try_end_a52_i1} :catchall_a52_i1

    goto :goto_a52_i1

    :catchall_a52_i1
    move-exception v0

    :goto_a52_i1
    :try_start_a52_r1
    invoke-virtual {v2}, Landroid/media/ImageReader;->close()V
    :try_end_a52_r1
    .catch Ljava/lang/Throwable; {:try_start_a52_r1 .. :try_end_a52_r1} :catchall_a52_r1

    goto :goto_a52_r1

    :catchall_a52_r1
    move-exception v0

    :goto_a52_r1
    .line 171
    :try_start_a
    monitor-exit v1
    :try_end_a
    .catchall {:try_start_a .. :try_end_a} :catchall_9

    return-void

    .line 173
    :cond_6
    const/4 v3, 0x0

    .line 177
    :try_start_c
    new-instance v7, Landroid/view/SurfaceControl$Builder;

    invoke-direct {v7}, Landroid/view/SurfaceControl$Builder;-><init>()V

    const-string v9, "A52sOpticalSpot"

    .line 178
    invoke-virtual {v7, v9}, Landroid/view/SurfaceControl$Builder;->setName(Ljava/lang/String;)Landroid/view/SurfaceControl$Builder;

    move-result-object v7

    .line 179
    const/16 v9, 0xee

    invoke-virtual {v7, v9, v9}, Landroid/view/SurfaceControl$Builder;->setBufferSize(II)Landroid/view/SurfaceControl$Builder;

    move-result-object v7

    .line 180
    invoke-virtual {v7, v5}, Landroid/view/SurfaceControl$Builder;->setFormat(I)Landroid/view/SurfaceControl$Builder;

    move-result-object v7

    .line 181
    invoke-virtual {v7}, Landroid/view/SurfaceControl$Builder;->build()Landroid/view/SurfaceControl;

    move-result-object v8

    .line 182
    const/4 v7, 0x0

    new-instance v9, Landroid/view/SurfaceControl$Transaction;

    invoke-direct {v9}, Landroid/view/SurfaceControl$Transaction;-><init>()V

    .line 190
    invoke-virtual {v9, v8, v0}, Landroid/view/SurfaceControl$Transaction;->setBuffer(Landroid/view/SurfaceControl;Landroid/hardware/HardwareBuffer;)Landroid/view/SurfaceControl$Transaction;

    .line 191
    invoke-virtual {v9, v8, v4}, Landroid/view/SurfaceControl$Transaction;->setLayerStack(Landroid/view/SurfaceControl;I)Landroid/view/SurfaceControl$Transaction;

    .line 192
    const v4, 0x7fffffff

    invoke-virtual {v9, v8, v4}, Landroid/view/SurfaceControl$Transaction;->setLayer(Landroid/view/SurfaceControl;I)Landroid/view/SurfaceControl$Transaction;

    .line 193
    const v4, 0x43d28000    # 421.0f

    const v10, 0x44fc4000    # 2018.0f

    invoke-virtual {v9, v8, v4, v10}, Landroid/view/SurfaceControl$Transaction;->setPosition(Landroid/view/SurfaceControl;FF)Landroid/view/SurfaceControl$Transaction;

    .line 194
    invoke-virtual {v9, v8}, Landroid/view/SurfaceControl$Transaction;->show(Landroid/view/SurfaceControl;)Landroid/view/SurfaceControl$Transaction;

    .line 195
    invoke-virtual {v9}, Landroid/view/SurfaceControl$Transaction;->apply()V

    # The Samsung SDE never self-arms the FOD mask from the plane: without
    # an explicit mask_brightness write, actual_mask_brightness stays 0 and
    # every capture is dark (BAD_QUALITY 39 on the final enrollment tap).
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->writeMaskEnrollValue()V

    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->hideFpIcon()V

    .line 196
    invoke-virtual {v9}, Landroid/view/SurfaceControl$Transaction;->close()V

    .line 197
    sput-object v2, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sReader:Landroid/media/ImageReader;

    .line 198
    sput-object v6, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sImage:Landroid/media/Image;

    .line 199
    sput-object v8, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sSpotSc:Landroid/view/SurfaceControl;

    .line 200
    sput-object v3, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sDimSc:Landroid/view/SurfaceControl;

    .line 201
    sput-boolean v5, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLit:Z

    .line 202
    sput-boolean p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLitEnroll:Z

    .line 203
    const-string v4, "A52sxqUdfps"

    new-instance v5, Ljava/lang/StringBuilder;

    invoke-direct {v5}, Ljava/lang/StringBuilder;-><init>()V

    const-string v9, "showIllumination isEnroll="

    invoke-virtual {v5, v9}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v5

    invoke-virtual {v5, p0}, Ljava/lang/StringBuilder;->append(Z)Ljava/lang/StringBuilder;

    move-result-object p0

    const-string v5, " dimAlpha="

    invoke-virtual {p0, v5}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object p0

    invoke-virtual {p0, v7}, Ljava/lang/StringBuilder;->append(F)Ljava/lang/StringBuilder;

    move-result-object p0

    const-string v5, " usage=0x"

    invoke-virtual {p0, v5}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object p0

    .line 204
    invoke-virtual {v0}, Landroid/hardware/HardwareBuffer;->getUsage()J

    move-result-wide v9

    :try_start_a52_hb
    invoke-virtual {v0}, Landroid/hardware/HardwareBuffer;->close()V
    :try_end_a52_hb
    .catch Ljava/lang/Throwable; {:try_start_a52_hb .. :try_end_a52_hb} :catchall_a52_hb

    goto :goto_a52_hb

    :catchall_a52_hb
    move-exception v0

    :goto_a52_hb
    invoke-static {v9, v10}, Ljava/lang/Long;->toHexString(J)Ljava/lang/String;

    move-result-object v0

    invoke-virtual {p0, v0}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object p0

    invoke-virtual {p0}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object p0

    .line 203
    invoke-static {v4, p0}, Landroid/util/Slog;->i(Ljava/lang/String;Ljava/lang/String;)I
    :try_end_c
    .catchall {:try_start_c .. :try_end_c} :catchall_0

    .line 219
    goto :goto_8

    .line 205
    :catchall_0
    move-exception v0

    move-object p0, v0

    goto :goto_4

    :catchall_1
    move-exception v0

    move-object p0, v0

    move-object v3, v8

    goto :goto_4

    :catchall_2
    move-exception v0

    move-object p0, v0

    move-object v3, v8

    goto :goto_3

    :catchall_3
    move-exception v0

    move-object p0, v0

    move-object v2, v8

    move-object v3, v2

    :goto_3
    move-object v6, v3

    .line 206
    :goto_4
    :try_start_d
    const-string v0, "A52sxqUdfps"

    const-string v4, "showIllumination failed"

    invoke-static {v0, v4, p0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I
    :try_end_d
    .catchall {:try_start_d .. :try_end_d} :catchall_8

    .line 207
    if-eqz v8, :cond_7

    .line 208
    :try_start_e
    invoke-virtual {v8}, Landroid/view/SurfaceControl;->release()V
    :try_end_e
    .catchall {:try_start_e .. :try_end_e} :catchall_4

    goto :goto_5

    :catchall_4
    move-exception v0

    .line 210
    :cond_7
    :goto_5
    if-eqz v3, :cond_8

    .line 211
    :try_start_f
    invoke-virtual {v3}, Landroid/view/SurfaceControl;->release()V
    :try_end_f
    .catchall {:try_start_f .. :try_end_f} :catchall_5

    goto :goto_6

    :catchall_5
    move-exception v0

    .line 213
    :cond_8
    :goto_6
    if-eqz v6, :cond_9

    .line 214
    :try_start_10
    invoke-virtual {v6}, Landroid/media/Image;->close()V
    :try_end_10
    .catchall {:try_start_10 .. :try_end_10} :catchall_6

    goto :goto_7

    :catchall_6
    move-exception v0

    .line 216
    :cond_9
    :goto_7
    if-eqz v2, :cond_a

    .line 217
    :try_start_11
    invoke-virtual {v2}, Landroid/media/ImageReader;->close()V
    :try_end_11
    .catchall {:try_start_11 .. :try_end_11} :catchall_7

    goto :goto_8

    :catchall_7
    move-exception v0

    .line 222
    :cond_a
    :goto_8
    goto :goto_9

    .line 220
    :catchall_8
    move-exception v0

    move-object p0, v0

    .line 221
    :try_start_12
    const-string v0, "A52sxqUdfps"

    const-string v2, "showIllumination outer"

    invoke-static {v0, v2, p0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    .line 223
    :goto_9
    monitor-exit v1

    .line 224
    return-void

    .line 223
    :catchall_9
    move-exception v0

    move-object p0, v0

    monitor-exit v1
    :try_end_12
    .catchall {:try_start_12 .. :try_end_12} :catchall_9

    throw p0


.end method

.method private static writeMaskBrightnessZero()V
    .locals 3

    .line 106
    nop

    .line 108
    const/4 v0, 0x0

    :try_start_0
    new-instance v1, Ljava/io/FileOutputStream;

    const-string v2, "/sys/class/lcd/panel/mask_brightness"

    invoke-direct {v1, v2}, Ljava/io/FileOutputStream;-><init>(Ljava/lang/String;)V
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_2

    .line 109
    :try_start_1
    const-string v0, "0"

    invoke-virtual {v0}, Ljava/lang/String;->getBytes()[B

    move-result-object v0

    invoke-virtual {v1, v0}, Ljava/io/FileOutputStream;->write([B)V
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_1

    .line 112
    nop

    .line 113
    :try_start_2
    invoke-virtual {v1}, Ljava/io/FileOutputStream;->close()V

    goto :goto_1

    :catchall_0
    move-exception v0

    goto :goto_1

    .line 110
    :catchall_1
    move-exception v0

    move-object v0, v1

    goto :goto_0

    :catchall_2
    move-exception v1

    .line 112
    :goto_0
    if-eqz v0, :cond_0

    .line 113
    invoke-virtual {v0}, Ljava/io/FileOutputStream;->close()V
    :try_end_2
    .catchall {:try_start_2 .. :try_end_2} :catchall_0

    .line 116
    :cond_0
    :goto_1
    return-void
.end method

.method private static writeMaskEnrollValue()V
    .locals 3

    .line 300
    :try_start_0
    new-instance v0, Ljava/io/FileOutputStream;

    const-string v1, "/sys/class/lcd/panel/mask_brightness"

    invoke-direct {v0, v1}, Ljava/io/FileOutputStream;-><init>(Ljava/lang/String;)V

    invoke-virtual {v0}, Ljava/io/FileOutputStream;->flush()V

    const-string v1, "331"

    invoke-virtual {v1}, Ljava/lang/String;->getBytes()[B

    move-result-object v1

    invoke-virtual {v0, v1}, Ljava/io/FileOutputStream;->write([B)V

    invoke-virtual {v0}, Ljava/io/FileOutputStream;->flush()V

    invoke-virtual {v0}, Ljava/io/FileOutputStream;->close()V
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catch_0

    return-void

    :catch_0
    move-exception v0

    const-string v1, "A52sxqUdfps"

    const-string v2, "writeMaskEnrollValue failed"

    invoke-static {v1, v2, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    return-void
.end method



# virtual methods
.method public onPointerEvent(Landroid/view/MotionEvent;)V
    .locals 9

    .line 427
    :try_start_0
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    if-eqz v0, :cond_0

    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mScheduler:Lcom/android/server/biometrics/sensors/BiometricScheduler;

    invoke-virtual {v0}, Lcom/android/server/biometrics/sensors/BiometricScheduler;->getCurrentClient()Lcom/android/server/biometrics/sensors/BaseClientMonitor;

    move-result-object v0

    goto :goto_0

    :cond_0
    const/4 v0, 0x0

    .line 428
    :goto_0
    instance-of v0, v0, Lcom/android/server/biometrics/sensors/AcquisitionClient;

    const/4 v1, 0x0

    if-nez v0, :cond_3

    .line 429
    iget-boolean p1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mTouching:Z

    .line 431
    sget-object v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLock:Ljava/lang/Object;

    monitor-enter v0
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_1

    .line 432
    :try_start_1
    sget-boolean v2, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sLit:Z

    .line 433
    monitor-exit v0
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_0

    .line 434
    if-nez p1, :cond_1

    if-eqz v2, :cond_2

    .line 435
    :cond_1
    :try_start_2
    iput-boolean v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mTouching:Z

    .line 436
    invoke-static {}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->forceCleanup()V

    .line 437
    if-eqz p1, :cond_2

    .line 438
    invoke-direct {p0, v1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->postDispatch(Z)V
    :try_end_2
    .catchall {:try_start_2 .. :try_end_2} :catchall_1

    .line 441
    :cond_2
    return-void

    .line 433
    :catchall_0
    move-exception p1

    :try_start_3
    monitor-exit v0
    :try_end_3
    .catchall {:try_start_3 .. :try_end_3} :catchall_0

    :try_start_4
    throw p1

    .line 443
    :cond_3
    invoke-virtual {p1}, Landroid/view/MotionEvent;->getActionMasked()I

    move-result v0

    .line 444
    nop

    .line 445
    const/4 v2, 0x1

    if-eq v0, v2, :cond_a

    const/4 v3, 0x3

    if-ne v0, v3, :cond_4

    goto :goto_5

    .line 448
    :cond_4
    iget-boolean v3, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mTouching:Z

    if-eqz v3, :cond_5

    sget v3, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sReleaseRadiusSq:F

    goto :goto_1

    :cond_5
    sget v3, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sHitRadiusSq:F

    .line 449
    :goto_1
    const/4 v4, 0x6

    if-ne v0, v4, :cond_6

    invoke-virtual {p1}, Landroid/view/MotionEvent;->getActionIndex()I

    move-result v0

    goto :goto_2

    :cond_6
    const/4 v0, -0x1

    .line 450
    :goto_2
    invoke-virtual {p1}, Landroid/view/MotionEvent;->getPointerCount()I

    move-result v4

    .line 451
    move v5, v1

    :goto_3
    if-ge v5, v4, :cond_9

    .line 452
    if-ne v5, v0, :cond_7

    .line 453
    goto :goto_4

    .line 455
    :cond_7
    invoke-virtual {p1, v5}, Landroid/view/MotionEvent;->getX(I)F

    move-result v6

    sget v7, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sCx:F

    sub-float/2addr v6, v7

    .line 456
    invoke-virtual {p1, v5}, Landroid/view/MotionEvent;->getY(I)F

    move-result v7

    sget v8, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->sCy:F

    sub-float/2addr v7, v8

    .line 457
    mul-float/2addr v6, v6

    mul-float/2addr v7, v7

    add-float/2addr v6, v7

    cmpg-float v6, v6, v3

    if-gtz v6, :cond_8

    .line 458
    nop

    .line 459
    move p1, v2

    goto :goto_6

    .line 451
    :cond_8
    :goto_4
    add-int/lit8 v5, v5, 0x1

    goto :goto_3

    :cond_9
    move p1, v1

    goto :goto_6

    .line 446
    :cond_a
    :goto_5
    move p1, v1

    .line 463
    :goto_6
    if-eqz p1, :cond_b

    iget-boolean v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mTouching:Z

    if-nez v0, :cond_b

    .line 464
    iput-boolean v2, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mTouching:Z

    .line 465
    invoke-direct {p0, v2}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->postDispatch(Z)V

    goto :goto_7

    .line 466
    :cond_b
    if-nez p1, :cond_c

    iget-boolean p1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mTouching:Z

    if-eqz p1, :cond_c

    .line 467
    iput-boolean v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->mTouching:Z

    .line 468
    invoke-direct {p0, v1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->postDispatch(Z)V
    :try_end_4
    .catchall {:try_start_4 .. :try_end_4} :catchall_1

    .line 472
    :cond_c
    :goto_7
    goto :goto_8

    .line 470
    :catchall_1
    move-exception p1

    .line 471
    const-string v0, "A52sxqUdfps"

    const-string v1, "onPointerEvent failed"

    invoke-static {v0, v1, p1}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    .line 473
    :goto_8
    return-void
.end method

.method static hideFpIcon()V
    .locals 2

    const/4 v0, 0x0

    invoke-static {v0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->setFpIconAlpha(F)V

    :try_start_hf_sleep
    const-wide/16 v0, 0x19

    invoke-static {v0, v1}, Ljava/lang/Thread;->sleep(J)V
    :try_end_hf_sleep
    .catch Ljava/lang/Throwable; {:try_start_hf_sleep .. :try_end_hf_sleep} :catch_hf_sleep

    :catch_hf_sleep
    return-void
.end method

.method static restoreFpIcon()V
    .locals 1

    const/high16 v0, 0x3f800000    # 1.0f

    invoke-static {v0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->setFpIconAlpha(F)V

    return-void
.end method

.method private static setFpIconAlpha(F)V
    .locals 9

    :try_start_fi
    const-string v0, "window"

    invoke-static {v0}, Landroid/os/ServiceManager;->getService(Ljava/lang/String;)Landroid/os/IBinder;

    move-result-object v0

    if-eqz v0, :ret_fi

    const-string v1, "com.android.server.wm.WindowManagerService"

    invoke-static {v1}, Ljava/lang/Class;->forName(Ljava/lang/String;)Ljava/lang/Class;

    move-result-object v1

    const-string v2, "mWindowMap"

    invoke-virtual {v1, v2}, Ljava/lang/Class;->getDeclaredField(Ljava/lang/String;)Ljava/lang/reflect/Field;

    move-result-object v2

    const/4 v3, 0x1

    invoke-virtual {v2, v3}, Ljava/lang/reflect/Field;->setAccessible(Z)V

    invoke-virtual {v2, v0}, Ljava/lang/reflect/Field;->get(Ljava/lang/Object;)Ljava/lang/Object;

    move-result-object v1

    check-cast v1, Ljava/util/Map;

    new-instance v2, Ljava/util/ArrayList;

    invoke-interface {v1}, Ljava/util/Map;->values()Ljava/util/Collection;

    move-result-object v3

    invoke-direct {v2, v3}, Ljava/util/ArrayList;-><init>(Ljava/util/Collection;)V

    invoke-virtual {v2}, Ljava/util/ArrayList;->iterator()Ljava/util/Iterator;

    move-result-object v2

    const/4 v4, 0x0

    :loop_fi
    invoke-interface {v2}, Ljava/util/Iterator;->hasNext()Z

    move-result v3

    if-eqz v3, :done_fi

    invoke-interface {v2}, Ljava/util/Iterator;->next()Ljava/lang/Object;

    move-result-object v3

    invoke-virtual {v3}, Ljava/lang/Object;->toString()Ljava/lang/String;

    move-result-object v5

    const-string v6, " OnScreenFingerprint"

    invoke-virtual {v5, v6}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z

    move-result v5

    if-eqz v5, :loop_fi

    invoke-virtual {v3}, Ljava/lang/Object;->getClass()Ljava/lang/Class;

    move-result-object v5

    const-string v6, "getSurfaceControl"

    const/4 v7, 0x0

    new-array v8, v7, [Ljava/lang/Class;

    invoke-virtual {v5, v6, v8}, Ljava/lang/Class;->getMethod(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;

    move-result-object v5

    new-array v8, v7, [Ljava/lang/Object;

    invoke-virtual {v5, v3, v8}, Ljava/lang/reflect/Method;->invoke(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;

    move-result-object v5

    if-eqz v5, :loop_fi

    check-cast v5, Landroid/view/SurfaceControl;

    new-instance v6, Landroid/view/SurfaceControl$Transaction;

    invoke-direct {v6}, Landroid/view/SurfaceControl$Transaction;-><init>()V

    invoke-virtual {v6, v5, p0}, Landroid/view/SurfaceControl$Transaction;->setAlpha(Landroid/view/SurfaceControl;F)Landroid/view/SurfaceControl$Transaction;

    invoke-virtual {v6}, Landroid/view/SurfaceControl$Transaction;->apply()V

    invoke-virtual {v6}, Landroid/view/SurfaceControl$Transaction;->close()V

    add-int/lit8 v4, v4, 0x1

    goto :loop_fi

    :done_fi
    new-instance v0, Ljava/lang/StringBuilder;

    invoke-direct {v0}, Ljava/lang/StringBuilder;-><init>()V

    const-string v1, "fp icon alpha="

    invoke-virtual {v0, v1}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    invoke-virtual {v0, p0}, Ljava/lang/StringBuilder;->append(F)Ljava/lang/StringBuilder;

    const-string v1, " windows="

    invoke-virtual {v0, v1}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    invoke-virtual {v0, v4}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    invoke-virtual {v0}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object v0

    const-string v1, "A52sxqUdfps"

    invoke-static {v1, v0}, Landroid/util/Slog;->d(Ljava/lang/String;Ljava/lang/String;)I
    :try_end_fi
    .catch Ljava/lang/Throwable; {:try_start_fi .. :try_end_fi} :catch_fi

    :ret_fi
    return-void

    :catch_fi
    move-exception v0

    const-string v1, "A52sxqUdfps"

    const-string v2, "setFpIconAlpha failed"

    invoke-static {v1, v2, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    return-void
.end method

.method public static onEnrollStart()V
    .locals 3

    :try_start_es
    new-instance v0, Ljava/io/File;

    const-string v1, "/sys/class/lcd/panel/mask_brightness"

    invoke-direct {v0, v1}, Ljava/io/File;-><init>(Ljava/lang/String;)V

    invoke-virtual {v0}, Ljava/io/File;->exists()Z

    move-result v0

    if-nez v0, :cond_es_go

    return-void

    :cond_es_go
    const/4 v0, 0x1

    invoke-static {v0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->showIllumination(Z)V
    :try_end_es
    .catch Ljava/lang/Throwable; {:try_start_es .. :try_end_es} :catch_es

    return-void

    :catch_es
    move-exception v0

    const-string v1, "A52sxqUdfps"

    const-string v2, "onEnrollStart failed"

    invoke-static {v1, v2, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    return-void
.end method
"""

# Anonymous Runnable used by postDispatch() to hop touch dispatch onto the
# biometrics handler thread.
_A52SXQ_UDFPS_HELPER_RUNNABLE_SMALI = r""".class Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper$1;
.super Ljava/lang/Object;
.source "A52sxqUdfpsHelper.java"

# interfaces
.implements Ljava/lang/Runnable;


# annotations
.annotation system Ldalvik/annotation/EnclosingMethod;
    value = Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;->postDispatch(Z)V
.end annotation

.annotation system Ldalvik/annotation/InnerClass;
    accessFlags = 0x0
    name = null
.end annotation


# instance fields
.field final synthetic this$0:Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;

.field final synthetic val$down:Z

.field final synthetic val$ext:Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;


# direct methods
.method constructor <init>(Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;ZLcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;)V
    .locals 0
    .annotation system Ldalvik/annotation/MethodParameters;
        accessFlags = {
            0x8010,
            0x1010,
            0x1010
        }
        names = {
            null,
            null,
            null
        }
    .end annotation

    .annotation system Ldalvik/annotation/Signature;
        value = {
            "()V"
        }
    .end annotation

    .line 410
    iput-boolean p2, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper$1;->val$down:Z

    iput-object p3, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper$1;->val$ext:Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;

    iput-object p1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper$1;->this$0:Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;

    invoke-direct {p0}, Ljava/lang/Object;-><init>()V

    return-void
.end method


# virtual methods
.method public run()V
    .locals 2

    .line 413
    :try_start_0
    const-string v0, "A52sxqUdfps"

    iget-boolean v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper$1;->val$down:Z

    if-eqz v1, :cond_0

    const-string v1, "dispatchTouchDown"

    goto :goto_0

    :cond_0
    const-string v1, "dispatchTouchUp"

    :goto_0
    invoke-static {v0, v1}, Landroid/util/Slog;->d(Ljava/lang/String;Ljava/lang/String;)I

    .line 414
    iget-boolean v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper$1;->val$down:Z
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_0

    .line 417
    iget-object v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper$1;->val$ext:Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;

    .line 414
    if-eqz v0, :cond_1

    .line 415
    :try_start_1
    invoke-virtual {v1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;->dispatchTouchDown()V

    goto :goto_1

    .line 417
    :cond_1
    invoke-virtual {v1}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintServiceProviderExtImpl;->dispatchTouchUp()V
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_0

    .line 420
    :goto_1
    goto :goto_2

    .line 419
    :catchall_0
    move-exception v0

    .line 421
    :goto_2
    return-void
.end method
"""


_A52SXQ_UDFPS_HELPER_CLS = "Lcom/android/server/biometrics/sensors/fingerprint/aidl/A52sxqUdfpsHelper;"
_A52SXQ_FP_PROVIDER_CLS = (
    "Lcom/android/server/biometrics/sensors/fingerprint/aidl/"
    "FingerprintServiceProviderExtImpl;"
)


def _inject_after_method_locals(
    text: str, signature: str, injection: str, min_locals: int = 0
):
    method_re = re.compile(
        r"(\.method public "
        + re.escape(signature)
        + r"\n    \.locals )(\d+)(\n)"
    )
    match = method_re.search(text)
    if not match:
        return text, False
    insertion_point = match.end(3)
    prefix = text[:insertion_point]
    if min_locals and int(match.group(2)) < min_locals:
        prefix = text[: match.start(2)] + str(min_locals) + match.group(3)
    new_text = prefix + injection + text[insertion_point:]
    return new_text, True


def _patch_a52sxq_udfps_bridge(out_dir: str) -> bool:
    provider = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "biometrics",
            "sensors",
            "fingerprint",
            "aidl",
            "FingerprintServiceProviderExtImpl.smali",
        ),
    )
    udfps_helper = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "biometrics",
            "sensors",
            "fingerprint",
            "UdfpsHelperExtImpl.smali",
        ),
    )
    if not provider or not udfps_helper:
        return False

    changed = False
    aidl_dir = os.path.dirname(provider)
    for filename, content in (
        ("A52sxqUdfpsHelper.smali", _A52SXQ_UDFPS_HELPER_SMALI),
        (
            "A52sxqUdfpsHelper$1.smali",
            _A52SXQ_UDFPS_HELPER_RUNNABLE_SMALI,
        ),
    ):
        target = os.path.join(aidl_dir, filename)
        existing = None
        if os.path.isfile(target):
            with open(target, "r") as f:
                existing = f.read()
        if existing != content:
            with open(target, "w") as f:
                f.write(content)
            changed = True

    cls = _A52SXQ_FP_PROVIDER_CLS
    helper = _A52SXQ_UDFPS_HELPER_CLS
    entry_injection = (
        f"\n    iget-object v0, p0, {cls}->mContext:Landroid/content/Context;\n"
        f"\n    iget-object v1, p0, {cls}->mHandler:Landroid/os/Handler;\n"
        f"\n    iget-object v2, p0, {cls}->mScheduler:"
        "Lcom/android/server/biometrics/sensors/BiometricScheduler;\n"
        f"\n    invoke-static {{p0, v0, v1, v2}}, {helper}->ensureRegistered("
        f"{cls}Landroid/content/Context;Landroid/os/Handler;"
        "Lcom/android/server/biometrics/sensors/BiometricScheduler;)V\n"
    )

    with open(provider, "r") as f:
        text = f.read()
    # onSystemReady() is skipped when the fingerprint provider is not up yet
    # (seen after a system_server restart), and FingerprintServiceExtImpl
    # returns before the provider's authPreOperation() for keyguard clients.
    # closeFingerKeymodeIfOpen() runs ahead of that keyguard early return on
    # every authenticate, so the lock screen registers the helper too.
    # Without it only enrollment registered it, and fingerprint unlock stayed
    # dead until a finger was (re-)enrolled.
    for signature in (
        "onSystemReady()V",
        "enrollPreOperation(Landroid/os/IBinder;Ljava/lang/String;I)V",
        "authPreOperation(Landroid/os/IBinder;Ljava/lang/String;)V",
        "closeFingerKeymodeIfOpen()V",
    ):
        method_start = text.find(f".method public {signature}\n")
        if method_start == -1:
            continue
        method_end = text.find(".end method", method_start)
        if "A52sxqUdfpsHelper;->ensureRegistered" in text[method_start:method_end]:
            continue
        text, did = _inject_after_method_locals(
            text, signature, entry_injection, min_locals=3
        )
        changed = changed or did
    # Pre-light the spot as soon as enrollment starts so the first press
    # isn't captured before HBM is up.
    if f"{helper}->onEnrollStart()V" not in text:
        method_hdr = (
            ".method public enrollPreOperation(Landroid/os/IBinder;Ljava/lang/String;I)V"
        )
        start = text.find(method_hdr)
        if start != -1:
            end = text.find(".end method", start)
            body = text[start:end]
            ensure_call = (
                f"    invoke-static {{p0, v0, v1, v2}}, {helper}->ensureRegistered("
                f"{cls}Landroid/content/Context;Landroid/os/Handler;"
                "Lcom/android/server/biometrics/sensors/BiometricScheduler;)V\n"
            )
            if body.count(ensure_call) == 1:
                body = body.replace(
                    ensure_call,
                    ensure_call + f"\n    invoke-static {{}}, {helper}->onEnrollStart()V\n",
                    1,
                )
                text = text[:start] + body + text[end:]
                changed = True
    if "A52sxqUdfpsHelper;->onHalPointerDown" not in text:
        down_re = re.compile(
            r"(\.method public handleOnPointerDown\(\)Z\n.*?)"
            r"(    iput-boolean v0, p0, "
            + re.escape(cls)
            + r"->mIsTouchDownState:Z\n)",
            re.S,
        )
        match = down_re.search(text)
        if match:
            injection = (
                "\n    invoke-static {v2}, " + helper + "->onHalPointerDown("
                "Lcom/android/server/biometrics/sensors/BaseClientMonitor;)V\n"
            )
            insert_at = match.end(2)
            text = text[:insert_at] + injection + text[insert_at:]
            changed = True

    # handleOnPointerUp: after move-result-object v1 (getCurrentClient)
    if "A52sxqUdfpsHelper;->onHalPointerUp" not in text:
        up_re = re.compile(
            r"(\.method public handleOnPointerUp\(\)Z\n.*?move-result-object v1\n)",
            re.S,
        )
        match = up_re.search(text)
        if match:
            injection = (
                "\n    invoke-static {v1}, " + helper + "->onHalPointerUp("
                "Lcom/android/server/biometrics/sensors/BaseClientMonitor;)V\n"
            )
            insert_at = match.end(1)
            text = text[:insert_at] + injection + text[insert_at:]
            changed = True

    # Samsung's HAL does not implement the Oplus cmd-1010 transaction, so
    # ColorOS's getEnrollmentTotalTimes reads a garbage 0 and the enroll UI
    # never completes. Return the real per-finger capture count directly.
    if "cond_a52sxq_total_orig" not in text:
        total_injection = (
            "\n"
            '    const-string v0, "ro.vendor.fingerprint.type"\n'
            "\n"
            "    invoke-static {v0}, Landroid/os/SystemProperties;->get(Ljava/lang/String;)Ljava/lang/String;\n"
            "\n"
            "    move-result-object v0\n"
            "\n"
            '    const-string v1, "udfps_optical"\n'
            "\n"
            "    invoke-virtual {v1, v0}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z\n"
            "\n"
            "    move-result v0\n"
            "\n"
            "    if-eqz v0, :cond_a52sxq_total_orig\n"
            "\n"
            "    const/16 v0, 0x14\n"
            "\n"
            "    return v0\n"
            "\n"
            "    :cond_a52sxq_total_orig\n"
        )
        text, did = _inject_after_method_locals(
            text,
            "getEnrollmentTotalTimes(I)I",
            total_injection,
            min_locals=2,
        )
        changed = changed or did

    # Stale glow view / mask_brightness cleanup when a client leaves the
    # scheduler mid-touch (cancel auth, cancel enroll, enroll finished).
    if f"{helper}->forceCleanup()V" not in text:
        cleanup_injection = (
            f"\n    invoke-static {{}}, {helper}->forceCleanup()V\n"
        )
        for signature in (
            "handleCancelAuthentication(ILandroid/os/IBinder;)V",
            "handleCancelEnrollment(ILandroid/os/IBinder;)V",
        ):
            text, did = _inject_after_method_locals(
                text, signature, cleanup_injection
            )
            changed = changed or did

        enroll_done_injection = (
            "\n"
            "    if-nez p2, :cond_a52sxq_no_done\n"
            "\n"
            f"    invoke-static {{}}, {helper}->forceCleanup()V\n"
            "\n"
            "    :cond_a52sxq_no_done\n"
        )
        text, did = _inject_after_method_locals(
            text,
            "handleOnEnrollment(Landroid/hardware/fingerprint/Fingerprint;I)V",
            enroll_done_injection,
        )
        changed = changed or did

    with open(provider, "w") as f:
        f.write(text)

    # NOTE: the old UdfpsHelperExtImpl.lambda$writeLcdHighLightPath$0 hook was
    # removed on purpose: it raced the A52sxqUdfpsHelper pointer state machine
    # for mask_brightness ownership. A52sxqUdfpsHelper is now the sole owner.

    return changed


_A52SXQ_PLUS_KEY_SMALI = r""".class public Lcom/android/server/policy/A52sxqPlusKeyHelper;
.super Ljava/lang/Object;


# static fields
.field private static sChordActive:Z

.field private static sChordDownTime:J

.field private static sSwallowNextUp:Z

.field private static sVolDownDown:Z

.field private static sVolDownTime:J

.field private static sVolUpDown:Z

.field private static sVolUpTime:J


# direct methods
.method public static onKeyBeforeQueueing(Landroid/view/KeyEvent;ZIIZ)Z
    .locals 14

    move/16 v13, p2

    const/16 v0, 0x18

    if-eq v13, v0, :cond_key_ok

    const/16 v0, 0x19

    if-eq v13, v0, :cond_key_ok

    const/4 v0, 0x0

    return v0

    :cond_key_ok
    invoke-virtual {p0}, Landroid/view/KeyEvent;->getAction()I

    move-result v0

    invoke-virtual {p0}, Landroid/view/KeyEvent;->getRepeatCount()I

    move-result v1

    invoke-virtual {p0}, Landroid/view/KeyEvent;->getEventTime()J

    move-result-wide v2

    if-nez v0, :cond_not_down

    if-lez v1, :cond_no_repeat

    sget-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sChordActive:Z

    return v0

    :cond_no_repeat
    const/16 v0, 0x18

    if-eq v13, v0, :cond_set_vup

    const/4 v0, 0x1

    sput-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sVolDownDown:Z

    sput-wide v2, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sVolDownTime:J

    goto :cond_chord_check

    :cond_set_vup
    const/4 v0, 0x1

    sput-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sVolUpDown:Z

    sput-wide v2, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sVolUpTime:J

    :cond_chord_check
    sget-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sVolUpDown:Z

    if-eqz v0, :cond_false

    sget-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sVolDownDown:Z

    if-eqz v0, :cond_false

    sget-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sChordActive:Z

    if-nez v0, :cond_false

    sget-wide v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sVolUpTime:J

    sget-wide v4, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sVolDownTime:J

    sub-long v0, v0, v4

    invoke-static {v0, v1}, Ljava/lang/Math;->abs(J)J

    move-result-wide v0

    const-wide/16 v4, 0xc8

    cmp-long v4, v0, v4

    if-gtz v4, :cond_false

    const/4 v0, 0x1

    sput-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sChordActive:Z

    sput-wide v2, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sChordDownTime:J

    const/4 v0, 0x0

    sput-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sSwallowNextUp:Z

    :try_start_down
    new-instance v6, Landroid/view/KeyEvent;

    move-wide v7, v2

    move-wide v9, v2

    const/4 v11, 0x0

    const/16 v12, 0x30c

    const/4 v13, 0x0

    invoke-direct/range {v6 .. v13}, Landroid/view/KeyEvent;-><init>(JJIII)V

    invoke-static {}, Lcom/android/server/policy/StrategyActionButtonKeyLaunchApp;->getInstance()Lcom/android/server/policy/StrategyActionButtonKeyLaunchApp;

    move-result-object v7

    if-eqz v7, :cond_log_down

    move-object v8, v6

    move/16 v9, p3

    const/16 v10, 0x30c

    const/4 v11, 0x1

    move/16 v12, p4

    invoke-virtual/range {v7 .. v12}, Lcom/android/server/policy/StrategyActionButtonKeyLaunchApp;->actionInterceptKeyBeforeQueueing(Landroid/view/KeyEvent;IIZZ)I

    :cond_log_down
    const-string v0, "A52sxqPlusKey"

    const-string v1, "VolUp+VolDown -> PlusKey DOWN"

    invoke-static {v0, v1}, Landroid/util/Slog;->i(Ljava/lang/String;Ljava/lang/String;)I
    :try_end_down
    .catchall {:try_start_down .. :try_end_down} :catch_down

    goto :cond_ret_true

    :catch_down
    move-exception v0

    const-string v1, "A52sxqPlusKey"

    const-string v4, "pluskey down failed"

    invoke-static {v1, v4, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    goto :cond_ret_true

    :cond_not_down
    const/4 v4, 0x1

    if-ne v0, v4, :cond_false

    const/16 v0, 0x18

    if-eq v13, v0, :cond_clear_vup

    const/4 v0, 0x0

    sput-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sVolDownDown:Z

    goto :cond_up_chord

    :cond_clear_vup
    const/4 v0, 0x0

    sput-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sVolUpDown:Z

    :cond_up_chord
    sget-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sChordActive:Z

    if-eqz v0, :cond_swallow

    const/4 v0, 0x0

    sput-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sChordActive:Z

    const/4 v0, 0x1

    sput-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sSwallowNextUp:Z

    :try_start_up
    new-instance v6, Landroid/view/KeyEvent;

    sget-wide v7, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sChordDownTime:J

    move-wide v9, v2

    const/4 v11, 0x1

    const/16 v12, 0x30c

    const/4 v13, 0x0

    invoke-direct/range {v6 .. v13}, Landroid/view/KeyEvent;-><init>(JJIII)V

    invoke-static {}, Lcom/android/server/policy/StrategyActionButtonKeyLaunchApp;->getInstance()Lcom/android/server/policy/StrategyActionButtonKeyLaunchApp;

    move-result-object v7

    if-eqz v7, :cond_log_up

    move-object v8, v6

    move/16 v9, p3

    const/16 v10, 0x30c

    const/4 v11, 0x0

    move/16 v12, p4

    invoke-virtual/range {v7 .. v12}, Lcom/android/server/policy/StrategyActionButtonKeyLaunchApp;->actionInterceptKeyBeforeQueueing(Landroid/view/KeyEvent;IIZZ)I

    :cond_log_up
    const-string v0, "A52sxqPlusKey"

    const-string v1, "VolUp+VolDown -> PlusKey UP"

    invoke-static {v0, v1}, Landroid/util/Slog;->i(Ljava/lang/String;Ljava/lang/String;)I
    :try_end_up
    .catchall {:try_start_up .. :try_end_up} :catch_up

    goto :cond_ret_true

    :catch_up
    move-exception v0

    const-string v1, "A52sxqPlusKey"

    const-string v4, "pluskey up failed"

    invoke-static {v1, v4, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    :cond_ret_true
    const/4 v0, 0x1

    return v0

    :cond_swallow
    sget-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sSwallowNextUp:Z

    if-eqz v0, :cond_false

    const/4 v0, 0x0

    sput-boolean v0, Lcom/android/server/policy/A52sxqPlusKeyHelper;->sSwallowNextUp:Z

    const/4 v0, 0x1

    return v0

    :cond_false
    const/4 v0, 0x0

    return v0
.end method
"""

_PK_HELPER_CLS = "Lcom/android/server/policy/A52sxqPlusKeyHelper;"


def _patch_a52sxq_plus_key_chord(out_dir: str) -> bool:
    target = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "policy",
            "PhoneWindowManagerExtImpl.smali",
        ),
    )
    if not target:
        return False

    changed = False
    policy_dir = os.path.dirname(target)
    helper_path = os.path.join(policy_dir, "A52sxqPlusKeyHelper.smali")
    existing = None
    if os.path.isfile(helper_path):
        with open(helper_path, "r") as f:
            existing = f.read()
    if existing != _A52SXQ_PLUS_KEY_SMALI:
        with open(helper_path, "w") as f:
            f.write(_A52SXQ_PLUS_KEY_SMALI)
        changed = True

    with open(target, "r") as f:
        text = f.read()
    if "A52sxqPlusKeyHelper" in text:
        return changed

    hook_re = re.compile(
        r"(    invoke-virtual \{v2, v3, v6\}, "
        r"Lcom/android/server/policy/StrategyVolumeKeyEndTalkback;"
        r"->notifyKeyBeforeQueueing\(Landroid/view/KeyEvent;I\)V\n)"
    )
    match = hook_re.search(text)
    if not match:
        return changed
    injection = (
        "\n    invoke-static {v3, v4, v5, v6, v7}, "
        + _PK_HELPER_CLS
        + "->onKeyBeforeQueueing(Landroid/view/KeyEvent;ZIIZ)Z\n"
        "\n    move-result v2\n"
        "\n    if-eqz v2, :cond_a52_plus_orig\n"
        "\n    return v8\n"
        "\n    :cond_a52_plus_orig\n"
    )
    insert_at = match.end(1)
    text = text[:insert_at] + injection + text[insert_at:]
    with open(target, "w") as f:
        f.write(text)
    return True


def _install_a52sxq_ringtones(ctx: PatchContext) -> None:
    my_product = ctx.partition_dirs.get("my_product")
    if not my_product:
        return
    source_root = os.path.join(
        my_product, "res", "audio", "haptic_ringtone", "output170HZ"
    )
    if not os.path.isdir(source_root):
        return

    targets = []
    product = ctx.partition_dirs.get("product")
    if product:
        targets.append(product)
    my_stock = ctx.partition_dirs.get("my_stock")
    if my_stock:
        targets.append(my_stock)
    if not targets:
        return

    installed = 0
    for category in ("ringtones", "notifications"):
        source_dir = os.path.join(source_root, category)
        if not os.path.isdir(source_dir):
            continue
        for filename in sorted(os.listdir(source_dir)):
            if not filename.endswith(".ogg"):
                continue
            source = os.path.join(source_dir, filename)
            if not os.path.isfile(source):
                continue
            for partition in targets:
                target = os.path.join(
                    partition, "media", "audio", category, filename
                )
                fsops.copy_file(source, target)
                os.chmod(target, 0o644)
                installed += 1
    if installed:
        ctx.log(
            f"Installed {installed} stock ColorOS ringtone/notification tones"
        )


_A52SXQ_LOG_ENROLL_SMALI = """
.method private static a52LogEnrollProgress(III)V
    .locals 3

    :try_start_0
    const-string v0, "A52sxqFod"

    new-instance v1, Ljava/lang/StringBuilder;

    invoke-direct {v1}, Ljava/lang/StringBuilder;-><init>()V

    const-string v2, "onEnrollmentProgress fid="

    invoke-virtual {v1, v2}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v1

    invoke-virtual {v1, p0}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    move-result-object v1

    const-string v2, " raw="

    invoke-virtual {v1, v2}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v1

    invoke-virtual {v1, p1}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    move-result-object v1

    const-string v2, " mapped="

    invoke-virtual {v1, v2}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v1

    invoke-virtual {v1, p2}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    move-result-object v1

    invoke-virtual {v1}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object v1

    invoke-static {v0, v1}, Landroid/util/Slog;->i(Ljava/lang/String;Ljava/lang/String;)I
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_0

    :catchall_0
    return-void
.end method
"""


def _patch_a52sxq_fod_services(out_dir: str) -> bool:
    changed = False

    window_state = _find_smali(
        out_dir,
        os.path.join("com", "android", "server", "wm", "WindowState.smali"),
    )
    if window_state:
        with open(window_state, "r") as f:
            text = f.read()
        if "OnScreenFingerprintPressedIcon" not in text:
            method_re = re.compile(
                r"(\.method getTouchableRegion\(Landroid/graphics/Region;\)V\n"
                r"    \.locals \d+\n)"
            )
            match = method_re.search(text)
            if match:
                injection = (
                    "\n"
                    "    invoke-virtual {p0}, Lcom/android/server/wm/WindowState;->getWindowTag()Ljava/lang/CharSequence;\n"
                    "\n"
                    "    move-result-object v0\n"
                    "\n"
                    "    if-eqz v0, :cond_a52_touch_orig\n"
                    "\n"
                    "    invoke-interface {v0}, Ljava/lang/CharSequence;->toString()Ljava/lang/String;\n"
                    "\n"
                    "    move-result-object v0\n"
                    "\n"
                    '    const-string v1, "OnScreenFingerprintPressedIcon"\n'
                    "\n"
                    "    invoke-virtual {v1, v0}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z\n"
                    "\n"
                    "    move-result v0\n"
                    "\n"
                    "    if-eqz v0, :cond_a52_touch_orig\n"
                    "\n"
                    "    invoke-virtual {p1}, Landroid/graphics/Region;->setEmpty()V\n"
                    "\n"
                    "    return-void\n"
                    "\n"
                    "    :cond_a52_touch_orig\n"
                )
                new_text = (
                    text[: match.end(1)] + injection + text[match.end(1) :]
                )
                with open(window_state, "w") as f:
                    f.write(new_text)
                changed = True

    aidl_handler = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "biometrics",
            "sensors",
            "fingerprint",
            "aidl",
            "AidlResponseHandler.smali",
        ),
    )
    if aidl_handler:
        with open(aidl_handler, "r") as f:
            text = f.read()
        if "sA52LastRawRemain" not in text:
            # Track both mapped and raw remaining counts so Samsung's 0..100
            # reports reset cleanly on new sessions, advance 20..1 without
            # faking progress on duplicate/failed taps, and log raw callbacks.
            field_line = (
                "\n.field private static sA52LastRemain:I\n"
                ".field private static sA52LastRawRemain:I\n"
            )
            fields_marker = "\n.field private final mLockoutResetDispatcher"
            if fields_marker in text:
                text = text.replace(
                    fields_marker, field_line + fields_marker, 1
                )
            elif "\n# static fields" in text:
                text = text.replace(
                    "\n# static fields", field_line + "\n# static fields", 1
                )
            else:
                super_marker = re.search(r"^\.super [^\n]+\n", text, re.M)
                if not super_marker:
                    return changed
                text = (
                    text[: super_marker.end()]
                    + field_line
                    + text[super_marker.end() :]
                )
            injection = (
                "\n"
                "    move v3, p2\n"
                "\n"
                "    if-gtz p2, :cond_a52_prog_active\n"
                "\n"
                "    const/4 v0, 0x0\n"
                "\n"
                "    sput v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/AidlResponseHandler;->sA52LastRemain:I\n"
                "\n"
                "    sput v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/AidlResponseHandler;->sA52LastRawRemain:I\n"
                "\n"
                "    invoke-static {p1, v3, p2}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/AidlResponseHandler;->a52LogEnrollProgress(III)V\n"
                "\n"
                "    goto :cond_a52_prog_orig\n"
                "\n"
                "    :cond_a52_prog_active\n"
                '    const-string v0, "ro.vendor.fingerprint.type"\n'
                "\n"
                "    invoke-static {v0}, Landroid/os/SystemProperties;->get(Ljava/lang/String;)Ljava/lang/String;\n"
                "\n"
                "    move-result-object v0\n"
                "\n"
                '    const-string v1, "udfps_optical"\n'
                "\n"
                "    invoke-virtual {v1, v0}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z\n"
                "\n"
                "    move-result v0\n"
                "\n"
                "    if-eqz v0, :cond_a52_prog_orig\n"
                "\n"
                "    sget v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/AidlResponseHandler;->sA52LastRawRemain:I\n"
                "\n"
                "    if-le p2, v0, :cond_a52_prog_same_session\n"
                "\n"
                "    const/4 v1, 0x0\n"
                "\n"
                "    sput v1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/AidlResponseHandler;->sA52LastRemain:I\n"
                "\n"
                "    :cond_a52_prog_same_session\n"
                "    sput p2, Lcom/android/server/biometrics/sensors/fingerprint/aidl/AidlResponseHandler;->sA52LastRawRemain:I\n"
                "\n"
                "    add-int/lit8 v2, p2, 0x4\n"
                "\n"
                "    div-int/lit8 v2, v2, 0x5\n"
                "\n"
                "    const/4 v1, 0x1\n"
                "\n"
                "    if-ge v2, v1, :cond_a52_prog_hi\n"
                "\n"
                "    const/4 v2, 0x1\n"
                "\n"
                "    :cond_a52_prog_hi\n"
                "    const/16 v1, 0x13\n"
                "\n"
                "    if-le v2, v1, :cond_a52_prog_mono\n"
                "\n"
                "    const/16 v2, 0x13\n"
                "\n"
                "    :cond_a52_prog_mono\n"
                "    sget v1, Lcom/android/server/biometrics/sensors/fingerprint/aidl/AidlResponseHandler;->sA52LastRemain:I\n"
                "\n"
                "    if-ge p2, v0, :cond_a52_prog_store\n"
                "\n"
                "    const/4 v0, 0x1\n"
                "\n"
                "    if-le v1, v0, :cond_a52_prog_store\n"
                "\n"
                "    if-lt v2, v1, :cond_a52_prog_store\n"
                "\n"
                "    add-int/lit8 v2, v1, -0x1\n"
                "\n"
                "    :cond_a52_prog_store\n"
                "    sput v2, Lcom/android/server/biometrics/sensors/fingerprint/aidl/AidlResponseHandler;->sA52LastRemain:I\n"
                "\n"
                "    move p2, v2\n"
                "\n"
                "    invoke-static {p1, v3, p2}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/AidlResponseHandler;->a52LogEnrollProgress(III)V\n"
                "\n"
                "    :cond_a52_prog_orig\n"
            )
            text, did = _inject_after_method_locals(
                text, "onEnrollmentProgress(II)V", injection, min_locals=4
            )
            if did:
                if ".method private static a52LogEnrollProgress(III)V" not in text:
                    end = text.rfind(".end class")
                    if end != -1:
                        text = (
                            text[:end]
                            + _A52SXQ_LOG_ENROLL_SMALI
                            + "\n.end class"
                            + text[end + len(".end class") :]
                        )
                    else:
                        text = text.rstrip() + "\n" + _A52SXQ_LOG_ENROLL_SMALI
                with open(aidl_handler, "w") as f:
                    f.write(text)
                changed = True

    # ColorOS FingprintSwitchHelper.deleteAllFingerprints() passes fingerId == 0
    # (legacy HIDL wildcard) to FingerprintManager.remove(). On AIDL HALs,
    # delegate fingerId == 0 to scheduleRemoveAll() so real template IDs are removed.
    fp_provider = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "biometrics",
            "sensors",
            "fingerprint",
            "aidl",
            "FingerprintProvider.smali",
        ),
    )
    if fp_provider:
        with open(fp_provider, "r") as f:
            text = f.read()
        sig = (
            "scheduleRemove(ILandroid/os/IBinder;"
            "Landroid/hardware/fingerprint/IFingerprintServiceReceiver;"
            "IILjava/lang/String;)V"
        )
        match, _ = _method_block(text, sig)
        if match and ":cond_a52_single_rm" not in match.group(0):
            batch_inj = (
                "\n"
                "    if-nez p4, :cond_a52_single_rm\n"
                "\n"
                "    move-object v0, p0\n"
                "\n"
                "    move v1, p1\n"
                "\n"
                "    move-object v2, p2\n"
                "\n"
                "    move-object v3, p3\n"
                "\n"
                "    move v4, p5\n"
                "\n"
                "    move-object v5, p6\n"
                "\n"
                "    invoke-virtual/range {v0 .. v5}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintProvider;->scheduleRemoveAll(ILandroid/os/IBinder;Landroid/hardware/fingerprint/IFingerprintServiceReceiver;ILjava/lang/String;)V\n"
                "\n"
                "    return-void\n"
                "\n"
                "    :cond_a52_single_rm\n"
            )
            text, did = _inject_after_method_locals(
                text, sig, batch_inj, min_locals=6
            )
            if did:
                with open(fp_provider, "w") as f:
                    f.write(text)
                changed = True

    return changed


def _a52sxq_last_smali_dir(out_dir: str) -> str | None:
    best = None
    best_index = -1
    for entry in os.listdir(out_dir):
        match = re.fullmatch(r"smali_classes(\d+)", entry)
        if match and os.path.isdir(os.path.join(out_dir, entry)):
            index = int(match.group(1))
            if index > best_index:
                best_index = index
                best = entry
    if best is None and os.path.isdir(os.path.join(out_dir, "smali")):
        best = "smali"
    return best


_A52SXQ_AOD_DT2W_SMALI = r""".class public Lcom/android/server/policy/A52sxqAodDt2wHelper;
.super Ljava/lang/Object;
.source ""


# static fields
.field static sFirstDownMs:J

.field static sFirstUpMs:J

.field static sAwaitingSecond:Z

.field static sLastSleepMs:J

.field static sLastWakeMs:J


# direct methods
.method public constructor <init>()V
    .locals 0

    invoke-direct {p0}, Ljava/lang/Object;-><init>()V

    return-void
.end method

.method public static onSleep()V
    .locals 3

    invoke-static {}, Landroid/os/SystemClock;->uptimeMillis()J

    move-result-wide v0

    sput-wide v0, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sLastSleepMs:J

    const-wide/16 v0, 0x0

    sput-wide v0, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstDownMs:J

    sput-wide v0, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstUpMs:J

    const/4 v2, 0x0

    sput-boolean v2, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sAwaitingSecond:Z

    return-void
.end method

.method public static onWake()V
    .locals 3

    invoke-static {}, Landroid/os/SystemClock;->uptimeMillis()J

    move-result-wide v0

    sput-wide v0, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sLastWakeMs:J

    const-wide/16 v0, 0x0

    sput-wide v0, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstDownMs:J

    sput-wide v0, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstUpMs:J

    const/4 v2, 0x0

    sput-boolean v2, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sAwaitingSecond:Z

    return-void
.end method

.method public static onNonInteractiveMotion(Landroid/content/Context;Landroid/os/PowerManager;III)V
    .locals 12

    :try_start_0
    if-eqz p2, :cond_ret

    and-int/lit16 v0, p3, 0x1002

    const/16 v1, 0x1002

    if-ne v0, v1, :cond_ret

    if-eqz p0, :cond_ret

    if-eqz p1, :cond_ret

    move/from16 v11, p4

    invoke-static {}, Landroid/os/SystemClock;->uptimeMillis()J

    move-result-wide v2

    sget-wide v4, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sLastSleepMs:J

    sub-long v6, v2, v4

    const-wide/16 v8, 0x190

    cmp-long v10, v6, v8

    if-ltz v10, :cond_ret

    sget-wide v4, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sLastWakeMs:J

    sub-long v6, v2, v4

    const-wide/16 v8, 0x1f4

    cmp-long v10, v6, v8

    if-ltz v10, :cond_ret

    if-eqz v11, :cond_down

    const/4 v0, 0x1

    if-ne v11, v0, :cond_not_up

    sget-wide v4, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstDownMs:J

    const-wide/16 v8, 0x0

    cmp-long v10, v4, v8

    if-eqz v10, :cond_reset

    sub-long v6, v2, v4

    const-wide/16 v8, 0xfa

    cmp-long v10, v6, v8

    if-gtz v10, :cond_reset

    sput-wide v2, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstUpMs:J

    const/4 v0, 0x1

    sput-boolean v0, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sAwaitingSecond:Z

    goto :cond_ret

    :cond_not_up
    const/4 v0, 0x3

    if-eq v11, v0, :cond_reset

    and-int/lit16 v0, v11, 0xff

    const/4 v1, 0x5

    if-eq v0, v1, :cond_reset

    goto :cond_ret

    :cond_down
    sget-boolean v0, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sAwaitingSecond:Z

    if-eqz v0, :cond_down_fresh

    sget-wide v4, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstDownMs:J

    const-wide/16 v8, 0x0

    cmp-long v10, v4, v8

    if-eqz v10, :cond_down_fresh

    sub-long v6, v2, v4

    const-wide/16 v8, 0x3c

    cmp-long v10, v6, v8

    if-ltz v10, :cond_down_bounce

    const-wide/16 v8, 0x190

    cmp-long v10, v6, v8

    if-gtz v10, :cond_down_fresh

    sget-wide v4, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstUpMs:J

    sub-long v6, v2, v4

    const-wide/16 v8, 0x14

    cmp-long v10, v6, v8

    if-ltz v10, :cond_down_bounce

    const-wide/16 v4, 0x0

    sput-wide v4, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstDownMs:J

    sput-wide v4, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstUpMs:J

    const/4 v0, 0x0

    sput-boolean v0, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sAwaitingSecond:Z

    invoke-virtual {p0}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;

    move-result-object v0

    const-string v1, "oplus_customize_gesture_open_type"

    const/4 v4, 0x1

    const/4 v5, -0x2

    invoke-static {v0, v1, v4, v5}, Landroid/provider/Settings$Secure;->getIntForUser(Landroid/content/ContentResolver;Ljava/lang/String;II)I

    move-result v6

    if-eqz v6, :cond_ret

    const-string v1, "oplus_customize_double_touch"

    invoke-static {v0, v1, v4, v5}, Landroid/provider/Settings$Secure;->getIntForUser(Landroid/content/ContentResolver;Ljava/lang/String;II)I

    move-result v6

    if-eqz v6, :cond_ret

    sput-wide v2, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sLastWakeMs:J

    const/16 v0, 0xf

    const-string v1, "a52sxq:aod_dt2w"

    invoke-virtual {p1, v2, v3, v0, v1}, Landroid/os/PowerManager;->wakeUp(JILjava/lang/String;)V

    const-string v0, "A52sxqAodDt2w"

    const-string v1, "double-tap on AOD -> waking screen"

    invoke-static {v0, v1}, Landroid/util/Slog;->i(Ljava/lang/String;Ljava/lang/String;)I

    goto :cond_ret

    :cond_down_bounce
    goto :cond_ret

    :cond_down_fresh
    sget-wide v4, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstDownMs:J

    const-wide/16 v8, 0x0

    cmp-long v10, v4, v8

    if-eqz v10, :cond_down_new

    sub-long v6, v2, v4

    const-wide/16 v8, 0x3c

    cmp-long v10, v6, v8

    if-ltz v10, :cond_down_new

    goto :cond_ret

    :cond_down_new
    sput-wide v2, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstDownMs:J

    const-wide/16 v4, 0x0

    sput-wide v4, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstUpMs:J

    const/4 v0, 0x0

    sput-boolean v0, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sAwaitingSecond:Z

    goto :cond_ret

    :cond_reset
    const-wide/16 v4, 0x0

    sput-wide v4, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstDownMs:J

    sput-wide v4, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sFirstUpMs:J

    const/4 v0, 0x0

    sput-boolean v0, Lcom/android/server/policy/A52sxqAodDt2wHelper;->sAwaitingSecond:Z

    :cond_ret
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catch_0

    goto :cond_done

    :catch_0
    move-exception v0

    const-string v1, "A52sxqAodDt2w"

    const-string v2, "motion hook failed"

    invoke-static {v1, v2, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    :cond_done
    return-void
.end method
"""


# Screen-off tap gestures without the OnePlus touch HAL.
#
# ColorOS reads and writes the touch panel's gesture nodes only through
# vendor.oplus.hardware.touch.IOplusTouch, which the PixelOS vendor doesn't
# have. The a52sxq kernel exposes the same nodes as /proc/touchpanel/*
# (double_tap_enable = node 1, coordinate = node 2, OnePlus formats) and
# reports a single tap as KEY_F4. When KEY_F4 arrives, ColorOS reads node 2 to
# get the gesture type (16 = single tap -> show AOD); with the HAL missing it
# gets nothing and drops the tap. A52sxqTouchNodeHelper serves nodes 1 and 2
# from /proc for the main panel (dId 0) before the HAL is asked.
_A52SXQ_TOUCH_NODE_HELPER_CLS = "Lcom/android/server/wm/A52sxqTouchNodeHelper;"
_A52SXQ_TOUCH_NODE_HELPER_SMALI = """.class public Lcom/android/server/wm/A52sxqTouchNodeHelper;
.super Ljava/lang/Object;


.method private static path(II)Ljava/lang/String;
    .locals 1

    if-nez p0, :cond_none

    const/4 v0, 0x1

    if-ne p1, v0, :cond_not_1

    const-string v0, "/proc/touchpanel/double_tap_enable"

    return-object v0

    :cond_not_1
    const/4 v0, 0x2

    if-ne p1, v0, :cond_none

    const-string v0, "/proc/touchpanel/coordinate"

    return-object v0

    :cond_none
    const/4 v0, 0x0

    return-object v0
.end method

.method public static read(II)Ljava/lang/String;
    .locals 3

    invoke-static {p0, p1}, Lcom/android/server/wm/A52sxqTouchNodeHelper;->path(II)Ljava/lang/String;

    move-result-object v0

    if-eqz v0, :cond_null

    :try_start_0
    new-instance v1, Ljava/io/File;

    invoke-direct {v1, v0}, Ljava/io/File;-><init>(Ljava/lang/String;)V

    invoke-virtual {v1}, Ljava/io/File;->exists()Z

    move-result v2

    if-eqz v2, :cond_null

    invoke-virtual {v1}, Ljava/io/File;->toPath()Ljava/nio/file/Path;

    move-result-object v1

    invoke-static {v1}, Ljava/nio/file/Files;->readAllBytes(Ljava/nio/file/Path;)[B

    move-result-object v1

    new-instance v2, Ljava/lang/String;

    invoke-direct {v2, v1}, Ljava/lang/String;-><init>([B)V

    invoke-virtual {v2}, Ljava/lang/String;->trim()Ljava/lang/String;

    move-result-object v2
    :try_end_0
    .catch Ljava/lang/Throwable; {:try_start_0 .. :try_end_0} :catch_0

    return-object v2

    :catch_0
    move-exception v1

    const-string v2, "A52sxqTouchNode"

    invoke-static {v2, v0, v1}, Landroid/util/Log;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    :cond_null
    const/4 v0, 0x0

    return-object v0
.end method

.method public static supports(II)Z
    .locals 1

    invoke-static {p0, p1}, Lcom/android/server/wm/A52sxqTouchNodeHelper;->path(II)Ljava/lang/String;

    move-result-object v0

    if-eqz v0, :cond_no

    new-instance p0, Ljava/io/File;

    invoke-direct {p0, v0}, Ljava/io/File;-><init>(Ljava/lang/String;)V

    invoke-virtual {p0}, Ljava/io/File;->exists()Z

    move-result v0

    return v0

    :cond_no
    const/4 v0, 0x0

    return v0
.end method
"""


def _patch_a52sxq_face_camera_state(out_dir: str) -> bool:
    """Don't announce face unlock's front-camera use to SystemUI.

    Every face unlock opens the front camera from co.aospa.sense, and the
    "oplus.intent.action.camerastate" broadcast makes SystemUI add an
    OplusFrontCameraPinholeView window and play the punch-hole glow animation
    on its own render thread. That lands exactly on the AOD -> lock screen ->
    home transition. Skip the broadcast for face unlock only; real camera
    apps still get the animation.
    """
    svc = _find_smali(
        out_dir,
        os.path.join("com", "android", "server", "camera", "OplusCameraStateBroadcast.smali"),
    )
    if not svc:
        return False
    with open(svc) as f:
        text = f.read()
    if "cond_a52sxq_cam_state" in text:
        return False
    injection = (
        "\n    const-string v0, \"co.aospa.sense\"\n\n"
        "    invoke-virtual {v0, p3}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z\n\n"
        "    move-result v0\n\n"
        "    if-eqz v0, :cond_a52sxq_cam_state\n\n"
        "    return-void\n\n"
        "    :cond_a52sxq_cam_state\n"
    )
    text, did = _inject_after_method_locals(
        text,
        "notifyCameraState(Landroid/content/Context;ILjava/lang/String;ILjava/lang/String;I)V",
        injection,
        min_locals=1,
    )
    if did:
        with open(svc, "w") as f:
            f.write(text)
    return did


def _patch_a52sxq_touch_node_fallback(out_dir: str) -> bool:
    svc = _find_smali(
        out_dir,
        os.path.join("com", "android", "server", "wm", "ColorTouchNodeManagerService.smali"),
    )
    if not svc:
        return False
    changed = False
    helper_path = os.path.join(os.path.dirname(svc), "A52sxqTouchNodeHelper.smali")
    existing = open(helper_path).read() if os.path.isfile(helper_path) else None
    if existing != _A52SXQ_TOUCH_NODE_HELPER_SMALI:
        with open(helper_path, "w") as f:
            f.write(_A52SXQ_TOUCH_NODE_HELPER_SMALI)
        changed = True

    with open(svc, "r") as f:
        text = f.read()
    if "A52sxqTouchNodeHelper;->read" in text:
        return changed
    h = _A52SXQ_TOUCH_NODE_HELPER_CLS
    read_inj = (
        "\n    invoke-static {{{args}}}, " + h + "->read(II)Ljava/lang/String;\n\n"
        "    move-result-object v0\n\n"
        "    if-eqz v0, :cond_a52sxq_node_hal\n\n"
        "    return-object v0\n\n"
        "    :cond_a52sxq_node_hal\n"
    )
    support_inj = (
        "\n    invoke-static {p1, p2}, " + h + "->supports(II)Z\n\n"
        "    move-result v0\n\n"
        "    if-eqz v0, :cond_a52sxq_node_hal\n\n"
        "    return v0\n\n"
        "    :cond_a52sxq_node_hal\n"
    )
    did_any = False
    for sig, inj in (
        # readNodeFile(nodeFlag) always targets the main panel (dId 0)
        ("readNodeFile(I)Ljava/lang/String;",
         read_inj.replace("{{{args}}}", "{v0, p1}").replace(
             "\n    invoke-static", "\n    const/4 v0, 0x0\n\n    invoke-static", 1)),
        ("readNodeFileByDevice(II)Ljava/lang/String;", read_inj.replace("{{{args}}}", "{p1, p2}")),
        ("isTouchNodeSupport(II)Z", support_inj),
    ):
        text, did = _inject_after_method_locals(text, sig, inj, min_locals=1)
        did_any = did_any or did
    if did_any:
        with open(svc, "w") as f:
            f.write(text)
        changed = True
    return changed


def _patch_a52sxq_aod_dt2w(out_dir: str) -> bool:
    changed = False

    pwm = _find_smali(
        out_dir,
        os.path.join(
            "com", "android", "server", "policy", "PhoneWindowManager.smali"
        ),
    )
    if not pwm:
        return False

    target_dir = os.path.dirname(pwm)
    helper_path = os.path.join(target_dir, "A52sxqAodDt2wHelper.smali")
    if not os.path.isfile(helper_path) or (
        open(helper_path).read() != _A52SXQ_AOD_DT2W_SMALI
    ):
        with open(helper_path, "w") as f:
            f.write(_A52SXQ_AOD_DT2W_SMALI)
        changed = True

    with open(pwm, "r") as f:
        text = f.read()
    if "A52sxqAodDt2wHelper" not in text:
        method_re = re.compile(
            r"(\.method public interceptMotionBeforeQueueingNonInteractive\("
            r"IIIJI\)I\n    \.locals \d+\n)"
        )
        match = method_re.search(text)
        if match:
            injection = (
                "\n"
                "    move-object/from16 v6, p0\n"
                "\n"
                "    iget-object v0, v6, Lcom/android/server/policy/"
                "PhoneWindowManager;->mContext:Landroid/content/Context;\n"
                "\n"
                "    iget-object v1, v6, Lcom/android/server/policy/"
                "PhoneWindowManager;->mPowerManager:Landroid/os/PowerManager;\n"
                "\n"
                "    move/from16 v2, p1\n"
                "\n"
                "    move/from16 v3, p2\n"
                "\n"
                "    move/from16 v4, p3\n"
                "\n"
                "    invoke-static/range {v0 .. v4}, Lcom/android/server/policy/"
                "A52sxqAodDt2wHelper;->onNonInteractiveMotion("
                "Landroid/content/Context;Landroid/os/PowerManager;III)V\n"
            )
            text = text[: match.end(1)] + injection + text[match.end(1) :]
            changed = True

    # Reset the tap state machine on sleep/wake transitions so stale taps and
    # the post-sleep/post-wake grace windows track the real power state.
    for method_sig, hook in (
        (
            r"(\.method public startedGoingToSleep\(IIZ\)V\n    \.locals \d+\n)",
            "onSleep",
        ),
        (
            r"(\.method public finishedWakingUp\(II\)V\n    \.locals \d+\n)",
            "onWake",
        ),
    ):
        method_re = re.compile(method_sig)
        match = method_re.search(text)
        if match and f"A52sxqAodDt2wHelper;->{hook}()V" not in text:
            injection = (
                f"\n    invoke-static {{}}, Lcom/android/server/policy/"
                f"A52sxqAodDt2wHelper;->{hook}()V\n"
            )
            text = text[: match.end(1)] + injection + text[match.end(1) :]
            changed = True

    if changed:
        with open(pwm, "w") as f:
            f.write(text)

    return changed


_A52SXQ_USB_STATE_RECEIVER_SMALI = """.class final Lcom/android/server/A52sxqUsbStateReceiver;
.super Landroid/content/BroadcastReceiver;
.source ""


# instance fields
.field private final mService:Lcom/android/server/BatteryService;


# direct methods
.method constructor <init>(Lcom/android/server/BatteryService;)V
    .locals 0

    invoke-direct {p0}, Landroid/content/BroadcastReceiver;-><init>()V

    iput-object p1, p0, Lcom/android/server/A52sxqUsbStateReceiver;->mService:Lcom/android/server/BatteryService;

    return-void
.end method


# virtual methods
.method public onReceive(Landroid/content/Context;Landroid/content/Intent;)V
    .locals 2

    if-eqz p2, :cond_ret

    const-string v0, "configured"

    const/4 v1, 0x0

    invoke-virtual {p2, v0, v1}, Landroid/content/Intent;->getBooleanExtra(Ljava/lang/String;Z)Z

    move-result v0

    if-eqz v0, :cond_ret

    iget-object v0, p0, Lcom/android/server/A52sxqUsbStateReceiver;->mService:Lcom/android/server/BatteryService;

    invoke-virtual {v0}, Lcom/android/server/BatteryService;->a52sxqOnUsbConfigured()V

    :cond_ret
    return-void
.end method
"""

# a52sxqUsbDataActive() latches once android0/state reads CONFIGURED, and keeps
# reporting USB through the DISCONNECTED/CONNECTED blip of a gadget function
# switch. plugType() clears the latch when the charger goes offline (real
# unplug). Without the latch every USB picker choice flips plugType USB->AC->USB
# and SystemUI treats it as a fresh plug-in, re-opening the picker.
_A52SXQ_BATTERY_USB_HELPERS_SMALI = """
.field private static sA52sxqUsbLatched:Z

.method private static a52sxqUsbDataActive()Z
    .locals 5

    const/4 v4, 0x0

    :try_start_0
    new-instance v0, Ljava/io/File;

    const-string/jumbo v1, "/sys/class/android_usb/android0/state"

    invoke-direct {v0, v1}, Ljava/io/File;-><init>(Ljava/lang/String;)V

    invoke-virtual {v0}, Ljava/io/File;->exists()Z

    move-result v1

    if-eqz v1, :cond_latched

    new-instance v1, Ljava/io/FileInputStream;

    invoke-direct {v1, v0}, Ljava/io/FileInputStream;-><init>(Ljava/io/File;)V

    const/16 v2, 0x20

    new-array v2, v2, [B

    invoke-virtual {v1, v2}, Ljava/io/FileInputStream;->read([B)I

    move-result v3

    invoke-virtual {v1}, Ljava/io/FileInputStream;->close()V

    if-lez v3, :cond_latched

    new-instance v1, Ljava/lang/String;

    invoke-direct {v1, v2, v4, v3}, Ljava/lang/String;-><init>([BII)V

    invoke-virtual {v1}, Ljava/lang/String;->trim()Ljava/lang/String;

    move-result-object v1

    const-string v2, "CONFIGURED"

    invoke-virtual {v1, v2}, Ljava/lang/String;->equalsIgnoreCase(Ljava/lang/String;)Z

    move-result v1
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catch_0

    if-eqz v1, :cond_latched

    sput-boolean v1, Lcom/android/server/BatteryService;->sA52sxqUsbLatched:Z

    return v1

    :catch_0
    move-exception v0

    :cond_latched
    sget-boolean v0, Lcom/android/server/BatteryService;->sA52sxqUsbLatched:Z

    return v0
.end method

.method a52sxqOnUsbConfigured()V
    .locals 3

    iget-object v0, p0, Lcom/android/server/BatteryService;->mLock:Ljava/lang/Object;

    monitor-enter v0

    :try_start_0
    iget-boolean v1, p0, Lcom/android/server/BatteryService;->mUpdatesStopped:Z

    if-nez v1, :cond_0

    iget-object v1, p0, Lcom/android/server/BatteryService;->mHealthInfo:Landroid/hardware/health/HealthInfo;

    if-eqz v1, :cond_0

    iget-boolean v2, v1, Landroid/hardware/health/HealthInfo;->chargerAcOnline:Z

    if-eqz v2, :cond_0

    iget-boolean v1, v1, Landroid/hardware/health/HealthInfo;->chargerUsbOnline:Z

    if-nez v1, :cond_0

    const/4 v1, 0x0

    invoke-direct {p0, v1}, Lcom/android/server/BatteryService;->processValuesLocked(Z)V

    :cond_0
    monitor-exit v0
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_0

    return-void

    :catchall_0
    move-exception v1

    :try_start_1
    monitor-exit v0
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_0

    throw v1
.end method

.method private a52sxqRegisterUsbReceiver()V
    .locals 6

    :try_start_0
    iget-object v0, p0, Lcom/android/server/BatteryService;->mContext:Landroid/content/Context;

    if-eqz v0, :cond_ret

    new-instance v1, Lcom/android/server/A52sxqUsbStateReceiver;

    invoke-direct {v1, p0}, Lcom/android/server/A52sxqUsbStateReceiver;-><init>(Lcom/android/server/BatteryService;)V

    new-instance v2, Landroid/content/IntentFilter;

    const-string v3, "android.hardware.usb.action.USB_STATE"

    invoke-direct {v2, v3}, Landroid/content/IntentFilter;-><init>(Ljava/lang/String;)V

    const/4 v3, 0x0

    iget-object v4, p0, Lcom/android/server/BatteryService;->mHandler:Landroid/os/Handler;

    const/4 v5, 0x4

    invoke-virtual/range {v0 .. v5}, Landroid/content/Context;->registerReceiver(Landroid/content/BroadcastReceiver;Landroid/content/IntentFilter;Ljava/lang/String;Landroid/os/Handler;I)Landroid/content/Intent;

    :cond_ret
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catch_0

    return-void

    :catch_0
    move-exception v0

    return-void
.end method
"""


def _patch_a52sxq_usb_plugged_type(out_dir: str) -> bool:
    """Report BATTERY_PLUGGED_USB when Samsung PDIC marks AC online with USB data CONFIGURED."""
    bs = _find_smali(
        out_dir, os.path.join("com", "android", "server", "BatteryService.smali")
    )
    if not bs:
        return False

    changed = False
    receiver_path = os.path.join(
        os.path.dirname(bs), "A52sxqUsbStateReceiver.smali"
    )
    if (
        not os.path.isfile(receiver_path)
        or open(receiver_path).read() != _A52SXQ_USB_STATE_RECEIVER_SMALI
    ):
        with open(receiver_path, "w") as f:
            f.write(_A52SXQ_USB_STATE_RECEIVER_SMALI)
        changed = True

    with open(bs, "r") as f:
        text = f.read()
    original = text

    plug_match, _ = _method_block(
        text, "plugType(Landroid/hardware/health/HealthInfo;)I"
    )
    if plug_match and "a52sxqUsbDataActive" not in plug_match.group(0):
        ac_re = re.compile(
            r"(iget-boolean v0, p0, Landroid/hardware/health/HealthInfo;->chargerAcOnline:Z\s+"
            r"if-eqz v0, (:cond_\w+)\s+)"
            r"const/4 v0, 0x1\s+"
            r"return v0"
        )
        ac_m = ac_re.search(plug_match.group(0))
        new_block, count = ac_re.subn(
            r"\1"
            "invoke-static {}, Lcom/android/server/BatteryService;->a52sxqUsbDataActive()Z\n\n"
            "    move-result v0\n\n"
            "    if-eqz v0, :cond_a52sxq_ac\n\n"
            "    const/4 v0, 0x0\n\n"
            "    iput-boolean v0, p0, Landroid/hardware/health/HealthInfo;->chargerAcOnline:Z\n\n"
            "    const/4 v0, 0x1\n\n"
            "    iput-boolean v0, p0, Landroid/hardware/health/HealthInfo;->chargerUsbOnline:Z\n\n"
            "    const/4 v0, 0x2\n\n"
            "    return v0\n\n"
            "    :cond_a52sxq_ac\n"
            "    const/4 v0, 0x1\n\n"
            "    return v0",
            plug_match.group(0),
            count=1,
        )
        if count:
            # Real unplug (AC offline): drop the USB latch.
            off_label = f"    {ac_m.group(2)}\n"
            if new_block.count(off_label) == 1:
                new_block = new_block.replace(
                    off_label,
                    off_label
                    + "    const/4 v0, 0x0\n\n"
                    "    sput-boolean v0, Lcom/android/server/BatteryService;"
                    "->sA52sxqUsbLatched:Z\n\n",
                    1,
                )
            text = (
                text[: plug_match.start()]
                + new_block
                + text[plug_match.end() :]
            )

    boot_match, _ = _method_block(text, "onBootPhase(I)V")
    if boot_match and "a52sxqRegisterUsbReceiver" not in boot_match.group(0):
        boot_re = re.compile(
            r"(invoke-direct \{p0\}, Lcom/android/server/BatteryService;"
            r"->updateBatteryWarningLevelLocked\(\)V\s+"
            r"monitor-exit v0\n)"
        )
        new_boot, count = boot_re.subn(
            r"\1\n"
            "    invoke-direct {p0}, Lcom/android/server/BatteryService;"
            "->a52sxqRegisterUsbReceiver()V\n",
            boot_match.group(0),
            count=1,
        )
        if count:
            text = (
                text[: boot_match.start()]
                + new_boot
                + text[boot_match.end() :]
            )

    if ".method private static a52sxqUsbDataActive()Z" not in text:
        end = text.rfind(".end class")
        if end != -1:
            text = (
                text[:end]
                + _A52SXQ_BATTERY_USB_HELPERS_SMALI
                + "\n.end class"
                + text[end + len(".end class") :]
            )
        else:
            text = text.rstrip() + "\n" + _A52SXQ_BATTERY_USB_HELPERS_SMALI

    if text != original:
        with open(bs, "w") as f:
            f.write(text)
        changed = True

    return changed


_A52SXQ_FACE_SYNC_HELPER_SMALI = """.class public final Lcom/android/server/biometrics/sensors/face/sense/A52sxqFaceSyncHelper;
.super Ljava/lang/Object;
.source ""


# direct methods
.method public static onFacesRemoved(Landroid/content/Context;I)V
    .locals 5

    if-nez p0, :cond_begin

    return-void

    :cond_begin
    invoke-static {}, Landroid/os/Binder;->clearCallingIdentity()J

    move-result-wide v0

    :try_start_0
    invoke-static {}, Landroid/app/ActivityManager;->getCurrentUser()I

    move-result v2

    invoke-static {p1}, Lcom/android/server/biometrics/sensors/face/FaceUtils;->getLegacyInstance(I)Lcom/android/server/biometrics/sensors/face/FaceUtils;

    move-result-object v3

    invoke-virtual {v3, p0, v2}, Lcom/android/server/biometrics/sensors/face/FaceUtils;->getBiometricsForUser(Landroid/content/Context;I)Ljava/util/List;

    move-result-object v3

    if-eqz v3, :cond_clear

    invoke-interface {v3}, Ljava/util/List;->isEmpty()Z

    move-result v3

    if-eqz v3, :cond_done

    :cond_clear
    invoke-virtual {p0}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;

    move-result-object v3

    if-eqz v3, :cond_done

    const-string v4, "enrolled_face_id_to_name"

    const/4 p1, 0x0

    invoke-static {v3, v4, p1, v2}, Landroid/provider/Settings$Secure;->putStringForUser(Landroid/content/ContentResolver;Ljava/lang/String;Ljava/lang/String;I)Z

    const-string v4, "key_face_templates_enrolled"

    const/4 p1, 0x0

    invoke-static {v3, v4, p1, v2}, Landroid/provider/Settings$Secure;->putIntForUser(Landroid/content/ContentResolver;Ljava/lang/String;II)Z
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_0

    :catchall_0
    :cond_done
    invoke-static {v0, v1}, Landroid/os/Binder;->restoreCallingIdentity(J)V

    return-void
.end method

.method public static postOrDelayAfterBind(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;ILjava/lang/Runnable;)V
    .locals 3

    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->getService(I)Lvendor/aospa/biometrics/face/ISenseService;

    move-result-object v0

    if-nez v0, :cond_post

    invoke-virtual {p0, p1}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->bindService(I)Z

    move-result v0

    if-eqz v0, :cond_post

    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHandler:Landroid/os/Handler;

    const-wide/16 v1, 0x1f4

    invoke-virtual {v0, p2, v1, v2}, Landroid/os/Handler;->postDelayed(Ljava/lang/Runnable;J)Z

    return-void

    :cond_post
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mHandler:Landroid/os/Handler;

    invoke-virtual {v0, p2}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z

    return-void
.end method

.method public static syncEnrolledFaces(Landroid/content/Context;ILjava/util/List;)V
    .locals 8

    if-eqz p0, :cond_ret

    if-eqz p2, :cond_ret

    invoke-interface {p2}, Ljava/util/List;->isEmpty()Z

    move-result v0

    if-eqz v0, :cond_begin

    :cond_ret
    return-void

    :cond_begin
    invoke-static {}, Landroid/os/Binder;->clearCallingIdentity()J

    move-result-wide v0

    :try_start_0
    invoke-virtual {p0}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;

    move-result-object v2

    if-eqz v2, :cond_done

    const-string v3, "enrolled_face_id_to_name"

    invoke-static {v2, v3, p1}, Landroid/provider/Settings$Secure;->getStringForUser(Landroid/content/ContentResolver;Ljava/lang/String;I)Ljava/lang/String;

    move-result-object v3

    invoke-static {v3}, Landroid/text/TextUtils;->isEmpty(Ljava/lang/CharSequence;)Z

    move-result v3

    if-eqz v3, :cond_done

    const-string v3, "enrolled_face_id_to_name_study"

    invoke-static {v2, v3, p1}, Landroid/provider/Settings$Secure;->getStringForUser(Landroid/content/ContentResolver;Ljava/lang/String;I)Ljava/lang/String;

    move-result-object v3

    invoke-static {v3}, Landroid/text/TextUtils;->isEmpty(Ljava/lang/CharSequence;)Z

    move-result v3

    if-eqz v3, :cond_done

    new-instance v3, Ljava/lang/StringBuilder;

    invoke-direct {v3}, Ljava/lang/StringBuilder;-><init>()V

    invoke-interface {p2}, Ljava/util/List;->size()I

    move-result v4

    const/4 v5, 0x0

    :goto_0
    if-ge v5, v4, :cond_loop_done

    invoke-interface {p2, v5}, Ljava/util/List;->get(I)Ljava/lang/Object;

    move-result-object v6

    check-cast v6, Landroid/hardware/face/Face;

    if-eqz v6, :cond_next

    invoke-virtual {v3}, Ljava/lang/StringBuilder;->length()I

    move-result v7

    if-lez v7, :cond_append

    const/16 v7, 0x3b

    invoke-virtual {v3, v7}, Ljava/lang/StringBuilder;->append(C)Ljava/lang/StringBuilder;

    :cond_append
    invoke-virtual {v6}, Landroid/hardware/face/Face;->getBiometricId()I

    move-result v7

    invoke-virtual {v3, v7}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    const/16 v7, 0x2c

    invoke-virtual {v3, v7}, Ljava/lang/StringBuilder;->append(C)Ljava/lang/StringBuilder;

    :cond_next
    add-int/lit8 v5, v5, 0x1

    goto :goto_0

    :cond_loop_done
    invoke-virtual {v3}, Ljava/lang/StringBuilder;->length()I

    move-result v4

    if-lez v4, :cond_done

    const-string v4, "enrolled_face_id_to_name"

    invoke-virtual {v3}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object v3

    invoke-static {v2, v4, v3, p1}, Landroid/provider/Settings$Secure;->putStringForUser(Landroid/content/ContentResolver;Ljava/lang/String;Ljava/lang/String;I)Z

    const-string v4, "key_face_templates_enrolled"

    const/4 v5, 0x1

    invoke-static {v2, v4, v5, p1}, Landroid/provider/Settings$Secure;->putIntForUser(Landroid/content/ContentResolver;Ljava/lang/String;II)Z
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_0

    :catchall_0
    :cond_done
    invoke-static {v0, v1}, Landroid/os/Binder;->restoreCallingIdentity(J)V

    return-void
.end method
"""


def _patch_a52sxq_face_sense(out_dir: str) -> bool:
    stock_root = os.path.abspath(
        os.path.join(
            os.path.dirname(__file__), "..", "..", "..", "a52sxq_stock"
        )
    )
    sense_smali = os.path.join(stock_root, "face", "sense_smali")
    if not os.path.isdir(sense_smali):
        return False

    target_dir_name = _a52sxq_last_smali_dir(out_dir)
    if target_dir_name is None:
        return False
    target_root = os.path.join(out_dir, target_dir_name)

    changed = False
    for sub in (
        os.path.join(
            "com",
            "android",
            "server",
            "biometrics",
            "sensors",
            "face",
            "sense",
        ),
        os.path.join("vendor", "aospa", "biometrics", "face"),
    ):
        source = os.path.join(sense_smali, sub)
        target = os.path.join(target_root, sub)
        if not os.path.isdir(source):
            continue
        if os.path.isdir(target):
            continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copytree(source, target)
        changed = True

    sense_provider = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "biometrics",
            "sensors",
            "face",
            "sense",
            "SenseProvider.smali",
        ),
    )
    if sense_provider:
        helper_path = os.path.join(
            os.path.dirname(sense_provider), "A52sxqFaceSyncHelper.smali"
        )
        if (
            not os.path.isfile(helper_path)
            or open(helper_path).read() != _A52SXQ_FACE_SYNC_HELPER_SMALI
        ):
            with open(helper_path, "w") as f:
                f.write(_A52SXQ_FACE_SYNC_HELPER_SMALI)
            changed = True

        with open(sense_provider, "r") as f:
            sp_text = f.read()
        sp_orig = sp_text

        sync_body = (
            "    .locals 1\n\n"
            "    iget p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mSensorId:I\n\n"
            "    invoke-static {p1}, Lcom/android/server/biometrics/sensors/face/FaceUtils;->getLegacyInstance(I)Lcom/android/server/biometrics/sensors/face/FaceUtils;\n\n"
            "    move-result-object p1\n\n"
            "    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->mContext:Landroid/content/Context;\n\n"
            "    invoke-virtual {p1, v0, p2}, Lcom/android/server/biometrics/sensors/face/FaceUtils;->getBiometricsForUser(Landroid/content/Context;I)Ljava/util/List;\n\n"
            "    move-result-object p0\n\n"
            "    invoke-static {v0, p2, p0}, Lcom/android/server/biometrics/sensors/face/sense/A52sxqFaceSyncHelper;->syncEnrolledFaces(Landroid/content/Context;ILjava/util/List;)V\n\n"
            "    return-object p0"
        )
        enrolled_match, _ = _method_block(
            sp_text, "getEnrolledFaces(II)Ljava/util/List;"
        )
        if (
            enrolled_match
            and "A52sxqFaceSyncHelper;->syncEnrolledFaces"
            not in enrolled_match.group(0)
        ):
            sp_text, _ = _replace_method_body(
                sp_text, "getEnrolledFaces(II)Ljava/util/List;", sync_body
            )

        for sig in (
            "scheduleRemove(ILandroid/os/IBinder;IILandroid/hardware/face/IFaceServiceReceiver;Ljava/lang/String;)V",
            "scheduleRemoveAll(ILandroid/os/IBinder;ILandroid/hardware/face/IFaceServiceReceiver;Ljava/lang/String;)V",
        ):
            m, _ = _method_block(sp_text, sig)
            if m and "postOrDelayAfterBind" not in m.group(0):
                post_call = "invoke-virtual {p1, v0}, Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z"
                if post_call in m.group(0):
                    new_blk = m.group(0).replace(
                        post_call,
                        "invoke-static {p0, v2, v0}, Lcom/android/server/biometrics/sensors/face/sense/A52sxqFaceSyncHelper;->postOrDelayAfterBind(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;ILjava/lang/Runnable;)V",
                        1,
                    )
                    sp_text = (
                        sp_text[: m.start()] + new_blk + sp_text[m.end() :]
                    )

        if sp_text != sp_orig:
            with open(sense_provider, "w") as f:
                f.write(sp_text)
            changed = True

    hal_ctrl = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "biometrics",
            "sensors",
            "face",
            "sense",
            "SenseProvider$HalResultController.smali",
        ),
    )
    if hal_ctrl:
        with open(hal_ctrl, "r") as f:
            hc_text = f.read()
        rm_match, _ = _method_block(hc_text, "lambda$onRemoved$4([I)V")
        if rm_match:
            rm_orig = rm_match.group(0)
            rm_blk = re.sub(
                r"(if-ge v1, v4, :cond_2\n)\n"
                r"    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider\$HalResultController;->mContext:Landroid/content/Context;\n\n"
                r"    iget v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider\$HalResultController;->mSensorId:I\n\n"
                r"    invoke-static \{v0, v1\}, Lcom/android/server/biometrics/sensors/face/sense/A52sxqFaceSyncHelper;->onFacesRemoved\(Landroid/content/Context;I\)V\n",
                r"\1",
                rm_orig,
                count=1,
            )
            if (
                "A52sxqFaceSyncHelper;->onFacesRemoved" not in rm_blk
                and "\n    :cond_2\n" in rm_blk
            ):
                rm_blk = rm_blk.replace(
                    "\n    :cond_2\n",
                    "\n    :cond_2\n\n"
                    "    iget-object v4, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$HalResultController;->mContext:Landroid/content/Context;\n\n"
                    "    iget v5, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$HalResultController;->mSensorId:I\n\n"
                    "    invoke-static {v4, v5}, Lcom/android/server/biometrics/sensors/face/sense/A52sxqFaceSyncHelper;->onFacesRemoved(Landroid/content/Context;I)V\n",
                    1,
                )
            if rm_blk != rm_orig:
                hc_text = (
                    hc_text[: rm_match.start()]
                    + rm_blk
                    + hc_text[rm_match.end() :]
                )
                with open(hal_ctrl, "w") as f:
                    f.write(hc_text)
                changed = True

    auth_service = _find_smali(
        out_dir,
        os.path.join(
            "com", "android", "server", "biometrics", "AuthService.smali"
        ),
    )
    if auth_service:
        with open(auth_service, "r") as f:
            text = f.read()
        if "SenseUtils;->canUseProvider" not in text:
            method_start = text.find(
                ".method private static registerFaceSensors("
            )
            if method_start != -1:
                anchor = 'const-string v1, "AuthService"\n'
                pos = text.find(anchor, method_start)
                if pos != -1:
                    insert_at = pos + len(anchor)
                    injection = (
                        "\n"
                        "    invoke-static {}, Lcom/android/server/biometrics"
                        "/sensors/face/sense/SenseUtils;->canUseProvider()Z\n"
                        "\n"
                        "    move-result v0\n"
                        "\n"
                        "    if-nez v0, :cond_1\n"
                    )
                    text = text[:insert_at] + injection + text[insert_at:]
                    with open(auth_service, "w") as f:
                        f.write(text)
                    changed = True

    wrapper_rel = os.path.join(
        "com",
        "android",
        "server",
        "biometrics",
        "sensors",
        "face",
        "FaceService$FaceServiceWrapper.smali",
    )
    wrapper = _find_smali(out_dir, wrapper_rel)
    if wrapper:
        with open(wrapper, "r") as f:
            text = f.read()
        modified = False

        if ":cond_a52_sense_orig" not in text:
            providers_start = text.find(
                ".method private getProviders("
                "Landroid/hardware/face/FaceSensorConfigurations;)"
                "Ljava/util/List;"
            )
            if providers_start != -1:
                anchor = (
                    "    invoke-direct {v0}, Ljava/util/ArrayList;"
                    "-><init>()V\n"
                )
                pos = text.find(anchor, providers_start)
                if pos != -1:
                    insert_at = pos + len(anchor)
                    injection = (
                        "\n"
                        "    invoke-static {}, Lcom/android/server/biometrics"
                        "/sensors/face/sense/SenseUtils;->canUseProvider()Z\n"
                        "\n"
                        "    move-result v1\n"
                        "\n"
                        "    if-eqz v1, :cond_a52_sense_orig\n"
                        "\n"
                        "    invoke-direct {p0}, Lcom/android/server"
                        "/biometrics/sensors/face/FaceService"
                        "$FaceServiceWrapper;->getSenseProviders()"
                        "Ljava/util/List;\n"
                        "\n"
                        "    move-result-object v1\n"
                        "\n"
                        "    invoke-interface {v0, v1}, Ljava/util/List;"
                        "->addAll(Ljava/util/Collection;)Z\n"
                        "\n"
                        "    return-object v0\n"
                        "\n"
                        "    :cond_a52_sense_orig\n"
                    )
                    text = text[:insert_at] + injection + text[insert_at:]
                    modified = True

        reg_start = text.find(
            ".method public registerAuthenticators("
            "Landroid/hardware/face/FaceSensorConfigurations;)V"
        )
        end = text.find("\n.end method", reg_start) if reg_start != -1 else -1
        if (
            reg_start != -1
            and end != -1
            and "canUseProvider" not in text[reg_start:end]
        ):
            anchor = "    if-nez v0, :cond_0\n"
            pos = text.find(anchor, reg_start)
            if pos != -1 and pos < end:
                insert_at = pos + len(anchor)
                injection = (
                    "\n"
                    "    invoke-static {}, Lcom/android/server/biometrics"
                    "/sensors/face/sense/SenseUtils;->canUseProvider()Z\n"
                    "\n"
                    "    move-result v0\n"
                    "\n"
                    "    if-nez v0, :cond_0\n"
                )
                text = text[:insert_at] + injection + text[insert_at:]
                modified = True

        if ".method private getSenseProviders" not in text:
            sense_method = """
.method private getSenseProviders()Ljava/util/List;
    .locals 10

    new-instance v0, Ljava/util/ArrayList;

    invoke-direct {v0}, Ljava/util/ArrayList;-><init>()V

    new-instance v1, Landroid/hardware/face/FaceSensorPropertiesInternal;

    new-instance v5, Ljava/util/ArrayList;

    invoke-direct {v5}, Ljava/util/ArrayList;-><init>()V

    const/4 v8, 0x0

    const/4 v9, 0x0

    const/16 v2, 0x3f0

    const/4 v3, 0x1

    const/4 v4, 0x1

    const/4 v6, 0x1

    const/4 v7, 0x0

    invoke-direct/range {v1 .. v9}, Landroid/hardware/face/FaceSensorPropertiesInternal;-><init>(IIILjava/util/List;IZZZ)V

    new-instance v2, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

    iget-object v3, p0, Lcom/android/server/biometrics/sensors/face/FaceService$FaceServiceWrapper;->this$0:Lcom/android/server/biometrics/sensors/face/FaceService;

    invoke-virtual {v3}, Lcom/android/server/biometrics/sensors/face/FaceService;->getContext()Landroid/content/Context;

    move-result-object v3

    iget-object v4, p0, Lcom/android/server/biometrics/sensors/face/FaceService$FaceServiceWrapper;->this$0:Lcom/android/server/biometrics/sensors/face/FaceService;

    invoke-static {v4}, Lcom/android/server/biometrics/sensors/face/FaceService;->-$$Nest$fgetmBiometricStateCallback(Lcom/android/server/biometrics/sensors/face/FaceService;)Lcom/android/server/biometrics/sensors/BiometricStateCallback;

    move-result-object v4

    iget-object p0, p0, Lcom/android/server/biometrics/sensors/face/FaceService$FaceServiceWrapper;->this$0:Lcom/android/server/biometrics/sensors/face/FaceService;

    invoke-static {p0}, Lcom/android/server/biometrics/sensors/face/FaceService;->-$$Nest$fgetmLockoutResetDispatcher(Lcom/android/server/biometrics/sensors/face/FaceService;)Lcom/android/server/biometrics/sensors/LockoutResetDispatcher;

    move-result-object p0

    invoke-direct {v2, v3, v4, v1, p0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;-><init>(Landroid/content/Context;Lcom/android/server/biometrics/sensors/BiometricStateCallback;Landroid/hardware/face/FaceSensorPropertiesInternal;Lcom/android/server/biometrics/sensors/LockoutResetDispatcher;)V

    invoke-interface {v0, v2}, Ljava/util/List;->add(Ljava/lang/Object;)Z

    return-object v0
.end method
"""
            text = text.rstrip() + "\n" + sense_method
            modified = True

        if modified:
            with open(wrapper, "w") as f:
                f.write(text)
            changed = True

    starter_req = _find_smali(
        out_dir,
        os.path.join(
            "com", "android", "server", "wm", "ActivityStarter$Request.smali"
        ),
    )
    if starter_req:
        with open(starter_req, "r") as f:
            text = f.read()
        if "maybeRedirectFaceEnroll" not in text:
            resolve_start = text.find(
                ".method resolveActivity("
                "Lcom/android/server/wm/ActivityTaskSupervisor;)V"
            )
            if resolve_start != -1:
                anchor = "    move-object/from16 v1, p0\n"
                pos = text.find(anchor, resolve_start)
                end = text.find("\n.end method", resolve_start)
                if pos != -1 and (end == -1 or pos < end):
                    insert_at = pos + len(anchor)
                    injection = (
                        "\n"
                        "    iget-object v0, v1, Lcom/android/server/wm/"
                        "ActivityStarter$Request;->intent:"
                        "Landroid/content/Intent;\n"
                        "\n"
                        "    invoke-static {v0}, Lcom/android/server/biometrics"
                        "/sensors/face/sense/SenseUtils;"
                        "->maybeRedirectFaceEnroll(Landroid/content/Intent;)V\n"
                    )
                    text = text[:insert_at] + injection + text[insert_at:]
                    with open(starter_req, "w") as f:
                        f.write(text)
                    changed = True

    scheduler = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "biometrics",
            "sensors",
            "BiometricScheduler.smali",
        ),
    )
    if scheduler:
        with open(scheduler, "r") as f:
            text = f.read()
        if ":cond_a52_has_retriever" not in text:
            anchor_line = (
                "    iget-object v0, p0, Lcom/android/server/biometrics"
                "/sensors/BiometricScheduler;->mCurrentUserRetriever:"
                "Ljava/util/function/Supplier;\n"
            )
            if text.count(anchor_line) == 1:
                injection = (
                    "\n"
                    "    if-nez v0, :cond_a52_has_retriever\n"
                    "\n"
                    "    invoke-virtual {p0}, Lcom/android/server/biometrics"
                    "/sensors/BiometricScheduler;"
                    "->startNextOperationIfIdle()V\n"
                    "\n"
                    "    return-void\n"
                    "\n"
                    "    :cond_a52_has_retriever\n"
                )
                text = text.replace(anchor_line, anchor_line + injection, 1)
                with open(scheduler, "w") as f:
                    f.write(text)
                changed = True

    return changed


_A52SXQ_RAISE_TO_WAKE_SMALI = r""".class public Lcom/android/server/policy/A52sxqRaiseToWakeHelper;
.super Landroid/hardware/TriggerEventListener;
.source "A52sxqRaiseToWakeHelper.java"


# static fields
.field static sInstance:Lcom/android/server/policy/A52sxqRaiseToWakeHelper;

.field static sPowerManager:Landroid/os/PowerManager;

.field static sSensor:Landroid/hardware/Sensor;

.field static sSensorManager:Landroid/hardware/SensorManager;


# direct methods
.method public constructor <init>()V
    .locals 0

    invoke-direct {p0}, Landroid/hardware/TriggerEventListener;-><init>()V

    return-void
.end method

.method public static onScreenOff(Landroid/content/Context;)V
    .locals 4

    if-nez p0, :cond_begin

    return-void

    :cond_begin
    :try_start_0
    invoke-virtual {p0}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;

    move-result-object v0

    const-string v1, "oplus_customize_gesture_wake_up_arouse"

    const/4 v2, 0x0

    invoke-static {v0, v1, v2}, Landroid/provider/Settings$Secure;->getInt(Landroid/content/ContentResolver;Ljava/lang/String;I)I

    move-result v0

    if-nez v0, :cond_enabled

    invoke-static {p0}, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->onScreenOn(Landroid/content/Context;)V

    goto :cond_done

    :cond_enabled
    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensorManager:Landroid/hardware/SensorManager;

    if-nez v0, :cond_have_sm

    const-string v1, "sensor"

    invoke-virtual {p0, v1}, Landroid/content/Context;->getSystemService(Ljava/lang/String;)Ljava/lang/Object;

    move-result-object v0

    check-cast v0, Landroid/hardware/SensorManager;

    sput-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensorManager:Landroid/hardware/SensorManager;

    const-string v1, "power"

    invoke-virtual {p0, v1}, Landroid/content/Context;->getSystemService(Ljava/lang/String;)Ljava/lang/Object;

    move-result-object v0

    check-cast v0, Landroid/os/PowerManager;

    sput-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sPowerManager:Landroid/os/PowerManager;

    :cond_have_sm
    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensorManager:Landroid/hardware/SensorManager;

    if-eqz v0, :cond_done

    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensor:Landroid/hardware/Sensor;

    if-nez v0, :cond_have_sensor

    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensorManager:Landroid/hardware/SensorManager;

    const/16 v1, 0x19

    const/4 v2, 0x1

    invoke-virtual {v0, v1, v2}, Landroid/hardware/SensorManager;->getDefaultSensor(IZ)Landroid/hardware/Sensor;

    move-result-object v0

    sput-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensor:Landroid/hardware/Sensor;

    if-nez v0, :cond_have_sensor

    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensorManager:Landroid/hardware/SensorManager;

    const/16 v1, 0x19

    invoke-virtual {v0, v1}, Landroid/hardware/SensorManager;->getDefaultSensor(I)Landroid/hardware/Sensor;

    move-result-object v0

    sput-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensor:Landroid/hardware/Sensor;

    :cond_have_sensor
    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensor:Landroid/hardware/Sensor;

    if-eqz v0, :cond_done

    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sInstance:Lcom/android/server/policy/A52sxqRaiseToWakeHelper;

    if-nez v0, :cond_have_instance

    new-instance v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;

    invoke-direct {v0}, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;-><init>()V

    sput-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sInstance:Lcom/android/server/policy/A52sxqRaiseToWakeHelper;

    :cond_have_instance
    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensorManager:Landroid/hardware/SensorManager;

    sget-object v1, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sInstance:Lcom/android/server/policy/A52sxqRaiseToWakeHelper;

    sget-object v2, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensor:Landroid/hardware/Sensor;

    invoke-virtual {v0, v1, v2}, Landroid/hardware/SensorManager;->requestTriggerSensor(Landroid/hardware/TriggerEventListener;Landroid/hardware/Sensor;)Z

    move-result v0

    const-string v0, "A52sxqRaiseToWake"

    const-string v1, "armed pickup sensor"

    invoke-static {v0, v1}, Landroid/util/Slog;->d(Ljava/lang/String;Ljava/lang/String;)I

    :cond_done
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catch_all

    return-void

    :catch_all
    move-exception v0

    const-string v1, "A52sxqRaiseToWake"

    const-string v2, "onScreenOff failed"

    invoke-static {v1, v2, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    return-void
.end method

.method public static onScreenOn(Landroid/content/Context;)V
    .locals 3

    :try_start_0
    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensorManager:Landroid/hardware/SensorManager;

    if-eqz v0, :cond_done

    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensor:Landroid/hardware/Sensor;

    if-eqz v0, :cond_done

    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sInstance:Lcom/android/server/policy/A52sxqRaiseToWakeHelper;

    if-eqz v0, :cond_done

    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensorManager:Landroid/hardware/SensorManager;

    sget-object v1, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sInstance:Lcom/android/server/policy/A52sxqRaiseToWakeHelper;

    sget-object v2, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sSensor:Landroid/hardware/Sensor;

    invoke-virtual {v0, v1, v2}, Landroid/hardware/SensorManager;->cancelTriggerSensor(Landroid/hardware/TriggerEventListener;Landroid/hardware/Sensor;)Z

    :cond_done
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catch_all

    return-void

    :catch_all
    move-exception v0

    const-string v1, "A52sxqRaiseToWake"

    const-string v2, "onScreenOn failed"

    invoke-static {v1, v2, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    return-void
.end method


# virtual methods
.method public onTrigger(Landroid/hardware/TriggerEvent;)V
    .locals 5

    :try_start_0
    sget-object v0, Lcom/android/server/policy/A52sxqRaiseToWakeHelper;->sPowerManager:Landroid/os/PowerManager;

    if-eqz v0, :cond_done

    invoke-virtual {v0}, Landroid/os/PowerManager;->isInteractive()Z

    move-result v1

    if-nez v1, :cond_done

    invoke-static {}, Landroid/os/SystemClock;->uptimeMillis()J

    move-result-wide v1

    const/4 v3, 0x4

    const-string v4, "a52sxq:raise_to_wake"

    invoke-virtual {v0, v1, v2, v3, v4}, Landroid/os/PowerManager;->wakeUp(JILjava/lang/String;)V

    const-string v0, "A52sxqRaiseToWake"

    const-string v1, "pickup triggered -> waking screen"

    invoke-static {v0, v1}, Landroid/util/Slog;->i(Ljava/lang/String;Ljava/lang/String;)I

    :cond_done
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catch_all

    return-void

    :catch_all
    move-exception v0

    const-string v1, "A52sxqRaiseToWake"

    const-string v2, "onTrigger failed"

    invoke-static {v1, v2, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    return-void
.end method
"""


def _patch_a52sxq_raise_to_wake(out_dir: str) -> bool:
    target = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "policy",
            "PhoneWindowManagerExtImpl.smali",
        ),
    )
    if not target:
        return False
    with open(target, "r") as f:
        text = f.read()
    changed = False

    helper_path = os.path.join(
        os.path.dirname(target), "A52sxqRaiseToWakeHelper.smali"
    )
    if not os.path.isfile(helper_path):
        with open(helper_path, "w") as f:
            f.write(_A52SXQ_RAISE_TO_WAKE_SMALI)
        changed = True

    if "A52sxqRaiseToWakeHelper" not in text:
        hooks = (
            (
                ".method public startedGoingToSleep()V",
                "onScreenOff",
            ),
            (
                ".method public finishedWakingUp()V",
                "onScreenOn",
            ),
        )
        for signature, call in hooks:
            method_re = re.compile(
                r"(" + re.escape(signature) + r"\n    \.locals \d+\n)"
            )
            match = method_re.search(text)
            if not match:
                continue
            injection = (
                "\n"
                "    iget-object v0, p0, Lcom/android/server/policy/"
                "PhoneWindowManagerExtImpl;->mContext:"
                "Landroid/content/Context;\n"
                "\n"
                "    invoke-static {v0}, Lcom/android/server/policy/"
                "A52sxqRaiseToWakeHelper;->"
                + call
                + "(Landroid/content/Context;)V\n"
            )
            text = text[: match.end(1)] + injection + text[match.end(1) :]
            changed = True

    if changed:
        with open(target, "w") as f:
            f.write(text)
    return changed


_A52SXQ_PANEL_STUB_SMALI = r""".class public Lcom/android/server/display/A52sxqDisplayPanelFeatureStub;
.super Landroid/os/Binder;
.source "A52sxqDisplayPanelFeatureStub.java"


# static fields
.field static sRegistered:Z


# direct methods
.method public constructor <init>()V
    .locals 0

    invoke-direct {p0}, Landroid/os/Binder;-><init>()V

    return-void
.end method

.method public static registerOnce()V
    .locals 3

    :try_start_0
    sget-boolean v0, Lcom/android/server/display/A52sxqDisplayPanelFeatureStub;->sRegistered:Z

    if-nez v0, :cond_done

    const/4 v0, 0x1

    sput-boolean v0, Lcom/android/server/display/A52sxqDisplayPanelFeatureStub;->sRegistered:Z

    const-string v0, "vendor.oplus.hardware.displaypanelfeature.IDisplayPanelFeature/default"

    new-instance v1, Lcom/android/server/display/A52sxqDisplayPanelFeatureStub;

    invoke-direct {v1}, Lcom/android/server/display/A52sxqDisplayPanelFeatureStub;-><init>()V

    invoke-static {v0, v1}, Landroid/os/ServiceManager;->addService(Ljava/lang/String;Landroid/os/IBinder;)V

    const-string v0, "A52sxqPanelStub"

    const-string v1, "registered IDisplayPanelFeature stub"

    invoke-static {v0, v1}, Landroid/util/Slog;->i(Ljava/lang/String;Ljava/lang/String;)I

    :cond_done
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catch_all

    return-void

    :catch_all
    move-exception v0

    const-string v1, "A52sxqPanelStub"

    const-string v2, "register failed"

    invoke-static {v1, v2, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    return-void
.end method


# virtual methods
.method public onTransact(ILandroid/os/Parcel;Landroid/os/Parcel;I)Z
    .locals 6

    const/4 v0, 0x1

    if-eq p1, v0, :cond_get_value

    const/4 v0, 0x2

    if-eq p1, v0, :cond_set_value

    const/4 v0, 0x3

    if-eq p1, v0, :cond_get_info

    const v0, 0xffffff

    if-eq p1, v0, :cond_version

    const v0, 0xfffffe

    if-eq p1, v0, :cond_hash

    invoke-super {p0, p1, p2, p3, p4}, Landroid/os/Binder;->onTransact(ILandroid/os/Parcel;Landroid/os/Parcel;I)Z

    move-result v0

    return v0

    :cond_get_value
    const-string v1, "vendor.oplus.hardware.displaypanelfeature.IDisplayPanelFeature"

    invoke-virtual {p2, v1}, Landroid/os/Parcel;->enforceInterface(Ljava/lang/String;)V

    invoke-virtual {p2}, Landroid/os/Parcel;->readInt()I

    move-result v2

    invoke-virtual {p2}, Landroid/os/Parcel;->readInt()I

    move-result v3

    invoke-virtual {p3}, Landroid/os/Parcel;->writeNoException()V

    const/4 v4, 0x0

    invoke-virtual {p3, v4}, Landroid/os/Parcel;->writeInt(I)V

    if-gtz v3, :cond_have_len

    const/4 v4, 0x0

    invoke-virtual {p3, v4}, Landroid/os/Parcel;->writeIntArray([I)V

    goto :cond_true

    :cond_have_len
    new-array v4, v3, [I

    const/16 v5, 0xd3

    if-ne v2, v5, :cond_check_d9

    const/4 v2, 0x0

    const/16 v5, 0x10

    aput v5, v4, v2

    goto :cond_write_arr

    :cond_check_d9
    const/16 v5, 0xd9

    if-ne v2, v5, :cond_write_arr

    const/4 v2, 0x0

    const/4 v5, 0x7

    aput v5, v4, v2

    :cond_write_arr
    invoke-virtual {p3, v4}, Landroid/os/Parcel;->writeIntArray([I)V

    goto :cond_true

    :cond_set_value
    const-string v1, "vendor.oplus.hardware.displaypanelfeature.IDisplayPanelFeature"

    invoke-virtual {p2, v1}, Landroid/os/Parcel;->enforceInterface(Ljava/lang/String;)V

    invoke-virtual {p3}, Landroid/os/Parcel;->writeNoException()V

    const/4 v4, 0x0

    invoke-virtual {p3, v4}, Landroid/os/Parcel;->writeInt(I)V

    goto :cond_true

    :cond_get_info
    const-string v1, "vendor.oplus.hardware.displaypanelfeature.IDisplayPanelFeature"

    invoke-virtual {p2, v1}, Landroid/os/Parcel;->enforceInterface(Ljava/lang/String;)V

    invoke-virtual {p2}, Landroid/os/Parcel;->readInt()I

    move-result v2

    invoke-virtual {p2}, Landroid/os/Parcel;->readInt()I

    move-result v3

    invoke-virtual {p3}, Landroid/os/Parcel;->writeNoException()V

    const/4 v4, 0x0

    invoke-virtual {p3, v4}, Landroid/os/Parcel;->writeInt(I)V

    if-gez v3, :cond_info_empty

    const/4 v4, 0x0

    invoke-virtual {p3, v4}, Landroid/os/Parcel;->writeStringArray([Ljava/lang/String;)V

    goto :cond_true

    :cond_info_empty
    const/4 v4, 0x0

    new-array v4, v4, [Ljava/lang/String;

    invoke-virtual {p3, v4}, Landroid/os/Parcel;->writeStringArray([Ljava/lang/String;)V

    goto :cond_true

    :cond_version
    const-string v1, "vendor.oplus.hardware.displaypanelfeature.IDisplayPanelFeature"

    invoke-virtual {p2, v1}, Landroid/os/Parcel;->enforceInterface(Ljava/lang/String;)V

    invoke-virtual {p3}, Landroid/os/Parcel;->writeNoException()V

    const/4 v4, 0x1

    invoke-virtual {p3, v4}, Landroid/os/Parcel;->writeInt(I)V

    goto :cond_true

    :cond_hash
    const-string v1, "vendor.oplus.hardware.displaypanelfeature.IDisplayPanelFeature"

    invoke-virtual {p2, v1}, Landroid/os/Parcel;->enforceInterface(Ljava/lang/String;)V

    invoke-virtual {p3}, Landroid/os/Parcel;->writeNoException()V

    const-string v4, "86d5512f98a34fe15c70d7bb459d3f7e853bcde3"

    invoke-virtual {p3, v4}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V

    goto :cond_true

    :cond_true
    const/4 v0, 0x1

    return v0
.end method
"""


def _patch_a52sxq_display_panel_feature_stub(out_dir: str) -> bool:
    changed = False

    dms_ext = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "display",
            "DisplayManagerServiceExtImpl.smali",
        ),
    )

    target_dir = None
    if dms_ext:
        target_dir = os.path.dirname(dms_ext)
    else:
        for candidate in ("smali", "smali_classes2"):
            probe = os.path.join(
                out_dir, candidate, "com", "android", "server", "display"
            )
            if os.path.isdir(probe):
                target_dir = probe
                break
    if target_dir is None:
        return False

    stub_path = os.path.join(target_dir, "A52sxqDisplayPanelFeatureStub.smali")
    if not os.path.isfile(stub_path) or (
        open(stub_path).read() != _A52SXQ_PANEL_STUB_SMALI
    ):
        with open(stub_path, "w") as f:
            f.write(_A52SXQ_PANEL_STUB_SMALI)
        changed = True

    if dms_ext:
        with open(dms_ext, "r") as f:
            text = f.read()
        if "A52sxqDisplayPanelFeatureStub" not in text:
            ctor_start = text.find(
                ".method public constructor <init>(Ljava/lang/Object;)V"
            )
            if ctor_start != -1:
                anchor = (
                    "    invoke-direct {p0}, Ljava/lang/Object;-><init>()V\n"
                )
                pos = text.find(anchor, ctor_start)
                end = text.find("\n.end method", ctor_start)
                if pos != -1 and (end == -1 or pos < end):
                    insert_at = pos + len(anchor)
                    injection = (
                        "\n"
                        "    invoke-static {}, Lcom/android/server/display/"
                        "A52sxqDisplayPanelFeatureStub;->registerOnce()V\n"
                    )
                    text = text[:insert_at] + injection + text[insert_at:]
                    with open(dms_ext, "w") as f:
                        f.write(text)
                    changed = True

    pwm = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "policy",
            "PhoneWindowManagerExtImpl.smali",
        ),
    )
    if pwm:
        with open(pwm, "r") as f:
            text = f.read()
        if "A52sxqDisplayPanelFeatureStub" not in text:
            method_re = re.compile(
                r"(\.method public finishedWakingUp\(\)V\n    \.locals \d+\n)"
            )
            match = method_re.search(text)
            if match:
                injection = (
                    "\n"
                    "    invoke-static {}, Lcom/android/server/display/"
                    "A52sxqDisplayPanelFeatureStub;->registerOnce()V\n"
                )
                text = text[: match.end(1)] + injection + text[match.end(1) :]
                with open(pwm, "w") as f:
                    f.write(text)
                changed = True

    return changed


_A52SXQ_CRYPTOENG_SMALI_DIR = os.path.join(
    os.path.dirname(__file__), "a52sxq_cryptoeng", "smali"
)
_A52SXQ_CRYPTOENG_REGISTER = (
    "    invoke-static {}, Lcom/android/server/a52sxq/"
    "A52sxqCryptoengService;->register()V\n"
)


def _patch_a52sxq_cryptoeng(out_dir: str) -> bool:
    """Install the software cryptoeng service into oplus-services.jar.

    ColorOS keeps the privacy password (app lock, hidden apps, Private Safe)
    in RPMB through vendor.oplus.hardware.cryptoeng.ICryptoeng, which the
    a52sxq vendor does not have. A52sxqCryptoengService (Java source and
    build.sh in a52sxq_cryptoeng/) answers the PMS commands from
    /data/system; system_server registers it once, from the same
    DisplayManagerServiceExtImpl constructor as the display panel stub.
    """
    dms_ext = _find_smali(
        out_dir,
        os.path.join(
            "com",
            "android",
            "server",
            "display",
            "DisplayManagerServiceExtImpl.smali",
        ),
    )
    if not dms_ext or not os.path.isdir(_A52SXQ_CRYPTOENG_SMALI_DIR):
        return False

    # Same dex as the hook site, as for the panel stub.
    rel = os.path.relpath(dms_ext, out_dir)
    smali_root = os.path.join(out_dir, rel.split(os.sep, 1)[0])

    changed = False
    for dirpath, _, files in os.walk(_A52SXQ_CRYPTOENG_SMALI_DIR):
        for name in files:
            if not name.endswith(".smali"):
                continue
            src = os.path.join(dirpath, name)
            dst = os.path.join(
                smali_root, os.path.relpath(src, _A52SXQ_CRYPTOENG_SMALI_DIR)
            )
            with open(src, "r") as f:
                content = f.read()
            if os.path.isfile(dst):
                with open(dst, "r") as f:
                    if f.read() == content:
                        continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, "w") as f:
                f.write(content)
            changed = True

    with open(dms_ext, "r") as f:
        text = f.read()
    if "A52sxqCryptoengService;->register()V" not in text:
        ctor_start = text.find(
            ".method public constructor <init>(Ljava/lang/Object;)V"
        )
        anchor = "    invoke-direct {p0}, Ljava/lang/Object;-><init>()V\n"
        pos = text.find(anchor, ctor_start) if ctor_start != -1 else -1
        end = text.find("\n.end method", ctor_start)
        if pos != -1 and (end == -1 or pos < end):
            insert_at = pos + len(anchor)
            text = (
                text[:insert_at]
                + "\n"
                + _A52SXQ_CRYPTOENG_REGISTER
                + text[insert_at:]
            )
            with open(dms_ext, "w") as f:
                f.write(text)
            changed = True

    return changed


def _install_a52sxq_vintf_manifest(ctx: PatchContext) -> None:
    system_ext = ctx.partition_dirs.get("system_ext")
    if not system_ext:
        return
    target = os.path.join(
        system_ext,
        "etc",
        "vintf",
        "manifest",
        "a52sxq_displaypanelfeature.xml",
    )
    os.makedirs(os.path.dirname(target), exist_ok=True)
    content = (
        '<manifest version="9.0" type="framework">\n'
        '    <hal format="aidl">\n'
        "        <name>vendor.oplus.hardware.displaypanelfeature</name>\n"
        "        <fqname>IDisplayPanelFeature/default</fqname>\n"
        "    </hal>\n"
        "</manifest>\n"
    )
    if os.path.isfile(target) and open(target).read() == content:
        return
    with open(target, "w") as f:
        f.write(content)
    os.chmod(target, 0o644)
    ctx.log("Installed a52sxq IDisplayPanelFeature VINTF manifest")


def _extract_apk_v2_cert_hex(apk_path: str) -> str | None:
    """Return the lowercase DER hex of the first signer certificate from an
    APK's v2/v3 signing block (pair ids 0x7109871a / 0xf05368c0), or None
    when the APK has no signing block."""
    import struct

    with open(apk_path, "rb") as f:
        data = f.read()
    eocd = data.rfind(b"PK\x05\x06")
    if eocd < 0:
        return None
    cd_off = struct.unpack_from("<I", data, eocd + 16)[0]
    if cd_off < 32 or data[cd_off - 16 : cd_off] != b"APK Sig Block 42":
        return None
    blk_size = struct.unpack_from("<Q", data, cd_off - 24)[0]

    def read_lp(buf: bytes, pos: int) -> tuple[int, bytes]:
        n = struct.unpack_from("<I", buf, pos)[0]
        return pos + 4 + n, buf[pos + 4 : pos + 4 + n]

    pos = cd_off - blk_size
    end = cd_off - 24
    while pos + 12 <= end:
        seq_len = struct.unpack_from("<Q", data, pos)[0]
        seq_end = pos + 8 + seq_len
        if seq_end > end:
            return None
        pair_id = struct.unpack_from("<I", data, pos + 8)[0]
        if pair_id in (0x7109871A, 0xF05368C0):
            val = data[pos + 12 : seq_end]
            _p, signers = read_lp(val, 0)
            _p, signer = read_lp(signers, 0)
            p, signed_data = read_lp(signer, 0)
            p, _digests = read_lp(signed_data, 0)
            p, certs = read_lp(signed_data, p)
            _p, cert = read_lp(certs, 0)
            return cert.hex()
        pos = seq_end
    return None


_A52SXQ_ENFORCING_CIL = """\
; a52sxq enforcing sepolicy: stub display panel feature service + init
; helper domain + allow rules for AVCs observed on the permissive build.
(type a52sxq_displaypanelfeature_service)
(roletype object_r a52sxq_displaypanelfeature_service)
(typeattributeset service_manager_type (a52sxq_displaypanelfeature_service))
(typeattributeset system_api_service (a52sxq_displaypanelfeature_service))
(allow system_server a52sxq_displaypanelfeature_service (service_manager (add find)))
(allow domain a52sxq_displaypanelfeature_service (service_manager (find)))
(type a52sxq_cryptoeng_service)
(roletype object_r a52sxq_cryptoeng_service)
(typeattributeset service_manager_type (a52sxq_cryptoeng_service))
(typeattributeset system_api_service (a52sxq_cryptoeng_service))
(allow system_server a52sxq_cryptoeng_service (service_manager (add find)))
(allow system_app a52sxq_cryptoeng_service (service_manager (find)))
(allow platform_app a52sxq_cryptoeng_service (service_manager (find)))
(allow priv_app a52sxq_cryptoeng_service (service_manager (find)))
(type a52sxq_init)
(roletype object_r a52sxq_init)
(typeattributeset domain (a52sxq_init))
(typepermissive a52sxq_init)
(allow init a52sxq_init (process (transition rlimitinh siginh noatsecure)))
(allow a52sxq_init shell_exec (file (execute read open getattr map execute_no_trans)))
(allow a52sxq_init toolbox_exec (file (execute read open getattr map execute_no_trans)))
(allow a52sxq_init system_file (file (execute read open getattr map execute_no_trans)))
(allow a52sxq_init vendor_configs_file (file (mounton getattr read open)))
(allow a52sxq_init shell_data_file (dir (search)))
(allow a52sxq_init shell_data_file (file (read open getattr)))
(allow system_server sysfs_lcd_writable (file (read write open getattr)))
(allow system_server sysfs_battery (file (read write open getattr)))
(allow system_server sysfs_touchscreen_writable (file (read write open getattr)))
(allow system_server logd_exec (file (getattr read open map execute execute_no_trans)))
(allow system_server zygote (binder (call transfer)))
(allow zygote system_server (binder (transfer)))
(allow system_suspend sysfs_battery (file (read open getattr)))
(allow netd proc_net (dir (add_name write)))
(allow netd proc_net (file (create read write open getattr)))
(allow hal_graphics_allocator_default device (chr_file (ioctl read write open getattr)))
(allow mediaserver device (chr_file (ioctl read write open getattr)))
(allow mediacodec device (chr_file (ioctl read write open getattr)))
(allow hal_thermal_default sysfs (file (read open getattr)))
(allow vendor_hal_perf_default vendor_sysfs_msm_perf (dir (add_name write)))
(allow vendor_hal_perf_default vendor_sysfs_msm_perf (file (create read write open getattr)))
(allow vendor_hal_perf_default sysfs_devices_system_cpu (dir (add_name write)))
(allow vendor_hal_perf_default sysfs_devices_system_cpu (file (create read write open getattr)))
(allow vendor_hal_perf_default vendor_sysfs_devfreq (dir (add_name write)))
(allow vendor_hal_perf_default vendor_sysfs_devfreq (file (create read write open getattr)))
(allow vendor_hal_perf_default sysfs (dir (add_name write)))
(allow vendor_hal_perf_default sysfs (file (create read write open getattr)))
(allow system_app vendor_system_prop (file (read open getattr map)))
(allow priv_app vendor_system_prop (file (read open getattr map)))
(allow priv_app_36 vendor_system_prop (file (read open getattr map)))
(allow engineermode_app vendor_system_prop (file (read open getattr map)))
(allow device_as_webcam vendor_system_prop (file (read open getattr map)))
(allow cameraserver init (unix_stream_socket (connectto)))
(allow cameraserver property_socket (sock_file (write)))
(allow platform_app sysfs_net (dir (search)))
(allow platform_app sysfs_net (file (read open getattr)))
(allow mediaprovider vendor_hal_perf2_service (service_manager (find)))
(allow device_as_webcam vendor_hal_perf2_service (service_manager (find)))
"""


def _patch_a52sxq_selinux_enforcing(
    ctx: PatchContext, stock_root: str | None = None
) -> None:
    """SELinux Enforcing boot support.

    - plat_mac_permissions.xml: signer blocks for the injected PixelOS-signed
      APKs (NfcNci -> seinfo=nfc; ParanoidSense/Iwlan/ImsMediaService ->
      seinfo=platform) so they leave u:r:zygote:s0.
    - plat_file_contexts: labels for device nodes the ColorOS policy never
      declares (/dev/ion, /dev/kmsg_debug). Unlabelled nodes fall back to the
      generic `device` type, which halts every enforcing boot: the Samsung
      keymaster HAL loops on /dev/ion, keystore2 therefore never publishes
      IKeystoreService and vold can never mount /data.
    - system_ext_service_contexts + system_ext_sepolicy(.debug).cil: service
      context + rules for the stub IDisplayPanelFeature binder service, the
      a52sxq_init domain for init.a52sxq.rc oneshots, and allow rules for
      AVCs observed live in permissive.
    """
    if stock_root is None:
        stock_root = os.path.abspath(
            os.path.join(
                os.path.dirname(__file__), "..", "..", "..", "a52sxq_stock"
            )
        )
    system = ctx.system_root()
    system_ext = ctx.partition_dirs.get("system_ext")
    if not system_ext:
        return

    # 1. mac_permissions signer blocks for injected APKs.
    mac_path = os.path.join(
        system, "etc", "selinux", "plat_mac_permissions.xml"
    )
    signer_certs = (
        (
            "nfc",
            os.path.join(
                stock_root, "nfc", "priv-app", "NfcNci", "NfcNci.apk"
            ),
        ),
        ("platform", os.path.join(stock_root, "face", "ParanoidSense.apk")),
    )
    if os.path.isfile(mac_path):
        with open(mac_path, "r", errors="surrogateescape") as f:
            mac = f.read()
        for seinfo, apk in signer_certs:
            if not os.path.isfile(apk):
                ctx.log(f"mac_permissions: {apk} missing, skipped")
                continue
            cert_hex = _extract_apk_v2_cert_hex(apk)
            if not cert_hex:
                ctx.log(f"mac_permissions: no signing cert in {apk}")
                continue
            if cert_hex in mac:
                continue
            block = (
                f'<signer signature="{cert_hex}">'
                f'<seinfo value="{seinfo}"/></signer>'
            )
            if "</policy>" not in mac:
                ctx.log("plat_mac_permissions.xml has no </policy>, skipped")
                break
            mac = mac.replace("</policy>", block + "</policy>")
            ctx.log(
                f"mac_permissions: added {seinfo} signer for {os.path.basename(apk)}"
            )
        with open(mac_path, "w", errors="surrogateescape") as f:
            f.write(mac)

    # 2. Device node labels the ColorOS policy does not carry. /dev/ion is
    #    ion_device in stock Samsung firmware; here ueventd fell back to the
    #    generic `device` type, so vendor.keymaster-4-0 was denied read on it
    #    ~200 times per boot and never registered its HAL. /dev/kmsg_debug is
    #    created by init on userdebug builds and was tmpfs-labelled, which
    #    denied crash_dump the tombstone it was trying to write.
    fc_path = os.path.join(system, "etc", "selinux", "plat_file_contexts")
    fc_line = (
        "/dev/ion u:object_r:ion_device:s0\n"
        "/dev/kmsg_debug u:object_r:kmsg_debug_device:s0\n"
    )
    if os.path.isfile(fc_path):
        with open(fc_path, "r", errors="surrogateescape") as f:
            text = f.read()
        if "u:object_r:ion_device:s0" not in text:
            if not text.endswith("\n"):
                text += "\n"
            text += (
                "# a52sxq: device nodes this policy does not label\n" + fc_line
            )
            with open(fc_path, "w", errors="surrogateescape") as f:
                f.write(text)
            ctx.log(
                "plat_file_contexts: labelled /dev/ion and /dev/kmsg_debug"
            )

    # 3. Service context for the stub IDisplayPanelFeature binder service.
    svc_ctx_path = os.path.join(
        system_ext, "etc", "selinux", "system_ext_service_contexts"
    )
    svc_lines = (
        (
            "a52sxq_displaypanelfeature_service",
            "vendor.oplus.hardware.displaypanelfeature.IDisplayPanelFeature/default "
            "u:object_r:a52sxq_displaypanelfeature_service:s0\n",
        ),
        # Software stand-in for the OnePlus cryptoeng TA (privacy password),
        # registered by system_server; see a52sxq_cryptoeng/.
        (
            "a52sxq_cryptoeng_service",
            "vendor.oplus.hardware.cryptoeng.ICryptoeng/default "
            "u:object_r:a52sxq_cryptoeng_service:s0\n",
        ),
    )
    if os.path.isfile(svc_ctx_path):
        with open(svc_ctx_path, "r", errors="surrogateescape") as f:
            text = f.read()
        added = []
        for label, svc_line in svc_lines:
            if label in text:
                continue
            if not text.endswith("\n"):
                text += "\n"
            text += svc_line
            added.append(label)
        if added:
            with open(svc_ctx_path, "w", errors="surrogateescape") as f:
                f.write(text)
            ctx.log(f"system_ext_service_contexts: added {', '.join(added)}")

    # 4. CIL rules in system_ext sepolicy (both release and debug variants).
    boot_avcs = ""
    avcs_path = os.path.join(
        ctx.patches_dir, "37", "oxygenos", "a52sxq_boot_avcs.cil"
    )
    if os.path.isfile(avcs_path):
        with open(avcs_path, "r", errors="surrogateescape") as f:
            boot_avcs = f.read().strip("\n")
    for cil in ("system_ext_sepolicy.cil", "system_ext_sepolicy_debug.cil"):
        path = os.path.join(system_ext, "etc", "selinux", cil)
        if not os.path.isfile(path):
            continue
        with open(path, "r", errors="surrogateescape") as f:
            text = f.read()
        # Replace a previously appended block instead of skipping it: with
        # --reuse-cache the tree already carries the rules from an older build,
        # and skipping would silently keep the stale policy (rule updates would
        # never reach the image).
        marker = _A52SXQ_ENFORCING_CIL.strip("\n").splitlines()[0]
        if marker in text:
            text = text[: text.index(marker)].rstrip("\n") + "\n"
        if not text.endswith("\n"):
            text += "\n"
        text += "\n" + _A52SXQ_ENFORCING_CIL
        if boot_avcs:
            text += boot_avcs + "\n"
        with open(path, "w", errors="surrogateescape") as f:
            f.write(text)
        ctx.log(f"{cil}: wrote a52sxq enforcing rules")


def _patch_a52sxq_usb_init(ctx: PatchContext) -> None:
    """Fix USB picker + USB ADB against Samsung's ffs-mtp vendor stack.

    ColorOS's init.usb.configfs.rc races with Samsung's init.qcom.usb.rc:
    - the Wi-Fi-ADB "none" block clears sys.usb.ffs.ready while adbd keeps
      running (tls_server), permanently blocking every later ffs trigger;
    - unguarded mtp.gs0/ptp.gs1 triggers bind UDC before Samsung's
      vendor.usb.use_ffs_mtp=1 ffs.mtp/ffs.ptp triggers can run;
    - cleanup only removes f1..f3 (Samsung binds up to f9 + os_desc/b.1).
    Also drops the boot-time persist.vendor.usb.config clobber in init.usb.rc
    (Samsung's empty string matches `*` and wipes sys.usb.config at boot).
    """
    system = ctx.system_root()
    if not system:
        return

    rc = os.path.join(system, "etc", "init", "hw", "init.usb.configfs.rc")
    if not os.path.isfile(rc):
        ctx.log(f"WARNING: {rc} not found; USB ffs-mtp fix skipped")
    else:
        with open(rc, "r") as f:
            text = f.read()
        if "# a52sxq ffs-mtp usb fix" not in text:
            # 1. Keep sys.usb.ffs.ready at 1 in the Wi-Fi ADB "none" block:
            #    adbd stays alive with tls_server enabled and never re-opens
            #    /dev/usb-ffs/adb/ep0, so clearing ffs.ready deadlocks every
            #    later ffs trigger (adb, mtp,adb, ...).
            tls_none = (
                "on property:sys.usb.config=none && property:sys.usb.configfs=1 "
                "&& property:persist.adb.tls_server.enable=1\n"
                '    write /config/usb_gadget/g1/UDC "none"\n'
                "    setprop sys.usb.ffs.ready 0\n"
            )
            tls_none_fixed = (
                "on property:sys.usb.config=none && property:sys.usb.configfs=1 "
                "&& property:persist.adb.tls_server.enable=1\n"
                '    write /config/usb_gadget/g1/UDC "none"\n'
            )
            if tls_none in text:
                text = text.replace(tls_none, tls_none_fixed, 1)

            # 2. Expand gadget teardown f1..f3 -> f1..f9 + os_desc/b.1
            #    (matches Samsung's init.qcom.usb.rc cleanup).
            old_rm = (
                "    rm /config/usb_gadget/g1/configs/b.1/f1\n"
                "    rm /config/usb_gadget/g1/configs/b.1/f2\n"
                "    rm /config/usb_gadget/g1/configs/b.1/f3\n"
            )
            new_rm = (
                "".join(
                    f"    rm /config/usb_gadget/g1/configs/b.1/f{i}\n"
                    for i in range(1, 10)
                )
                + "    rm /config/usb_gadget/g1/os_desc/b.1\n"
            )
            text = text.replace(old_rm, new_rm)

            # 3. Gate the legacy mtp.gs0 / ptp.gs1 triggers to non-ffs vendor
            #    stacks so they never bind UDC first on Samsung.
            legacy = [
                (
                    "on property:sys.usb.config=mtp && property:sys.usb.configfs=1\n",
                    "on property:sys.usb.config=mtp && property:sys.usb.configfs=1 "
                    "&& property:vendor.usb.use_ffs_mtp=0\n",
                ),
                (
                    "on property:sys.usb.ffs.ready=1 && property:sys.usb.config=mtp,adb"
                    " && property:sys.usb.configfs=1\n",
                    "on property:sys.usb.ffs.ready=1 && property:sys.usb.config=mtp,adb"
                    " && property:sys.usb.configfs=1"
                    " && property:vendor.usb.use_ffs_mtp=0\n",
                ),
                (
                    "on property:sys.usb.config=ptp && property:sys.usb.configfs=1\n",
                    "on property:sys.usb.config=ptp && property:sys.usb.configfs=1 "
                    "&& property:vendor.usb.use_ffs_mtp=0\n",
                ),
                (
                    "on property:sys.usb.ffs.ready=1 && property:sys.usb.config=ptp,adb"
                    " && property:sys.usb.configfs=1\n",
                    "on property:sys.usb.ffs.ready=1 && property:sys.usb.config=ptp,adb"
                    " && property:sys.usb.configfs=1"
                    " && property:vendor.usb.use_ffs_mtp=0\n",
                ),
            ]
            for old_line, new_line in legacy:
                text = text.replace(old_line, new_line, 1)

            # 4. Add ffs.mtp / ffs.ptp triggers for Samsung's use_ffs_mtp=1 stack
            #    (MtpService expects /dev/usb-ffs/mtp per sys.usb.mtp.device_type=3).
            #    Clear f1..f9 + os_desc/b.1 first so symlink never fails with EEXIST
            #    when racing with vendor's init.qcom.usb.rc triggers.
            rm_lines = (
                "".join(
                    f"    rm /config/usb_gadget/g1/configs/b.1/f{i}\n"
                    for i in range(1, 10)
                )
                + "    rm /config/usb_gadget/g1/os_desc/b.1\n"
            )
            ffs_block = (
                "\n# a52sxq ffs-mtp usb fix: Samsung vendor uses ffs.mtp/ffs.ptp\n"
                "on property:sys.usb.config=mtp && property:sys.usb.configfs=1"
                " && property:vendor.usb.use_ffs_mtp=1\n"
                + rm_lines
                + "    write /config/usb_gadget/g1/idVendor 0x18d1\n"
                "    write /config/usb_gadget/g1/idProduct 0x4ee1\n"
                '    write /config/usb_gadget/g1/configs/b.1/strings/0x409/configuration "mtp"\n'
                "    symlink /config/usb_gadget/g1/functions/ffs.mtp"
                " /config/usb_gadget/g1/configs/b.1/f1\n"
                "    symlink /config/usb_gadget/g1/configs/b.1"
                " /config/usb_gadget/g1/os_desc/b.1\n"
                "    write /config/usb_gadget/g1/UDC ${sys.usb.controller}\n"
                "    setprop sys.usb.state ${sys.usb.config}\n"
                "\n"
                "on property:sys.usb.ffs.ready=1 && property:sys.usb.config=mtp,adb"
                " && property:sys.usb.configfs=1"
                " && property:vendor.usb.use_ffs_mtp=1\n"
                + rm_lines
                + "    write /config/usb_gadget/g1/idVendor 0x18d1\n"
                "    write /config/usb_gadget/g1/idProduct 0x4ee2\n"
                '    write /config/usb_gadget/g1/configs/b.1/strings/0x409/configuration "mtp_adb"\n'
                "    symlink /config/usb_gadget/g1/functions/ffs.mtp"
                " /config/usb_gadget/g1/configs/b.1/f1\n"
                "    symlink /config/usb_gadget/g1/functions/ffs.adb"
                " /config/usb_gadget/g1/configs/b.1/f2\n"
                "    symlink /config/usb_gadget/g1/configs/b.1"
                " /config/usb_gadget/g1/os_desc/b.1\n"
                "    write /config/usb_gadget/g1/UDC ${sys.usb.controller}\n"
                "    setprop sys.usb.state ${sys.usb.config}\n"
                "\n"
                "on property:sys.usb.config=ptp && property:sys.usb.configfs=1"
                " && property:vendor.usb.use_ffs_mtp=1\n"
                + rm_lines
                + "    write /config/usb_gadget/g1/idVendor 0x18d1\n"
                "    write /config/usb_gadget/g1/idProduct 0x4ee5\n"
                '    write /config/usb_gadget/g1/configs/b.1/strings/0x409/configuration "ptp"\n'
                "    symlink /config/usb_gadget/g1/functions/ffs.ptp"
                " /config/usb_gadget/g1/configs/b.1/f1\n"
                "    symlink /config/usb_gadget/g1/configs/b.1"
                " /config/usb_gadget/g1/os_desc/b.1\n"
                "    write /config/usb_gadget/g1/UDC ${sys.usb.controller}\n"
                "    setprop sys.usb.state ${sys.usb.config}\n"
                "\n"
                "on property:sys.usb.ffs.ready=1 && property:sys.usb.config=ptp,adb"
                " && property:sys.usb.configfs=1"
                " && property:vendor.usb.use_ffs_mtp=1\n"
                + rm_lines
                + "    write /config/usb_gadget/g1/idVendor 0x18d1\n"
                "    write /config/usb_gadget/g1/idProduct 0x4ee6\n"
                '    write /config/usb_gadget/g1/configs/b.1/strings/0x409/configuration "ptp_adb"\n'
                "    symlink /config/usb_gadget/g1/functions/ffs.ptp"
                " /config/usb_gadget/g1/configs/b.1/f1\n"
                "    symlink /config/usb_gadget/g1/functions/ffs.adb"
                " /config/usb_gadget/g1/configs/b.1/f2\n"
                "    symlink /config/usb_gadget/g1/configs/b.1"
                " /config/usb_gadget/g1/os_desc/b.1\n"
                "    write /config/usb_gadget/g1/UDC ${sys.usb.controller}\n"
                "    setprop sys.usb.state ${sys.usb.config}\n"
            )
            text += ffs_block
            with open(rc, "w") as f:
                f.write(text)
            ctx.log(
                "Patched init.usb.configfs.rc for Samsung ffs-mtp USB stack"
            )

    usb_rc = os.path.join(system, "etc", "init", "hw", "init.usb.rc")
    if not os.path.isfile(usb_rc):
        ctx.log(f"WARNING: {usb_rc} not found; init.usb.rc clobber fix skipped")
    else:
        with open(usb_rc, "r") as f:
            text = f.read()
        if "# a52sxq ffs-mtp usb fix" not in text:
            clobber = (
                "#ifdef OPLUS_FEATURE_STORAGE_USB\n"
                "#Xuefeng.Peng@ANDROID.STORAGE.2112625, 2019/07/03, Add for set"
                " default sys.usb.config on boot as sometimes time sequence"
                " changed cause sys.usb.config can not be set by"
                " persist.sys.usb.config\n"
                "on boot && property:persist.vendor.usb.config=*\n"
                "    setprop sys.usb.config ${persist.vendor.usb.config}\n"
                "    setprop persist.sys.usb.config ${persist.vendor.usb.config}\n"
                "#endif/*OPLUS_FEATURE_STORAGE_USB*/\n"
            )
            if clobber in text:
                text = text.replace(
                    clobber,
                    "# a52sxq ffs-mtp usb fix: dropped boot-time"
                    " persist.vendor.usb.config clobber (Samsung's empty"
                    " value matched '*')\n",
                    1,
                )
                with open(usb_rc, "w") as f:
                    f.write(text)
                ctx.log(
                    "Dropped persist.vendor.usb.config boot clobber in init.usb.rc"
                )


def _patch_a52sxq_libui_fod_usage(ctx: PatchContext) -> bool:
    """Allow gralloc usage bit 34 (0x400000933L optical FOD spot) in /system/lib64/libui.so."""
    system_root = ctx.system_root()
    if not system_root:
        return False
    libui = os.path.join(system_root, "lib64", "libui.so")
    if not os.path.isfile(libui):
        return False

    old = bytes.fromhex("e8ffdff289ffdff2")
    new = bytes.fromhex("68ffdff209ffdff2")
    with open(libui, "rb") as f:
        data = f.read()

    if data.count(new) == 1 and old not in data:
        return False
    if data.count(old) != 1:
        ctx.log(
            "WARNING: unexpected libui.so gralloc usage mask pattern; skipped FOD bit-34 patch"
        )
        return False

    offset = data.index(old)
    patched = data[:offset] + new + data[offset + len(old) :]
    tmp_path = libui + ".tmp"
    with open(tmp_path, "wb") as f:
        f.write(patched)
    os.replace(tmp_path, libui)
    ctx.log(
        f"Patched libui.so at 0x{offset:x} to accept optical FOD gralloc bit 34"
    )
    return True


def _patch_a52sxq_global_gms(ctx: PatchContext) -> None:
    my_product = ctx.partition_dirs.get("my_product")
    if not my_product:
        return
    target = os.path.join(
        my_product, "etc", "permissions", "oplus_google_cn_gms_features.xml"
    )
    if not os.path.isfile(target):
        return
    content = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<permissions>\n"
        '    <feature name="com.google.android.feature.GOOGLE_BUILD" />\n'
        '    <feature name="com.google.android.feature.GOOGLE_EXPERIENCE" />\n'
        '    <feature name="com.google.android.feature.EXCHANGE_6_2" />\n'
        "</permissions>\n"
    )
    with open(target, "r") as f:
        if f.read() == content:
            return
    with open(target, "w") as f:
        f.write(content)
    ctx.log("Replaced CN GMS feature lock with global Google feature set")

    # Remove the CN GMS kill switch: ColorOS checks oplus.software.disable_cn_gms
    # (oplus-services.jar / OplusExSystemService / Settings) to force-disable
    # com.google.android.gms via disable_gms_apps_settings on every boot.
    control = os.path.join(
        my_product, "etc", "permissions", "oplus.feature.control_cn_gms.xml"
    )
    if os.path.isfile(control):
        os.remove(control)
        ctx.log(
            "Removed oplus.feature.control_cn_gms.xml (CN GMS kill switch)"
        )

    scan_dirs = [
        os.path.join(my_product, "etc", "permissions"),
    ]
    my_region = ctx.partition_dirs.get("my_region")
    if my_region:
        scan_dirs.append(os.path.join(my_region, "etc", "extension"))
    for scan_dir in scan_dirs:
        if not os.path.isdir(scan_dir):
            continue
        for xml in glob.glob(os.path.join(scan_dir, "*.xml")):
            if xml == target or xml == control:
                continue
            with open(xml, "r", errors="replace") as f:
                text = f.read()
            if "oplus.software.disable_cn_gms" not in text:
                continue
            fsops.drop_lines(xml, "oplus.software.disable_cn_gms")
            ctx.log(f"Stripped disable_cn_gms feature from {xml}")


def _patch_performance_manager_stub(out_dir: str) -> bool:
    target = _find_smali(
        out_dir,
        os.path.join("android", "os", "PerformanceManager.smali"),
    )
    if not target:
        return False
    with open(target, "r") as f:
        text = f.read()

    method_re = re.compile(
        r"\.method private static blacklist getPerformanceService\(\)"
        r"Lvendor/oplus/hardware/performance/IPerformance;\n"
        r"    \.locals \d+\n"
        r".*?"
        r"\.end method\n",
        re.S,
    )
    match = method_re.search(text)
    if not match:
        return False

    if "const/4 v0, 0x0\n\n    return-object v0" in match.group(0):
        return False

    replacement = (
        ".method private static blacklist getPerformanceService()"
        "Lvendor/oplus/hardware/performance/IPerformance;\n"
        "    .locals 1\n"
        "\n"
        "    const/4 v0, 0x0\n"
        "\n"
        "    return-object v0\n"
        ".end method\n"
    )
    text = text[: match.start()] + replacement + text[match.end() :]
    with open(target, "w") as f:
        f.write(text)
    return True


def _patch_oplus_refresh_rate_stub(out_dir: str) -> bool:
    changed = False
    stub_body = "    .locals 1\n\n    const/4 v0, 0x0\n\n    return-object v0"

    vrr_mgr = _find_smali(
        out_dir, os.path.join("com", "oplus", "vrr", "OPlusRefreshRateManager.smali")
    )
    if vrr_mgr:
        with open(vrr_mgr, "r") as f:
            text = f.read()
        sig = "getOPlusRefreshRateService()Lcom/oplus/vrr/IOPlusRefreshRate;"
        match, _ = _method_block(text, sig)
        if match and "const/4 v0, 0x0\n\n    return-object v0" not in match.group(0):
            new_text, did = _replace_method_body(text, sig, stub_body)
            if did:
                with open(vrr_mgr, "w") as f:
                    f.write(new_text)
                changed = True

    vrr_inner = _find_smali(
        out_dir,
        os.path.join("com", "oplus", "vrr", "OPlusRefreshRateManager$1.smali"),
    )
    if vrr_inner:
        with open(vrr_inner, "r") as f:
            text = f.read()
        sig = "create()Lcom/oplus/vrr/IOPlusRefreshRate;"
        match, _ = _method_block(text, sig)
        if match and "const/4 v0, 0x0\n\n    return-object v0" not in match.group(0):
            new_text, did = _replace_method_body(text, sig, stub_body)
            if did:
                with open(vrr_inner, "w") as f:
                    f.write(new_text)
                changed = True

    return changed


_OPLUSROM_DISPLAY_PROP = "ro.build.version.oplusrom.display"
_VERSION_LABEL_CLASS = "Landroid/os/PortVersionLabel;"


def _version_label_smali(suffix: str) -> str:
    if '"' in suffix or "\\" in suffix or "\n" in suffix:
        raise ValueError(f"unsupported version label suffix: {suffix!r}")
    return f"""\
.class public final {_VERSION_LABEL_CLASS}
.super Ljava/lang/Object;
.source "PortVersionLabel.java"


# Appends the port tag to the ColorOS version, for Settings only. Other apps
# parse {_OPLUSROM_DISPLAY_PROP} as a version, so they keep the real value.
.method public static apply(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    .registers 4

    if-eqz p1, :keep

    const-string v0, "{_OPLUSROM_DISPLAY_PROP}"

    invoke-virtual {{v0, p0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v0

    if-eqz v0, :keep

    invoke-virtual {{p1}}, Ljava/lang/String;->isEmpty()Z

    move-result v0

    if-nez v0, :keep

    invoke-static {{}}, Landroid/app/ActivityThread;->currentPackageName()Ljava/lang/String;

    move-result-object v0

    const-string v1, "com.android.settings"

    invoke-virtual {{v1, v0}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v0

    if-eqz v0, :keep

    const-string v0, "{suffix}"

    invoke-virtual {{p1, v0}}, Ljava/lang/String;->endsWith(Ljava/lang/String;)Z

    move-result v1

    if-nez v1, :keep

    invoke-virtual {{p1, v0}}, Ljava/lang/String;->concat(Ljava/lang/String;)Ljava/lang/String;

    move-result-object v0

    return-object v0

    :keep
    return-object p1
.end method
"""


def _patch_version_label(out_dir: str, suffix: str) -> bool:
    """Show "<ColorOS version><suffix>" in Settings (About device card).

    Hooks SystemProperties.get() in framework.jar instead of rebuilding
    Settings.apk, which is v3-signed only and would lose its platform
    signature. The helper only rewrites ro.build.version.oplusrom.display, and
    only inside the com.android.settings process.
    """
    props = _find_smali(
        out_dir, os.path.join("android", "os", "SystemProperties.smali")
    )
    if not props:
        return False
    with open(props, "r") as f:
        text = f.read()
    helper_path = os.path.join(os.path.dirname(props), "PortVersionLabel.smali")
    hook = (
        f"    invoke-static {{p0, v0}}, {_VERSION_LABEL_CLASS}->apply("
        "Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;\n\n"
        "    move-result-object v0\n\n"
    )
    changed = False
    for params, native in (
        ("Ljava/lang/String;", "invoke-static {p0}"),
        ("Ljava/lang/String;Ljava/lang/String;", "invoke-static {p0, p1}"),
    ):
        pat = re.compile(
            r"(\.method public static [^\n]*get\(" + re.escape(params) + r"\)"
            r"Ljava/lang/String;\n(?:(?!\.end method).)*?"
            + re.escape(native)
            + r", Landroid/os/SystemProperties;->native_get\([^\n]*\n\n"
            r"    move-result-object v0\n\n)"
            r"(    return-object v0\n)",
            re.S,
        )
        match = pat.search(text)
        if not match:
            return False
        if _VERSION_LABEL_CLASS in match.group(1):
            continue
        text = text[: match.end(1)] + hook + text[match.start(2) :]
        changed = True
    helper = _version_label_smali(suffix)
    old_helper = None
    if os.path.isfile(helper_path):
        with open(helper_path, "r") as f:
            old_helper = f.read()
    if old_helper != helper:
        with open(helper_path, "w") as f:
            f.write(helper)
        changed = True
    if changed:
        with open(props, "w") as f:
            f.write(text)
    return changed


_A52SXQ_OSENSE_MEM_SCALE = 0.6


def _scale_osense_mem(value: str) -> str:
    """Scale MB thresholds of one <mem> value, keeping appcare percentages.

    Handles both "a|b|c" (memory_config) and "trig-purpose-appcare|..."
    (clear_level) forms; 0 stays 0 (disabled level).
    """

    def scaled(mb: str) -> str:
        n = int(mb)
        return str(int(round(n * _A52SXQ_OSENSE_MEM_SCALE / 50.0)) * 50) if n else "0"

    levels = []
    for level in value.split("|"):
        parts = level.split("-")
        if len(parts) == 3:
            parts = [scaled(parts[0]), scaled(parts[1]), parts[2]]
        elif len(parts) == 1:
            parts = [scaled(parts[0])]
        else:
            return value
        levels.append("-".join(parts))
    return "|".join(levels)


def _patch_a52sxq_osense_memory_thresholds(ctx: PatchContext) -> None:
    """Stop Osense killing apps on every app switch on the 6 GB A52s.

    The A52s reports ~5.5 GB and lands in the total="6" tier, whose
    app_switch/launcher thresholds (smart-force kill below 1600 MB available)
    are stricter than the 8 GB tier and sit right where the phone normally
    idles while switching apps. That produced o-kill(4010) on almost every
    switch. Scale the 6 GB app_switch*/launcher* trigger and purpose values to
    60%; real memory pressure is still handled by lmkd (PSI).
    """
    my_stock = ctx.partition_dirs.get("my_stock")
    if not my_stock:
        return
    path = os.path.join(
        my_stock, "etc", "extension", "sys_osense_appmng_decisionmaker_config.xml"
    )
    if not os.path.isfile(path):
        return
    # newline="" keeps the file's CRLF line endings untouched.
    with open(path, "r", encoding="utf-8", newline="") as f:
        text = f.read()
    marker = "<!-- a52sxq: 6 GB thresholds scaled -->"
    if marker in text:
        return

    scene_re = re.compile(
        r'(<scene name="(?:app_switch|launcher)[^"]*">)(.*?)(</scene>)', re.S
    )
    mem_re = re.compile(r'(<mem total="6" value=")([^"]+)(")')
    count = 0

    def fix_scene(match: "re.Match[str]") -> str:
        nonlocal count

        def fix_mem(mem: "re.Match[str]") -> str:
            nonlocal count
            new_value = _scale_osense_mem(mem.group(2))
            if new_value != mem.group(2):
                count += 1
            return mem.group(1) + new_value + mem.group(3)

        return match.group(1) + mem_re.sub(fix_mem, match.group(2)) + match.group(3)

    text = scene_re.sub(fix_scene, text)
    if not count:
        return
    newline = "\r\n" if "\r\n" in text else "\n"
    text = text.replace("<resources>", "<resources>" + newline + "    " + marker, 1)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    ctx.log(f"Osense: scaled {count} 6 GB memory thresholds for a52sxq")


def _patch_a52sxq_noisy_services_and_logs(ctx: PatchContext) -> None:
    system = ctx.system_root()
    system_ext = ctx.partition_dirs.get("system_ext")

    if system_ext:
        # #7: oplus_kmsg_wb_helper aborts init second_stage (missing seclabel + /proc/phoenix).
        fsops.rmrf(
            os.path.join(system_ext, "etc", "init", "oplus_kmsg_wb_helper.rc")
        )
        # #8: loc_sys_service retries vendor.qti.gnss.ILocAidlGnss thousands of times;
        # vendor HIDL GNSS already works.
        fsops.rmrf(os.path.join(system_ext, "etc", "init", "loc_sys_service.rc"))

        # #12: minidumpreader SIGSEGVs in readRestartInfo() on every boot.
        debug_rc = os.path.join(
            system_ext, "etc", "init", "init.oplus.debug.rc"
        )
        if os.path.isfile(debug_rc):
            with open(debug_rc, "r") as f:
                rc_text = f.read()
            svc_pat = re.compile(
                r"(^service\s+readdump\s+system/system_ext/bin/minidumpreader\n"
                r"(?:[ \t]+[^\n]*\n)*)",
                re.M,
            )
            match = svc_pat.search(rc_text)
            if match and "\n    disabled\n" not in match.group(1):
                new_rc = (
                    rc_text[: match.end(1)]
                    + "    disabled\n"
                    + rc_text[match.end(1) :]
                )
                with open(debug_rc, "w") as f:
                    f.write(new_rc)
                ctx.log("Disabled minidumpreader (readdump) in init.oplus.debug.rc")

        # #11: silence SchedAssist binderSetThreadUxFlagByIoctl() when binder UX node is absent.
        sched_assist = os.path.join(
            system_ext, "lib64", "libSchedAssistExtImpl.so"
        )
        patch_elf_symbol(
            ctx,
            sched_assist,
            "_ZN7android18SchedAssistExtImpl28binderSetThreadUxFlagByIoctlEii",
            "00008012C0035FD6",
        )

    # #10: silence servicemanager BinderStats spam when /dev/binder_stats is absent.
    servicemanager = os.path.join(system, "bin", "servicemanager")
    hexpatch(
        ctx,
        servicemanager,
        "082040391f050071a10f00543f2303d5",
        "c0035fd61f050071a10f00543f2303d5",
    )


def _patch_oos17_frameworks(
    ctx: PatchContext, *, version_label: str | None = None
) -> None:
    system = ctx.system_root()
    fw_dir = os.path.join(system, "framework")
    services_jar = os.path.join(fw_dir, "services.jar")
    oplus_jar = os.path.join(fw_dir, "oplus-services.jar")

    if os.path.isfile(services_jar):

        def edit_services(out_dir: str) -> bool:
            changed = _patch_signature_permission_allowlist(out_dir)
            changed = _patch_shared_uid_allowlist(out_dir) or changed
            changed = _patch_a52sxq_fod_services(out_dir) or changed
            changed = _patch_a52sxq_face_sense(out_dir) or changed
            changed = _patch_a52sxq_aod_dt2w(out_dir) or changed
            changed = _patch_a52sxq_usb_plugged_type(out_dir) or changed
            cds = _find_smali(
                out_dir,
                os.path.join(
                    "com",
                    "android",
                    "server",
                    "display",
                    "color",
                    "ColorDisplayService.smali",
                ),
            )
            if cds:
                with open(cds, "r") as f:
                    text = f.read()
                new_text, count = _COLOR_MODE_THROW_RE.subn(
                    r"\1    return-void\n\2", text, count=1
                )
                if count:
                    with open(cds, "w") as f:
                        f.write(new_text)
                    changed = True
            return changed

        if edit_framework(services_jar, edit_services, no_debug_info=True):
            _remove_stale_profiles(services_jar)
        fsops.rmrf(os.path.join(fw_dir, "oat", "arm64", "services.*"))
        fsops.rmrf(os.path.join(fw_dir, "services.jar.fsv_meta"))

    framework_jar = os.path.join(fw_dir, "framework.jar")
    if os.path.isfile(framework_jar):

        def edit_framework_jar(out_dir: str) -> bool:
            changed = _patch_performance_manager_stub(out_dir)
            changed = _patch_oplus_refresh_rate_stub(out_dir) or changed
            if version_label:
                changed = (
                    _patch_version_label(out_dir, version_label) or changed
                )
            return changed

        if edit_framework(
            framework_jar, edit_framework_jar, no_debug_info=True
        ):
            _remove_stale_profiles(framework_jar)
        fsops.rmrf(os.path.join(fw_dir, "oat", "arm64", "framework.*"))
        fsops.rmrf(os.path.join(fw_dir, "framework.jar.fsv_meta"))

    if os.path.isfile(oplus_jar):

        def edit_oplus(out_dir: str) -> bool:
            changed = _replace_wait_for_service(out_dir)
            changed = _patch_oplus_battery_service(out_dir, ctx.log) or changed
            changed = _patch_a52sxq_udfps_bridge(out_dir) or changed
            changed = _patch_a52sxq_plus_key_chord(out_dir) or changed
            changed = _patch_a52sxq_raise_to_wake(out_dir) or changed
            changed = _patch_a52sxq_touch_node_fallback(out_dir) or changed
            changed = _patch_a52sxq_face_camera_state(out_dir) or changed
            changed = (
                _patch_a52sxq_display_panel_feature_stub(out_dir) or changed
            )
            changed = _patch_a52sxq_cryptoeng(out_dir) or changed

            theia = _find_smali(
                out_dir,
                os.path.join(
                    "com", "android", "server", "theia", "TheiaUtil.smali"
                ),
            )
            if theia:
                with open(theia, "r") as f:
                    text = f.read()
                for sig in (
                    "notePowerkeyProcessEvent(Ljava/lang/String;ZZ)V",
                    "notePowerkeyProcessStagePoint(Ljava/lang/String;)V",
                ):
                    text, did = _stub_void_method(text, sig)
                    changed = changed or did
                with open(theia, "w") as f:
                    f.write(text)

            game_gpu = _find_smali(
                out_dir,
                os.path.join(
                    "com",
                    "android",
                    "server",
                    "app",
                    "features",
                    "GameGpuControlPanel.smali",
                ),
            )
            if game_gpu:
                with open(game_gpu, "r") as f:
                    text = f.read()
                new_text, did = _stub_void_method_overloads(
                    text, "onBootCompleted"
                )
                if did:
                    with open(game_gpu, "w") as f:
                        f.write(new_text)
                    changed = True

            app_errors = _find_smali(
                out_dir,
                os.path.join(
                    "com", "android", "server", "am", "AppErrorsExtImpl.smali"
                ),
            )
            if app_errors:
                with open(app_errors, "r") as f:
                    text = f.read()
                new_text, did = _stub_void_method(
                    text,
                    "notifyZygoteProcessAppCrashed("
                    "Landroid/content/Context;"
                    "Lcom/android/server/am/ProcessRecord;)V",
                )
                if did:
                    with open(app_errors, "w") as f:
                        f.write(new_text)
                    changed = True

            zen = _find_smali(
                out_dir,
                os.path.join(
                    "com",
                    "android",
                    "server",
                    "zenmode",
                    "ZenModeManagerExtImpl.smali",
                ),
            )
            if zen:
                with open(zen, "r") as f:
                    text = f.read()
                zen_re = re.compile(
                    r"^(    iget-object (v\d+), p0, "
                    r"Lcom/android/server/zenmode/ZenModeManagerExtImpl;"
                    r"->mNotificationLight:"
                    r"Lcom/android/server/lights/LogicalLight;\n)"
                    r"(\n)"
                    r"(    invoke-virtual \{\2\}, "
                    r"Lcom/android/server/lights/LogicalLight;"
                    r"->turnOff\(\)V\n)",
                    re.M,
                )
                new_text, count = zen_re.subn(
                    r"\1\n    if-eqz \2, :cond_no_notif_light\n\n"
                    r"\4\n    :cond_no_notif_light\n",
                    text,
                    count=1,
                )
                if count:
                    with open(zen, "w") as f:
                        f.write(new_text)
                    changed = True

            return changed

        if edit_framework(oplus_jar, edit_oplus, no_debug_info=True):
            _remove_stale_profiles(oplus_jar)
        fsops.rmrf(os.path.join(fw_dir, "oat", "arm64", "oplus-services.*"))
        fsops.rmrf(os.path.join(fw_dir, "oplus-services.jar.fsv_meta"))


def patch(ctx: PatchContext) -> None:
    system_dir = ctx.partition_dirs["system"]
    my_product = ctx.partition_dirs.get("my_product")
    odm = ctx.partition_dirs.get("odm")
    system = ctx.system_root()

    patch_binder_monitor(ctx)

    if my_product and odm:
        my_product_audio_config = os.path.join(
            my_product, "etc", "audio_policy_configuration.xml"
        )
        odm_audio_config = os.path.join(
            odm, "etc", "virtual_audio_policy_configuration.xml"
        )
        mystic_path = "/system/mystic/virtual_audio_policy_configuration.xml"

        if os.path.exists(odm_audio_config):
            fsops.copy_file(odm_audio_config, os.path.join(system, "mystic"))

            if os.path.exists(my_product_audio_config):
                with open(my_product_audio_config, "r+") as f:
                    data = f.read()
                    data = data.replace(
                        "/odm/etc/virtual_audio_policy_configuration.xml",
                        mystic_path,
                    )

                    f.seek(0)
                    f.write(data)
                    f.truncate()

    phh_files = [
        "etc/fake_audio_policy_volume.xml",
        "etc/usb_audio_policy_configuration.xml",
    ]

    for i in phh_files:
        fsops.rmrf(os.path.join(system, i))

    # Merge my_* build.props so the build info reflects the device.
    for partition in ctx.image_files:
        if not partition.startswith("my_"):
            continue

        partition_dir = ctx.partition_dirs[partition]
        partition_prop_path = f"{partition_dir}/build.prop"
        if not os.path.exists(partition_prop_path):
            partition_prop_path = f"{partition_dir}/etc/build.prop"
            if not os.path.exists(partition_prop_path):
                continue

        remove_props = [
            "ro.product.odm.model",
            "ro.product.first_api_level",
            "ro.product.model",
            "ro.product.name",
            "ro.product.vendor.name",
            "ro.product.device",
            "ro.product.vendor.model",
            "ro.product.odm.name",
            "ro.product.bootimage.model",
            "ro.product.bootimage.name",
            "ro.zygote",
        ]

        for i in remove_props:
            fsops.drop_lines(partition_prop_path, i)

        if ctx.is_android_at_least(17):
            _strip_conflicting_props(partition_prop_path)

        fsops.append_file(
            partition_prop_path, f"{system_dir}/system/build.prop"
        )

        system_prop = ctx.reload_props(
            "system", f"{system_dir}/system/build.prop"
        )

        ctx.info.device_brand = system_prop.get_device_brand()
        ctx.info.device_manufacturer = system_prop.get_device_manufacturer()
        ctx.info.device_model = (
            system_prop.get_market_name() or system_prop.get_device_model()
        )
        ctx.info.device_codename = system_prop.get_device()
        ctx.info.build_fingerprint = system_prop.get_build_fingerprint()


def patch_frameworks(ctx: PatchContext) -> None:
    if not ctx.is_android_at_least(17):
        return
    _patch_oos17_frameworks(ctx)


def after_rom_patches(ctx: PatchContext) -> None:
    if not ctx.is_android_at_least(17):
        return

    _patch_surfaceflinger_hwc(ctx)
    _patch_a52sxq_libui_fod_usage(ctx)
    _patch_a52sxq_noisy_services_and_logs(ctx)
    _patch_inputflinger_powerkey(ctx)
    _patch_bluetooth_ldac(ctx)
    _patch_oplus_performance_hal(ctx)
    _prepare_laurel_bpf_compat(ctx)
    _prepare_a52sxq_bpf_compat(ctx)
    _ensure_zygote_and_mediaserver(ctx)
    _ensure_llndk_camera_metadata(ctx)
    _clean_multimedia_daemon_list(ctx)
    _clean_op15_overlays_and_features(ctx)
    _clean_stock_system_props(ctx)
    _patch_nfc_crash(ctx)
    _install_a52sxq_ims_and_nfc(ctx)
    _install_a52sxq_face_unlock(ctx)
    _install_a52sxq_vintf_manifest(ctx)
    _patch_a52sxq_global_gms(ctx)
    _patch_a52sxq_usb_init(ctx)
    _patch_a52sxq_carrier_config(ctx)
    _install_a52sxq_ringtones(ctx)
    _fix_oplus_opex_avbkey(ctx)
    _apply_a52sxq_device_info(ctx)
