#!/bin/sh
set -u

section() {
    printf '\n=== %s ===\n' "$1"
}

show_cmd() {
    name=$1
    if command -v "$name" >/dev/null 2>&1; then
        printf '%-12s %s\n' "$name" "$(command -v "$name")"
        "$name" --version 2>&1 | sed -n '1p' || true
    else
        printf '%-12s not found\n' "$name"
    fi
}

section "OS / kernel"
uname -a
if [ -r /etc/os-release ]; then
    cat /etc/os-release
fi
printf 'cmdline: '
cat /proc/cmdline 2>/dev/null || true

section "Required userspace tools"
show_cmd python3
show_cmd socat
show_cmd fuser
show_cmd lsof
show_cmd adb

section "Kernel USB gadget support"
config_file=""
for candidate in "/boot/config-$(uname -r)" /proc/config.gz; do
    if [ -r "$candidate" ]; then
        config_file=$candidate
        break
    fi
done
if [ -n "$config_file" ]; then
    printf 'kernel config: %s\n' "$config_file"
    if [ "$config_file" = /proc/config.gz ]; then
        zcat "$config_file" 2>/dev/null | grep -E '^CONFIG_(CONFIGFS_FS|USB_GADGET|USB_LIBCOMPOSITE|USB_CONFIGFS|USB_CONFIGFS_ACM|USB_CONFIGFS_F_FS|USB_G_SERIAL)=' || true
    else
        grep -E '^CONFIG_(CONFIGFS_FS|USB_GADGET|USB_LIBCOMPOSITE|USB_CONFIGFS|USB_CONFIGFS_ACM|USB_CONFIGFS_F_FS|USB_G_SERIAL)=' "$config_file" || true
    fi
else
    printf 'kernel config not readable\n'
fi

printf '\nUDC(s):\n'
if [ -d /sys/class/udc ]; then
    find /sys/class/udc -mindepth 1 -maxdepth 1 -printf '%f\n' 2>/dev/null || ls -1 /sys/class/udc 2>/dev/null || true
else
    printf '/sys/class/udc is absent\n'
fi

printf '\nModules:\n'
for module in libcomposite usb_f_acm g_serial; do
    if modinfo "$module" >/dev/null 2>&1; then
        printf '%-16s available\n' "$module"
    else
        printf '%-16s not available as a module (it may be built in)\n' "$module"
    fi
done
lsmod 2>/dev/null | grep -E '(^| )(libcomposite|usb_f_acm|u_serial|g_serial|usb_f_fs)( |$)' || true

section "configfs and active USB gadget"
mount | grep -E ' type configfs ' || printf 'configfs is not mounted\n'
gadget_root=/sys/kernel/config/usb_gadget
if [ -d "$gadget_root" ]; then
    for gadget in "$gadget_root"/*; do
        [ -d "$gadget" ] || continue
        printf '\nGadget: %s\n' "$gadget"
        for item in idVendor idProduct bcdDevice bDeviceClass UDC; do
            [ -r "$gadget/$item" ] && printf '  %-14s %s\n' "$item" "$(cat "$gadget/$item" 2>/dev/null)"
        done
        printf '  functions:\n'
        find "$gadget/functions" -mindepth 1 -maxdepth 1 -printf '    %f\n' 2>/dev/null || true
        printf '  configurations and links:\n'
        find "$gadget/configs" -mindepth 1 -maxdepth 2 -printf '    %p -> %l\n' 2>/dev/null || true
    done
else
    printf '%s is absent\n' "$gadget_root"
fi

section "ADB conflict check"
ps -ef 2>/dev/null | grep '[a]dbd' || printf 'adbd process not found\n'
for unit in adbd.service android-tools-adbd.service; do
    systemctl is-enabled "$unit" 2>/dev/null && systemctl --no-pager --full status "$unit" 2>/dev/null | sed -n '1,12p'
done

section "GNSS UART candidates"
for dev in /dev/ttyS0 /dev/serial0 /dev/ttyAMA0 /dev/ttyUSB0; do
    if [ -e "$dev" ]; then
        ls -l "$dev"
        readlink -f "$dev" 2>/dev/null || true
    fi
done
printf '\nserial consoles:\n'
cat /proc/consoles 2>/dev/null || true
printf '\nUART holders:\n'
if command -v fuser >/dev/null 2>&1; then
    fuser -v /dev/ttyS0 2>&1 || true
fi
if command -v lsof >/dev/null 2>&1; then
    lsof /dev/ttyS0 2>/dev/null || true
fi

section "Cap power interface"
power_path=/sys/class/leds/ext_5v_out/brightness
if [ -r "$power_path" ]; then
    ls -l "$power_path"
    printf 'brightness=%s\n' "$(cat "$power_path")"
else
    printf '%s is absent or unreadable\n' "$power_path"
fi

section "Relevant installed applications"
find /usr/share/APPLaunch /opt /home -maxdepth 5 -type f \
    \( -iname '*gps*' -o -iname '*gnss*' -o -iname '*lora*' \) \
    -print 2>/dev/null | sed -n '1,200p'

printf '\nProbe complete. This script made no changes.\n'
