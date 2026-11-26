#!/usr/bin/env python3
"""LampOS Installer - TUI поверх archinstall.

Запуск:   python lampos_installer.py            (live-ISO Arch, от root)
Проверка: python lampos_installer.py --dry-run  (ничего не трогает)
Ctrl+E в любой момент -> обычный archinstall.
"""
import curses
import datetime
import json
import locale
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import uuid

DRY = "--dry-run" in sys.argv

# ---- настройки LampOS (меняй тут) -----------------------------------------
VERSION = "LampOs v0.1[beta]"
PACKAGES = ["nano", "git", "base-devel"]
# XFCE + оформление World Machine (ставится всегда)
TWM_PACKAGES = [
    "xorg-server", "xfce4", "xfce4-goodies", "network-manager-applet",
    "sddm", "qt6-5compat", "qt6-svg",
    "conky", "mpv", "terminus-font", "plymouth",
]
KERNELS = ["linux"]
TIMEZONE = "UTC"
# ---------------------------------------------------------------------------

LOGO = [
    " ██╗      █████╗ ███╗   ███╗██████╗      ██████╗ ██████╗    ",
    " ██║     ██╔══██╗████╗ ████║██╔══██╗    ██╔═══██╗██╔═══╝    ",
    " ██║     ███████║██╔████╔██║██████╔╝    ██║   ██║███████╗   ",
    " ██║     ██╔══██║██║╚██╔╝██║██╔═══╝     ██║   ██║╚════██║   ",
    " ███████╗██║  ██║██║ ╚═╝ ██║██║         ╚██████╔╝███████║   ",
    " ╚══════╝╚═╝  ╚═╝╚═╝     ╚═╝╚═╝          ╚═════╝ ╚══════╝   ",
]
# Скрипт, который archinstall запустит ВНУТРИ новой системы в самом конце:
# ставит yay, качает TWM-xfce и twm-sddm-theme с GitHub, раскладывает оформление.
# @USER@ подставляется ниже. Лог в новой системе: /var/log/lampos-post.log
POST_INSTALL = r"""#!/usr/bin/env bash
exec >>/var/log/lampos-post.log 2>&1
set +e
U=@USER@
H=/home/$U
echo "== LampOS post-install: start"

# временно разрешаем sudo без пароля (нужно для сборки yay), в конце уберём
echo "$U ALL=(ALL) NOPASSWD: ALL" > /etc/sudoers.d/99-lampos-tmp
chmod 440 /etc/sudoers.d/99-lampos-tmp

echo "== yay"
sudo -u "$U" bash -c 'cd /tmp && rm -rf yay-bin && git clone https://aur.archlinux.org/yay-bin.git && cd yay-bin && makepkg -si --noconfirm'

echo "== TWM: скачиваем"
  cd /tmp
  rm -rf TWM-xfce twm-sddm-theme
  git clone --depth 1 https://github.com/pdn6606/TWM-xfce.git
  git clone --depth 1 https://github.com/ref-err/twm-sddm-theme.git
  R=/tmp/TWM-xfce

  echo "== TWM: раскладываем файлы"
  cp -r $R/TWM-theme /usr/share/themes/
  cp -r $R/TWM-icons /usr/share/icons/
  cp -r $R/TWM-cursor /usr/share/icons/
  cp -r $R/TWM-fonts /usr/share/fonts/
  mkdir -p /usr/share/backgrounds /usr/share/lampos
  cp -r $R/TWM-Wallpapers /usr/share/backgrounds/
  cp $R/TWM.png /usr/share/backgrounds/
  cp $R/startup.ogg /usr/share/lampos/
  cp -r $R/TWM-plymouth /usr/share/plymouth/themes/
  mkdir -p /boot/grub/themes
  cp -r $R/TWM-GRUB /boot/grub/themes/
  cp -r /tmp/twm-sddm-theme /usr/share/sddm/themes/
  rm -rf /usr/share/sddm/themes/twm-sddm-theme/.git
  fc-cache -f

  echo "== TWM: SDDM"
  mkdir -p /etc/sddm.conf.d
  printf '[Theme]\nCurrent=twm-sddm-theme\n' > /etc/sddm.conf.d/lampos-theme.conf

  echo "== TWM: GRUB + Plymouth"
  if grep -q '^GRUB_THEME=' /etc/default/grub; then
    sed -i 's|^GRUB_THEME=.*|GRUB_THEME="/boot/grub/themes/TWM-GRUB/theme.txt"|' /etc/default/grub
  else
    echo 'GRUB_THEME="/boot/grub/themes/TWM-GRUB/theme.txt"' >> /etc/default/grub
  fi
  grep -q splash /etc/default/grub || sed -i 's/^GRUB_CMDLINE_LINUX_DEFAULT="\(.*\)"/GRUB_CMDLINE_LINUX_DEFAULT="\1 quiet splash"/' /etc/default/grub
  plymouth-set-default-theme TWM-plymouth
  grep -q plymouth /etc/mkinitcpio.conf || sed -i '/^HOOKS=/ s/\budev\b/udev plymouth/' /etc/mkinitcpio.conf
  mkinitcpio -P
  grub-mkconfig -o /boot/grub/grub.cfg

  echo "== TWM: настройки XFCE для пользователя"
  for D in /etc/skel "$H"; do
    mkdir -p "$D/.config/gtk-3.0" "$D/.config/autostart" "$D/.config/xfce4/xfconf/xfce-perchannel-xml"
    cp $R/gtk.css "$D/.config/gtk-3.0/gtk.css"

    cat > "$D/.config/xfce4/xfconf/xfce-perchannel-xml/xsettings.xml" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<channel name="xsettings" version="1.0">
  <property name="Net" type="empty">
    <property name="ThemeName" type="string" value="TWM-theme"/>
    <property name="IconThemeName" type="string" value="TWM-icons"/>
  </property>
  <property name="Gtk" type="empty">
    <property name="FontName" type="string" value="Volter (Goldfish) Regular 10"/>
    <property name="MonospaceFontName" type="string" value="Terminus Medium 12"/>
    <property name="CursorThemeName" type="string" value="TWM-cursor"/>
  </property>
</channel>
EOF

    cat > "$D/.config/xfce4/xfconf/xfce-perchannel-xml/xfwm4.xml" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<channel name="xfwm4" version="1.0">
  <property name="general" type="empty">
    <property name="theme" type="string" value="TWM-theme"/>
    <property name="title_font" type="string" value="Volter (Goldfish) Regular 12"/>
    <property name="title_alignment" type="string" value="left"/>
  </property>
</channel>
EOF

    cat > "$D/.config/autostart/lampos-startup.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=LampOS startup sound
Exec=mpv --no-video /usr/share/lampos/startup.ogg
EOF
  done
  chown -R "$U:$U" "$H/.config"
  rm -rf /tmp/TWM-xfce /tmp/twm-sddm-theme

rm -f /etc/sudoers.d/99-lampos-tmp
echo "== LampOS post-install: done"
"""


