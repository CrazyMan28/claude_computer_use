---
name: ccu
description: Use when the user says "set up ccu", wants Claude Code, Codex, Cursor or Forge to work together or message each other through ccu, wants to install, update, repair, check or remove ccu, wants to pair their phone with it, or asks Claude Code to message or start another agent while ccu isn't ready for that. ccu is the claude_computer_use hub, MCP server and phone approvals on this computer, and not ccusage.
allowed-tools: Bash(ccu doctor), Bash(ccu connect), Bash(ccu connect *), Bash(ccu pair-phone), Bash(ccu isolate), Bash(ccu pair), PowerShell(ccu doctor), PowerShell(ccu connect), PowerShell(ccu connect *), PowerShell(ccu pair-phone), PowerShell(ccu isolate), PowerShell(ccu pair)
---

# Set up ccu

<!-- Put here by `ccu setup`. `ccu uninstall` removes it. -->

You run the commands. The owner answers your questions, approves on their phone, and does what only a person can do.

**Start with the command `ccu doctor`, alone.** It ends with `Next:` and the one next step. Do that, run `ccu doctor` again, and go on until it says everything is set up.

`ccu doctor`, `ccu connect`, `ccu pair-phone`, `ccu isolate` and `ccu pair` run without a permission question, but only as the whole command, with nothing before, after or around them, and only until your turn ends. When the owner comes back later, load this skill again first.

Three commands wait for the owner. Your reply that runs one begins with its message, in the owner's language, and the command gets a 10 minute timeout:

| Message to the owner | Command |
| --- | --- |
| ccu's window opens with a code. In the ccu app on your phone, press Pair and scan it. | `ccu pair-phone` |
| Your phone asks you now. Look at what will change and approve it there. | `ccu connect ...`, every time |
| Windows asks for permission now. Then a window opens where you sign in to each agent. | `ccu isolate` |

1. **The command isn't found:** try `~/.local/bin/ccu doctor`. If that works, use that path from now on. If it isn't there either, or they want an update, run the installer in the background. It takes a few minutes.
   - Windows (PowerShell): `$env:CCU_SETUP_ARGS='--no-open'; irm https://raw.githubusercontent.com/CrazyMan28/claude_computer_use/main/install.ps1 | iex`
   - Linux: `curl -fsSL https://raw.githubusercontent.com/CrazyMan28/claude_computer_use/main/install.sh | CCU_SETUP_ARGS=--no-open bash`
2. **When it asks which agents should work together,** ask the questions below and connect everything they chose with one `ccu connect`.
3. **Finished:** say in a few lines what is connected, and what `ccu connect` said only they can still do. Ask them to open a new Claude Code window, because this one doesn't have ccu's tools yet, and to try there what `ccu doctor` says at the end. Then offer the Chrome extension, which is optional: `ccu pair` has the steps.

**If everything is set up already,** `ccu connect` without names shows what is connected, and in which folders. To add an agent, name the connected ones again too, with their folder and `--windows`, or the new one can't message them. Leave out `--messages` to keep the rules they have. Anything is switched off in the ccu app.

## The questions

Ask with AskUserQuestion, in words they would use. It takes 2 to 4 choices for each question. Ask the first question alone, then the others that still matter, all at once. The last one ends with: "Your phone asks you next, to approve all of it."

| Ask | Choices | Goes into `ccu connect` |
| --- | --- | --- |
| Which agents should work with Claude Code? (several) | Those that `ccu doctor` found on this computer: Codex, Cursor, Forge. And another Claude Code in the background | `codex` `cursor` `forge` `claude` |
| May agents message each other without asking you? | Ask me each time (recommended). Don't ask me | `--messages ask` or `--messages allow` |
| In which folder may agents work? They get a copy, not the real files | Only for `codex` and `claude`. Up to four that `ccu doctor` listed. If it listed fewer than two, also offer to make a new Git project with a first commit | `--folder FOLDER` |
| What about the windows you open yourself? | Messages reach them (recommended). Messages, and they ask my phone before they change files or run commands. Leave them alone, but not with Cursor: ccu reaches it only through its windows | `--windows`, or `--windows --check`, or nothing |
| Give agents a Windows account of their own now, so they can't reach your files? Windows asks for permission, and a window opens where you sign in to each agent | Only for `codex` and `claude`, if `ccu doctor` says that agents still run as you. Yes, right after the phone (recommended). Later | Nothing: it is `ccu isolate`, after `ccu connect` |

For example: `ccu connect codex cursor --folder "C:\code\shop" --messages ask --windows`

- **Only Claude Code is on this computer:** ask whether they want another one in the background, yes or no.
- **They chose Forge:** it needs none of the other questions, and can't use anything until they allow it in the ccu app.
- **They chose only Forge, or no agent:** you are finished after that, even if `ccu doctor` still asks which agents.
- **They chose Later for the account:** you are finished after `ccu connect`. Tell them that Codex and Claude Code can't work in the background until it is done, and that saying "set up ccu" again does it.
- **They chose `--check`:** their own commands ring their phone from then on, and so do yours. Connect without it first, and run the same command again with `--check`, and without `forge`, as the very last step.

## While you do it

| When | Do this |
| --- | --- |
| They have to do something first, like getting their phone ready | Ask with AskUserQuestion whether they are ready, and go on from their answer. |
| `ccu isolate` runs out of time | Its window is still open. Let them finish there, then run `ccu doctor`. Don't start it twice. |
| The folder isn't a Git project, or has no commit | Ask before you change their folder, or take another one. |
| They say no, or a step can't work | Stop there and say what works already. Don't look for a way around an approval. |
| You could edit a settings file of Codex, Cursor or Claude Code yourself | Leave it to `ccu connect`. It shows the owner each file on the phone and puts it back if something fails. |
| They want ccu gone | Ask once more, then run `ccu uninstall`. |
