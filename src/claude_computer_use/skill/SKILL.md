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

These commands need the owner. Your reply that runs one begins with its message, in the owner's language, and the command gets a 10 minute timeout:

| Message to the owner | Command |
| --- | --- |
| ccu's window opens with a code. In the ccu app on your phone, press Pair and scan it. | `ccu pair-phone` |
| Your phone asks you now. Look at what will change and approve it there. | `ccu connect ...` |
| Agents that get started for you run in their own Windows account, so they can't touch your files. Windows asks you now, and then a window opens where you sign in to each agent. | `ccu isolate` |
| ccu's window opens at Grok bot now. | `ccu connect grok`, the second time |

1. **The command isn't found:** try `~/.local/bin/ccu doctor`. If that works, use that path from now on. If it isn't there either, or they want an update, run the installer in the background. It takes a few minutes.
   - Windows (PowerShell): `$env:CCU_SETUP_ARGS='--no-open'; irm https://raw.githubusercontent.com/CrazyMan28/claude_computer_use/main/install.ps1 | iex`
   - Linux: `curl -fsSL https://raw.githubusercontent.com/CrazyMan28/claude_computer_use/main/install.sh | CCU_SETUP_ARGS=--no-open bash`
2. **When it asks which agents should work together,** ask the two questions below and connect everything they chose with one `ccu connect`.
3. **Finished:** say in a few lines what is connected, and what `ccu connect` said only they can still do. Then show them how to use it, in a new Claude Code window, because this one doesn't have ccu's tools yet:
   - "Tell the Claude Code that's open in shop to run the tests"
   - "Start a Claude Code here and have it fix the login"

**If everything is set up already,** `ccu connect` without names shows what is connected. To add an agent, name the connected ones again too, or the new one can't message them. Leave out `--messages` to keep the rules they have. Anything is switched off in the ccu app.

## The two questions

Ask both at once with AskUserQuestion, and nothing else. Use words the owner uses: "background agent", "hub" and "isolate" are ccu's words, not theirs.

| Ask | Choices | Goes into `ccu connect` |
| --- | --- | --- |
| Which agents should work with Claude Code? (several) | Those that `ccu doctor` found on this computer: Codex, Cursor, Forge. And Grok bot. With only one choice, add "Only Claude Code" | `claude`, always, and `codex` `cursor` `forge` `grok` |
| May agents message each other without asking you? Your phone asks you next, to approve all of it. Then Windows asks too: agents get an account of their own, so they can't touch your files. | Ask me each time (recommended). Don't ask me | `--messages ask` or `--messages allow` |

For example: `ccu connect claude codex cursor --messages ask`

**The rest is decided already, so it is no question:**

- **The folder:** whoever starts an agent picks it, usually the one it works in itself. The owner sees it on the phone when they are asked.
- **Windows that are open:** messages reach them.
- **The account for agents:** it is the next step, `ccu isolate`. If they say no to Windows, you are finished: messages between open windows work, and the first time they want to start an agent, you offer it again.
- **Grok bot:** it is connected with the others, but can come in only after `ccu isolate`. Then run `ccu connect grok`. The phone doesn't ask again: ccu's window opens, and the command says what they do there.
- **They don't understand something:** say in one or two plain sentences what it does for them, then ask only that question again.

Only if they bring it up themselves: `--folder FOLDER` allows one Git project and no other, and has to be said again whenever you add an agent. `--no-windows` leaves open windows alone, but not with Cursor, because ccu reaches it only through them. `--check` makes the windows they open ask their phone before they change files or run commands. Your own commands ring it too from then on, so connect without it first, and run the same command again with `--check`, and without `forge`, as the very last step.

## While you do it

| When | Do this |
| --- | --- |
| They have to do something first, like getting their phone ready | Ask with AskUserQuestion whether they are ready, and go on from their answer. |
| `ccu isolate` runs out of time | Its window is still open. Let them finish there, then run `ccu doctor`. Don't start it twice. |
| They say no, or a step can't work | Stop there and say what works already. Don't look for a way around an approval. |
| You could edit a settings file of Codex, Cursor or Claude Code yourself | Leave it to `ccu connect`. It shows the owner each file on the phone and puts it back if something fails. |
| They want ccu gone | Ask once more, then run `ccu uninstall`. |
