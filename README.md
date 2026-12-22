# Claude Computer Use (`ccu`)

Desktop control and Chrome control for the regular **`claude` CLI** (Claude Code) on **Windows**.
Claude gets tools to take screenshots, move and click the mouse, type, read text on screen (OCR), drive apps through UI Automation, work with Excel/Word/PowerPoint, and fully control Chrome tabs.

> Windows works today. Linux code is included (KDE/Sway Wayland backend) but its installer isn't wired up yet.

## Install (Windows, one command)

Open **PowerShell** (no admin needed) and run:

```powershell
irm https://raw.githubusercontent.com/CrazyMan28/claude_computer_use/main/install.ps1 | iex
```

That's it. The installer:

1. checks that Claude Code (`claude`) is installed
2. installs [uv](https://docs.astral.sh/uv/) if needed (it brings its own Python)
3. installs `ccu`
4. runs `ccu setup`, which:
   - creates a random access token in `%USERPROFILE%\.ccu\config.yaml`
   - starts the local server on `127.0.0.1:8830` and sets it to start at every logon
   - registers it with Claude Code as the MCP server **`ccu`**
   - sets up Chrome pairing and opens `chrome://extensions`
5. runs `ccu doctor` to show what's working

Then start `claude` and type `/mcp`. You should see **`ccu` connected**. Try:

> take a screenshot, open Notepad and type hello

Re-run the same command any time to upgrade.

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

## Other agents and phone approvals

Claude Code uses the token `ccu setup` made, and only from this PC. Any other
agent (a Grok bot, another assistant) gets its **own** token, and by default
every call it makes waits for you to approve it on your phone:

```powershell
ccu pair-phone                               # scan the QR code in the ccu app, once
ccu client add grok                          # approve on your phone, then its token is shown once
```

From the app you approve or deny each call, set allow/ask/deny per tool or per
risk tier, turn an agent off, or stop everything (`ccu lock` does the same on the
PC). Every call is logged (`ccu audit`). Details: [SECURITY.md](SECURITY.md).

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
| `ccu doctor` | Checks the server, Claude Code registration, pairing host and extension |
| `ccu start` / `ccu stop` | Start or stop the background server |
| `ccu serve` | Run the server in the foreground (for debugging) |
| `ccu pair [--show]` | Chrome pairing help; `--show` prints the port and token |
| `ccu uninstall [--purge]` | Undo setup; `--purge` also deletes the config, token and logs |
| `ccu client add/list/set/rotate/remove` | Tokens and per-tool permissions for other agents |
| `ccu pair-phone` | Show a QR code that pairs the ccu app on your phone |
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
```

CI (`.github/workflows/ci.yml`) runs the tests on Windows and Linux. On Windows it also runs the real `install.ps1`, checks the native host, makes live MCP calls (a screenshot and the mouse position), then uninstalls.

## Credits

The engine, Windows backend and extension are ported from the author's Cindro project (MIT). See [LICENSE](LICENSE).
