#!/usr/bin/env python3
"""Apply company artwork and network defaults to a clean RustDesk 1.5.3 tree."""

import argparse
import base64
import binascii
from io import BytesIO
import ipaddress
import json
import os
from pathlib import Path
import re
import sys
import unicodedata
from xml.etree import ElementTree

from PIL import Image, ImageDraw


ICON_SIZES = {(size, size) for size in (16, 32, 48, 64, 256)}
ANDROID_DENSITIES = {"mdpi": 1, "hdpi": 1.5, "xhdpi": 2, "xxhdpi": 3, "xxxhdpi": 4}
ANDROID_RES = "flutter/android/app/src/main/res"
ANDROID_KOTLIN = "flutter/android/app/src/main/kotlin/com/carriez/flutter_hbb"


def company_name(value):
    value = unicodedata.normalize("NFC", value.strip())
    if not 1 <= len(value) <= 65 or not all(
        char in " ._-" or unicodedata.category(char)[0] in "LMN" for char in value
    ) or not any(char.isalnum() for char in value):
        raise ValueError(
            "APP_COMPANY_NAME deve ter de 1 a 65 caracteres: letras, números, "
            "espaços, ponto, hífen ou sublinhado."
        )
    return value


def server_host(value):
    value = value.strip().lower()
    if "%" in value:
        raise ValueError("RENDEZVOUS_SERVER deve ser um endereço público sem escopo de interface.")
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
        if len(value) <= 253 and not re.fullmatch(r"[0-9.]+", value) and re.fullmatch(
            rf"{label}(?:\.{label})+", value
        ):
            return value
        raise ValueError("RENDEZVOUS_SERVER deve ser um DNS ou IP público sem protocolo ou porta.")
    return f"[{ip}]" if ip.version == 6 else str(ip)


def public_key(value):
    value = value.strip()
    try:
        decoded = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        decoded = b""
    if len(decoded) != 32 or base64.b64encode(decoded).decode("ascii") != value:
        raise ValueError("RS_PUB_KEY deve conter a chave pública Ed25519 Base64 de id_ed25519.pub.")
    return value


def patch_text(root, name, *edits):
    path = root / name
    content = path.read_text(encoding="utf-8")
    for old, new, expected in edits:
        count = content.count(old)
        if count != expected:
            snippet = old.splitlines()[0][:90]
            raise ValueError(f"{name}: esperado {expected} ocorrência(s) de {snippet!r}, encontrado {count}.")
        content = content.replace(old, new)
    return content.encode("utf-8")


def png(image, size=None):
    if size:
        image = image.resize(size, Image.Resampling.LANCZOS)
    data = BytesIO()
    image.save(data, format="PNG")
    return data.getvalue()


def load_png(path, size):
    with Image.open(path) as image:
        if image.format != "PNG" or image.size != size:
            raise ValueError(f"{path}: use PNG {size[0]} × {size[1]} px.")
        return image.convert("RGBA")


def centered_mark(image, size, ratio):
    canvas = Image.new("RGBA", (size, size))
    side = round(size * ratio)
    offset = (size - side) // 2
    canvas.alpha_composite(image.resize((side, side), Image.Resampling.LANCZOS), (offset, offset))
    return canvas


