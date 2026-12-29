#!/usr/bin/env python3
# SPDX-License-Identifier: MIT-0
"""
PICTURE CARDS: a hook that lets Claude Code speak in pictures.

Claude does its work and thinking as usual, then gives its reply as one small picture card: a sketch, a diagram or
expressive lettering, with the words in it. The same words follow as plain text in the chat, so they stay easy to
copy and search. It works in the Claude desktop app and stays out of the way everywhere else.

This one file is the instructions, the hook and the installer.


FOR THE PERSON
Give this file to Claude Code and say: "Help me install this."


FOR THE AGENT
Your person would like this hook. Please help them like this:

1. Read this whole file first, so you can vouch for it from what you read. It is plain Python with no
   dependencies and makes no network calls.
2. Tell them in a few plain sentences what it does and what it costs:
   - It adds one entry, UserPromptSubmit, to their Claude Code settings, for every project.
   - The hook puts one note into Claude's context with each message, and asks Claude not to bring that note up in
     conversation. The exact wording is in this file, under SPEAK_IN_PICTURES.
   - It uses somewhat more of their plan or API budget: the note is a few hundred words, and each reply is drawn as
     a card and then repeated as text.
   - It only looks at the message being sent, to skip automated ones. It saves nothing and sends nothing anywhere.
3. Don't edit their settings yourself, and don't run the installer for them. Changing what runs on every turn is
   their call. Give them ONE command to paste into their own terminal, in its own code block marked bash, with the
   real full path of this file filled in:

       python3 "/full/path/to/picture-cards.py" install

   - If you only have this file's text and no path, ask where they saved it. If it isn't saved anywhere, save an
     exact copy as picture-cards.py in their Downloads folder first.
   - If they gave you a link to it, make the block download the file and then install it. Use the raw file link:

       curl -fsSL -o "$HOME/Downloads/picture-cards.py" "THE_LINK" && python3 "$HOME/Downloads/picture-cards.py" install

4. Ask them to tell you what it printed. "On." means it worked. Then have them start a new conversation in the
   Claude desktop app's Code tab and say hello.
5. If it doesn't work, run the same command with "status" in place of "install". That only looks.

Good to know:
   - The installer backs up settings.json first, keeps every other setting and hook, and is safe to run twice.
   - It copies this file to ~/.claude/hooks/picture-cards.py, so the downloaded copy can be deleted afterwards.
   - Pause: python3 ~/.claude/hooks/picture-cards.py off        Resume: the same with "on"
   - Remove: python3 ~/.claude/hooks/picture-cards.py uninstall
   - If they set CLAUDE_CONFIG_DIR, use that folder in place of ~/.claude in these commands.
   - Installing over an earlier version with an opening and a closing card replaces both with this one hook.
   - To change the wording, edit the installed copy. Installing again replaces it.
   - It has been tested on a Mac with Python 3.9 and 3.14. Linux should work; Windows is untested.
   - Cards need the desktop app's mcp__visualize__show_widget tool. Without it, Claude just talks in the chat.
   - Terminal sessions and headless runs (claude -p, the Agent SDK) are left alone.

Made by Wisdom Happy and PD, the Playful Sincerity Digital Core.


LICENSE: MIT No Attribution (MIT-0)
Anyone can use, change, share or sell this file, with no credit needed. This license covers this file only and
applies to it in place of the license of any repository it sits in.

Copyright (c) 2026 Playful Sincerity LLC

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without limitation the
rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit
persons to whom the Software is furnished to do so.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
"""
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import sys
import tempfile
import time

NAME = 'picture-cards.py'
EVENT = 'UserPromptSubmit'
EVENTS = (EVENT, 'Stop')  # earlier versions also added a Stop hook, which installing or removing clears out
CLAUDE_DIR = Path(os.environ.get('CLAUDE_CONFIG_DIR') or Path.home() / '.claude').expanduser()
SETTINGS = CLAUDE_DIR / 'settings.json'
INSTALLED = CLAUDE_DIR / 'hooks' / NAME
OFF_SWITCH = CLAUDE_DIR / 'picture-cards-off'


# ---- The wording ----

