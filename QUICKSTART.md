# Quick start: Exegete by hand in Claude Desktop

Exegete (formerly qualcoder-mcp) is agentic QDA: a qualitative data
analysis application you use in conversation with an AI assistant,
compatible with QualCoder. QualCoder is free software for qualitative
analysis. This guide sets up Exegete by hand: you type a few commands in
a Terminal window and edit Claude Desktop's settings file.

If you are new to Exegete, the one-click extension for Claude Desktop
needs no typed commands: [README, "One click in Claude Desktop"](https://github.com/nicotem/exegete#one-click-in-claude-desktop).

## What you need

- Python 3.11 or newer.
- Claude Desktop, or another app that can start Exegete, such as Claude
  Code ("Claude Code instead of Claude Desktop", below).
- A project, if you have one: a folder whose name ends in `.qda`, kept
  in QualCoder's file format. If you have none, the assistant can create
  one in the conversation (step 3 says where it goes).
- If you are still choosing how to run the AI, [Installing Exegete from the Terminal, "Choosing your AI host: data-governance options (Experimental)"](docs/installing-from-the-terminal.md#choosing-your-ai-host-data-governance-options-experimental)
  compares Claude's plans, an API key and a model that runs on your own
  computer. The API-key and LM Studio routes are Experimental.

### Claude Code instead of Claude Desktop

In Claude Code, leave out step 3's settings file. Instead, run
`claude mcp add exegete -- <venv-python> -m exegete.server` in an empty
folder, with the path `which python` gives in place of `<venv-python>`
(the Terminal guide, "Claude Code"). If you start Claude Code in your home
folder, or in one that holds a study, it reads that study without asking.

Claude Code opens files by itself, outside Exegete. A study kept on the
same computer is within its reach, wherever your practice projects are,
and Exegete's list of projects tells it where each listed project is.
What Claude Code opens goes to Anthropic, the AI provider that runs its
model. While training is on, Anthropic may train its models on it. If
that matters for a study, you could work on that study in Claude
Desktop's chat. There, you could keep computer use off, connect no
folder that holds your projects or transcripts, and add no other
extension that reads files ([PRIVACY.md, "Assistants that open files by themselves"](PRIVACY.md#assistants-that-open-files-by-themselves)).

## Installation steps

### 1. Install Exegete

These steps install Exegete from its source. You can install it from
PyPI instead: `pip install exegete` in a virtual environment, or
`pipx install exegete` (the Terminal guide, "Installing from PyPI").
PDF and EPUB need its optional part, `"exegete[pdf-epub]"` in place of
`exegete`, or `".[pdf-epub]"` in place of `.` below (the Terminal
guide, "PDF and EPUB: the optional part").

<!-- ci: run source -->
```bash
# Go to where you want Exegete, such as Documents (~ is your home folder)
cd ~/Documents

# Copy Exegete's code from GitHub
git clone https://github.com/nicotem/exegete.git
cd exegete

# Create a virtual environment (a folder for Exegete's libraries), switch it on
python3 -m venv venv
source venv/bin/activate

# Install Exegete
pip install -e .
```

### 2. Find your project

A project is a folder, not a single file. It may be in one of these places:

- `~/Documents/Exegete projects/MyProject.qda/`, where Exegete makes
  projects on this route unless `EXEGETE_WORKSPACE` names another folder
- `~/Exegete projects/MyProject.qda/`, where the desktop extension makes
  them by default
- if you use QualCoder, `~/Documents/QualCoder_projects/MyProject/MyProject.qda/`
  or `~/QualCoder/MyProject/MyProject.qda/`, or the folder that its list
  of recent projects shows

In a Terminal, `find ~ -name "*.qda" -type d 2>/dev/null` searches your
home folder for projects. If you have no project yet, skip this step:
step 3 says what to leave out, and in step 5 you can ask the assistant
to create one.

### 3. Configure Claude Desktop

First find two things, with the virtual environment still switched on:

<!-- ci: run source -->
```bash
# Get Python path (while virtual environment is active)
which python
# Example output: /Users/yourname/Documents/exegete/venv/bin/python

# Get your username
whoami
# Example output: yourname
```

Then open Claude Desktop's settings file, from Settings, Developer, Edit
Config. On a Mac, `open ~/Library/Application\ Support/Claude/` also
opens its folder. Add this to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "exegete": {
      "command": "/Users/yourname/Documents/exegete/venv/bin/python",
      "args": ["-m", "exegete.server"],
      "env": {
        "EXEGETE_PROJECT_PATH": "/Users/yourname/Exegete projects/MyProject.qda",
        "EXEGETE_CODER_NAME": "Your name"
      }
    }
  }
}
```

In it, replace `yourname` with your user name, the paths with the ones
you found above, and `Your name` with your own coder name, the name on
the codings you make by hand. You can leave that line out: Claude then
asks for the name when a project is made. If you have no project yet,
leave out the `EXEGETE_PROJECT_PATH` line, as below. Exegete then starts
with no project selected.

```json
{
  "mcpServers": {
    "exegete": {
      "command": "/Users/yourname/Documents/exegete/venv/bin/python",
      "args": ["-m", "exegete.server"],
      "env": {
        "EXEGETE_CODER_NAME": "Your name"
      }
    }
  }
}
```

On this route, a new project goes to `~/Documents/Exegete projects`
unless `EXEGETE_WORKSPACE` names another folder. iCloud (Desktop and
Documents) or OneDrive may sync Documents, and so copy your projects,
with their transcripts, off the computer. A sync service can also leave
a damaged copy. It may copy a project's database and the working file
beside it, the database's journal, at different moments. You could
name a folder outside Documents, such as `~/Exegete projects`. To do so,
add `"EXEGETE_WORKSPACE": "/Users/yourname/Exegete projects"` as a line
of the `env` block, with a comma after the line before it (the Terminal
guide, "What you need" and "Environment variables Exegete reads").

### 4. Restart Claude Desktop

Quit Claude Desktop completely, with Cmd+Q on a Mac, and open it again.

### 5. Try it

**Before you try it.** What Claude reads through Exegete (passages,
codes, memos, names) goes to Anthropic, the AI provider that runs
Claude's AI model. While training is on, Anthropic may use your
conversations, with any participants' data in them, to train its models.
On a personal plan (Free, Pro, Max or Ultra), the setting "Help improve our
AI models" at https://claude.ai/settings/data-privacy-controls switches
training off (Anthropic's pages, read on 4 November 2026). The same pages
say that rating a reply, with a thumbs up or down, can still let Anthropic
train on that conversation, and so can a flag for a safety review.
[Where your data goes](https://github.com/nicotem/exegete#where-your-data-goes),
in the README, says the rest: the checks before participants' data, and
which assistants open files by themselves.

If you have no project yet, ask Claude to "Create a new project in Exegete
called Practice". Exegete first asks the assistant to check your coder
name with you and to say where the project will be made. If your coder
name is already set, the project is made with that name at once, and the
answer says where. You set it with `EXEGETE_CODER_NAME` in the `env`
section above, or with "Your coder name" in the extension's settings,
which reaches Exegete once Claude Desktop has been quit and opened again.

Then try "Can you give me a summary of my project?", "What codes do I
have?" and "Show me the most frequently used codes". The "Example
requests" section of [TOOLS.md](TOOLS.md) has more.

## Updating later

When a new version is out, first quit Claude Desktop, or the app that
starts Exegete, so that no copy of Exegete runs while its files change.
In a Terminal, go into Exegete's folder with `cd`, run `git pull`, then
`venv/bin/pip install -e .`, or `venv/bin/pip install -e ".[pdf-epub]"`
for PDF and EPUB as well. New tools appear once the app is open again.
`venv/bin/python -m exegete.server --version` prints the installed
version, and `venv/bin/pip show exegete` shows it too. Both spell it as
PyPI does, with an a for alpha: `0.15.4a0` for `0.15.4-alpha`. An
update never touches your projects or their backups: it changes only
Exegete's own code.

## Troubleshooting

### Claude cannot connect

1. **The settings file's syntax.** The JSON must be valid, with its
   commas, quotes and brackets in place.
2. **The paths.** Each must be complete, from the top of the disk. The
   Python path is the virtual environment's, as `which python` shows.
3. **The project folder.** `ls -ld /path/to/your/project.qda` shows
   whether it exists (skip this if you have no project yet).
4. **The restart.** Restart Claude Desktop after every change to the
   settings file.

### Start Exegete by hand

Leave out the `export` line if you have no project yet.

<!-- ci: run source waits -->
```bash
cd ~/Documents/exegete
source venv/bin/activate
export EXEGETE_PROJECT_PATH="/path/to/your/project.qda"
python -m exegete.server
```
<!-- ci: expect source: that is not there -->

Exegete should start without errors, then wait for an app that is not
there. To stop it, press Ctrl+C or close the Terminal window. After a
Ctrl+C, it prints one more line, ending in `Stopped by Ctrl+C`.

### Common errors

**"No project selected"**: Exegete has no project open. If your settings
name a project, check that `EXEGETE_PROJECT_PATH` is in the `env`
section and spelt correctly. Otherwise, ask Claude to list and select a
project. The error also gives the last project used on this computer,
if it still exists, so Claude can open it again in one step.

**"...EXEGETE_PROJECT_PATH was not found"**, as Exegete starts, or **"The
project set in the host's configuration could not be opened"**, in its
answers: check that the path to the `.qda` folder is right and complete,
and that the folder holds `data.qda`.

**"Module not found"**: check that you ran `pip install -e .` in the virtual
environment, or `pip install -e ".[pdf-epub]"` for PDF and EPUB as well, and
that the Python path in the settings file is the virtual environment's.

## Getting help

- [The Terminal guide's troubleshooting section](docs/installing-from-the-terminal.md#troubleshooting)
- If you use QualCoder, [its documentation](https://github.com/ccbogel/QualCoder/wiki)
- [GitHub Issues](https://github.com/nicotem/exegete/issues), the only
  support channel. It is public: participants' data put into an issue is
  published with it. Requests by email get no reply ([SUPPORT.md](SUPPORT.md)).