def asset_changes(branding):
    icon = load_png(branding / "icon.png", (1024, 1024))
    android_mark = load_png(branding / "android-foreground.png", (432, 432))
    notification = load_png(branding / "android-notification.png", (96, 96))
    splash = load_png(branding / "windows-splash.png", (96, 32))
    for path, artwork in (
        ("android-foreground.png", android_mark),
        ("android-notification.png", notification),
    ):
        if artwork.getchannel("A").getextrema() != (0, 255):
            raise ValueError(f"{path}: use fundo transparente e traços opacos.")
    if any(
        (red, green, blue) != (255, 255, 255) and alpha
        for red, green, blue, alpha in notification.get_flattened_data()
    ):
        raise ValueError("android-notification.png deve usar somente branco sobre transparência.")

    ico, icns = branding / "windows.ico", branding / "macos.icns"
    with Image.open(ico) as image:
        if image.format != "ICO" or not ICON_SIZES.issubset(image.ico.sizes()):
            raise ValueError("windows.ico deve incluir 16, 32, 48, 64 e 256 px.")
        image.load()
    with Image.open(icns) as image:
        if image.format != "ICNS" or (512, 512, 2) not in image.info["sizes"]:
            raise ValueError("macos.icns deve incluir a representação 512 px @2x (1024 px).")
        image.load()

    logo = (branding / "logo.svg").read_bytes()
    svg = ElementTree.fromstring(logo)
    if svg.tag != "{http://www.w3.org/2000/svg}svg" or svg.get("viewBox") != "0 0 256 256":
        raise ValueError('logo.svg deve ter xmlns SVG e viewBox="0 0 256 256".')
    if any(element.tag.rsplit("}", 1)[-1] in {"script", "image", "foreignObject", "text"}
           for element in svg.iter()):
        raise ValueError("logo.svg deve usar formas vetoriais e texto convertido em curvas.")

    ico_bytes = ico.read_bytes()
    tray = Image.new("RGBA", (96, 96))
    tray.putalpha(notification.getchannel("A"))
    files = {
        "res/icon.png": png(icon),
        "res/mac-icon.png": png(icon),
        "res/32x32.png": png(icon, (32, 32)),
        "res/64x64.png": png(icon, (64, 64)),
        "res/128x128.png": png(icon, (128, 128)),
        "res/128x128@2x.png": png(icon, (256, 256)),
        "res/mac-tray-dark-x2.png": png(tray, (60, 60)),
        "res/mac-tray-light-x2.png": png(tray, (48, 48)),
        "res/icon.ico": ico_bytes,
        "res/tray-icon.ico": ico_bytes,
        "flutter/windows/runner/resources/app_icon.ico": ico_bytes,
        "flutter/macos/Runner/AppIcon.icns": icns.read_bytes(),
        "libs/portable/src/res/label.png": png(splash),
        "flutter/assets/icon.svg": logo,
        "res/scalable.svg": logo,
        "res/logo.svg": logo,
        "fastlane/metadata/android/en-US/images/icon.png": png(icon, (512, 512)),
    }
    for density, factor in ANDROID_DENSITIES.items():
        folder = f"{ANDROID_RES}/mipmap-{density}"
        size = round(48 * factor)
        mark = centered_mark(icon, size, 0.85)
        square = Image.new("RGBA", (size, size), "white")
        square.alpha_composite(mark)
        large_mask = Image.new("L", (size * 4, size * 4))
        ImageDraw.Draw(large_mask).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
        round_icon = square.copy()
        round_icon.putalpha(large_mask.resize((size, size), Image.Resampling.LANCZOS))
        foreground_size = round(108 * factor)
        notification_size = round(24 * factor)
        files[f"{folder}/ic_launcher.png"] = png(square)
        files[f"{folder}/ic_launcher_round.png"] = png(round_icon)
        files[f"{folder}/ic_launcher_foreground.png"] = png(
            android_mark, (foreground_size, foreground_size)
        )
        files[f"{folder}/ic_stat_logo.png"] = png(
            notification, (notification_size, notification_size)
        )
    return files


