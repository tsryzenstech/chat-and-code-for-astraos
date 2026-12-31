<img src="app/icon.png" width="96" alt="">

# Chat & Code (for astraOS)

Chat with Claude, and let Claude Code work in your folders, on [astraOS](https://github.com/tnuproject/astraos): in
windows drawn in Lyra with **Bubble Motion**, the springs of astraOS.

> **Not affiliated with Anthropic.** This is an unofficial app. Anthropic, PBC neither made, approves nor supports it.
> "Claude" and "Claude Code" are trademarks of Anthropic, PBC and are used here only to say what the app works with. That
> is why it has a name and an icon of its own.

## Chat

Messages go to the Claude API through Anthropic's own library for Python. You sign in with Anthropic's tool
(`ant auth login`) or enter an API key from the Claude Console; what you use is billed there. **A plan on claude.ai
does not cover this**: Anthropic does not let other apps use those plans. For them the app opens claude.ai in your browser.

Answers come in as they are written, with tables, code in colour and the summary of the thinking. Pictures, PDFs and
text files can be added, questions written anew, answers stopped; searching the web is off until you turn it on.

## Code

This side starts the Claude Code that is **installed on your computer**, unchanged, and shows what it does: each step,
each change as a difference, the plan, the list of things to do. You sign in to Claude Code yourself, in its own way, with
a plan or with the Claude Console. If it is missing, the app offers to run Anthropic's installer in a terminal you can see.

It works in the folder you choose. Before the first time in a folder the app asks whether you trust it, and Claude Code
asks before it changes files or runs programs, unless you choose another mode. The mode without any questions is not offered.

## Where things are

Talks are files in the folder of this app. A key is kept in the store for secrets of astraOS. Claude Code keeps its own
record of its sessions in your home folder. Anthropic gets what is sent with each message.

## On phones

On a phone with astraOS it shows the official site, claude.ai, dressed for a phone: a bar of its own below, back by the edge, downloads and
sharing with those of the system, and sign-in and history apart from the browser. The common half of such apps is
[mobile/clients/site](https://github.com/tnuproject/astraos/tree/mobile/mobile/clients/site) of astraOS; what is special to
this one is `app/phone/src/site.lyra`.

## Building

    bash pack.sh OUT.apkg KEY

fetches the libraries (`engine/fetch.py`, checked against the sums in `engine/libs.txt`) for x86_64 and aarch64 and makes
the package with the tool `apkg` of astraOS.

## Licence

GNU GPL, version 3 or later. The libraries in the package have licences of their own (MIT, BSD, Apache 2.0, PSF): they are
in `LICENCES.txt` beside them.
