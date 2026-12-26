"""Risk tiers for every ccu tool.

Each tool belongs to exactly one tier. A client's policy says what happens per
tier (allow / ask / deny) and can override single tools. A tool that is not in
any list below is treated as DANGEROUS, so a new tool added later is never
silently allowed.

  read       looks at the screen, windows, tabs or documents; changes nothing
  control    moves the mouse, types, clicks, switches windows or tabs
  dangerous  runs code, launches programs, reads or writes the clipboard,
             writes files or documents, closes things, or talks to Chrome's
             debugger directly
"""

from __future__ import annotations

READ = "read"
CONTROL = "control"
DANGEROUS = "dangerous"
TIERS = (READ, CONTROL, DANGEROUS)

# Messages and agents. They have rules of their own, for each pair, and no tier.
HUB_TOOLS = frozenset({
    "agent_profiles", "agent_start", "agent_send", "agent_status", "agent_output", "agent_diff", "agent_stop",
    "agent_list", "message_peers", "message_send",
})

READ_TOOLS = frozenset({
    "session_info", "desktop_screenshot", "window_list", "app_list", "workspace_list",
    "mouse_position", "clipboard_formats", "wait_for_screen_change", "wait_for_screen_idle",
    "screen_ocr", "screen_find_text", "window_screenshot",
    "ui_tree", "ui_find", "ui_focused", "ui_element_at",
    "office_status", "excel_read_range", "word_read", "ppt_list_slides",
    "sheet_read_selection", "sheet_read_range", "sheet_active_cell",
    "browser_status", "browser_tabs", "browser_snapshot", "browser_screenshot",
    "browser_console", "browser_visual_inspect",
})

CONTROL_TOOLS = frozenset({
    "mouse_move", "mouse_click", "mouse_drag", "scroll", "key_press", "type_text",
    "window_activate", "window_set", "workspace_switch", "workspace_create",
    "workspace_rename", "desktop_calibrate",
    "mouse_drag_smooth", "mouse_click_ex", "mouse_down", "mouse_up", "key_down", "key_up",
    "input_release_all", "mouse_hover", "scroll_smooth", "type_text_paced",
    "sheet_goto", "sheet_shortcut", "click_text",
    "ui_click", "ui_set_value", "ui_toggle", "ui_expand", "ui_select",
    "browser_tab_new", "browser_tab_activate", "browser_navigate", "browser_click",
    "browser_type", "browser_select", "browser_scroll",
    "browser_click_xy", "browser_move_xy", "browser_drag_xy", "browser_scroll_xy",
    "browser_mouse_down", "browser_mouse_up", "browser_mouse_down_xy",
    "browser_mouse_move_xy", "browser_mouse_up_xy", "browser_key_press",
    "browser_type_trusted", "browser_input_release",
})

# Listed for the record; anything unknown lands here too.
DANGEROUS_TOOLS = frozenset({
    "app_launch", "window_close", "desktop_reset",
    "clipboard_get", "clipboard_set", "clipboard_get_table", "clipboard_set_table",
    "sheet_paste_table", "sheet_set_cell",
    "office_open", "excel_write_range", "excel_run",
    "word_insert", "word_find_replace", "word_save_as",
    "ppt_add_slide", "ppt_set_text", "ppt_export",
    "browser_eval", "browser_cdp", "browser_tab_close",
})

assert not (READ_TOOLS & CONTROL_TOOLS)
assert not (READ_TOOLS & DANGEROUS_TOOLS)
assert not (CONTROL_TOOLS & DANGEROUS_TOOLS)


def tier_of(tool: str) -> str:
    if tool in READ_TOOLS:
        return READ
    if tool in CONTROL_TOOLS:
        return CONTROL
    return DANGEROUS