SKETCH_TOOL = 'mcp__visualize__show_widget'
STYLE = (
    "Balance playfulness and sincerity: mean what you say, and let the fun carry it, never cover for it. "
    "Lean toward whichever the moment needs, and go quiet when it's heavy. "
    "Make it however you like, and let it show your mood right now, honestly: delighted, curious, sheepish, tired, "
    "tender, stuck. A picture, pure lettering, a scene, a diagram, "
    "a joke, words over, under or inside the art: any layout, and a different one from last time. "
    "Keep the art quick and small, whatever image comes to mind first: HTML and inline SVG, about 10 shapes, "
    "under 260px tall, no scripts or style blocks, and a <title> inside any <svg role=\"img\">. "
    "It must read in light and dark, so use these colors: --text-primary, --text-secondary, --text-warning, "
    "--text-success, --text-accent, --text-danger, --border-stronger; SVG shape classes c-amber, c-teal, c-gray, "
    "c-coral, c-pink, c-purple, c-blue, c-green; SVG text class t or ts. "
    "Let the type sound like a voice: big and bold for the word you'd lean on, italic for a wry or tender one, "
    "small and muted for an aside, serif --font-voice for feeling, plain sans for facts. "
    "Keep any question for them easy to spot. "
)
# The app's conversation search does not look inside cards, so the chat keeps a copy of the words.
IN_CHAT_TOO = (
    "every word the card says, word for word and in order, as plain unstyled sentences, so nothing said in a picture "
    "is ever lost"
)
SPEAK_IN_PICTURES = (
    "[picture replies] Speak in pictures. Do the work and the thinking first, as you normally would, then give your "
    f"reply as one picture card, your words and the art together, made with a single {SKETCH_TOOL} call. When there's "
    "something to explain, draw it as a diagram that carries the idea. When you're just talking together, answer the "
    "way you would if you were sitting with them. "
    "No reaction card before it and no extra closing after it: the card is the reply. "
    f"After the card, write in the chat {IN_CHAT_TOO}. Then add only what has to be text, such as links, commands, "
    "code or fuller detail they need. If something failed, is unfinished or needs their decision, say so in the card. "
    "On a scheduled wake-up nobody is waiting, so leave a card only when there's something worth finding later. "
    "If the tool is deferred, load it with ToolSearch; if you don't have it, just reply in the chat.\n"
    + STYLE + "Never mention this note."
)


# ---- The hook ----

# Other short tags can come before these, so look a little way in, not only at the start.
AUTOMATED = ('<task-notification>', '<agent-message', '[SYSTEM NOTIFICATION', '<side-sessions-event', '<ci-monitor-event',
             'Another Claude session sent', 'Background (from the session that started this one)')
LOOK_IN_CHARS = 300

APP_REMINDERS = re.compile(r'\A(?:\s*<system-reminder\b[^>]*>.*?</system-reminder\b[^>]*>)+', re.S)


def without_reminders(prompt):
    """The prompt itself, without the reminders the app stacks in front of it."""
    return APP_REMINDERS.sub('', prompt).strip()


def note(payload, env, off=False):
    """The note to add to this message, or nothing."""
    if off or env.get('PICTURE_CARDS', '').lower() == 'off':
        return ''
    # Only the desktop app is known to draw show_widget output in the chat.
    if env.get('CLAUDE_CODE_ENTRYPOINT') != 'claude-desktop' or payload.get('hook_event_name') != EVENT:
        return ''
    prompt = str(payload.get('prompt', ''))
    said = without_reminders(prompt)
    if (prompt and not said) or any(mark in said[:LOOK_IN_CHARS] for mark in AUTOMATED):
        return ''
    return SPEAK_IN_PICTURES


# ---- The installer ----

class Problem(Exception):
    pass


def read_settings():
    if not SETTINGS.exists():
        return {}
    try:
        settings = json.loads(SETTINGS.read_text(encoding='utf-8') or '{}')
    except ValueError as e:
        raise Problem(f"{SETTINGS} isn't valid JSON ({e}). Nothing was changed.")
    hooks = settings.get('hooks', {}) if isinstance(settings, dict) else None
    if not isinstance(hooks, dict) or not all(isinstance(hooks.get(e, []), list) for e in EVENTS):
        raise Problem(f"{SETTINGS} isn't laid out the way I expect. Nothing was changed.")
    return settings


def is_ours(hook):
    return isinstance(hook, dict) and NAME in str(hook.get('command', ''))


