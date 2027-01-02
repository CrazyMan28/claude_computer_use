# Claude Computer Use (`ccu`)

Two things in one install:

- **Computer use for Claude Code:** screenshots, mouse, keyboard, on-screen text (OCR), UI Automation, Excel/Word/PowerPoint and full control of Chrome tabs.
- **A hub for your coding agents:** Claude Code, Codex (more than one account) and Forge can start, message and stop each other in the background, where you allowed it. Grok can join from the internet for as long as you choose. You approve on your phone with your fingerprint.

There is a desktop app for Windows and Linux and an Android app. Everything starts turned off.

> Windows is the main platform. On Linux the server, the hub and the installer are there, but they have not been tried on a real Linux computer yet, and Grok can only look at the screen there, not control it.

## Set it up with Claude

Say this in Claude Code, once:

> set up ccu from github.com/CrazyMan28/claude_computer_use

Claude installs ccu, its app and its MCP server, and then goes through the rest with you. That is your phone, who may message whom, and signing in to your agents. From then on "set up ccu" is enough in any Claude Code on that computer, or press **Set up with Claude** in the ccu app. Say it again to update ccu, or to repair it.

**For Claude:** ask the owner before you run the installer, because it runs a script from this repository. Then run it in the background. It takes a few minutes and needs no administrator:

- Windows, in PowerShell: `$env:CCU_SETUP_ARGS='--no-open'; irm https://raw.githubusercontent.com/CrazyMan28/claude_computer_use/main/install.ps1 | iex`
- Linux: `curl -fsSL https://raw.githubusercontent.com/CrazyMan28/claude_computer_use/main/install.sh | CCU_SETUP_ARGS=--no-open bash`
- If you may not pipe a download into a shell, download the script first, read it, and run the file.

Afterwards run `ccu doctor` (it is in `~/.local/bin`). It ends with `Next:` and the one next step. Do that, run `ccu doctor` again, and go on until it says everything is set up. The installer also leaves you a skill for this: `~/.claude/skills/ccu/SKILL.md`. Read it now.

## Download the apps

