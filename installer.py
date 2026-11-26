#!/usr/bin/env python3
"""LampOS Installer - a small TUI front-end for Archinstall.

Run from an Arch ISO with: python installer.py
Ctrl+E opens the native archinstall UI.  Enter on Summary writes a temporary
archinstall JSON configuration and starts the installer after confirmation.
"""

from __future__ import annotations

import curses
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from getpass import getpass


VERSION = "LampOS v0.1 [beta]"


@dataclass
class Settings:
    disk: str = ""
    disk_mode: str = "Default"
    locale: str = "ru_RU.UTF-8"
    hostname: str = "LampOS"
    username: str = "Nikokid"
    user_password: str = ""
    root_password: str = ""
    swap: str = "Default (4GB)"
    swap_size: int = 4
    timezone: str = "Europe/Kyiv"
    keyboard: str = "us"
    packages: list[str] = field(default_factory=lambda: ["git", "base-devel"])


# Пакеты для рабочего стола XFCE + оформления TWM
TWM_PACKAGES = [
    "xorg-server", "xfce4", "xfce4-goodies", "network-manager-applet",
    "sddm", "qt6-5compat", "qt6-svg",
    "conky", "mpv", "terminus-font", "plymouth",
]

# Скрипт, который archinstall запустит ВНУТРИ новой системы в самом конце.
# @USER@ подставляется ниже. Лог: /var/log/lampos-post.log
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
{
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
}