def post_install_script(user):
    return POST_INSTALL.replace("@USER@", shlex.quote(user))


LW, RW = 60, 26
MIB = 1024 * 1024


# ============================== UI ==========================================
def bios_time():
    try:
        d = open("/sys/class/rtc/rtc0/date").read().strip()
        t = open("/sys/class/rtc/rtc0/time").read().strip()
        return f"{d} {t[:5]}"
    except OSError:
        return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def header_lines():
    right = [
        (" " * 4 + "LampOS Installer").ljust(RW),
        None,
        (" " + VERSION).ljust(RW),
        (" Time: " + bios_time()).ljust(RW),
        None,
        "Ctrl+E > Go to archinstall".ljust(RW),
    ]
    rows = ["┌" + "─" * LW + "┬" + "─" * RW + "┐"]
    for logo, r in zip(LOGO, right):
        left = "│" + logo.ljust(LW)
        rows.append(left + ("├" + "─" * RW + "┤" if r is None else "│" + r + "│"))
    rows.append("└" + "─" * LW + "┴" + "─" * RW + "┘")
    return rows


def put(scr, y, x, s, attr=0):
    h, w = scr.getmaxyx()
    if 0 <= y < h and 0 <= x < w:
        try:
            scr.addnstr(y, x, s, w - x, attr)
        except curses.error:
            pass