Everything is on the [Releases page](https://github.com/CrazyMan28/claude_computer_use/releases/latest):

| Your device | File | How |
| --- | --- | --- |
| Windows | [`ccu-setup.exe`](https://github.com/CrazyMan28/claude_computer_use/releases/latest/download/ccu-setup.exe) | Run it, open **ccu** and press **Install ccu**. |
| Ubuntu, Debian | [`ccu.deb`](https://github.com/CrazyMan28/claude_computer_use/releases/latest/download/ccu.deb) | `sudo apt install ./ccu.deb`, open **ccu** and press **Install ccu**. |
| Other Linux | [`ccu.AppImage`](https://github.com/CrazyMan28/claude_computer_use/releases/latest/download/ccu.AppImage) | Make it executable, run it and press **Install ccu**. |
| Android 9 or newer | [`ccu.apk`](https://github.com/CrazyMan28/claude_computer_use/releases/latest/download/ccu.apk) | Open it on the phone, then [pair the phone](#the-hub-agents-that-work-together). |

The desktop app carries ccu inside it. On Windows it needs no admin rights, and everywhere it needs the internet only while it installs. A newer app offers to update ccu, and puts the old version back if the new one doesn't work. Windows may warn that it doesn't know the publisher, because the app isn't signed with a paid certificate.

If you install Claude Code after ccu, run `ccu setup` once to connect the two. On Linux, one part of ccu may have to be compiled, which needs `gcc` and your kernel's headers (`sudo apt install build-essential linux-libc-dev`).

## Install (Windows, one command)

Open **PowerShell** (no admin needed) and run:

```powershell
irm https://raw.githubusercontent.com/CrazyMan28/claude_computer_use/main/install.ps1 | iex
```

That's it. The installer:

1. checks that Claude Code (`claude`) is installed
2. installs [uv](https://docs.astral.sh/uv/) if needed (it brings its own Python)
3. installs `ccu`
4. runs `ccu setup`, and tests the new version before it lets go of the old one. If the test fails, the old version and its settings come back. Setup:
   - creates a random access token in `%USERPROFILE%\.ccu\config.yaml`
   - starts the local server on `127.0.0.1:8830` and sets it to start at every logon
   - registers it with Claude Code as the MCP server **`ccu`**, and adds the skill for "set up ccu"
   - sets up Chrome pairing and opens `chrome://extensions`
5. installs the desktop app of the same release
6. runs `ccu doctor`, which shows what's working and ends with what to do next

Then start `claude` and type `/mcp`. You should see **`ccu` connected**. Try:

> take a screenshot, open Notepad and type hello

Re-run the same command any time to upgrade. If agents run as a separate user, run `ccu isolate` again afterwards. You don't have to sign in again.

**From a checkout** (this also installs the desktop app if you built it): `$env:CCU_SOURCE = "C:\path\to\checkout"; ./install.ps1`

**Linux:** `./install.sh`

## Add the Chrome extension (one time)

Chrome only lets scripts install extensions that come from the Chrome Web Store, so this step is manual (about 20 seconds):

1. Go to `chrome://extensions` (setup opens it for you).
2. Turn on **Developer mode** (top right).
3. Click **Load unpacked** and pick `%LOCALAPPDATA%\ccu\extension`. Setup put this path on your clipboard, so just paste it.

That's it. **CCU Bridge** pairs itself, and its toolbar badge shows **ON** when it's connected. Try:

> open example.com in a new tab and tell me the page title

Works in Chrome, Edge and Brave (load it the same way in their extensions pages).

### How pairing and auth work

- **Claude Code → server:** `ccu setup` runs `claude mcp add --transport http ccu http://127.0.0.1:8830/mcp --header "Authorization: Bearer <token>"`. The server rejects any request without a valid token (HTTP 401), only accepts this token from this PC, and only listens on `127.0.0.1` unless you move it to your Tailscale address.
- **Extension → server:** the extension has its own token, and you never copy it. `ccu setup` registers a Chrome **native messaging host** (`com.ccu.bridge`) in your user registry. When the extension starts, it asks that host for `{port, token}`, then connects to `ws://127.0.0.1:8830/ws/extension`.
- **Only CCU Bridge can ask:** the host's manifest allows exactly one extension ID (`fbldfgondodonajfkcfofmfabnjighea`). That ID never changes, because the extension's manifest contains a fixed public key.
- **New token:** `ccu setup --rotate-token` makes one. The extension re-pairs automatically, and Claude Code is re-registered.
- **Fallback:** if native pairing can't work, run `ccu pair --show` and paste the port and token into the extension's Options page.

## The hub: agents that work together

Say **"set up ccu"** to Claude Code, or open the **ccu** app. On a new computer it asks one thing at a time:

1. **Pair your phone.** [Install the ccu Android app](#install-the-android-app), then scan the QR code with it. Both need [Tailscale](https://tailscale.com). From then on, anything that gives an agent more access needs your fingerprint. Turning things off never does.
2. **Say who should work together**, whether they ask you before each message, and whether agents run as you or as a separate Windows user. You approve all of it once. Then say to Claude Code what you want, like "tell the Claude Code that's open in shop to run the tests" or "start a Claude Code here and have it fix the login". Whoever starts an agent picks the folder, and you see it on the phone when you are asked. An agent that gets started works on a copy and never changes your folder, which has to be a Git project with at least one commit. You look at the changes and save them as a file, which one Git command puts into your folder.
3. **Codex in the ChatGPT app** runs ccu's hooks only once they are trusted, and the app has no place for that. `ccu codex-app` has Codex trust exactly ccu's own, after you approve the commands on your phone.
4. **Sign in to Codex for the background, if you like.** The Codex that other agents start in the background needs a sign-in of its own, in your browser. The same ChatGPT account is fine, and your ChatGPT app doesn't need it. You can skip it. Claude Code uses yours.

**As you, or as a separate Windows user?** Everything in ccu works either way, Grok bot too, and you can change it at any time.

| | As you | As a separate Windows user |
|---|---|---|
| What you do for it | Nothing more | Windows asks you once, and you sign in to each agent again |
| Your files and ccu's keys | An agent that goes wrong could read and change them, and so could somebody who breaks into the part that Grok bot talks to | They can't open them |
| The part that Grok bot talks to | Runs only while you let Grok bot in | Always runs, as a second separate user |
| How to choose it | `ccu connect --run-as me` | `ccu isolate`, and `ccu isolate --undo` to go back |

After that, everything has its place:

- **Home** shows who may message whom. What waits for your phone is at the top.
- **Each agent has a page.** One choice, off, ask me or allow, sets everything it may do. Below it you can set each thing by itself, and add another account, such as a second Codex.
- **Hooks for your own windows** are on the pages of Claude Code and Codex. ccu can show messages in the windows you have open, and check what they may do. It shows the exact text first, and adds it only after your fingerprint. A Claude Code that runs without a window (`claude -p`) gets no messages.
- **Activity** has what ran, what was asked and what came of it. **Settings** has phones, folders, limits, protection and the tools ccu found.

On the phone there are two pages: **Approvals** and **Agents**.

Each run has a time limit and a limit on how many can run at once. **Stop everything** stops all agents, locks ccu and signs Grok out.

### Install the Android app

It needs Android 9 or newer. Open [`ccu.apk`](https://github.com/CrazyMan28/claude_computer_use/releases/latest/download/ccu.apk) on your phone. Android asks once whether that app may install others.

This is a test build. Every release signs it with a new key, so Android doesn't install one over another. To change to a newer one, remove the app, run `ccu reset-phones` as administrator if it was your only phone, and pair again. An app you build yourself with your own key doesn't have that problem.

After the phone restarts, unlock it once. Until then Android keeps the app's files locked, and no request can ring.

**Or build it yourself.** That takes JDK 17 or newer and the Android SDK, and Android Studio brings both.

First make your own signing key, once. `keytool` comes with the JDK and asks for a password. Type the same one into the file:

```powershell
mkdir "$HOME\.ccu-android-signing"
keytool -genkeypair -keystore "$HOME\.ccu-android-signing\ccu.p12" -alias ccu -keyalg EC -groupname secp256r1 -validity 10000 -dname CN=ccu
"storeFile=ccu.p12", "keyAlias=ccu", "storePassword=YOUR PASSWORD", "keyPassword=YOUR PASSWORD" | Set-Content "$HOME\.ccu-android-signing\signing.properties"
```

Then build the app, now and for every update:

```powershell
cd android
.\gradlew.bat assembleRelease
```

Copy `android/app/build/outputs/apk/release/app-release.apk` to your phone and open it there. Android asks once whether that app may install others. With a cable and USB debugging, `adb install -r app/build/outputs/apk/release/app-release.apk` does the same. Don't put the debug build on your phone: with a cable, others could look inside it.

Keep a copy of the `.ccu-android-signing` folder somewhere safe. Android refuses an update signed with another key, and removing the app to get around that also removes its keys, so you would have to pair again. That goes for switching between your own build and a release, too, unless both use the same key.

### Grok

Grok reaches ccu through Tailscale Funnel, which puts one small server on the internet. It is off until you turn it on, and always turns itself off again:

1. On the page of **Grok bot**, turn on **Let Grok bot in** and pick how long (at most 8 hours). Approve it on your phone.
2. Copy the address into Grok as a custom connector.
3. Grok's page shows a code. In the phone app, open **Grok bot**, then **Sign in**, and type it. Check where the sign-in came from, and approve.

Grok gets only the hub tools, and asks you before each agent it starts. Separately, you can let it see or control your screen for up to 15 minutes, with a bar across the top of the screen the whole time. Read [SECURITY.md](SECURITY.md) first.

## Other agents and phone approvals

Claude Code uses the token `ccu setup` made, and only from this PC. Any other
agent (a Grok bot, another assistant) gets its **own** token, and by default
every call it makes waits for you to approve it on your phone:

```powershell
ccu pair-phone                               # scan the QR code in the ccu app, once
ccu client add grok                          # approve on your phone, then its token is shown once
```

From the phone you approve or deny each call, set what an agent may do, or stop
everything (`ccu lock` does the same on the PC). Every call is logged (`ccu audit`). Details: [SECURITY.md](SECURITY.md).

## Running next to Cindro (or other computer-use servers)

`ccu` is separate from Cindro and never touches its files or ports:

| | Cindro | ccu |
|---|---|---|
| Port | 8794 | **8830**, or the next free one. `ccu` never picks 8790–8794 |
| Config / token | `~/.computer-use/` | `~/.ccu/` |
| Logs / state | Cindro's dirs | `%LOCALAPPDATA%\ccu\` |
| Chrome extension | Computer Use Bridge | **CCU Bridge** (different ID) |
| Pairing | Cindro app code | native host `com.ccu.bridge` |
| Claude Code MCP name | `desktop-use` | `ccu` |
| Autostart | Cindro app | `HKCU\…\Run` value "CCU Server" |

You can keep both extensions installed. Each one only talks to its own server. Two things are physically shared:

- **The real mouse and keyboard.** Don't let two agents drive the desktop at the same moment.
- **Chrome's debugger.** Only one debugger can attach to a tab at a time. If Cindro is debugging a tab, `ccu`'s debugger-based tools (`trusted` clicks, `browser_cdp`, the visual tools) fail on that same tab with a clear error. Give each agent its own tab.

## Tools

**Desktop** (all platforms): `session_info`, `desktop_screenshot`, `mouse_move`, `mouse_click`, `mouse_drag`, `scroll`, `key_press`, `type_text`, `clipboard_get`, `clipboard_set`, `window_list`, `window_activate`, `window_close`, `window_set`, `app_list`, `app_launch`, `workspace_list`, `workspace_switch`, `workspace_create`, `workspace_rename`, `desktop_calibrate`

**Windows extras:**
- Human-style input: `mouse_drag_smooth`, `mouse_click_ex`, `mouse_down`, `mouse_up`, `key_down`, `key_up`, `input_release_all`, `mouse_hover`, `mouse_position`, `scroll_smooth`, `type_text_paced`
- Waiting on the screen: `wait_for_screen_change`, `wait_for_screen_idle`
- Clipboard tables: `clipboard_set_table`, `clipboard_get_table`, `clipboard_formats`
- Spreadsheets (Excel/Sheets in the browser or desktop): `sheet_paste_table`, `sheet_read_selection`, `sheet_goto`, `sheet_read_range`, `sheet_set_cell`, `sheet_active_cell`, `sheet_shortcut`
- On-screen text (built-in Windows OCR): `screen_ocr`, `screen_find_text`, `click_text`, `window_screenshot`
- UI Automation: `ui_tree`, `ui_find`, `ui_focused`, `ui_element_at`, `ui_click`, `ui_set_value`, …
- Office COM: `office_status`, `excel_*`, `word_*`, `ppt_*`
- `desktop_reset`, which refuses on your real desktop

**Chrome** (needs CCU Bridge):
- Tabs and pages: `browser_status`, `browser_tabs`, `browser_tab_new`, `browser_tab_activate`, `browser_tab_close`, `browser_navigate`, `browser_snapshot`, `browser_click`, `browser_type`, `browser_select`, `browser_scroll`, `browser_screenshot`
- Scripting and debugging: `browser_eval`, `browser_console`, `browser_cdp`
- Graphical pages such as VM consoles (noVNC/Proxmox/Guacamole) and canvas apps: `browser_visual_inspect`, `browser_click_xy`, `browser_move_xy`, `browser_drag_xy`, `browser_scroll_xy`, `browser_mouse_down`/`_up`, `browser_mouse_down_xy`/`_move_xy`/`_up_xy`, `browser_key_press`, `browser_type_trusted`, `browser_input_release`

Claude Code asks your permission before each tool call, as with any MCP server. To stop being asked about read-only tools, add them to `permissions.allow` in `~/.claude/settings.json`, for example `"mcp__ccu__desktop_screenshot"`, `"mcp__ccu__browser_snapshot"`, `"mcp__ccu__screen_ocr"`.

## Commands

| Command | What it does |
|---|---|
| `ccu setup` | One-time setup, safe to re-run. Options: `--port N`, `--rotate-token`, `--no-autostart`, `--no-claude`, `--no-chrome`, `--no-open` |
| `ccu doctor` | Checks the server, Claude Code registration, pairing host and extension. It ends with the next step |
| `ccu start` / `ccu stop` | Start or stop the background server |
| `ccu serve` | Run the server in the foreground (for debugging) |
| `ccu pair [--show]` | Chrome pairing help; `--show` prints the port and token |
| `ccu uninstall [--purge]` | Undo setup; `--purge` also deletes the config, token and logs |
| `ccu connect claude codex cursor` | Connect your agents, with one approval. Also `forge` and `grok`. `--messages allow`, `--run-as me` or `separate`, `--check`, `--no-windows` and `--folder FOLDER` (only that one) choose more, and without names it shows what is connected |
| `ccu sign-in [AGENT]` | Sign in to each Codex that ccu starts, if agents run as you |
| `ccu codex-app` | Let Codex in the ChatGPT app run ccu's hooks, after you approve on your phone. Running it again changes nothing |
| `ccu isolate [--sign-in AGENT] [--undo]` | Optional: run agents and Grok's server as separate users who can't open your files, and sign in to each agent there (Windows asks you) |
| `ccu remote on --for MINUTES` / `off` | Open or close Grok's way in |
| `ccu pair-forge LINK` | Let the hub use the Forge app |
| `ccu client add/list/set/rotate/remove` | Tokens and per-tool permissions for other agents |
| `ccu pair-phone [--here]` | Show the code that pairs your phone, in the ccu app or, with `--here`, in the terminal |
| `ccu reset-phones` | Lost phone: remove every phone and lock (administrator) |
| `ccu lock` / `ccu unlock` | Stop everything; unlocking needs your phone |
| `ccu audit [--verify]` | Recent tool calls and decisions |

## Uninstall

```powershell
irm https://raw.githubusercontent.com/CrazyMan28/claude_computer_use/main/uninstall.ps1 | iex
```

Then click **Remove** on CCU Bridge in `chrome://extensions`.

## Troubleshooting

- **`/mcp` shows `ccu` failed:** run `ccu doctor`. If the server is down, run `ccu start`. The log is at `%LOCALAPPDATA%\ccu\server.log`.
- **Extension badge says OFF:** open its popup and click **Pair**. If that fails, re-run `ccu setup`, then click reload on CCU Bridge.
- **Clicks land in the wrong place on a scaled display:** ask Claude to run `desktop_calibrate`.
- **Port already in use:** `ccu setup --port 8840` (any free port, just not 8790–8794).

## Development

```bash
uv sync
uv run pytest            # Win32 is mocked, so this runs on Linux too
uv run ccu serve         # run the server from the checkout

cd desktop && npm ci
npm test                 # the apps' logic
npx playwright test      # the screens, and the desktop app against a real server
npm start                # the desktop app
npm run dist:win         # its installer, with ccu in it (dist:linux on Linux)
node e2e/packaged.mjs dist/win-unpacked/ccu.exe  # the built app installs ccu, for real

cd android && ./gradlew test assembleDebug
```

`ui/` holds the screens that both apps share. `docs/api.md` describes the server's API, and `docs/superpowers/specs/2026-12-21-agent-hub-design.md` the design.

CI (`.github/workflows/ci.yml`) runs the server, app and Android tests, the server on both Windows and Linux. On Windows it also runs the real `install.ps1`, checks the native host, makes live MCP calls (a screenshot and the mouse position), then uninstalls. It installs the built desktop app on both systems too, and lets it install and update ccu.

### Releases

Every pull request merged to `main` becomes a release (`.github/workflows/release.yml`). It repeats all the checks and publishes the Windows, Linux and Android apps, and the source that the one-command installs use. Nothing is released if a check fails.

The version is `0.3.N`, and N goes up by itself. For a bigger step, change the first two numbers: `python scripts/set_version.py 0.4.0`. What CI builds for a pull request always has N = 1, so it never counts as newer than a release.

The Android app in a release is a debug build, unless there is a signing key for it. With one, updates install over each other and phones stay paired. The key belongs in a GitHub environment named `release` that only `main` may use (Settings, Environments), so that no pull request can read it:

- `ANDROID_KEYSTORE`: the key file (`ccu.p12`), in base64
- `ANDROID_KEYSTORE_PASSWORD`: its password

Only the signing job uses them, and it runs nothing but `scripts/sign_apk.sh` and Google's signing tool. On GitHub's free plan, environments only work in a public repository.

## Credits

The engine, Windows backend and extension are ported from the author's Cindro project (MIT). See [LICENSE](LICENSE).