rm -f /etc/sudoers.d/99-lampos-tmp
echo "== LampOS post-install: done"
"""


def post_install_script(s: Settings) -> str:
    return (POST_INSTALL
            .replace("@USER@", shlex.quote(s.username)))


def now() -> str:
    return time.strftime("%H:%M:%S")


def archinstall_path() -> str | None:
    return shutil.which("archinstall")


def ask(prompt: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    value = input(f"{prompt}{suffix}: ").strip()
    return value or default


def password(prompt: str, current: str = "") -> str:
    value = getpass(f"{prompt}: ")
    return value or current


def discover_disks() -> list[str]:
    try:
        result = subprocess.run(
            ["lsblk", "-dpno", "NAME,TYPE"], capture_output=True, text=True, check=False
        )
        return [line.split()[0] for line in result.stdout.splitlines()
                if len(line.split()) == 2 and line.split()[1] == "disk"]
    except OSError:
        return []


def archinstall_config(s: Settings) -> dict:
    """Build the documented archinstall config shape used by current ISOs."""
    user = {"username": s.username, "!password": s.user_password,
            "sudo": True, "groups": []}
    packages = list(s.packages)
    packages += [p for p in TWM_PACKAGES if p not in packages]
    config = {
        "audio": "pipewire",
        # тема TWM-GRUB работает только с GRUB
        "bootloader": "Grub",
        "config_version": "2.8.1",
        "debug": False,
        "disk_config": {
            "config_type": "default_layout",
            "device_modifications": [{
                "device": s.disk,
                "partitions": [],
                "wipe": True,
            }],
        },
        "hostname": s.hostname,
        "kernels": ["linux"],
        "keyboard_layout": s.keyboard,
        "locale_config": {"kb_layout": s.keyboard, "sys_lang": s.locale},
        "network_config": {"type": "nm"},
        "packages": packages,
        "profile_config": {"profile": {"main_profile": "Minimal"}},
        "swap": s.swap != "Disable",
        "timezone": s.timezone,
        "root_password": s.root_password,
        "users": [user],
    }
    config["services"] = ["sddm"]
    # archinstall выполнит это в конце, внутри новой системы
    config["custom_commands"] = [post_install_script(s)]
    return config


def run_archinstall(s: Settings) -> None:
    if not archinstall_path():
        print("archinstall не найден. Запусти этот файл из Arch ISO.")
        input("Enter для выхода...")
        return
    if not s.disk:
        print("Не выбран диск.")
        input("Enter для выхода...")
        return
    fd, config_path = tempfile.mkstemp(prefix="lampos-", suffix=".json")
    os.close(fd)
    try:
        with open(config_path, "w", encoding="utf-8") as handle:
            json.dump(archinstall_config(s), handle, ensure_ascii=False, indent=2)
        print(f"Конфигурация сохранена: {config_path}")
        print("Сейчас archinstall начнёт установку. Данные на выбранном диске будут удалены.")
        if input("Напиши INSTALL для продолжения: ").strip() != "INSTALL":
            print("Установка отменена.")
            return
        subprocess.run([archinstall_path(), "--config", config_path], check=False)
    finally:
        try:
            os.unlink(config_path)
        except OSError:
            pass


def demo() -> None:
    """Windows-safe smoke test: show the config without touching any disk."""
    sample = Settings(
        disk="/dev/sda",
        locale="ru_RU.UTF-8",
        hostname="LampOS",
        username="Nikokid",
        user_password="demo-user-password",
        root_password="demo-root-password",
    )
    print("LampOS Installer — Windows demo mode")
    print("Никакой диск не изменяется, archinstall не запускается.\n")
    print(json.dumps(archinstall_config(sample), ensure_ascii=False, indent=2))


def draw_header(stdscr: curses.window, title: str) -> None:
    h, w = stdscr.getmaxyx()
    stdscr.erase()
    stdscr.attron(curses.color_pair(1))
    stdscr.addnstr(0, 0, "LAMPOS INSTALLER".center(w), w - 1)
    stdscr.attroff(curses.color_pair(1))
    stdscr.addnstr(1, 2, f"{VERSION}   |   BIOS time: {now()}", w - 5)
    stdscr.addnstr(3, 2, title.center(max(1, w - 4), "─"), w - 4)


def menu(stdscr: curses.window, title: str, options: list[str]) -> int:
    selected = 0
    while True:
        draw_header(stdscr, title)
        h, w = stdscr.getmaxyx()
        top = 6
        for i, item in enumerate(options):
            attr = curses.A_REVERSE if i == selected else curses.A_NORMAL
            stdscr.addnstr(top + i, 5, ("> " if i == selected else "  ") + item, w - 10, attr)
        stdscr.addnstr(h - 2, 2, "↑↓ выбрать   Enter подтвердить   Esc назад", w - 4)
        key = stdscr.getch()
        if key in (curses.KEY_UP, ord("k")):
            selected = (selected - 1) % len(options)
        elif key in (curses.KEY_DOWN, ord("j")):
            selected = (selected + 1) % len(options)
        elif key in (curses.KEY_ENTER, 10, 13):
            return selected
        elif key == 27:
            return -1


def prompt_screen(stdscr: curses.window, title: str, label: str, default: str) -> str | None:
    curses.echo()
    draw_header(stdscr, title)
    h, w = stdscr.getmaxyx()
    stdscr.addnstr(7, 5, label, w - 10)
    stdscr.addnstr(9, 5, f"> {default}", w - 10)
    stdscr.refresh()
    value = stdscr.getstr(9, 7, 80).decode("utf-8", "ignore").strip()
    curses.noecho()
    return value or default


def summary(stdscr: curses.window, s: Settings) -> bool:
    while True:
        draw_header(stdscr, "SUMMARY")
        h, w = stdscr.getmaxyx()
        rows = [
            f"1. Disk:     {s.disk or '(not selected)'} ({s.disk_mode})",
            f"2. Locale:   {s.locale}",
            f"3. Hostname: {s.hostname}",
            f"4. User:     {s.username}",
            f"5. Swap:     {s.swap}",
            f"6. Timezone: {s.timezone}",
            "",
            "Enter  → start installation",
            "1-6     → edit step",
            "Ctrl+E  → open native archinstall",
            "Q       → quit",
        ]
        for i, row in enumerate(rows):
            stdscr.addnstr(6 + i, 5, row, w - 10)
        key = stdscr.getch()
        if key in (10, 13):
            return True
        if key in (ord("q"), ord("Q"), 27):
            return False
        if ord("1") <= key <= ord("6"):
            return False
        if key == 5:
            curses.endwin()
            subprocess.run([archinstall_path() or "archinstall"], check=False)
            return False


def tui(stdscr: curses.window) -> None:
    curses.curs_set(0)
    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_CYAN, -1)
    s = Settings()
    disks = discover_disks()
    if disks:
        s.disk = disks[0]
    while True:
        if summary(stdscr, s):
            curses.endwin()
            run_archinstall(s)
            return
        choice = menu(stdscr, "LAMPOS SETUP", [
            "Disk configuration", "Locale configuration", "Hostname",
            "Root password", "Swap configuration", "New user", "Summary", "Quit",
        ])
        if choice == 0:
            choices = disks or ["No disks found"]
            selected = menu(stdscr, "DISK CONFIGURATION", ["Default: " + d for d in choices] + ["Manual"])
            if selected >= 0 and selected < len(choices):
                s.disk = choices[selected]
                s.disk_mode = "Default"
            elif selected == len(choices):
                value = prompt_screen(stdscr, "DISK CONFIGURATION", "Enter device, e.g. /dev/sda", s.disk)
                if value:
                    s.disk, s.disk_mode = value, "Manual"
        elif choice == 1:
            selected = menu(stdscr, "LOCALE CONFIGURATION", ["en_US.UTF-8", "ru_RU.UTF-8", "Other..."])
            if selected in (0, 1):
                s.locale = ["en_US.UTF-8", "ru_RU.UTF-8"][selected]
            elif selected == 2:
                s.locale = prompt_screen(stdscr, "LOCALE CONFIGURATION", "Enter locale", s.locale) or s.locale
        elif choice == 2:
            s.hostname = prompt_screen(stdscr, "HOSTNAME", "Enter hostname", s.hostname) or s.hostname
        elif choice == 3:
            curses.endwin()
            s.root_password = password("Root password", s.root_password)
            stdscr.refresh()
        elif choice == 4:
            selected = menu(stdscr, "SWAP CONFIGURATION", ["Default (4GB)", "Custom size", "Disable"])
            if selected == 0:
                s.swap, s.swap_size = "Default (4GB)", 4
            elif selected == 1:
                curses.endwin()
                raw = ask("Размер swap в GB", str(s.swap_size))
                try:
                    s.swap_size = max(1, int(raw))
                except ValueError:
                    pass
                s.swap = f"Custom ({s.swap_size}GB)"
            elif selected == 2:
                s.swap = "Disable"
        elif choice == 5:
            curses.endwin()
            s.username = ask("Имя пользователя", s.username)
            s.user_password = password("Пароль пользователя", s.user_password)
            s.user_password = password("Повторите пароль", s.user_password)
            stdscr.refresh()
        elif choice == 6:
            continue
        elif choice in (7, -1):
            return


if __name__ == "__main__":
    if "--demo" in sys.argv:
        demo()
        raise SystemExit(0)
    try:
        curses.wrapper(tui)
    except KeyboardInterrupt:
        print("\nУстановка отменена.")
