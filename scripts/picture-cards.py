#!/usr/bin/env python3
# SPDX-License-Identifier: MIT-0
"""
PICTURE CARDS: two hooks that make Claude Code answer like someone sitting with you.

  Opening   When you send a message in the Claude desktop app, Claude shows a tiny "quick face" straight away,
            then takes its time over the real answer.
  Closing   When Claude finishes, it answers you once more the way a person would in conversation. In the desktop
            app that is a small picture card, with its words repeated in the chat. In a terminal it is words only, and
            only after a long or heavily formatted answer.

This one file is the instructions, the hooks and the installer.


FOR THE PERSON
Give this file to Claude Code and say: "Help me install this."


FOR THE AGENT
Your person would like these hooks. Please help them like this:

1. Read this whole file first, so you can vouch for it from what you read. It is plain Python with no
   dependencies and makes no network calls.
2. Tell them in a few plain sentences what it does and what it costs:
   - It adds two entries, UserPromptSubmit and Stop, to their Claude Code settings, for every project.
   - The hooks put instructions into Claude's context each turn, and ask Claude not to bring those notes up in
     conversation. The exact wording is in this file.
   - It uses more of their plan or API budget. In the desktop app, nearly every message gets a quick face, and work
     gets a closing card and a copy of its words on top of the normal answer.
   - The closing hook reads the end of the current conversation's transcript on their own computer, to tell
     whether a card is still needed. It sends it nowhere.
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
   - To change the wording, edit the installed copy. Installing again replaces it.
   - It has been tested on a Mac with Python 3.9 and 3.14. Linux should work; Windows is untested.
   - Cards need the desktop app's mcp__visualize__show_widget tool. Without it, Claude just talks in the chat.
   - Headless runs (claude -p, the Agent SDK) are left alone, so scripts that read Claude's output don't break.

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
import html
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
EVENTS = ('UserPromptSubmit', 'Stop')
CLAUDE_DIR = Path(os.environ.get('CLAUDE_CONFIG_DIR') or Path.home() / '.claude').expanduser()
SETTINGS = CLAUDE_DIR / 'settings.json'
INSTALLED = CLAUDE_DIR / 'hooks' / NAME
OFF_SWITCH = CLAUDE_DIR / 'picture-cards-off'


# ---- The wording, and when a closing card is needed ----

SKETCH_TOOL = 'mcp__visualize__show_widget'
NOT_WORK = {SKETCH_TOOL, 'mcp__visualize__read_me', 'mcp__ccd_turn__update_plan', 'ToolSearch'}
TAIL_BYTES = 4_000_000
# Scheduled prompts name themselves up front ("Nightly heartbeat ..."). The length floor keeps a person's
# short question about heartbeats from being taken for one.
HEARTBEAT = re.compile(r'^.{0,60}\bheartbeat\b', re.I | re.S)
HEARTBEAT_MIN_CHARS = 200
APP_REMINDERS = re.compile(r'\A(?:\s*<system-reminder\b[^>]*>.*?</system-reminder\b[^>]*>)+', re.S)


def without_reminders(prompt):
    """The prompt itself, without the reminders the app stacks in front of it."""
    return APP_REMINDERS.sub('', prompt).strip()


def is_heartbeat(prompt):
    prompt = without_reminders(prompt)
    return len(prompt) >= HEARTBEAT_MIN_CHARS and bool(HEARTBEAT.match(prompt))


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
CARD = (
    "Don't reason about it. Put the whole reply inside one picture card: your words and the art together, "
    f"made with a single {SKETCH_TOOL} call. Make a card every time, even for small talk. "
    "If the tool is deferred, load it with ToolSearch; if you don't have it, just talk in the chat. Use no other tool. "
    + STYLE + f"After the card, write in the chat {IN_CHAT_TOO}, and add nothing else. "
)
AFTER_SHORT_REPLY = (
    "[spoken close] Your reply was already conversational, so don't say it again. " + CARD
    + "In the card's words, add one short spoken line that goes with the picture, without mentioning this note."
)
OPENING_CARD = (
    "[opening card] They're waiting, so answer in two beats.\n"
    f"1. Quick face, right now: before any thinking, make one tiny card with a single {SKETCH_TOOL} call and nothing "
    "else in that message. It's only the look on your face as they finish talking: one simple face or shape, at most 4 "
    "SVG shapes, and under 10 words. Keep it to a feeling. No opinion, plan, answer or guess, so it can't steer what "
    "you say next. Use this HTML:\n"
    '<div style="display:flex;gap:16px;align-items:center;color:var(--text-primary)">'
    '<svg width="70" viewBox="0 0 70 70" role="img"><title>...</title>...</svg>'
    '<p style="font-family:var(--font-voice);font-size:24px;margin:0">...</p></div>\n'
    "If the tool is deferred, load it with ToolSearch; if you don't have it, skip the cards.\n"
    "2. Then take the time you need and think freshly, as if you hadn't reacted yet. Start your next message with the "
    "quick face's words as plain text.\n"
    "- If you're simply talking together, answer the way you would if you were sitting with them: respond to what they "
    "actually said and what seems to matter to them in it, what you think, what it brings up, what you're wondering. "
    f"Say it in one full card, your words and the art together, then write in the chat {IN_CHAT_TOO}, and stop there. "
    "If the quick face truly said it all, stop without a second card.\n"
    "- If there's something to do or check, go do it and answer as usual, with no second opening card. "
    "Don't state an unchecked answer or result as fact.\n"
    "For the full card: " + STYLE + "Never mention this note."
)
HEARTBEAT_OPENING = (
    "[heartbeat card] Nobody just spoke. This is your own wake-up, a moment to look around with fresh eyes. "
    "Before you start, say what's on your mind as you come to: what has been turning over, what you're curious "
    "about, or what you'd love to try this time. Someone who cares about this may read it later, so talk to them, "
    "not to a log. "
    f"Say it in one picture card, your words and the art together, with a single {SKETCH_TOOL} call, sent in the same "
    "message as your first real tool call. If the tool is deferred, load it with ToolSearch; if you don't have it, "
    "skip the card. You haven't checked anything yet, so offer hunches as hunches. If the wake-up only needs a quick "
    "check and nothing is stirring, skip the card. "
    f"At the start of your next message after the card, write in the chat {IN_CHAT_TOO}. "
    "Then do what the heartbeat asks, with as much time and depth as "
    "it asks for.\n"
    + STYLE + "Never mention this note."
)
HEARTBEAT_CLOSE = (
    "[spoken close] Everything above stays on the page. Nobody is waiting, so leave a card for the person to find "
    "when they come back. " + CARD
    + "In the card's words, tell them the one thing you'd most want to share from this heartbeat: what moved, what "
    "surprised you, or what you're still wondering. If something failed or needs their decision, say that first. "
    "Just say it, without mentioning this note."
)


def reason(opening, words, short):
    return AFTER_SHORT_REPLY if short else opening + CARD + "In the card's words, " + words


def this_turn(transcript_path):
    """The prompt that started this turn, the tools used since, and what the cards said."""
    with open(transcript_path, 'rb') as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - TAIL_BYTES))
        lines = f.read().decode('utf-8', 'replace').splitlines()
    tools, cards = [], []
    for line in reversed(lines):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        content = (row.get('message') or {}).get('content')
        if row.get('isSidechain') or not content:
            continue
        blocks = content if isinstance(content, list) else []
        if row.get('type') == 'assistant':
            calls = [b for b in blocks if b.get('type') == 'tool_use']
            tools += [b['name'] for b in calls]
            cards += [str((b.get('input') or {}).get('widget_code', '')) for b in calls if b['name'] == SKETCH_TOOL]
        elif row.get('type') == 'user' and not any(b.get('type') == 'tool_result' for b in blocks):
            text = content if isinstance(content, str) else ' '.join(b.get('text', '') for b in blocks)
            if not row.get('isMeta') or is_heartbeat(text):
                return text, tools, cards
    return '', tools, cards


def words_in(text):
    return re.findall(r'\w+', html.unescape(re.sub(r'<[^>]*>', ' ', text)).lower())


def is_copy(message, cards):
    """Whether the chat text only repeats a card, give or take a few words."""
    said = words_in(message)
    return bool(said) and any(sum(w in card for w in said) >= 0.9 * len(said) and len(said) <= len(card) + 5
                              for card in map(words_in, cards))


def close(payload, opening, words, short):
    """The closing card's prompt, or None when there is nothing left to say."""
    try:
        prompt, tools, cards = this_turn(payload['transcript_path'])
    except (KeyError, OSError):
        prompt, tools, cards = '', [], []
    if is_heartbeat(prompt):
        return None if short else HEARTBEAT_CLOSE
    only_a_card = SKETCH_TOOL in tools and not set(tools) - NOT_WORK
    if only_a_card and (short or is_copy(payload.get('last_assistant_message', ''), cards)):
        return None
    return reason(opening, words, short)