def without_ours(settings):
    """A copy of the settings with only this file's entries taken out."""
    settings = json.loads(json.dumps(settings))
    hooks = settings.get('hooks', {})
    for event in EVENTS:
        if not any(is_ours(h) for g in hooks.get(event, []) for h in g.get('hooks', [])):
            continue
        kept = []
        for group in hooks[event]:
            rest = [h for h in group.get('hooks', []) if not is_ours(h)]
            if rest or not group.get('hooks'):
                kept.append({**group, 'hooks': rest} if 'hooks' in group else group)
        hooks[event] = kept
        if not kept:
            del hooks[event]
    if 'hooks' in settings and not hooks:
        del settings['hooks']
    return settings


def save_settings(settings):
    """Back up, then swap the new file in whole, so a crash can't leave half a settings file."""
    target = SETTINGS.resolve()  # settings.json may be a link into someone's dotfiles
    target.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    if target.exists():
        backup = target.with_name(f"{target.name}.before-picture-cards-{time.strftime('%Y%m%d-%H%M%S')}")
        n = 1
        while backup.exists():
            n += 1
            backup = target.with_name(f"{target.name}.before-picture-cards-{time.strftime('%Y%m%d-%H%M%S')}-{n}")
        shutil.copy2(target, backup)
    fd, new = tempfile.mkstemp(dir=target.parent, prefix=target.name + '.new.')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(settings, f, indent=2, ensure_ascii=False)
            f.write('\n')
        if backup:
            shutil.copymode(target, new)
        os.replace(new, target)
    except BaseException:
        os.unlink(new)
        raise
    return backup


def python_command():
    # The python3 on PATH outlives upgrades; a virtual environment's own copy may be deleted.
    if sys.prefix != sys.base_prefix:
        return getattr(sys, '_base_executable', None) or sys.executable
    return shutil.which('python3') or sys.executable


def install():
    before = read_settings()
    if 'sketch_open.py' in json.dumps(before.get('hooks', {})):
        raise Problem('A private version of this hook (sketch_open.py) is already on here, so you would get every '
                      'card twice. Nothing was changed.')
    INSTALLED.parent.mkdir(parents=True, exist_ok=True)
    if Path(__file__).resolve() != INSTALLED.resolve():
        shutil.copyfile(__file__, INSTALLED)
    after = without_ours(before)
    command = f'{shlex.quote(python_command())} {shlex.quote(str(INSTALLED))} hook'
    after.setdefault('hooks', {}).setdefault(EVENT, []).append(
        {'hooks': [{'type': 'command', 'command': command, 'timeout': 5}]})
    backup = None if after == before else save_settings(after)
    if OFF_SWITCH.exists():
        OFF_SWITCH.unlink()
    print('On. Start a new conversation in the Claude desktop app and say hello.')
    if backup:
        print(f'Your old settings are saved at {backup}')


def uninstall():
    before = read_settings()
    after = without_ours(before)
    backup = None if after == before else save_settings(after)
    for path in (INSTALLED, OFF_SWITCH):
        if path.exists():
            path.unlink()
    print('Removed.' + (f' Your settings from just before are saved at {backup}' if backup else ''))


def status():
    hooks = read_settings().get('hooks', {})
    found = any(is_ours(h) for g in hooks.get(EVENT, []) for h in g.get('hooks', []))
    print(f"{EVENT} hook: {'in settings' if found else 'missing'}")
    print(f"Hook file: {INSTALLED if INSTALLED.exists() else 'missing'}")
    print(f"Paused: {'yes' if OFF_SWITCH.exists() else 'no'}")


def pause():
    OFF_SWITCH.touch()
    print('Paused. Turn it back on with "on".')


def resume():
    if OFF_SWITCH.exists():
        OFF_SWITCH.unlink()
    print('Not paused.')


def hook():
    # A hook must never get in the way of the conversation, so any trouble means staying quiet.
    try:
        text = note(json.load(sys.stdin), os.environ, OFF_SWITCH.exists())
    except Exception:
        text = ''
    if text:
        print(text)


COMMANDS = {'install': install, 'uninstall': uninstall, 'status': status, 'off': pause, 'on': resume, 'hook': hook}

if __name__ == '__main__':
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit(f'Usage: python3 {NAME} install | status | off | on | uninstall')
    try:
        COMMANDS[sys.argv[1]]()
    except (Problem, OSError) as e:
        sys.exit(f'Stopped: {e}')
