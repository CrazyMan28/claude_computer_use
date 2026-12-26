---
name: ccu
description: Use when the user says "set up ccu", wants Claude Code, Codex, Cursor or Forge to work together or message each other through ccu, wants to install, update, repair, check or remove ccu, wants to pair their phone with it, or asks Claude Code to message or start another agent while ccu isn't ready for that. ccu is the claude_computer_use hub, MCP server and phone approvals on this computer, and not ccusage.
allowed-tools: Bash(ccu doctor), Bash(ccu connect), Bash(ccu connect *), Bash(ccu pair-phone), Bash(ccu isolate), Bash(ccu pair), PowerShell(ccu doctor), PowerShell(ccu connect), PowerShell(ccu connect *), PowerShell(ccu pair-phone), PowerShell(ccu isolate), PowerShell(ccu pair)
---

# Set up ccu

<!-- Put here by `ccu setup`. `ccu uninstall` removes it. -->

You run the commands. The owner answers your questions, approves on their phone, and does what only a person can do.

**Start with the command `ccu doctor`, alone.** Its last line is always the one next step. Do it, run `ccu doctor` again, and go on until it says everything is set up.

ccu's setup commands run without a permission question, but only as the whole command: nothing before, after or around them.

1. **The command isn't found, or they want an update:** run the installer in the background. It takes a few minutes and also brings the ccu app.
   - Windows (PowerShell): `$env:CCU_SETUP_ARGS='--no-open'; irm https://raw.githubusercontent.com/CrazyMan28/claude_computer_use/main/install.ps1 | iex`
   - Linux: `curl -fsSL https://raw.githubusercontent.com/CrazyMan28/claude_computer_use/main/install.sh | CCU_SETUP_ARGS=--no-open bash`
   - Afterwards `ccu` is in `~/.local/bin`, which this window may not have on its PATH yet.
2. **When it asks which agents should work together,** ask the questions below and connect everything they chose with one `ccu connect`.
3. **Finished:** say in a few lines what is connected, and what `ccu connect` said only they can still do. Ask them to open a new Claude Code window, because this one doesn't have ccu's tools yet, and to try what the last line of `ccu doctor` says. Then offer the Chrome extension, which is optional: `ccu pair` has the steps.

If everything is set up already, `ccu connect` without names shows what is connected. Show them, and ask what they want to change.

## The questions

Ask all four at once with AskUserQuestion, each in words they would use. Offer only agents that `ccu doctor` found on this computer.

| Ask | Choices | Goes into `ccu connect` |
| --- | --- | --- |
| Which agents should work with Claude Code? (several) | Codex, Cursor, Forge, another Claude Code in the background | `codex` `cursor` `forge` `claude` |
| May agents message each other without asking you? | Ask me each time (recommended). Don't ask me | `--messages ask` or `--messages allow` |
| In which folder may agents work? They get a copy, not the real files | The folders `ccu doctor` listed, and the one you are in if it is a Git project | `--folder FOLDER`, for `codex` and `claude` |
| What about the windows you open yourself? | Messages reach them (recommended). Messages, and they ask my phone before they change files or run commands. Leave them alone | `--windows`, or `--windows --check`, or nothing |

For example: `ccu connect codex cursor --folder "C:\code\shop" --messages ask --windows`

With `--check` your own commands ring their phone too. So connect without it first, and run the same command again with `--check` as the very last step.

## While you do it

| When | Do this |
| --- | --- |
| A command waits for the owner (`ccu pair-phone`, `ccu connect`, `ccu isolate`) | First say in one or two sentences what they will see and press. Then run it with a 10 minute timeout. |
| The folder isn't a Git project, or has no commit | Ask before you change their folder, or take another one. |
| They say no, or a step can't work | Stop there and say what works already. Don't look for a way around an approval. |
| You could edit a settings file of Codex, Cursor or Claude Code yourself | Leave it to `ccu connect`. It shows the owner each file on the phone and puts it back if something fails. |