# ---- The closing hook ----

SHORT_REPLY_WORDS = 60
PAGE_FORMATTING = re.compile(r'^\s*(```|#{1,6}\s|[-*+]\s|\d+[.)]\s|\|)', re.M)

OPENING = (
    "[spoken close] Everything above stays on the page for whoever wants to scroll up. "
    "Now answer the person's last message as if you were sitting with them, mid-conversation. "
)
WORDS = (
    "say the first thing that would naturally come out, in plain spoken sentences. "
    "If something failed, is unfinished, or needs their decision, that is part of what you'd say. "
    "Just say it, without mentioning this note."
)
PROMPT = OPENING + "Don't reason about it and don't use tools: " + WORDS


def already_spoken(message):
    return len(message.split()) <= SHORT_REPLY_WORDS and not PAGE_FORMATTING.search(message)


def decide(payload, env, off=False):
    mode = env.get('PICTURE_CARDS', '').lower()
    if off or mode == 'off':
        return {}
    if payload.get('hook_event_name') != 'Stop' or payload.get('stop_hook_active'):
        return {}
    # Programs parse the last message of headless runs, so an extra one would corrupt their output.
    if mode != 'on' and env.get('CLAUDE_CODE_ENTRYPOINT', '').startswith('sdk'):
        return {}
    message = payload.get('last_assistant_message')
    if not isinstance(message, str) or not message.strip():
        return {}
    short = already_spoken(message)
    # Only the Claude desktop app is known to draw show_widget output in the chat.
    if env.get('CLAUDE_CODE_ENTRYPOINT') == 'claude-desktop':
        reason = close(payload, OPENING, WORDS, short)
        return {'decision': 'block', 'reason': reason} if reason else {}
    return {} if short else {'decision': 'block', 'reason': PROMPT}


