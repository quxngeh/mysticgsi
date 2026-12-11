#!/usr/bin/env bash
# Direct ColorOS 17 firmware-to-TWRP port for Samsung Galaxy A52s 5G (a52sxq).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

usage() {
    cat <<USAGE
Usage: ./port_a52sxq_twrp.sh <firmware.zip|dir> [output_twrp.zip] [options]
       ./port_a52sxq_twrp.sh --repack <old_port.zip> <output_twrp.zip> [--bundle <dir>|--no-bundle]

Options:
  --fs erofs|ext4     system.img filesystem (default: erofs)
  --work-dir <dir>    work directory (default: ./tmp/a52sxq_port)
  --reuse-cache       skip payload extraction if unpacked tree exists
  --keep-work         keep staging dir after zip creation
  --adb-pubkey <path> embed personal ADB public key (e.g. ~/.android/adbkey.pub)
  --release           public build: ADB off by default, no debug props, no ADB key
  --no-aperture       skip bundling LineageOS Aperture camera
  --allow-oversize    bypass super budget check
  --bundle <dir>      vendor/odm/boot/dtbo/vendor_boot/vbmeta(_system) images to
                      flash as-is (default: a52sxq_stock/bundle when it exists)
  --no-bundle         system/product only; keep the installed vendor/odm/boot
  --repack <zip>      reuse system/product from an existing port zip; only the
                      installer and bundled images are regenerated (minutes)
  -h, --help          show this help
USAGE
}

FS="erofs"
WORK_DIR="./tmp/a52sxq_port"
EXTRA_ARGS=()
POSITIONAL=()
REPACK=""

while [ $# -gt 0 ]; do
    case "$1" in
        --fs)
            FS="$2"; shift 2 ;;
        --fs=*)
            FS="${1#*=}"; shift ;;
        --work-dir)
            WORK_DIR="$2"; shift 2 ;;
        --work-dir=*)
            WORK_DIR="${1#*=}"; shift ;;
        --reuse-cache|--keep-work|--no-aperture|--allow-oversize|--release|--no-bundle)
            EXTRA_ARGS+=("$1"); shift ;;
        --bundle)
            EXTRA_ARGS+=(--bundle "$2"); shift 2 ;;
        --bundle=*)
            EXTRA_ARGS+=(--bundle "${1#*=}"); shift ;;
        --repack)
            REPACK="$2"; shift 2 ;;
        --repack=*)
            REPACK="${1#*=}"; shift ;;
        --adb-pubkey)
            EXTRA_ARGS+=(--adb-pubkey "$2"); shift 2 ;;
        --adb-pubkey=*)
            EXTRA_ARGS+=(--adb-pubkey "${1#*=}"); shift ;;
        -h|--help)
            usage; exit 0 ;;
        -*)
            echo "Unknown option: $1" >&2; usage; exit 1 ;;
        *)
            POSITIONAL+=("$1"); shift ;;
    esac
done

if [ -n "$REPACK" ]; then
    if [ ! -f "$REPACK" ] || [ "${#POSITIONAL[@]}" -ne 1 ]; then
        usage
        exit 1
    fi
    if [ -x "$SCRIPT_DIR/.venv/bin/python" ]; then
        PYTHON="$SCRIPT_DIR/.venv/bin/python"
    else
        PYTHON="$(command -v python3)"
    fi
    cd "$SCRIPT_DIR"
    exec "$PYTHON" tools/a52sxq_port.py --repack-from "$REPACK" "${POSITIONAL[0]}" \
        --work-dir "$WORK_DIR" "${EXTRA_ARGS[@]}"
fi

if [ "${#POSITIONAL[@]}" -lt 1 ]; then
    usage
    exit 1
fi

FIRMWARE="${POSITIONAL[0]}"
OUTPUT="${POSITIONAL[1]:-coloros17-a52sxq-twrp.zip}"

if [ "$FS" != "erofs" ] && [ "$FS" != "ext4" ]; then
    echo "Error: --fs must be erofs or ext4 (got: $FS)" >&2
    exit 1
fi

if [ ! -e "$FIRMWARE" ]; then
    echo "Error: firmware not found: $FIRMWARE" >&2
    exit 1
fi

if [ ! -d "$SCRIPT_DIR/a52sxq_stock" ]; then
    echo "Error: a52sxq_stock/ not found next to this script (needed for IMS/NFC/Aperture)" >&2
    exit 1
fi

if [ -x "$SCRIPT_DIR/.venv/bin/python" ]; then
    PYTHON="$SCRIPT_DIR/.venv/bin/python"
else
    PYTHON="$(command -v python3 || true)"
fi
if [ -z "$PYTHON" ]; then
    echo "Error: no python interpreter found (.venv/bin/python or python3)" >&2
    exit 1
fi

if [ "$FS" = "erofs" ] && ! command -v mkfs.erofs >/dev/null 2>&1 && [ ! -x /opt/homebrew/bin/mkfs.erofs ] && [ ! -x "$SCRIPT_DIR/tools/bin/Darwin/x86_64/mkfs.erofs" ]; then
    echo "Error: mkfs.erofs not found (brew install erofs-utils), or use --fs ext4" >&2
    exit 1
fi

if ! command -v java >/dev/null 2>&1; then
    echo "Error: java not found (needed for apktool framework patches)" >&2
    exit 1
fi

cd "$SCRIPT_DIR"
exec "$PYTHON" tools/a52sxq_port.py "$FIRMWARE" "$OUTPUT" \
    --fs "$FS" --work-dir "$WORK_DIR" "${EXTRA_ARGS[@]}"
