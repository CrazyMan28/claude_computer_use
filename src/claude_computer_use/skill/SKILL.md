---
name: ccu
description: Use when the user says "set up ccu", wants Claude Code, Codex, Cursor or Forge to work together or message each other through ccu, wants to install, update, repair, check or remove ccu, wants to pair their phone with it, or asks Claude Code to message or start another agent while ccu isn't ready for that. ccu is the claude_computer_use hub, MCP server and phone approvals on this computer, and not ccusage.
allowed-tools: Bash(ccu doctor), Bash(ccu connect), Bash(ccu connect *), Bash(ccu pair-phone), Bash(ccu isolate), Bash(ccu sign-in), Bash(ccu codex-app), Bash(ccu pair), PowerShell(ccu doctor), PowerShell(ccu connect), PowerShell(ccu connect *), PowerShell(ccu pair-phone), PowerShell(ccu isolate), PowerShell(ccu sign-in), PowerShell(ccu codex-app), PowerShell(ccu pair)
---

# Set up ccu

<!-- Put here by `ccu setup`. `ccu uninstall` removes it. -->

You run the commands. The owner answers your questions, approves on their phone, and does what only a person can do.

**Start with the command `ccu doctor`, alone.** It ends with `Next:` and the one next step. Do that, run `ccu doctor` again, and go on until it says everything is set up.

`ccu doctor`, `ccu connect`, `ccu pair-phone`, `ccu sign-in`, `ccu codex-app`, `ccu isolate` and `ccu pair` run without a permission question, but only as the whole command, with nothing before, after or around them, and only until your turn ends. When the owner comes back later, load this skill again first.

These commands need the owner. Your reply that runs one begins with its message, in the owner's language, and the command gets a 10 minute timeout:

| Message to the owner | Command |
| --- | --- |
| ccu's window opens with a code. In the ccu app on your phone, press Pair and scan it. | `ccu pair-phone` |
| Your phone asks you now. Look at what will change and approve it there. | `ccu connect ...` |
| Your browser opens now. Sign in to Codex there. | `ccu sign-in` |
| Your phone asks you now. It names the commands that Codex will run. Approve it there. | `ccu codex-app` |
| Windows asks you now, and then a window opens where you sign in to each agent. | `ccu isolate`, only if they chose a separate Windows user |
| ccu's window opens at Grok bot now. | `ccu connect grok`, if it is still to do after `ccu isolate` |

1. **The command isn't found:** try `~/.local/bin/ccu doctor`. If that works, use that path from now on. If it isn't there either, or they want an update, run the installer in the background. It takes a few minutes.
   - Windows (PowerShell): `$env:CCU_SETUP_ARGS='--no-open'; irm https://raw.githubusercontent.com/CrazyMan28/claude_computer_use/main/install.ps1 | iex`
   - Linux: `curl -fsSL https://raw.githubusercontent.com/CrazyMan28/claude_computer_use/main/install.sh | CCU_SETUP_ARGS=--no-open bash`
2. **When it asks which agents should work together,** ask the three questions below and connect everything they chose with one `ccu connect`.
3. **Finished:** say in a few lines what is connected, and what `ccu connect` said only they can still do. Then show them how to use it, in a new Claude Code window, because this one doesn't have ccu's tools yet:
   - "Tell the Claude Code that's open in shop to run the tests"
   - "Start a Claude Code here and have it fix the login"

**If everything is set up already,** `ccu connect` without names shows what is connected. To add an agent, name the connected ones again too, or the new one can't message them. Leave out `--messages` and `--run-as` to keep what they chose. Anything is switched off in the ccu app.

## The three questions

Ask all three at once with AskUserQuestion, and nothing else. Use words the owner uses: "background agent", "hub" and "isolate" are ccu's words, not theirs.

| Ask | Choices | Goes into `ccu connect` |
| --- | --- | --- |
| Which agents should work with Claude Code? (several) | Those that `ccu doctor` found on this computer: Codex, Cursor, Forge. And Grok bot. With only one choice, add "Only Claude Code" | `claude`, always, and `codex` `cursor` `forge` `grok` |
| May agents message each other without asking you? | Ask me each time (recommended). Don't ask me | `--messages ask` or `--messages allow` |
| Should agents that get started for you run as you, or as a separate Windows user? Everything works either way. | As me: the simplest, nothing more to set up. They could read and change your files. As a separate Windows user: they can't open your files. Windows asks you once, and you sign in to each agent again | `--run-as me` or `--run-as separate` |

For example: `ccu connect claude codex cursor --messages ask --run-as me`

**The rest is decided already, so it is no question:**

- **The folder:** whoever starts an agent picks it, usually the one it works in itself. The owner sees it on the phone when they are asked.
- **Windows that are open:** messages reach them.
- **The separate Windows user:** only `ccu isolate` makes it, so that comes next if they chose it. If they say no to Windows then, offer `ccu connect --run-as me`. They can change their mind at any time, with these two commands.
- **Grok bot:** it works either way. ccu's window opens at Grok bot, and the command says what they do there. With a separate Windows user it can come in only after `ccu isolate`, so run `ccu connect grok` then. The phone doesn't ask again.
- **They don't understand something:** say in one or two plain sentences what it does for them, then ask only that question again.

Only if they bring it up themselves: `--folder FOLDER` allows one Git project and no other, and has to be said again whenever you add an agent. `--no-windows` leaves open windows alone, but not with Cursor, because ccu reaches it only through them. `--check` makes the windows they open ask their phone before they change files or run commands. Your own commands ring it too from then on, so connect without it first, and run the same command again with `--check`, and without `forge`, as the very last step.

## While you do it

| When | Do this |
| --- | --- |
| They have to do something first, like getting their phone ready | Ask with AskUserQuestion whether they are ready, and go on from their answer. |
| `ccu isolate` runs out of time | Its window is still open. Let them finish there, then run `ccu doctor`. Don't start it twice. |
| `Next:` offers `ccu codex-app` | Ask with AskUserQuestion: "Codex in your ChatGPT app doesn't get messages from your other agents yet. Should I set that up now?" Choices: Yes, do it. I'll do it myself. Not now. Yes: run it. Myself: show them `ccu codex-app` to type in a terminal, and wait until they say they did it themselves. Not now: go on. |
| `Next:` offers the Codex sign-in | Ask first: "Codex that your other agents start in the background needs a sign-in of its own. The same ChatGPT account is fine, and your ChatGPT app doesn't need it. Sign in now, or skip it?" |
| They skip or say no to `ccu codex-app` or the sign-in, also on the phone | Don't ask about it again. Go on with what `Next:` says comes after it, or finish. |
| They say no to anything else, or a step can't work | Stop there and say what works already. Don't look for a way around an approval. |
| You could edit a settings file of Codex, Cursor or Claude Code yourself | Leave it to `ccu connect`. It shows the owner each file on the phone and puts it back if something fails. |
| They want ccu gone | Ask once more, then run `ccu uninstall`. |
