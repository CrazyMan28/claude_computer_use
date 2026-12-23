---
name: ccu
description: Use when the user says "set up ccu", wants to install, update, repair, check or remove ccu, wants to pair their phone with it, or asks Claude Code to message or start Codex or another Claude while ccu isn't ready for that. ccu is the claude_computer_use hub, MCP server and phone approvals on this computer, and not ccusage.
---

# Set up ccu

<!-- Put here by `ccu setup`. `ccu uninstall` removes it. -->

**The last line of `ccu doctor` is always the one next step.** Do it, run `ccu doctor` again, and go on until it says everything is set up. You run the commands. The owner only does what a person has to do.

1. **No `ccu`, or they want an update:** run the installer in the background. It takes a few minutes and also brings the ccu app.
   - Windows (PowerShell): `$env:CCU_SETUP_ARGS='--no-open'; irm https://raw.githubusercontent.com/CrazyMan28/claude_computer_use/main/install.ps1 | iex`
   - Linux: `curl -fsSL https://raw.githubusercontent.com/CrazyMan28/claude_computer_use/main/install.sh | CCU_SETUP_ARGS=--no-open bash`
   - Afterwards `ccu` is in `~/.local/bin`, which this window may not have on its PATH yet.
2. **Run `ccu doctor`** and follow its last line, again and again.
3. **Finished:** ask them to open a new Claude Code window, because this one doesn't have ccu's tools yet, and to try what the last line says. Then offer the Chrome extension, which is optional: `ccu pair` has the steps.

## While you do it

| When | Do this |
| --- | --- |
| A command waits for the owner (`ccu pair-phone`, `ccu agent add`, `ccu isolate`) | First say in one or two sentences what they will see and press. Then run it with a 10 minute timeout. |
| It asks who may be messaged | One question: Codex, another Claude Code or both, in the folder you are in or another one. |
| The folder isn't a Git project, or has no commit | Ask before you change their folder, or take another one. |
| They say no, or a step can't work | Stop there and say what works already. Don't look for a way around an approval. |