def source_changes(root, company, host, key):
    app_name = f"{company} Suporte"
    app_literal = json.dumps(app_name, ensure_ascii=False)
    company_literal = json.dumps(company, ensure_ascii=False)
    # Keep platform identifiers stable. In upstream they are also service names,
    # URI schemes, file names and command arguments that cannot contain spaces.
    display_fn = f"pub fn get_display_name() -> String {{\n    {app_literal}.to_owned()\n}}"
    host_value = f"{host}:21116"
    relay_value = f"{host}:21117"
    enrollment = (Path(__file__).resolve().parent / "windows-deployment" / "enrollment.rs").read_text(
        encoding="utf-8"
    )

    rules = {
        "libs/hbb_common/src/config.rs": [
            ('pub const RENDEZVOUS_SERVERS: &[&str] = &["rs-ny.rustdesk.com"];',
             f'pub const RENDEZVOUS_SERVERS: &[&str] = &["{host_value}"];', 1),
            ('pub const RS_PUB_KEY: &str = "OeVuKk5nlHiXp+APNn0Y3pC1Iwpwn44JGqrQCsWqmBw=";',
             f'pub const RS_PUB_KEY: &str = "{key}";', 1),
            ("pub static ref OVERWRITE_SETTINGS: RwLock<HashMap<String, String>> = Default::default();",
             "pub static ref OVERWRITE_SETTINGS: RwLock<HashMap<String, String>> = RwLock::new(HashMap::from([\n"
             f'        ("custom-rendezvous-server".to_owned(), "{host_value}".to_owned()),\n'
             f'        ("relay-server".to_owned(), "{relay_value}".to_owned()),\n'
             '        ("key".to_owned(), RS_PUB_KEY.to_owned()),\n'
             "    ]));", 1),
        ],
        "src/common.rs": [
            ('#[inline]\npub fn is_rustdesk()', f'{display_fn}\n\n#[inline]\npub fn is_rustdesk()', 1),
            ('get_app_name() != "RustDesk"', 'get_display_name() != "RustDesk"', 1),
        ],
        "src/lang.rs": [
            ("if !crate::is_rustdesk() {", "if crate::is_custom_client() {", 1),
            ("let app_name = crate::get_app_name();", "let app_name = crate::get_display_name();", 1),
        ],
        "src/flutter_ffi.rs": [
            ("pub fn main_get_app_name() -> String {\n    get_app_name()",
             "pub fn main_get_app_name() -> String {\n    crate::get_display_name()", 1),
            ("SyncReturn(get_app_name())", "SyncReturn(crate::get_display_name())", 1),
        ],
        "src/flutter.rs": [
            ("crate::platform::wide_string(&crate::get_app_name())",
             "crate::platform::wide_string(&crate::get_display_name())", 1),
        ],
        "src/core_main.rs": [
            ('            } else if args[0] == "--silent-install" {',
             '            } else if args.len() == 1\n'
             '                && matches!(args[0].as_str(), "--dialo-show-password" | "--dialo-provision-password")\n'
             '            {\n'
             '                let show_dialog = args[0] == "--dialo-show-password";\n'
             '                if let Err(err) = platform::complete_dialo_enrollment(show_dialog) {\n'
             '                    log::warn!("Could not complete Diálo enrollment: {err}");\n'
             '                    if show_dialog {\n'
             '                        platform::report_dialo_enrollment_error();\n'
             '                    } else {\n'
             '                        return Some(CoreMainAction::ExitFailure(err));\n'
             '                    }\n'
             '                }\n'
             '                return None;\n'
             '            } else if args[0] == "--silent-install" {', 1),
            ("&crate::platform::FLUTTER_RUNNER_WIN32_WINDOW_CLASS,\n            &crate::get_app_name(),",
             "&crate::platform::FLUTTER_RUNNER_WIN32_WINDOW_CLASS,\n            &crate::get_display_name(),", 1),
        ],
        "src/tray.rs": [("crate::get_app_name(),", "crate::get_display_name(),", 2)],
        "Cargo.toml": [
            ('description = "RustDesk Remote Desktop"', f"description = {app_literal}", 1),
            ('ProductName = "RustDesk"', f"ProductName = {app_literal}", 1),
            ('FileDescription = "RustDesk Remote Desktop"', f"FileDescription = {app_literal}", 1),
            ('\nname = "RustDesk"\nidentifier', f"\nname = {app_literal}\nidentifier", 1),
            ('    "Win32_System_Com",', '    "Win32_System_Com",\n    "Win32_System_Console",', 1),
        ],
        "flutter/pubspec.yaml": [
            ("description: Your Remote Desktop Software", f"description: {app_literal}", 1),
        ],
        "flutter/windows/runner/Runner.rc": [
            ('"RustDesk Remote Desktop"', app_literal, 1),
            ('"ProductName", "RustDesk"', f'"ProductName", {app_literal}', 1),
            ('"CompanyName", "Purslane Tech Pte. Ltd."', f'"CompanyName", {company_literal}', 1),
        ],
        "libs/portable/build.rs": [
            ('res.set_icon("../../res/icon.ico")',
             f'res.set("ProductName", {app_literal})\n'
             f'            .set("FileDescription", {app_literal})\n'
             f'            .set("CompanyName", {company_literal})\n'
             '            .set_icon("../../res/icon.ico")', 1),
        ],
        "src/platform/windows.rs": [
            ('pub fn install_me(options: &str, path: String, silent: bool, debug: bool) -> ResultType<()> {',
             enrollment + '\npub fn install_me(options: &str, path: String, silent: bool, debug: bool) -> ResultType<()> {', 1),
            ('    let (installed_subkey, _, _, _) = get_install_info();\n'
             '    if get_windows_installer_state(&installed_subkey)? == Some(true) {',
             '    let (installed_subkey, _, _, previous_exe) = get_install_info();\n'
             '    if get_windows_installer_state(&installed_subkey)? == Some(true) {', 1),
            ('    for value in [&path, &exe, &cur_exe] {',
             '    for value in [&path, &exe, &cur_exe, &previous_exe] {', 1),
            ('    let shortcut_icon_location = get_custom_icon(&path, &cur_exe);',
             '''    if !silent
        && !config::is_outgoing_only()
        && Config::get_option("stop-service") != "Y"
        && (!Path::new(&previous_exe).is_file() || dialo_enrollment_is_pending(&installed_subkey))
        && !confirm_dialo_enrollment()
    {
        return Ok(());
    }
    let shortcut_icon_location = get_custom_icon(&path, &cur_exe);''', 1),
            ('    // Remember to check if \x60update_me\x60 need to be changed if changing the \x60cmds\x60.\n',
             r'''    // Check the previous installation before the standard installer removes it.
    let (check_enrollment, mark_enrollment, finish_enrollment) = if config::is_outgoing_only()
        || Config::get_option("stop-service") == "Y"
    {
        (String::new(), String::new(), String::new())
    } else {
        let check = format!(
            r#"set "RUSTDESK_DIALO_SETUP_PENDING="
if not exist "{previous_exe}" set "RUSTDESK_DIALO_SETUP_PENDING=1"
reg query "{installed_subkey}" /v {DIALO_PASSWORD_PENDING} >nul 2>&1 && set "RUSTDESK_DIALO_SETUP_PENDING=1"
"#
        );
        let mark = format!(
            r#"if defined RUSTDESK_DIALO_SETUP_PENDING (
    if not exist "{exe}" exit /b 1
    reg add "{subkey}" /f /v {DIALO_PASSWORD_PENDING} /t REG_DWORD /d 1 >nul
    if errorlevel 1 exit /b 1
)
"#
        );
        let finish = if silent {
            String::new()
        } else {
            format!(r#"if defined RUSTDESK_DIALO_SETUP_PENDING start "" /b /wait "{exe}" --dialo-show-password"#)
        };
        (check, mark, finish)
    };
    // Remember to check if update_me needs to be changed when modifying the install commands.
''', 1),
            ('        "\n{uninstall_str}\nchcp 65001\nmd \\"{path}\\"',
             '        "\n{check_enrollment}\n{uninstall_str}\nchcp 65001\nmd \\"{path}\\"', 1),
            (r'reg add {subkey} /f /v WindowsInstaller /t REG_DWORD /d 0' + "\n{mk_shortcut_commands}",
             r'reg add {subkey} /f /v WindowsInstaller /t REG_DWORD /d 0' + "\n{mark_enrollment}\n{mk_shortcut_commands}", 1),
            ('{import_config}\n{after_install}\n{sleep}',
             '{import_config}\n{after_install}\n{finish_enrollment}\n{sleep}', 1),
            (r'/v DisplayName /t REG_SZ /d \"{app_name}\"',
             r'/v DisplayName /t REG_SZ /d \"{display_name}\"', 1),
            (r'/v Publisher /t REG_SZ /d \"{app_name}\"',
             r'/v Publisher /t REG_SZ /d \"{display_name}\"', 1),
            ('    let current_exe = std::env::current_exe()?;\n    let cur_exe = current_exe',
             '    let display_name = crate::get_display_name();\n'
             '    let current_exe = std::env::current_exe()?;\n    let cur_exe = current_exe', 1),
            ('&format!("{app_name}.lnk"),', '&format!("{display_name}.lnk"),', 1),
            ('&format!("Uninstall {app_name}.lnk"),', '&format!("Uninstall {display_name}.lnk"),', 1),
            ('            tmp_path,\n            crate::get_app_name()',
             '            tmp_path,\n            display_name', 1),
            (r'{tmp_path}\\{app_name}.lnk', r'{tmp_path}\\{display_name}.lnk', 3),
            (r'{tmp_path}\\Uninstall {app_name}.lnk', r'{tmp_path}\\Uninstall {display_name}.lnk', 4),
            (r'%PUBLIC%\\Desktop\\{app_name}.lnk', r'%PUBLIC%\\Desktop\\{display_name}.lnk', 2),
            ('        uninstall_amyuni_idd=get_uninstall_amyuni_idd(),\n',
             '        uninstall_amyuni_idd=get_uninstall_amyuni_idd(),\n'
             '        display_name = crate::get_display_name(),\n', 1),
        ],
        "res/rustdesk.desktop": [("Name=RustDesk\n", f"Name={app_name}\n", 1)],
        "res/rustdesk-link.desktop": [("Name=RustDesk\n", f"Name={app_name}\n", 1)],
        "res/rustdesk.service": [("Description=RustDesk\n", f"Description={app_name}\n", 1)],
        "flutter/linux/my_application.cc": [
            ('set_title(header_bar, "rustdesk");', f"set_title(header_bar, {app_literal});", 1),
            ('set_title(window, "rustdesk");', f"set_title(window, {app_literal});", 1),
        ],
        "build.py": [
            ("Description: A remote control software.", f"Description: {app_name}", 1),
            (r'--volname \"RustDesk Installer\"', rf'--volname \"{app_name}\"', 1),
        ],
        "flutter/macos/Runner/Info.plist": [
            ("\t<key>CFBundleName</key>", f"\t<key>CFBundleDisplayName</key>\n"
             f"\t<string>{app_name}</string>\n\t<key>CFBundleName</key>", 1),
        ],
        "flutter/macos/Runner/Base.lproj/MainMenu.xib": [("APP_NAME", app_name, 6)],
        "res/osx-dist.sh": [('create-dmg --icon', f'create-dmg --volname "{app_name}" --icon', 1)],
        "flutter/android/app/src/main/AndroidManifest.xml": [
            ('android:label="RustDesk"', 'android:label="@string/app_name"', 1),
            ('android:label="RustDesk Input"', 'android:label="@string/input_service_name"', 1),
            ('android:roundIcon="@mipmap/ic_launcher"', 'android:roundIcon="@mipmap/ic_launcher_round"', 1),
        ],
        f"{ANDROID_RES}/values/strings.xml": [
            ('<string name="app_name">RustDesk</string>',
             f'<string name="app_name">{app_name}</string>\n'
             f'    <string name="input_service_name">{app_name} Input</string>', 1),
            ("when RustDesk screen sharing", f"when {app_name} screen sharing", 1),
            ("Keeps the RustDesk remote desktop", f"Keeps the {app_name} remote desktop", 1),
        ],
        f"{ANDROID_KOTLIN}/BootReceiver.kt": [
            ('"RustDesk is Open"', json.dumps(f"{app_name} is Open", ensure_ascii=False), 1),
        ],
        f"{ANDROID_KOTLIN}/MainService.kt": [
            ('const val DEFAULT_NOTIFY_TITLE = "RustDesk"', f"const val DEFAULT_NOTIFY_TITLE = {app_literal}", 1),
            ('val channelName = "RustDesk Service"', f'val channelName = "{app_name} Service"', 1),
            ('description = "RustDesk Service Channel"', f'description = "{app_name} Service Channel"', 1),
        ],
    }
    return {path: patch_text(root, path, *edits) for path, edits in rules.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path.cwd(), help="checkout do RustDesk 1.5.3")
    parser.add_argument("--branding", type=Path, default=Path(__file__).resolve().parent / "branding")
    parser.add_argument("--check", action="store_true", help="valida sem editar os arquivos")
    args = parser.parse_args()

    try:
        company = company_name(os.getenv("APP_COMPANY_NAME", ""))
        host = server_host(os.getenv("RENDEZVOUS_SERVER", ""))
        key = public_key(os.getenv("RS_PUB_KEY", ""))
        edits = source_changes(args.source, company, host, key)
        edits.update(asset_changes(args.branding))
        for destination in edits:
            if not (args.source / destination).is_file():
                raise ValueError(f"Arquivo esperado no checkout 1.5.3: {destination}")
        if not args.check:
            for destination, contents in edits.items():
                (args.source / destination).write_bytes(contents)
        print(f"{len(edits)} arquivos {'validados' if args.check else 'personalizados'} para {company} Suporte.")
    except (OSError, ValueError, ElementTree.ParseError) as error:
        sys.exit(f"Erro de personalização: {error}")


if __name__ == "__main__":
    main()
