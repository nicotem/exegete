# Installing Exegete

Exegete is a qualitative data analysis application that you use in
conversation with an AI assistant. This guide installs it as an
extension for Claude Desktop, on a Mac or on Windows, and takes you as
far as a first project. Claude Desktop is Anthropic's app for talking
with its assistant, Claude, and an extension adds tools that Claude can
use.

The extension needs no typed commands and no configuration file. You
do not need to install Python, the programming language Exegete is
written in: Claude Desktop installs the extension and fetches what it
needs.

Other ways of installing Exegete use the Terminal, the program where
commands are typed. They are in a guide of their own,
[Installing Exegete from the Terminal](docs/installing-from-the-terminal.md).
That guide covers installing with pip, pipx or uv, setting Exegete up
by hand for Claude Code, Codex, LM Studio or Claude Desktop, and
installing from the source code as a contributor.

Exegete was called qualcoder-mcp until version 0.14.0. What you set up
under that name keeps working, and
["Coming from qualcoder-mcp"](#coming-from-qualcoder-mcp), below, says
what changed.

## What you need

- **Claude Desktop**, the latest version, from
  https://claude.ai/download, and a Claude account to sign in with.
- **A Mac or a Windows computer.** This guide's steps are written for
  these two. Anthropic's help page "Install Claude Desktop", read on
  10 November 2026, lists Claude Desktop for macOS, for Windows and, as
  a beta, for Linux, on Ubuntu 22.04 or Debian 12 and later. Exegete's
  tests install and start the extension on Linux the way Claude Desktop
  does, but without Claude Desktop itself.
- **On a Mac, macOS 13 (Ventura) or later**, as the same page asks. From
  0.15.3, on a Mac with Apple silicon (M1 or later), the extension needs
  macOS 14 (Sonoma) or later. A library it fetches to read PDFs has no
  package for earlier releases of macOS there. On macOS 13 it does not
  start ("Troubleshooting", below, says what you can do). On an Intel
  Mac, the extension needs no more than Claude Desktop does.
- **The internet when Exegete first starts**, and after each update.
  At those times Claude Desktop fetches a tool called uv, which fetches
  Python and the libraries Exegete needs, the ready-made code it builds
  on. The largest are the libraries that read PDFs.
  ["PDF and EPUB: the optional part"](#pdf-and-epub-the-optional-part),
  below, gives their sizes.
- **A project, or none yet.** The assistant can create a project for
  you in the conversation, in a new folder. Or you can work on a
  project you have: a folder ending in `.qda`, made by Exegete or made
  in QualCoder, with a `data.qda` database file inside. Projects made in
  QualCoder 3.8 or 4.0 work (project schemas v14 to v17;
  [TOOLS.md lists the releases checked](TOOLS.md#supported-qualcoder-versions)).
- **QualCoder, optional.** QualCoder is free software for qualitative
  analysis. Today it does what Exegete does not do yet: bringing in
  images, audio and video, coding images, audio, video or an area of a
  PDF page, and graphs. If your study needs any of these now, you can
  use QualCoder for them. Documents need no other program: since 0.14.3,
  Exegete brings in documents itself with `import_documents`, PDF and
  EPUB among them ("PDF and EPUB: the optional part", below).
  QualCoder's releases are at
  https://github.com/ccbogel/QualCoder/releases. When this was checked
  on 4 November 2026, 4.0 was at the top of the page, marked "Latest",
  and 3.8.2 came next. Exegete works with both. It can tell that
  QualCoder has a project open only with 3.8.2, whose lock file shows
  it. Each release's downloads are under its notes, in Assets, for
  Windows, Linux and Macs with Apple Silicon (M1 or later). QualCoder
  offers none for older Intel Macs. Its notes there say how to open it
  the first time.

## Installing the extension

<a id="claude-desktop-the-one-click-extension-recommended"></a>

1. **Download the extension**, `exegete-<version>.mcpb`, from
   https://github.com/nicotem/exegete/releases. Take the newest release
   that has such a file under its Assets. Every release of this alpha
   is marked Pre-release, since Exegete is still in early testing. An
   early build marked "not a release" has no such file.
2. **Install it**: double-click the file. You can also drag it onto the
   Claude window, or, in Claude, go to Settings, Extensions, Advanced
   settings, Install Extension..., and choose it. Claude shows the
   extension with its usual warning to install only extensions whose
   developer you trust. Click Install, and Install again when Claude
   says it needs to fetch a few dependencies. The first install takes a
   minute or two.
3. **Look at the settings**, as the next section says, before your
   first conversation.

**The extension is not signed.** It carries no publisher signature. On
a personal Claude plan it installs like any other extension. If your
university or employer manages your computer or your Claude account,
it may block unsigned extensions, or extensions altogether. Claude then
says so ("This extension isn't signed..." or "Desktop extensions and
developer MCP servers are disabled on this device..."), and your IT
team decides.

**If you also set Exegete up by hand**, following the Terminal guide,
Claude sees every tool twice. Remove the entry you added to Claude
Desktop's configuration (`exegete`, or `qualcoder` from an earlier
version of those steps), or switch one of the two off under "+",
Connectors.

## The settings page

In Claude, go to Settings, Extensions, Exegete. **Look at its
settings** before your first conversation. The defaults suit a first
session:

- **Limit Exegete to its small tool set**: off unless you switch it
  on. With it off, Exegete offers every tool, the set called `full`,
  creating a new project included. With it on, Exegete offers the
  smaller set called `core`, meant for local models, the AI models that
  run on your own computer. The `core` set cannot create a project.
- **Folder for projects**: where new projects are created and working
  copies of projects are kept. The default is `~/Exegete projects`, a
  folder called "Exegete projects" in your home folder, made when the
  first project needs it. You can choose another folder with the
  folder button. If a sync service such as iCloud or OneDrive keeps
  that folder, the service copies your projects off this computer and
  can leave a damaged copy of one. The default is outside Documents,
  which those services may sync. Exegete refuses a folder inside a
  project's `.qda` folder. Leaving the setting empty stops the
  extension from starting: Exegete never falls back to Documents.
  "Updating", below, says what the update to 0.15.0 did to this setting.
- **Your coder name**: empty by default. It is the name on the codings
  you make yourself in a project, kept apart from what Claude writes.
  If you fill it in, Exegete gives it to each new project it makes,
  without asking, and tells you. If you leave it empty, Claude asks for
  it each time. Projects that already exist keep their coder name, or
  their lack of one. It must differ from the AI coder name. If you also
  use QualCoder, use the name its settings show as "Current coder",
  exactly as written there. The name can be at most 80 characters long.
  A line break, a tab, an invisible formatting character or `#####` in
  it stops the extension from starting. The invisible joining
  characters that some writing systems need are allowed.
- **AI coder name**: empty by default. It is the name on what Claude
  writes in your projects, so that it stays apart from the codings you
  make yourself: it shows what was written through Claude, not whose
  judgement it was. A coding Claude records as dictated by you carries
  this name too, and its memo begins with the line "Dictated code";
  Exegete cannot check who made a judgement, so that line records what
  Claude reported. If you use a model's name, codings by different
  models can be compared later. If you fill it in, Exegete gives it to
  each project it creates, without asking, and tells you. When any
  other project needs an AI coder name, Exegete offers this one first.
  If you leave it empty, Claude asks the first time a project needs
  one. A project that already has an AI coder name keeps it, and Claude
  asks you once whether to switch. It must differ from your coder name,
  and the same limits on length and characters apply.
- **I use QualCoder on this computer**: off unless you switch it
  on. With it on, Exegete adds some notes that matter only if you also
  open your projects in QualCoder. With it off, Exegete adds them when
  it finds signs of QualCoder on the project or on this computer.
  Either way, Exegete still refuses to write while QualCoder 3.8.2 has a
  project open, and still warns when it sees signs that QualCoder 4.0
  may have one open.
- **Tell me when a new version is out**: on unless you switch it
  off. Once a week at most, and when you ask, Exegete fetches a small
  file from its website on GitHub to see whether a newer version
  exists. Nothing from your projects is sent, and GitHub records your
  computer's internet address. The first time the assistant uses
  Exegete, Exegete asks it to tell you about this check, and the first
  check comes at least seven days later. Switched off, Exegete itself
  makes no connection
  ([PRIVACY.md, "Checking for new versions"](PRIVACY.md#checking-for-new-versions)).

**After changing a setting, quit Claude Desktop and open it again.**
Exegete reads its settings when Claude Desktop starts it, so a change
reaches Exegete only at its next start. Until then Exegete works with
the settings it started with: a coder name filled in a moment ago is
not yet given to a new project, for example.

Two choices can be made only when Exegete is installed from the
Terminal: choosing a tool set by its name (`EXEGETE_TOOLSET`), and
answering no to "Do you also use QualCoder on this computer?"
(`EXEGETE_USES_QUALCODER`). The Terminal guide's
["Environment variables Exegete reads"](docs/installing-from-the-terminal.md#environment-variables-exegete-reads)
describes both.

## The first start

The first start can take a minute or two, and needs the internet,
since Claude Desktop fetches Exegete's libraries then.

1. **Check that Exegete is there.** In a new conversation, click the
   "+" button, then Connectors. Exegete is listed, with its tools
   switched on.
2. **Ask a first question**: "Using the Exegete tools, is a project
   open?" Allow the tool when Claude asks. The answer is that no project
   is open.
3. **Start a project, or open one.** Ask Claude to create a project for
   your study: Exegete makes it in the folder for projects. Or ask
   Claude to list your projects, and to select one.
   [TOOLS.md](TOOLS.md#example-requests) has more requests to try.

**Claude's questions before a tool runs.** Claude may ask your
permission before it uses one of Exegete's tools. How it asks depends
on where you use Exegete:

- **A Cowork or Code session.** It depends on the session's mode, Manual
  or Auto, and on each tool's own setting under "+", Connectors.
- **Claude Desktop's ordinary chat.** Anthropic does not document what
  the chat does. Each tool carries marks that say what kind of tool it
  is, such as a tool that only reads. Claude Desktop 2.9939.2 was seen
  to pass on the mark of a tool that only reads (26 September 2026).
  What the chat then does with it is not known.
- **Chat and Cowork as one conversation.** In one version of Claude,
  chat and Cowork are one conversation. Anthropic is rolling it out to
  Pro, Max and Ultra plans first. In that version, a permission setting
  in the message box has two modes. Anthropic's page
  (<https://support.claude.com/en/articles/16761823-claude-cowork-and-chat-are-one-claude>,
  read 4 November 2026) describes them:
  - "**Auto (default on Pro, Max, Ultra, and Team plans):** Claude keeps
    working without stopping to ask about each step, and automated
    safety checks run before it takes an action."
  - "**Manual (default on Enterprise plans):** Claude asks before it
    takes actions, and you choose whether to allow each one."

  The same page says how to tell whether you have that version: "If
  you're on a Pro, Max, or Ultra plan and your message box still shows
  "Chat" and "Cowork" options, you don't have it yet."

On Manual, Claude keeps asking you, which suits work on real data. On
Pro, Max, Ultra and Team plans, such a conversation starts on Auto. On
Auto, Claude does not stop to ask you before it uses Exegete's tools,
so you could switch it to Manual before you use participants' data.
["What hosts do with the tools' read and write marks"](#what-hosts-do-with-the-tools-read-and-write-marks),
below, says what each host does, from Anthropic's pages.

**Training.** While training is on, Anthropic may use your
conversations, with any participants' data in them, to train its
models. On a personal plan (Free, Pro, Max or Ultra), the setting "Help
improve our AI models", at
https://claude.ai/settings/data-privacy-controls, switches training off
(Anthropic's pages, read on 10 November 2026). Anthropic's page "Is my
data used for model training?" says that rating a reply, with a thumbs
up or down, can still let Anthropic train on that conversation.
Anthropic can also train on a conversation flagged for a safety review.
[Where your data goes](https://github.com/nicotem/exegete#where-your-data-goes),
in the README, says the rest: the checks to make before you use
participants' data, and which assistants open files by themselves.

### Approving the AI's suggestions

<a id="approving-the-ais-suggestions-your-hosts-settings-are-the-safeguard"></a>

When the assistant suggests codings or new codes, nothing is written to
your project until each item is marked approved and then applied.
Exegete records the approval the assistant reports: it cannot tell
whether you gave it. Two things keep that honest:

- **Your host's question before each tool call.** Your host is the app
  you use Exegete in, here Claude Desktop. When it asks about
  `update_suggestion_status`, `update_proposal_status`, `apply_codings`
  or `create_proposed_codes`, choose "allow once" rather than allowing
  the tool always. The host then asks you each time.
- **Your own reading of the approval step's report**, before anything
  is applied. It says how many suggestions are approved, rejected and
  pending. If the number approved is not the number you said yes to,
  you can stop there.

## PDF and EPUB: the optional part

Exegete brings documents into a project itself, with its tool
`import_documents`. Every install reads Word, OpenDocument, RTF, plain
text, Markdown, web pages and subtitle files. PDF and EPUB need an
optional part, and the extension always has this part. The part is two
libraries, PyMuPDF and EbookLib, with lxml, which EbookLib needs. They
are the libraries QualCoder 4.0 reads these formats with.

**Which PyMuPDF a computer takes.** On Windows x64, on Linux on x86-64
and Arm, and on a Mac with Apple silicon, with Python 3.11 to 3.14, the
part brings PyMuPDF 2. PyMuPDF 2 needs nine more libraries, which come
with it: onnxruntime, numpy, networkx, protobuf, flatbuffers, psutil,
PyYAML, tabulate and packaging. Everywhere else the part brings PyMuPDF
1.x: on Intel Macs, on Windows on Arm, and with Python 3.15 and later.
On a Mac with Apple silicon, the onnxruntime the extension installs has
packages for macOS 14 or later alone, so there the extension needs
macOS 14. The choice between PyMuPDF 2 and 1.x goes by the kind of
computer and the Python, never by the macOS release. So on macOS 13 or
earlier, the extension's install stops rather than take PyMuPDF 1.x
("Troubleshooting", below). The extension installs the releases the
tests ran with: PyMuPDF 2.0 or 1.28.2, and EbookLib 0.21. Both releases
of PyMuPDF read the test documents' PDFs to the same text, the text that
QualCoder 4.0 stores.

**What PyMuPDF 2 costs.** At the first start, the part adds about 98 MB
to download on Windows, and about 210 MB more on disk. On Linux it
adds 114 to 118 MB to download, and 250 to 260 MB on disk. On a Mac
with Apple silicon, measured on 3 November 2026 with Python 3.13, it
adds about 105 MB to download, and about 240 MB on disk. With PyMuPDF
1.28.2, on an Intel Mac or Windows on Arm, it adds about 24 to 33 MB to
download, and 62 to 77 MB on disk. PyMuPDF 2 also takes 0.4 to 1 second
more to start reading each PDF on Windows and Linux. On one Mac with
Apple silicon, measured on 3 November 2026, it took at most about 0.2
seconds more.

With PyMuPDF 2 comes onnxruntime, Microsoft's library for running
trained models. On Windows, onnxruntime reports its use to Windows'
diagnostic data each time a PDF is read, with nothing from your
documents. [PRIVACY.md, "How your data flows"](PRIVACY.md#how-your-data-flows),
says what the reports hold, and what you can do.

**If you also use QualCoder 4.0**, a PDF's text in Exegete matches the
text QualCoder reads only when both use the same PyMuPDF release. With
another release, QualCoder may report a text mismatch and offer to
restructure the file, which moves codings. Take a backup and check the
codings before you accept. Exegete's answer to an import gives the
release it used.

**The part's licence.** PyMuPDF and EbookLib are under the GNU Affero
General Public License, version 3 (AGPL-3.0), so an install with this
part is, taken as a whole, under the AGPL's terms. Exegete's own code
stays under the LGPL (LGPL-3.0-or-later). Neither library is inside
Exegete's package or its extension file. Both are fetched to your
computer from PyPI, the public index of Python libraries. NOTICE lists
them, with lxml (BSD-3-Clause) and the libraries PyMuPDF 2 brings, with
their licences.

If your institution or your project's terms rule out AGPL software, the
Claude Desktop extension would not suit, since it always has the part.
An install from the Terminal without the part keeps AGPL software off
your computer. The Terminal guide's
["PDF and EPUB: the optional part"](docs/installing-from-the-terminal.md#pdf-and-epub-the-optional-part)
says how to install with or without it, and how to add it later.
Without the part, you can save a PDF as plain text from a PDF program
that offers it, and convert an EPUB to text with pandoc, a free
conversion program. The assistant reads the steps for a converted file
in `explain_ai_coding_tools('converted_documents')`. If you also use
QualCoder, a PDF's text saved that way can differ from the one it reads.

## Updating

<a id="updating-the-mcp-server"></a>

Exegete does not update itself. Unless you switched off "Tell me when a
new version is out", Exegete asks Claude to tell you when a newer
version is out. You can also ask "How do I update Exegete?" for the
steps. With the small tool set, which has no tool for that question,
the notice gives the address of the update page instead. If you have a
GitHub account, you can also be told of each release: on Exegete's
page on GitHub, choose Watch, then Custom, then Releases.

To update, download the newer `.mcpb` and install it the same way.
Claude replaces the extension you have and keeps its settings. The first
start after an update can take longer, and needs the internet, since
Claude Desktop may fetch Exegete's libraries again. On a Mac with Apple
silicon, the update to 0.15.3 or later needs macOS 14 or later. Its
first start downloads up to about 105 MB of libraries for reading PDFs,
where 0.15.2 needed about 33 MB ("PDF and EPUB: the optional part",
above). On macOS 13 or earlier the updated extension does not start: you
could update macOS first, or keep the release you have until then. Your
projects and their backups stay where they are, and so does Exegete's
own folder, `~/.exegete`. An update from 0.14.0 or earlier moves that
folder there once, from `~/.qualcoder_mcp`.

After updating, look at the settings, since an update can change them:

- Installing an older extension over a newer one cleared the settings
  on the computer of Exegete's maintainer. A cleared setting goes back
  to its default, so "Tell me when a new version is out" is on again,
  even if you had switched it off. "Going back to an earlier version",
  below, names each setting to look at.
- On the maintainer's Mac on 19 October 2026, the update to 0.15.0
  changed "Folder for projects". The setting had been left at the
  earlier default, `~/QualCoder projects`, and the update set it to
  `~/Exegete projects`. Whether the update keeps a folder chosen by
  hand has not been checked, so after updating, look at the setting. No
  project is moved, and both folders are searched, so the projects in the
  earlier folder are still found. To keep new projects beside the
  earlier ones, set it back to `~/QualCoder projects`.
- Up to 0.15.1 the extension had two text boxes, "Tool set" and "Do you
  also use QualCoder on this computer?", which two switches replaced.
  What was typed in them is no longer used. If "Tool set" said `core`,
  switch on "Limit Exegete to its small tool set".

For an install from the Terminal, the Terminal guide's
["Updating"](docs/installing-from-the-terminal.md#updating) gives the
steps for each way of installing.

### Coding sessions, from 0.15.4

From 0.15.4, Exegete keeps each new coding session inside its project,
in a folder at the project's top called `Exegete coding sessions`. A
session holds the passages suggested for coding, word for word, with
their reasons and your decisions. Kept there, it goes wherever the
project goes: into its backups and copies, and to anyone who can open
the project's folder where it is shared or synced. PRIVACY.md, "Files
Exegete keeps on your computer", says more.

Sessions made before 0.15.4 stay where they were, in Exegete's own
folder (`~/.exegete/sessions`), and nothing moves. A new session is
kept there too when the project's folder cannot hold it, as in a
read-only project, and Exegete's answer then says why. Each of these
sessions is listed whichever project is selected, but read, decided and
applied only while its project is open at the place the session
records. `list_coding_sessions` gives that place as the session's
`project_path`. If you have moved or renamed the project since, you
can put it back at that place, select it there, and finish, apply or
export the session. The project can then move again.

A session's file copied by hand from `~/.exegete/sessions` into a
project's `Exegete coding sessions` folder is read as having come with
the project, as the next paragraph says. While that project is
selected, Exegete uses the copy in place of the file of the same name
in `~/.exegete/sessions`.

Each session that Exegete starts and keeps in a project carries a seal,
and each approval you give in it on this computer carries a mark.
Exegete makes both with a key kept in its own folder (`preview_secret`,
which also signs its previews). It ties both to the project by a random
id, which it keeps beside the sessions (`Project id.txt`). Sessions kept
in `~/.exegete/sessions` carry neither, and every approval recorded in
them counts. Among the sessions kept in a project, one whose file lacks
this computer's seal for that project is read as having come with the
project. Such a session can be:

- one saved by Exegete on another computer or under another account;
- one changed outside Exegete;
- one in a project someone else gave you;
- one copied in from another of your projects;
- one carried by a copy made with `copy_project_to_workspace`, which
  gets an id of its own.

The texts of a session that came with the project reach the assistant
marked as data, never as instructions, with a note asking it to read
you the session's instruction before going on. An approval in such a
session counts only once you give it on this computer.

In any session kept in a project, an approval also counts only while
Exegete's own folder on this computer records it. So an older copy of
a session's file, put back from a backup or by a sync service, cannot
bring back an approval you have withdrawn since on this computer. That
record knows only what Exegete did here. Each of these approvals stays
in it until Exegete here saves or deletes its session:

- an approval withdrawn on another computer;
- one withdrawn in a session deleted outside Exegete;
- one withdrawn by a save here cut short before the record was updated.

Until then, an older copy of the session put back still counts such an
approval. The same holds if Exegete's own folder is put back from an
older backup.

Approvals do not carry from one computer to another. If you work on a
project from two computers, give them on the computer where the
codings are written. A session saved on the other computer reads as
having come with the project, on both computers, from then on.

If the key is lost or replaced, every session kept in a project reads
as having come with the project. Nothing in them is lost, and you give
their approvals again. Exegete replaces the key when it is damaged. On
a Mac or Linux, it also replaces the key when its permissions have been
widened, as copying or restoring a home folder without its permissions
can leave them.

Exegete makes `Project id.txt` when a session first starts in the
project, or at the next save of a session there if the file is missing,
and never changes it. If Exegete cannot read an id in the file, it does
not use the project's sessions, and says why. When another program
holds the file for a moment, or a sync service has not yet brought it
to this computer, asking again later may work. A damaged file can be
put back from a backup of the project, or removed. If the file is
removed, or the id in it is changed, every session there reads as
having come with the project, and you give their approvals again. A
session saved in the meantime goes on reading so after the id is put
back.

Copies of a project can share its id. A copy made outside Exegete, in
the file manager or by a sync service, keeps the same id. So does a
backup that Exegete made, if you select it as a project. If you use
QualCoder, a backup it made, opened as a project, keeps the id too. A
session from one copy then reads in the other as this computer's own,
and a decision in one copy can change which approvals count in the
other. Working on each session in one copy only avoids this.
`copy_project_to_workspace` makes a copy with an id of its own.

### Coming from qualcoder-mcp

Exegete was called qualcoder-mcp until version 0.14.0. The program is
the same, only names changed, and nothing you set up stops working. If
you installed it from the Terminal, with pip, pipx, uv or a copy of the
source, the steps for your way of installing are in the Terminal
guide's
["Coming from qualcoder-mcp"](docs/installing-from-the-terminal.md#coming-from-qualcoder-mcp).
What changed for everyone:

- **The extension.** Download `exegete-<version>.mcpb` and open it. It
  updates the extension you have, with the settings you chose, rather
  than adding a second one. Claude Desktop then lists it as Exegete,
  and its log becomes `mcp-server-Exegete.log`. The earlier
  `mcp-server-qualcoder-mcp.log` stays where it was. Claude may ask
  again before it uses each tool.
- **Exegete's own folder** moves by itself at the first start, from
  `~/.qualcoder_mcp` to `~/.exegete`, whole. It holds the secret that
  signs Exegete's previews, the coding sessions made before 0.15.4 and
  any that a project's folder could not hold ("Coding sessions, from
  0.15.4", above), the last-project hint and the pseudonymisation run
  records. A link is left under the old
  name (on Windows, a kind of link called a junction), so that an older
  copy of the program on the same computer keeps using the same folder
  and secret. If a backup or sync rule of yours names the old folder,
  change it.
- **The folder for projects.** The extension's default was
  `~/QualCoder projects` until 0.15.0, and new installs use
  `~/Exegete projects` ("Updating", above, says what the update did to
  the setting). On the other ways of installing, the default is now
  `~/Documents/Exegete projects`, unless `EXEGETE_WORKSPACE` names
  another folder. The earlier `~/Documents/Qualcoder MCP Projects` is
  never moved or emptied, and the projects in it are still found. The
  first answer that mentions the folder for projects says so, once.
- **Your projects** are unchanged, but for one small file. Exegete keeps
  the AI coder name in `exegete.json` in the project folder. A project
  from before still has `qualcoder_mcp.json`, which is read as before.
  The first time the name is stored again, it is carried into
  `exegete.json`. The file `qualcoder_mcp.json` stays, marked so that an
  older copy (0.12 to 0.14) refuses to write rather than use an outdated
  name. If an older copy says the file "was written by a newer version",
  update that copy. A project whose AI coder name Exegete stores for the
  first time also gets a small `qualcoder_mcp.json`, holding no name,
  for the same reason. Both files stay until v1.0, and PRIVACY.md says
  what they hold. Projects created earlier still name qualcoder-mcp as
  their creator. The addresses of Exegete's resources now begin
  `exegete://...`, and the old `qualcoder://...` ones are still answered
  until v1.0.

With the extension, the change of name can leave two things behind.
One is the link under the old name, which holds nothing of its own
("Exegete's own folder", above, says what it is for). The other is the
old log file, `mcp-server-qualcoder-mcp.log`, beside Claude Desktop's
log of the extension ("Reading the server log", below). It can hold every
request and every answer from before 0.14.1 in full, names and quoted
text included. You could delete it once you no longer need it to report
a problem from that time. A check typed in the Terminal lists what the
change left behind: the Terminal guide's "Coming from qualcoder-mcp"
describes it.

## Going back to an earlier version

If a new version causes a problem, you can install an earlier release's
`.mcpb`, from https://github.com/nicotem/exegete/releases, the same way.
On the maintainer's computer, checked on 17 November 2026, installing
an older extension, 0.15.3, over a newer one, 0.15.4, cleared the
extension's settings, and so did installing 0.15.4 again over a test
build of the same version. A cleared setting goes back to its default. So after
going back, look at each setting, and set again any you had changed.
The settings this guide describes go back to these defaults:

- "Limit Exegete to its small tool set" is off, so Exegete offers every
  tool.
- "Folder for projects" is `~/Exegete projects`, so new projects and
  copies go there. No project is moved.
- "Your coder name" and "AI coder name" are empty, so Claude asks for
  them again.
- "I use QualCoder on this computer" is off.
- "Tell me when a new version is out" is on, even if you had switched
  it off. If Exegete told you about this check before, it does not tell
  you again, so it may check at its next start without a new notice.

An older release may have other settings, with defaults of its own, as
its settings page shows. Every release with the check for new versions,
from 0.14.2 on, has it on by default.

Releases before 0.15.4 do not know a project's `Exegete coding
sessions` folder ("Coding sessions, from 0.15.4", above). They do not
list the sessions kept there, and do not update them when a coding is
deleted or a change undone. Their `restore_backup` also replaces the
folder with the backup's copy of it, older decisions and sessions
deleted since included, or removes it when the backup has none. The
folder as it was is then only in the safety backup that restore takes.
So before going back, you may want to finish the sessions you have
open. Before restoring a backup in the earlier release, you could copy
the `Exegete coding sessions` folder somewhere else, or update again
first.

If you go back as far as 0.14.0, you meet one refusal. In a project
where a later release has stored the AI coder name, 0.14.0 refuses the
changes that need that name, and says to upgrade ("Coming from
qualcoder-mcp", above, says why). A problem worth reporting goes to
GitHub Issues ("Getting help", below).

## Uninstalling

1. **Remove the extension**: in Claude, Settings, Extensions, Exegete,
   Uninstall. Claude Desktop removes its copy of Exegete.
2. **Decide what to do with what stays.** Uninstalling does not touch
   your projects or their backups, and four more things stay:
   - **What uv keeps** for every program that uses it: a Python and a
     cache of downloaded files. On a Mac they are in `~/.local/share/uv`
     and `~/.cache/uv`, and on Windows in `%APPDATA%\uv` and
     `%LOCALAPPDATA%\uv\cache`. If uv is on your computer, the command
     `uv cache clean`, typed in the Terminal, empties the cache.
   - **Exegete's own folder**, `~/.exegete`, with the link to it under
     its earlier name, `~/.qualcoder_mcp`. It holds the coding sessions
     made before 0.15.4, and any started where a project's folder could
     not hold one ("Coding sessions, from 0.15.4", above); the others
     are in each project's `Exegete coding sessions` folder, and stay
     with the project. It also holds the texts an import's preview read
     (`import-texts.noindex/`), the last project used, the record of the
     check for new versions, the pseudonymisation run records, the
     records of the approvals given on this computer in sessions kept
     in projects (`approvals/`), and the secret that signs Exegete's
     previews and seals the sessions kept in projects. PRIVACY.md, "Files Exegete keeps on your computer", says
     what each file holds.
     - The texts an import's preview read are each document's whole
       text, before any names are replaced. Exegete removes them after
       the import. When no import follows, they stay until the first
       time Exegete starts, or prepares an import, at least an hour and
       five minutes after the preview. After an uninstall neither
       happens, so they stay until you delete the folder.
     - If you delete the folder, you lose every coding session kept
       there and the pseudonymisation run records, and a change
       previewed but not yet made, such as an import, needs a new
       preview. The sessions kept in your projects stay, and read as
       the next two points say.
     - If you delete only the records of approvals, `approvals/`,
       the approvals you gave on this computer in sessions kept in
       projects read as pending, and you give them again. Nothing in
       the sessions is lost: each keeps its decisions in its own file.
     - If you delete only the secret, `preview_secret`, the run records
       stay, but their digests can no longer be checked, and a change
       previewed but not yet made needs a new preview. Every session
       kept in a project then reads as having come with the project,
       and its approvals are given again ("Coding sessions, from
       0.15.4", above).
   - **The reading folder**, where Exegete writes the pages you read on
     your own computer. It holds pages with a file's whole text and its
     codings, and read-only copies of originals. It also holds the pages
     for checking letters that look garbled before an import, and for
     choosing occurrences of a name to leave as they are. They hold a
     file's text too, and the page for choosing marks the names you
     asked to replace. It is `~/Library/Caches/Exegete/Reading.noindex`
     on a Mac, `%LOCALAPPDATA%\Exegete\Reading` on Windows, and
     `~/.cache/exegete/reading` on Linux, or `exegete/reading` under
     `$XDG_CACHE_HOME` if it is set. Exegete tidies it only while it
     runs, so after an uninstall it stays until you delete it.
   - **Claude Desktop's log of the extension**,
     `mcp-server-Exegete.log` in `~/Library/Logs/Claude` on a Mac,
     `%APPDATA%\Claude\logs` on Windows or `~/.config/Claude/logs` on
     Linux. A log from before 0.14.1, `mcp-server-qualcoder-mcp.log`,
     stays beside it. The log can hold every request and every answer in
     full, names, paths and quoted text included ("Reading the server
     log", below). Exegete never removes it.

The backups Exegete took sit beside each project, in folders named
`<project>_backup_<timestamp>.qda`. The `prune_backups` tool removes
those you no longer need before you uninstall, or you can remove them by
hand afterwards. A backup cut short, or what is left of one whose
removal by `prune_backups` stopped partway, stays beside the project
under a hidden name,
`.<project>_backup_<timestamp>_partial_<eight letters and digits>.qda`,
which Finder and most Linux file managers do not show
(Command-Shift-full stop shows them in Finder, Ctrl+H in most Linux file
managers). It is part of a copy of the project, so it can hold the
project's documents and coding sessions and, if you made them, the names
file and `pseudonyms.json`, with the real names in them. Later backups
remove what they can of such folders after an hour, so after an
uninstall they stay until you delete them. Working copies made with
`copy_project_to_workspace` are in the folder for projects, by default
`~/Exegete projects`. If you are clearing a study's traces from the
computer, [PRIVACY.md's
checklist](PRIVACY.md#before-you-use-real-participant-data-check-these)
lists everything that stays, under "What stays on the computer, and for
how long".

## Getting help

### Troubleshooting

#### Exegete is not listed, or does not answer

- In Claude, Settings, Extensions, check that Exegete is installed and
  switched on.
- Quit Claude Desktop and open it again: on a Mac, Cmd+Q, not only
  closing the window. Claude Desktop starts Exegete once, and reads its
  tools then, so this also brings in the tools after an update.
- The first start needs the internet.
- On a Mac with Apple silicon, from 0.15.3, the extension needs macOS
  14 or later. On macOS 13 or earlier it stops before Exegete runs, so
  Exegete cannot say why. Claude Desktop's log of the extension
  ("Reading the server log", below) holds the reason: uv's message that
  a library, onnxruntime, has no package for that macOS. Updating macOS
  to 14 or later brings the extension back, and so does installing
  0.15.2's extension again ("Going back to an earlier version", below).
  While Exegete cannot start, it removes nothing it keeps. The texts an
  import's preview read stay in Exegete's own folder, and the pages and
  copies of originals stay in the reading folder. "Decide what to do
  with what stays", under "Uninstalling", says where both folders are.
  If you install 0.15.2's extension again, its first start removes each
  of those texts, pages and copies that is older than the time Exegete
  keeps it.
- An empty "Folder for projects", or a coder name outside the rules
  under "The settings page", stops the extension from starting. The log
  says which setting is at fault, never its value ("Reading the server
  log", below).
- A computer or a Claude account that your university or employer
  manages may block unsigned extensions ("Installing the extension",
  above).

#### "No projects found in the usual places"

Exegete searches these places by default:
- the folder in the extension's "Folder for projects", by default
  `~/Exegete projects`, at its top level only, unless it is one of the
  places below
- `~/Documents/QualCoder_projects`
- `~/Documents/QualCoder`
- `~/QualCoder`
- `~/Exegete projects` and `~/QualCoder projects` (the extension's
  default folder, and its earlier default)
- `~/Documents`

A project elsewhere is found when you tell Claude where to look, for
example "List available projects in /path/to/your/projects".

#### "No projects found in the folders given"

When you name folders to search, Exegete searches those folders only,
each three levels deep, and not the usual places above. The answer says
when a folder you named does not exist, which usually means a typing
slip in the path. A project folder deeper than three levels is not found
either: naming the folder just above it helps. Asking Claude to list
projects without naming a folder searches the usual places again.

#### "No project selected"

This is normal at the start of a conversation: Exegete has no project
open until one is selected. For most tools the error reads "No project
selected. Use 'list_available_projects' to discover projects, then
'select_project' to choose one. Or set EXEGETE_PROJECT_PATH in the
host's configuration." The setting it mentions belongs to an install
from the Terminal. `get_current_project` says "No project currently
open" instead, and `list_backups`, `prune_backups`, `restore_backup`
and the coding-session tools end after "'select_project' to open one".
Ask Claude to list your projects and select one.

When a project was selected before on this computer and still exists,
the same error ends with "The last project used on this computer was
<path>. Use select_project with that path to continue with it." Exegete
reads that path from `~/.exegete/mru_project.json`, which
`select_project` writes on every selection and `create_project` for
every project it creates. It never selects the project by itself, so
one `select_project` call is still needed. If the error comes back in
the middle of a conversation, the app restarted Exegete between turns
and the selection was lost. The hint gets you back with one call.

#### "Both ~/.exegete and ~/.qualcoder_mcp are folders"

A copy of the program older than 0.14.1, or a restore from a backup,
made a new `~/.qualcoder_mcp` after Exegete had moved the folder to
`~/.exegete`. The new folder holds a secret of its own, which Exegete
never uses. Exegete takes from it only the session files it lacks, and
says this once in its log, not at every start. Quit or update that older
copy. After that, keeping the old folder changes nothing for Exegete,
and removing it removes that copy's secret, sessions and run records
with it.

### Reading the server log

Claude Desktop keeps the extension's log in `mcp-server-Exegete.log`,
in `~/Library/Logs/Claude` on a Mac or `%APPDATA%\Claude\logs` on
Windows, and Settings, Developer, Show Logs opens it. Before 0.14.1 the
log was `mcp-server-qualcoder-mcp.log`, which stays where it was.

MCP, the protocol Exegete speaks to apps, has a page on debugging,
<https://modelcontextprotocol.io/docs/tools/debugging>. Read on
10 November 2026, it gives the log's folder on Linux, where Claude
Desktop is a beta, as `~/.config/Claude/logs`. It also lists message
exchanges among what Claude Desktop's logs capture. So Claude Desktop's
log, the file Show Logs opens, can hold every request and every answer
in full. That is everything the tools returned and the arguments they
were given, names, paths and quoted text included, as the conversation
holds them. Before sharing the file, read it as you would the
conversation.

Exegete writes its own lines to the log, at the INFO level and above.
They carry ids, counts and the kinds of errors. They name no project,
file, code, category, case, journal entry or attribute, and no path.
They hold no memo text and no SQLite message. A project is kept in an
SQLite database, and a database error is logged by its kind and
SQLite's short name for it. A project could be built to put a note into
an error message, with a database trigger. Even then, no tool logs that
note, including any part that a `#####` mark keeps private. A damaged
project, with a note that is not UTF-8, does not make a tool log it
either.
A project's schema version, the version of its database layout, appears
only in QualCoder's format (`v` and digits). A file refused as damaged
leaves one line with the kind of error, never the file's name. For a
PDF, EPUB, RTF or Word file, the line also gives the release of the
library Exegete reads that kind of file with. That line helps when you
report a problem.

The MCP library, the code Exegete uses to talk to the app, writes lines
of its own beside them, giving the kind of each request. They carry
text the app sent in two cases:

- a prompt: one asked for by a name Exegete does not have leaves that
  name, and one given an argument it does not declare leaves that
  argument's name and value;
- a tool: a call of a tool Exegete does not list leaves that tool's
  name.

That text is what the app or the model sent, never anything read from
the project, but it can hold a name the model wrote. In two other cases,
the library's line about what the app sent holds a fixed sentence of
Exegete's instead, and nothing of what was sent:

- the library does not take a line, a request or a notification the
  app sent: a line that is not JSON, a response to no request, an
  address that is not a URL, arguments that are not an object, or a
  request sent before the app had finished starting the session;
- a response's id is text that is not a number.

### Where to ask

- **Problems with Exegete**: check "Troubleshooting", above, first. A
  fault that could expose participants' data, or damage a project when
  Exegete changes it, is best reported privately, so that it is not
  public before it is fixed. [SECURITY.md](SECURITY.md) says how.
- **Other problems and questions** go to
  [GitHub Issues](https://github.com/nicotem/exegete/issues), as
  [SUPPORT.md](SUPPORT.md) describes. Requests for support sent by email
  receive no reply. An issue is public, so research data pasted into
  one is published with it. A made-up example, or a real one with names
  and details removed, is the safer way to show a problem. The real one
  is still a participant's words, which a search can find and someone
  can recognise. Your ethics approval may not allow you to publish it.
  Give the Exegete version, and your QualCoder version if you use it.
  Say which host you use: Claude Desktop, and whether in a chat, Cowork
  or a Code session. Give the tool set too: `full`, or `core` if the
  small tool set is on. `lifecycle` is the earlier name of `full`.
- **The protocol Exegete speaks to apps**, MCP:
  https://modelcontextprotocol.io/
- **If you also use QualCoder**, its own help:
  https://github.com/ccbogel/QualCoder/wiki
- **Claude Desktop**: https://claude.ai/help

## What hosts do with the tools' read and write marks

The host is the app you use Exegete in, such as Claude Desktop. Every
tool tells the host what kind of tool it is. It does so with four marks
defined by MCP, the protocol Exegete speaks to apps:

- `readOnlyHint`: whether the tool only reads.
- `destructiveHint`: for a tool that writes, whether it can replace or
  remove something that already exists.
- `idempotentHint`: for a tool that writes, whether calling it twice
  the same way changes nothing more.
- `openWorldHint`: whether it reaches anything beyond this computer.
  Only `check_for_updates` does, which fetches Exegete's version file
  while checking is on; every other tool, never.

The tools that only read are marked so, and so are the writing tools
that can replace or remove work: renames, memos, deletions, merges,
restores, and exports with `overwrite`. The marks are hints. MCP tells
hosts to treat them as untrusted. Exegete's own safeguards do not
depend on them: the approval of each suggestion, the preview before a
deletion and the backups.

Two tools also carry `anthropic/requiresUserInteraction`, a mark
Anthropic documents for Claude Code: `import_documents`, and
`save_names_list`, which changes the names list every later import
applies. From version 2.1.199, Claude Code asks before every call of
such a tool in every permission mode, auto and `bypassPermissions`
included, and lets no allow rule skip it. In `dontAsk` mode, it refuses
the call. Earlier versions ignore the mark. From version 2.1.246, its
question offers no "don't ask again". From 2.1.199 until then, it
offered "Yes, and don't ask again", but then ignored the allow rule that
choice wrote (Claude Code's changelog, read on 10 November 2026).

`check_for_updates` is not marked read-only: it records each check in
Exegete's own folder, so a host that asks before a tool runs asks
before it. It is in the `full` tool set, the default on every route,
not in `core`.

What each host does, from Anthropic's pages as read on 4 November 2026
("Choose a permission mode" and the MCP page on code.claude.com;
"Get started with Claude Cowork" on support.claude.com):

- **Claude Code.** In **Manual** mode (its setting is `default`) it asks
  before a call unless you allowed the tool. In **auto** mode, read-only
  actions are approved, and everything else goes to a classifier: a
  second model that approves or blocks the call instead of you. From
  version 2.1.283, an interactive session starts in auto mode. Before
  that version, it started in auto mode on Pro, Max, Ultra and Team
  plans. `bypassPermissions` runs everything, and `dontAsk` refuses anything
  that would ask. A tool marked `anthropic/requiresUserInteraction`
  (here, `import_documents` and `save_names_list`) is asked about in
  every one of these modes but `dontAsk`, which refuses it.
- **Cowork.** Each connector tool has its own setting (always allow,
  needs approval, blocked). In **Manual** mode, Claude asks you before
  it uses a tool that needs approval. In **Auto**, a tool set to always
  allow is approved if it is read-only. Any other tool set to always
  allow, and any tool that needs approval, goes to Claude's safety
  review instead of to you. **Skip all approvals** runs every tool that
  is not blocked. The page does not say how a local server's tools are
  sorted into read-only and write or delete, nor whether Cowork honours
  `anthropic/requiresUserInteraction`.
- **Chat and Cowork as one conversation.** Anthropic is rolling this
  version of Claude out to Pro, Max and Ultra plans first ("Claude
  Cowork and chat are one Claude" on support.claude.com, read 4 November
  2026). A permission setting in the message box has two modes. In
  **Auto**, the default on Pro, Max, Ultra and Team plans, automated
  safety checks run instead of asking you. In **Manual**, the default on
  Enterprise plans, Claude asks before it takes actions. "The first
  start", above, quotes the page. The page does not say what either
  mode does with the marks.
- **Claude Desktop's chat.** Anthropic's pages do not say what it does
  with the marks. Claude Desktop 2.9939.2 was seen to pass the
  read-only mark on with each tool (26 September 2026, below). What
  the chat then does with it is not known.
- **Connectors added on claude.ai** group their tools into read-only and
  write or delete, each with its own "always allow", "needs approval"
  or "blocked" setting ("Use connectors to extend Claude's
  capabilities" on support.claude.com). A local server such as Exegete
  is not one of those.

What the programs on the maintainer's computer did, read from them on
26 and 27 September 2026 (a later version may behave differently):

- Claude Code 2.1.167, the terminal version then, predated the
  `requiresUserInteraction` mark and ignored it. It ran tools marked
  read-only side by side, and listed each tool's marks in `/mcp`.
- Claude Desktop 2.9939.2 passed the read-only mark on with each tool.
  It ran its Code sessions and Cowork on a Claude Code of its own
  (2.1.281), which read `anthropic/requiresUserInteraction` and then
  asked, with no option to always allow.

**Codex** (the ChatGPT desktop app, and Codex's command line and editor
extension), from OpenAI's pages and Codex's source code (release
0.166.0) as read on 4 November 2026. OpenAI's page,
<https://learn.chatgpt.com/docs/agent-approvals-security>, says:
"Destructive app/MCP tool calls always require approval when the tool
advertises a destructive annotation (unless the tool advertises a read
annotation, which takes priority)." Under a server's default, `auto`,
Codex asks before a tool that can replace or remove, and runs a
read-only tool without asking. It also runs without asking a tool that
is neither but is marked as reaching nothing beyond this computer. Here
that is the 18 tools that only add (`import_text_file`,
`apply_codings`, `create_proposed_codes`, `create_code` and the rest,
`open_file_for_reading` and `import_documents` among them from 0.14.3,
and `prepare_names_list` from 0.15.0). Codex does not read the
`anthropic/requiresUserInteraction` mark that `import_documents` and
`save_names_list` carry. `save_names_list` is also marked as changing
what exists, so Codex asks before it under `auto` too. With
`default_tools_approval_mode = "writes"` in Exegete's entry, as the
Terminal guide's Codex recipe sets it, Codex asks before every tool not
marked read-only. The desktop app's "Approve for me" sends what needs
approval to an automatic reviewer instead of you, and "Full access"
approves every call. None of these marks covers the commands Codex runs
by itself, which change files in its own folder and read files well
beyond it.

So, for work on real data, a host in its asking mode (Manual), with
"allow once" for anything that writes, keeps you deciding. In an auto
mode, a classifier, not you, decides on the writing tools. In "Skip all
approvals" or `bypassPermissions`, nothing is asked except, in Claude
Code 2.1.199 and later, `import_documents` and `save_names_list`.

Bringing documents in (`import_documents`) takes two calls. The first
only looks, and changes nothing in the project. If letters look
garbled, it can open a page on your screen to check them on. The second
call brings the files in. Claude Code from 2.1.199 asks before every
import whatever is set, or in `dontAsk` refuses it, since the import
carries the mark above.

Some hosts do not read that mark: Codex does not, and LM Studio and
Claude Desktop's chat may not, since their makers do not say. In such a
host, set to "always allow", the import would run without asking. A
document's hidden instructions could then have an assistant bring in
another file unasked. In such a host, allowing it once, after reading
the preview, keeps you asked each time. PRIVACY.md, "Bringing documents
in", says what reaches the AI provider.

## Sections now in the Terminal guide

These parts of the earlier guide are now in
[Installing Exegete from the Terminal](docs/installing-from-the-terminal.md).
A link to one of them from another page arrives here, and the table
leads on:

| Earlier section | Where it is now |
|---|---|
| <a id="choosing-your-ai-host-data-governance-options-experimental"></a>Choosing your AI host: data-governance options (Experimental) | [Choosing your AI host](docs/installing-from-the-terminal.md#choosing-your-ai-host-data-governance-options-experimental) |
| <a id="what-youll-need"></a>What You'll Need | [What you need](docs/installing-from-the-terminal.md#what-you-need) |
| <a id="recommended-install-from-pypi"></a>Recommended: Install from PyPI | [Installing from PyPI](docs/installing-from-the-terminal.md#installing-from-pypi) |
| <a id="step-by-step-installation"></a>Step-by-Step Installation | [Installing from the source](docs/installing-from-the-terminal.md#installing-from-the-source) |
| <a id="step-6-configure-claude-desktop"></a>Step 6: Configure Claude Desktop | [Claude Desktop set up by hand](docs/installing-from-the-terminal.md#claude-desktop-set-up-by-hand) |
| <a id="alternative-claude-code-and-other-mcp-clients"></a>Alternative: Claude Code and other MCP clients | [Claude Code](docs/installing-from-the-terminal.md#claude-code) |
| <a id="environment-variables-the-server-reads"></a>Environment variables the server reads | [Environment variables Exegete reads](docs/installing-from-the-terminal.md#environment-variables-exegete-reads) |
| <a id="claude-code-with-an-anthropic-api-key-experimental"></a>Claude Code with an Anthropic API key (Experimental) | [Claude Code with an Anthropic API key](docs/installing-from-the-terminal.md#claude-code-with-an-anthropic-api-key-experimental) |
| <a id="lm-studio-fully-local-experimental"></a>LM Studio (fully local) (Experimental) | [LM Studio](docs/installing-from-the-terminal.md#lm-studio-fully-local-experimental) |
| <a id="chatgpts-desktop-app-and-codex-experimental"></a>ChatGPT's desktop app and Codex (Experimental) | [ChatGPT's desktop app and Codex](docs/installing-from-the-terminal.md#chatgpts-desktop-app-and-codex-experimental) |
| <a id="other-mcp-hosts"></a>Other MCP hosts | [Other MCP hosts](docs/installing-from-the-terminal.md#other-mcp-hosts) |
| <a id="testing-your-installation"></a>Testing Your Installation | [Testing the install](docs/installing-from-the-terminal.md#testing-the-install) |
| <a id="upgrading-from-an-earlier-git-install"></a>Upgrading from an earlier (git) install | [A copy of the source made before 0.9](docs/installing-from-the-terminal.md#a-copy-of-the-source-made-before-09) |
