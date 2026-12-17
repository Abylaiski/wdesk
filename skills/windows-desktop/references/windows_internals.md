# Windows 11 Internals & Navigation Cheat Sheet

Use this reference to navigate Windows like a native power user.

## 1. Input, Kernel & Security Boundaries (MS Learn)
- **UIPI (User Interface Privilege Isolation):** Non-elevated `SendInput` cannot control elevated (Administrator), UAC, or `CredentialUIBroker.exe` (Windows Security / Windows Hello) windows — Windows blocks input *silently*. Always pause and ask the user for UAC / login / PIN dialogs.
- **Scan Codes vs Virtual Keys:** `windows-desktop-mcp` v4.0 uses `KEYEVENTF_SCANCODE` (`MapVirtualKeyW`) so hotkeys (`ctrl+c`, `ctrl+v`, `ctrl+t`, `ctrl+l`, `alt+tab`) work identically on Russian and English keyboard layouts, plus `GetAsyncKeyState` to guard against stuck modifiers.
- **Absolute Virtual Desktop Coordinates:** Mouse movement uses `MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK` (`0..65535`), eliminating Windows mouse acceleration drift across single and multi-monitor setups.

## 2. Essential Windows 11 Shortcuts (Faster & Cleaner Than Hunting Menus)
- `win` — Open Start / Search (type app name + `enter` to launch visibly)
- `win+d` — Show/restore Desktop
- `win+e` — Open File Explorer
- `win+i` — Open Windows Settings
- `win+r` — Run dialog (type `ms-settings:*`, `shell:*`, `devmgmt.msc`, `services.msc`, `ncpa.cpl`, `taskmgr`)
- `win+x` — Power User menu (Device Manager, Disk Management, Terminal, Event Viewer)
- `win+shift+s` — Snipping Tool
- `alt+tab` / `win+tab` — Switch windows / Task View
- `alt+f4` — Close active window
- `ctrl+shift+esc` — Task Manager
- `ctrl+l` / `f6` — Focus address bar (browsers & File Explorer)
- `ctrl+t` / `ctrl+w` / `ctrl+shift+n` — New tab / Close tab / Incognito (browsers)
- `ctrl+f` — Find in page / app

## 3. Direct Settings & Shell URIs (via `Win+R` or Explorer Address Bar)
- **Network & Wi-Fi:** `ms-settings:network-wifi`, `ms-settings:network-ethernet`, `ms-settings:network-vpn`, `ncpa.cpl`
- **Display & Sound:** `ms-settings:display`, `ms-settings:sound`, `mmsys.cpl`
- **Apps & Startup:** `ms-settings:appsfeatures`, `ms-settings:startupapps`, `shell:startup`
- **System & Updates:** `ms-settings:windowsupdate`, `ms-settings:about`, `ms-settings:storagesense`, `ms-settings:powersleep`
- **Privacy & Security:** `ms-settings:windowsdefender`, `ms-settings:privacy`
- **Special Folders:** `shell:AppsFolder` (all Store/Win32 apps), `shell:Desktop`, `shell:Downloads`, `shell:AppData`

## 4. Deep System Diagnostics (Read-Only PowerShell / CIM when asked about OS/Drivers/FS)
- **Drivers & Hardware:** `Get-PnpDevice -Status Error,Degraded`, `Get-CimInstance Win32_PnPSignedDriver`
- **Services & Processes:** `Get-Service`, `Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First 15`
- **Storage & Filesystem:** `Get-Volume`, `Get-PhysicalDisk`, `fsutil`
- **Network:** `Get-NetRoute`, `Get-NetIPConfiguration`, `Get-NetTCPConnection -State Listen`
- **Event Logs:** `Get-WinEvent -LogName System -MaxEvents 20`