def draw(scr, title, rows, cur=None, min_inner=24):
    scr.erase()
    h, w = scr.getmaxyx()
    hdr = header_lines()
    x0 = max(0, (w - len(hdr[0])) // 2)
    for i, line in enumerate(hdr):
        put(scr, 1 + i, x0, line)
    inner = max(min_inner, len(title) + 4, max((len(r) for r in rows), default=0) + 4)
    bx = max(0, (w - inner - 2) // 2)
    y = len(hdr) + 4
    put(scr, y, bx, "┌" + "─" * inner + "┐")
    put(scr, y + 1, bx, "│" + ("  " + title).ljust(inner) + "│")
    put(scr, y + 2, bx, "├" + "─" * inner + "┤")
    for i, r in enumerate(rows):
        mark = "> " if i == cur else "  "
        attr = curses.A_BOLD if i == cur else 0
        put(scr, y + 3 + i, bx, "│" + (" " + mark + r).ljust(inner) + "│", attr)
    put(scr, y + 3 + len(rows), bx, "└" + "─" * inner + "┘")
    scr.refresh()


def goto_archinstall():
    curses.endwin()
    if DRY:
        print("[dry-run] здесь запустился бы archinstall")
        sys.exit(0)
    os.execvp("archinstall", ["archinstall"])


def key(scr):
    try:
        k = scr.get_wch()
    except curses.error:
        return None
    if isinstance(k, str):
        if k in ("\n", "\r"):
            return "ENTER"
        if k == "\x05":
            goto_archinstall()
        if k in ("\x7f", "\b"):
            return "BACK"
        return k if k.isprintable() else None
    return {
        curses.KEY_UP: "UP",
        curses.KEY_DOWN: "DOWN",
        curses.KEY_ENTER: "ENTER",
        curses.KEY_BACKSPACE: "BACK",
    }.get(k)


def menu(scr, title, items):
    i = 0
    while True:
        draw(scr, title, items, i)
        k = key(scr)
        if k == "UP":
            i = (i - 1) % len(items)
        elif k == "DOWN":
            i = (i + 1) % len(items)
        elif k == "ENTER":
            return i


def msg(scr, title, text):
    while True:
        draw(scr, title, [text, "", "> OK"], min_inner=40)
        if key(scr) == "ENTER":
            return


def ask(scr, title, label, secret=False, default="", check=None):
    buf, err = default, ""
    while True:
        shown = "*" * len(buf) if secret else buf
        draw(scr, title, [label, shown + "█"] + ([err] if err else []), min_inner=40)
        k = key(scr)
        if k == "ENTER":
            if not buf:
                err = "Can't be empty"
                continue
            err = check(buf) if check else ""
            if not err:
                return buf
        elif k == "BACK":
            buf = buf[:-1]
        elif k and len(k) == 1:
            buf += k
            err = ""


def ask_password(scr, title):
    while True:
        p1 = ask(scr, title, "Password:", secret=True)
        p2 = ask(scr, title, "Repeat password:", secret=True)
        if p1 == p2:
            return p1
        msg(scr, title, "Passwords do not match. Try again.")


def run_tty(scr, cmd):
    curses.def_prog_mode()
    curses.endwin()
    rc = subprocess.call(cmd)
    curses.reset_prog_mode()
    scr.clear()
    scr.refresh()
    return rc


# ============================== диски =======================================
def hs(n):
    n = float(n)
    for u in ("B", "K", "M", "G", "T"):
        if n < 1024 or u == "T":
            return f"{n:.0f}{u}" if u == "B" else f"{n:.1f}{u}"
        n /= 1024


def lsblk_json(*args):
    return json.loads(subprocess.check_output(["lsblk", "-J", "-b", "-p", *args], text=True))


def list_disks():
    data = lsblk_json("-o", "NAME,SIZE,MODEL,TYPE,RO,LOG-SEC")
    return [d for d in data["blockdevices"]
            if d["type"] == "disk" and str(d["ro"]).lower() in ("0", "false")]


def list_parts(disk):
    data = lsblk_json("-o", "NAME,SIZE,TYPE", disk)
    kids = data["blockdevices"][0].get("children", [])
    return [c for c in kids if c["type"] == "part"]


def pick_disk(scr):
    disks = list_disks()
    if not disks:
        msg(scr, "NO DISKS", "No disks found")
        sys.exit(1)
    rows = [f"{d['name']}  {hs(d['size'])}  {d.get('model') or ''}".strip() for d in disks]
    return disks[menu(scr, "SELECT DISK", rows)]


def _size(sec, value):
    return {"sector_size": {"unit": "B", "value": sec}, "unit": "MiB", "value": value}


def _part(sec, start, length, fs, mp, flags):
    return {"status": "create", "type": "primary", "start": _size(sec, start),
            "size": _size(sec, length), "fs_type": fs, "mountpoint": mp,
            "mount_options": [], "dev_path": None, "obj_id": str(uuid.uuid4()),
            "flags": flags, "btrfs": []}


def default_layout(d, uefi):
    sec = int(d["log-sec"])
    total = int(d["size"]) // MIB
    if uefi:
        parts = [_part(sec, 1, 512, "fat32", "/boot", ["boot", "esp"])]
        start = 513
    else:
        parts = []  # BIOS: таблица MBR, GRUB встроится сам, отдельный раздел не нужен
        start = 1
    parts.append(_part(sec, start, total - start - 1, "ext4", "/", [] if uefi else ["boot"]))
    return {"config_type": "default_layout",
            "device_modifications": [{"device": d["name"], "wipe": True, "partitions": parts}]}


def manual_layout(scr, disk, uefi):
    if not DRY:
        run_tty(scr, ["cfdisk", disk["name"]])
    parts = list_parts(disk["name"])
    if not parts:
        msg(scr, "ERROR", "No partitions on this disk")
        return None
    rows = [f"{p['name']}  {hs(p['size'])}" for p in parts]
    root = parts[menu(scr, "ROOT PARTITION (ext4, will be formatted)", rows)]["name"]
    efi, fmt = None, False
    if uefi:
        efi = parts[menu(scr, "EFI PARTITION (mounted at /boot)", rows)]["name"]
        if efi == root:
            msg(scr, "ERROR", "EFI and root must be different")
            return None
        fmt = menu(scr, f"FORMAT {efi}?", ["No, keep contents", "Yes, format FAT32"]) == 1
    if not DRY:
        subprocess.run(["umount", "-R", "/mnt"], capture_output=True)
        steps = [["mkfs.ext4", "-F", root], ["mount", root, "/mnt"]]
        if uefi:
            if fmt:
                steps.append(["mkfs.fat", "-F32", efi])
            steps += [["mkdir", "-p", "/mnt/boot"], ["mount", efi, "/mnt/boot"]]
        for c in steps:
            r = subprocess.run(c, capture_output=True, text=True)
            if r.returncode:
                msg(scr, "ERROR", (r.stderr.strip().splitlines() or [" ".join(c)])[-1][:60])
                return None
    return {"config_type": "pre_mounted_config", "mountpoint": "/mnt"}


def step_disk(scr, uefi):
    while True:
        mode = menu(scr, "DISK CONFIGURATION", ["Default", "Manual"])
        disk = pick_disk(scr)
        if mode == 0:
            ok = menu(scr, f"ERASE {disk['name']}?", ["No, go back", "Yes, erase everything"])
            if ok != 1:
                continue
            return default_layout(disk, uefi), f"Default on {disk['name']}"
        cfg = manual_layout(scr, disk, uefi)
        if cfg:
            return cfg, f"Manual on {disk['name']}"


# ============================== локаль / раскладка / swap ===================
LOCALES = ["en_US", "ru_RU", "uk_UA", "de_DE", "fr_FR", "es_ES", "pl_PL"]
KEYMAPS = ["us", "ru", "ua", "de", "fr", "es", "pl"]


def pick(scr, title, options):
    i = menu(scr, title, options + ["Other..."])
    if i < len(options):
        return options[i]
    return ask(scr, title, "Type value:")


def pick_swap(scr):
    return menu(scr, "SWAP", ["Zram", "None"]) == 0


# ============================== конфиг ======================================
def archinstall_major():
    try:
        from importlib.metadata import version
        return int(version("archinstall").split(".")[0])
    except Exception:
        return 3


def hash_pw(p):
    return subprocess.run(["openssl", "passwd", "-6", "-stdin"], input=p + "\n",
                          capture_output=True, text=True, check=True).stdout.strip()


def build(disk_cfg, bootloader, hostname, user, upw, rpw, lang, kb, swap):
    config = {
        "archinstall-language": "English",
        "bootloader": bootloader,
        "disk_config": disk_cfg,
        "hostname": hostname,
        "kernels": KERNELS,
        "locale_config": {"kb_layout": kb, "sys_enc": "UTF-8", "sys_lang": lang},
        "network_config": {"type": "nm"},
        "ntp": True,
        "packages": PACKAGES + [p for p in TWM_PACKAGES if p not in PACKAGES],
        "services": ["sddm"],
        "custom_commands": [post_install_script(user)],
        "swap": swap,
        "timezone": TIMEZONE,
    }
    if archinstall_major() >= 3:
        creds = {"root_enc_password": hash_pw(rpw),
                 "users": [{"username": user, "enc_password": hash_pw(upw), "sudo": True}]}
    else:
        creds = {"!root-password": rpw,
                 "!users": [{"username": user, "!password": upw, "sudo": True}]}
    return config, creds


def run_install(scr, config, creds):
    d = os.path.abspath("lampos-dry") if DRY else tempfile.mkdtemp(prefix="lampos-")
    os.makedirs(d, exist_ok=True)
    cfg_p = os.path.join(d, "user_configuration.json")
    cred_p = os.path.join(d, "user_credentials.json")
    with open(cfg_p, "w") as f:
        json.dump(config, f, indent=2)
    with open(cred_p, "w") as f:
        json.dump(creds, f, indent=2)
    os.chmod(cred_p, 0o600)
    if DRY:
        msg(scr, "DRY RUN", f"Configs: {d}")
        return 0
    curses.def_prog_mode()
    curses.endwin()
    rc = subprocess.call(["archinstall", "--config", cfg_p, "--creds", cred_p, "--silent"])
    shutil.rmtree(d, ignore_errors=True)  # вместе с паролями
    print(f"\n=== archinstall finished with code {rc} ===")
    if rc != 0:
        print("--- last lines of /var/log/archinstall/install.log ---")
        try:
            with open("/var/log/archinstall/install.log", errors="replace") as f:
                print("".join(f.readlines()[-25:]))
        except OSError:
            print("(log not found)")
    input("\n[Enter] to return to LampOS Installer...")
    curses.reset_prog_mode()
    curses.flushinp()  # выбросить лишние нажатия Enter, чтобы не пролетели дальше
    scr.clear()
    return rc


# ============================== main ========================================
def valid_host(s):
    ok = s.replace("-", "").isalnum() and s.isascii() and not s.startswith("-")
    return "" if ok else "a-z, 0-9, '-' only"


def valid_user(s):
    ok = s.isascii() and s[0].islower() and all(c.islower() or c.isdigit() or c in "_-" for c in s)
    return "" if ok else "a-z, 0-9, _ - ; must start with a letter"


def main(scr):
    curses.curs_set(0)
    scr.keypad(True)
    scr.timeout(1000)  # чтобы тикали часы
    uefi = os.path.isdir("/sys/firmware/efi")

    disk_cfg, disk_label = step_disk(scr, uefi)
    hostname = ask(scr, "HOSTNAME", "Hostname:", default="lampos", check=valid_host)
    user = ask(scr, "USER", "Username:", check=valid_user)
    upw = ask_password(scr, "USER PASSWORD")
    rpw = ask_password(scr, "ROOT PASSWORD")
    lang = pick(scr, "LOCALE", LOCALES)
    kb = pick(scr, "KEYBOARD LAYOUT", KEYMAPS)
    swap = pick_swap(scr)
    bootloader = "Grub"  # тема TWM-GRUB работает только с GRUB

    summary = [f"Disk:     {disk_label}", f"Host:     {hostname}", f"User:     {user}",
               f"Locale:   {lang}", f"Keyboard: {kb}", f"Swap:     {'Zram' if swap else 'None'}", ""]
    while True:
        draw(scr, "SUMMARY", summary + ["Enter = install, Ctrl+C = cancel"], min_inner=44)
        if key(scr) == "ENTER":
            break

    config, creds = build(disk_cfg, bootloader, hostname, user, upw, rpw, lang, kb, swap)
    rc = run_install(scr, config, creds)
    if rc != 0:
        msg(scr, "ERROR", f"archinstall exited with code {rc}")
        return
    curses.flushinp()
    # по умолчанию выбран выход в консоль, перезагрузка только осознанно
    if menu(scr, "INSTALL COMPLETE", ["Exit to shell", "Reboot"]) == 1 and not DRY:
        curses.endwin()
        os.system("reboot")


if __name__ == "__main__":
    if os.geteuid() != 0 and not DRY:
        sys.exit("Запусти от root (или добавь --dry-run для проверки интерфейса)")
    locale.setlocale(locale.LC_ALL, "")
    os.environ.setdefault("ESCDELAY", "25")
    try:
        curses.wrapper(main)
    except KeyboardInterrupt:
        pass