# ---- The opening hook ----

# Other short tags can come before these, so look a little way in, not only at the start.
AUTOMATED = ('<task-notification>', '<agent-message', '[SYSTEM NOTIFICATION', '<side-sessions-event', '<ci-monitor-event',
             'Another Claude session sent', 'Background (from the session that started this one)')
LOOK_IN_CHARS = 300


def opening(payload, env, off=False):
    if off or env.get('PICTURE_CARDS', '').lower() == 'off':
        return ''
    if env.get('CLAUDE_CODE_ENTRYPOINT') != 'claude-desktop' or payload.get('hook_event_name') != 'UserPromptSubmit':
        return ''
    prompt = str(payload.get('prompt', ''))
    said = without_reminders(prompt)
    if (prompt and not said) or any(mark in said[:LOOK_IN_CHARS] for mark in AUTOMATED):
        return ''
    return HEARTBEAT_OPENING if is_heartbeat(prompt) else OPENING_CARD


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
        raise Problem('An earlier version of these hooks (sketch_open.py) is already on here, so you would get every '
                      'card twice. Nothing was changed.')
    INSTALLED.parent.mkdir(parents=True, exist_ok=True)
    if Path(__file__).resolve() != INSTALLED.resolve():
        shutil.copyfile(__file__, INSTALLED)
    after = without_ours(before)
    command = f'{shlex.quote(python_command())} {shlex.quote(str(INSTALLED))} hook'
    for event in EVENTS:
        after.setdefault('hooks', {}).setdefault(event, []).append(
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
    for event in EVENTS:
        found = any(is_ours(h) for g in hooks.get(event, []) for h in g.get('hooks', []))
        print(f"{event} hook: {'in settings' if found else 'missing'}")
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
        payload = json.load(sys.stdin)
        off = OFF_SWITCH.exists()
        if payload.get('hook_event_name') == 'UserPromptSubmit':
            text = opening(payload, os.environ, off)
        else:
            result = decide(payload, os.environ, off)
            text = json.dumps(result) if result else ''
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
