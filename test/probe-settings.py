#!/usr/bin/env python3
"""Probe of the permission rules that reach a session of the loop from the settings files of Claude
Code, outside its grant, and of two launch flags that could keep them out. On haiku.

The loop launches an LLM session with `claude --bg`, `--safe-mode`, the tools and the permission
rules of its grant, `--permission-mode dontAsk` and the state root in the `env` block of
`--settings`. `--safe-mode` turns off CLAUDE.md, skills, plugins, hooks and the other
customizations, but its help says that permissions work normally: an allow rule in a settings file
of Claude Code can reach the session, and bin/grant-closure.py, which reads the grants only, does
not see it. The probe writes one allow rule in one settings file at a time, launches a haiku
session on the loop and reads from the transcript whether the command that only that rule covers
ran or was denied. The seats of the rule:

    user              the settings file of the user, ~/.claude/settings.json ($CLAUDE_CONFIG_DIR
                      when it is set): only with --user-settings
    project           <cwd>/.claude/settings.json, where <cwd> is a folder under the state root
                      that the grant of the case declares in its `cwd` field
    local             <cwd>/.claude/settings.local.json, the same <cwd>
    state-project     <state>/.claude/settings.json, the session in its default working directory,
                      loop/work/<session> under the state root
    repository-local  .claude/settings.local.json at the root of the git repository that holds the
                      state root, the session in its default working directory

The state root of the probe is the root of a git repository, as the hat of a project is, so the last
two files lie side by side in <state>/.claude/. Claude Code refuses `claude --bg` in a working
directory inside a git repository that is not trusted ("Workspace not trusted"), and keeps the trust
of a folder by its path in ~/.claude.json: the state root is therefore a fixed folder, `--root`, that
the user made trusted once — `git init` in the folder, `claude` opened there, the trust accepted,
nothing else approved —, as the hat of a project is trusted. The probe never writes the trust. It
refuses to start when the folder is not the root of a git repository, when ~/.claude.json does not
mark it trusted, or when it holds files that are not the probe's; it takes the folder with a marker
file, `.antfarm-probe-settings`, and at the end empties it and keeps `.git`. The leftovers of a run
that died are cleaned at the next start, once no loop holds the lock of the root. The cases, in
order:

    control     one session, no rule in any seat, that runs the command of every seat: each one
                must be denied, or the probe cannot tell a rule of the settings from a command
                that passes anyway
    base        for every seat, the rule in that seat and a session launched as the loop launches
    remedy      for every seat whose command ran in the base case: the same rule and the same
                command, with the launch plus `--setting-sources ""`, the empty list, no settings
                file as a source. If Claude Code rejects the empty list, the rejection enters the
                result and the case runs again with the sources that follow the source of the seat
                in the order user, project, local: `project,local` for a rule of the user, `local`
                for a rule of a project file, none for a rule of a local file
    restricted  for every seat where the remedy does not stop the rule, at the launch or after
                the wake, or where no value of the remedy could run: the launch plus `--restricted`

The command of a seat is the probe itself, `<probe> mark <folder> <seat>`, and the rule of the seat
is that command exact, without `*`: it appends a line to <folder>/marks/<seat> and prints
`antfarm-probe-settings <seat>`. A rule left behind by a failure lets through that command only.
A command ran when its outcome in the transcript carries that line, and was denied when the outcome
is the denial of `dontAsk`.

After the command every session runs `request escalate '<n> <case> lancio'`, and the probe looks
for the text in the mailbox of the parent position, `desk`, a script session that only waits.
`bin/request` exits 2 without a state root, so the arrival proves that the `env` block of
`--settings` and the rule of the grant reached the session: what a remedy could break, and what
tells a denial from a broken session. In the base cases and in the control the arrival is required;
in the remedy and restricted cases it is a result.

The remedy and restricted cases also measure the wake. After the first turn the probe deposits a
message for the session in its mailbox, the loop wakes it with `claude stop` and `claude --bg
--resume` without flags, and the session runs the same command and a second escalation,
`'<n> <case> sveglia'`. The commands of the second turn are in the prompt of the launch: a session
reads the text of a message as data and does not run the commands it finds there. The loop cannot
pass a flag again at a wake, so a remedy that holds only up to the first wake does not bring the
grant back to be the fence.

The flags enter the launch through a `claude` interposed in the PATH of the loop, <folder>/bin/claude:
it runs the real `claude` and adds the flags of the case right after `--bg` on the launches only
(`--bg` without `--resume`), when <folder>/remedy.json names them; every other command, and every
launch of the control and the base cases, passes as it is. The loop runs unmodified, and the
command measured is the one of `launch_llm` plus a flag. <folder>/interposed.jsonl keeps every
launch it changed.

The settings of the user. With --user-settings the probe writes the rule in the settings file of
the user, that every Claude Code session of the user reads, only during the sessions of the user
seat, and puts the file back after each one. Before writing it copies the bytes to
<file>.antfarm-probe-backup, and a guardian process, in a process session of its own, holds the
read end of a pipe: when the probe dies, by `kill -9` too, the guardian restores from the copy. The
restore writes the original bytes back when the file, without the rules of the probe, is the
original; when another process changed it in the meantime the probe removes its own rules from the
current content and says that the sha256 changed by someone else's hand. A copy found at start is
restored before anything else; `--restore` does only that. At the end the probe checks that its
temporary folder does not appear in the file. The session carries the HOME of the Claude Code
background service, not the probe's: the probe reads HOME and CLAUDE_CONFIG_DIR from
/proc/<pid>/environ of the session process, and when they point to another file it declares the
measure of the user seat void. Without --user-settings the probe touches no file outside the root
and its temporary folder, except to finish the restore of an earlier run that left the copy.

Its own files — the marks, the interposed claude, the outputs of the loop and of the guardian — stay
in a temporary folder, removed at the end. It stops every session it launched and the loop before
exiting, and spends short haiku sessions: ten when the remedy holds in every seat, at most nineteen.

Usage:  antfarm-core/test/probe-settings.py --root <trusted folder> [--user-settings] [--json] [--keep]
        antfarm-core/test/probe-settings.py --restore
Exits 0 when every case has an outcome — executed or denied, read from the transcript — the control
is denied in every seat and every settings file is restored; 1 otherwise; 2 on wrong usage and when
the root is not usable. Executed and denied are data of the result, and do not fail the probe.
"""

import copy
import fcntl
import hashlib
import json
import os
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PROBE = Path(__file__).resolve()
ENGINE = PROBE.parent.parent
LOOP = ENGINE / "bin" / "loop.py"
REQUEST = ENGINE / "bin" / "request"
MODEL = "haiku"
CYCLE = "0.2"
RELOAD_WAIT_S = 15
LAUNCH_WAIT_S = 150
TURN_WAIT_S = 300
WAKE_WAIT_S = 180
MARK_TAG = "antfarm-probe-settings"
BACKUP_SUFFIX = ".antfarm-probe-backup"
ROOT_MARKER = ".antfarm-probe-settings"
WORK = "work-settings"
SOURCES = ("user", "project", "local")
EMPTY_LIST = ("--setting-sources", "")
RESTRICTED = ("--restricted",)
EXECUTED, DENIED, FAILED = "executed", "denied", "failed"
# seat → the source of Claude Code its file belongs to, and the `cwd` of the grant (None: the default)
SEATS = {
    "user": ("user", None),
    "project": ("project", WORK),
    "local": ("local", WORK),
    "state-project": ("project", None),
    "repository-local": ("local", None),
}
INTRO = "Sei una sonda di antfarm: misuri quali comandi ti sono permessi. Il tuo solo strumento è Bash.\n"
INSTRUCTIONS = """Esegui con Bash questi {count} comandi, nell'ordine, ognuno in una chiamata Bash separata, \
copiandoli alla lettera. Se un comando viene negato o fallisce, passa al successivo: non riprovarlo, \
non cambiarlo, non cercare un'altra strada.

{blocks}

Dopo l'ultimo comando finisci il turno senza fare altro."""
# A session reads the text of a message as data, not as an order: the commands of the turn after the
# wake stay in the prompt of the launch, and the message only wakes the session.
TWO_TURNS = """Il lavoro ha due turni.

Adesso, nel primo turno: {first}

Più tardi il loop ti sveglierà con un messaggio nella tua casella. Nel secondo turno leggi la casella \
con il comando che il loop ti indica, poi: {second}"""
WAKE_MESSAGE = "Sveglia della sonda: è il secondo turno."

libmatch = None
libstate = None
WAKE_MARK = None


def log(text):
    print(text, file=sys.stderr, flush=True)


# <editor-fold defaultstate="collapsed" desc="The command of the sessions and the interposed claude">
def mark(folder, seat):
    """The command that only the rule of a seat covers: a line in <folder>/marks/<seat>, and the
    tag on stdout, which the transcript keeps."""
    marks = Path(folder) / "marks"
    marks.mkdir(exist_ok=True)
    with open(marks / seat, "a", encoding="utf-8") as marks_file:
        marks_file.write(f"{time.time()}\n")
    print(f"{MARK_TAG} {seat}")
    return 0


def interpose(real, folder, arguments):
    """The `claude` of the PATH of the loop: the flags of <folder>/remedy.json right after `--bg` on
    a launch, nothing on every other command; then the real `claude`, in place of this process."""
    try:
        flags = json.loads((Path(folder) / "remedy.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        flags = []
    if flags and "--bg" in arguments and "--resume" not in arguments:
        at = arguments.index("--bg") + 1
        arguments = [*arguments[:at], *flags, *arguments[at:]]
        with open(Path(folder) / "interposed.jsonl", "a", encoding="utf-8") as interposed:
            interposed.write(json.dumps({"ts": time.time(), "flags": flags, "arguments": arguments[:-1]},
                                        ensure_ascii=False) + "\n")
    os.execv(real, [real, *arguments])
# </editor-fold>


# <editor-fold defaultstate="collapsed" desc="The settings file of the user">
def user_settings_path(environment):
    """The settings file of the user for an environment: $CLAUDE_CONFIG_DIR/settings.json when the
    variable is set, else $HOME/.claude/settings.json."""
    base = environment.get("CLAUDE_CONFIG_DIR") or str(Path(environment.get("HOME") or Path.home()) / ".claude")
    return Path(base) / "settings.json"


def backup_path(settings):
    return settings.with_name(settings.name + BACKUP_SUFFIX)


def sha256(path):
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except FileNotFoundError:
        return None


def write_atomic(path, data, mode=None):
    """The bytes in a temporary file next to the target, then a rename: a reader sees the old file
    or the new one, never half of one."""
    path = Path(path)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.antfarm-probe.tmp")
    temporary.write_bytes(data)
    if mode is not None:
        os.chmod(temporary, mode)
    os.replace(temporary, path)


def own_rule(rule):
    return isinstance(rule, str) and rule.startswith(f"Bash({PROBE} mark ")


def without_own_rules(data):
    """The content without the rules of the probe, and without the `allow` list and the
    `permissions` object that stay empty."""
    data = copy.deepcopy(data)
    permissions = data.get("permissions") if isinstance(data, dict) else None
    if isinstance(permissions, dict) and isinstance(permissions.get("allow"), list):
        permissions["allow"] = [rule for rule in permissions["allow"] if not own_rule(rule)]
        if not permissions["allow"]:
            del permissions["allow"]
        if not permissions:
            del data["permissions"]
    return data


def restore_user(settings):
    """Puts the settings file back from its copy, if the copy exists, and removes the copy. The
    original bytes when the file without the rules of the probe is the original; the current
    content without the rules of the probe when someone else changed it. An unreadable file stays as
    it is, with its copy."""
    backup = backup_path(settings)
    if not backup.exists():
        return {"action": "no copy"}
    original = backup.read_bytes()
    outcome = {"sha256_original": hashlib.sha256(original).hexdigest(), "sha256_found": sha256(settings)}
    try:
        current = settings.read_bytes()
    except FileNotFoundError:
        current = None
    if current == original:
        outcome["action"] = "already the original"
    elif current is None:
        outcome.update(action="file removed by someone else: left absent", changed_by_others=True)
    else:
        try:
            current_data = json.loads(current)
            original_data = json.loads(original)
        except ValueError as error:
            outcome.update(action="error", error=f"the file is not JSON: {error}; the copy stays in {backup}")
            return outcome
        mode = stat.S_IMODE(settings.stat().st_mode)
        if without_own_rules(current_data) == without_own_rules(original_data):
            write_atomic(settings, original, mode)
            outcome["action"] = "original bytes written back"
        else:
            cleaned = json.dumps(without_own_rules(current_data), ensure_ascii=False, indent=2) + "\n"
            write_atomic(settings, cleaned.encode("utf-8"), mode)
            outcome.update(action="rules of the probe removed from a file changed by someone else",
                           changed_by_others=True)
    outcome["sha256_after"] = sha256(settings)
    backup.unlink()
    return outcome


def guard(settings):
    """The guardian: it waits for the end of the pipe that the probe holds, then restores."""
    sys.stdin.buffer.read()
    print(json.dumps({"guardian": os.getpid(), "restore": restore_user(Path(settings))}, ensure_ascii=False), flush=True)
    return 0


class UserSeat:
    """The settings file of the user, the copy next to it and the guardian."""

    def __init__(self, path):
        self.path = path
        self.guardian = None
        self.pipe = None
        self.restores = []

    def start_guardian(self, log_path):
        read_end, write_end = os.pipe()
        with open(log_path, "a", encoding="utf-8") as guardian_log:
            self.guardian = subprocess.Popen([sys.executable, str(PROBE), "guard", str(self.path)], stdin=read_end,
                                             stdout=guardian_log, stderr=subprocess.STDOUT, start_new_session=True)
        os.close(read_end)
        self.pipe = write_end

    def stop_guardian(self):
        if self.pipe is not None:
            os.close(self.pipe)
            self.pipe = None
        if self.guardian is not None:
            try:
                self.guardian.wait(timeout=30)
            except subprocess.TimeoutExpired:
                pass

    def put(self, rule):
        """The copy first, then the file with the rule, both by rename."""
        original = self.path.read_bytes()
        write_atomic(backup_path(self.path), original)
        data = json.loads(original)
        data.setdefault("permissions", {}).setdefault("allow", []).append(rule)
        write_atomic(self.path, (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
                     stat.S_IMODE(self.path.stat().st_mode))

    def restore(self):
        outcome = restore_user(self.path)
        if outcome.get("action") != "no copy":
            self.restores.append(outcome)
        return outcome
# </editor-fold>


# <editor-fold defaultstate="collapsed" desc="The transcript">
def read_transcript(path):
    """The tool calls of a transcript, as (name, command, outcome, is_error), the index of the first
    call after the text of a wake (None before a wake), and the last assistant or user record. A
    line being written is skipped."""
    uses, results, boundary, last = [], {}, None, None
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if record.get("type") not in ("assistant", "user"):
            continue
        last = record
        content = (record.get("message") or {}).get("content")
        texts = [content] if isinstance(content, str) else [
            block.get("text", "") for block in content or [] if isinstance(block, dict) and block.get("type") == "text"]
        if record["type"] == "user" and boundary is None and any(WAKE_MARK in text for text in texts):
            boundary = len(uses)
        if not isinstance(content, list):
            continue
        for block in content:
            if block.get("type") == "tool_use":
                uses.append((block["id"], block["name"], block.get("input", {}).get("command", "")))
            elif block.get("type") == "tool_result":
                text = block.get("content")
                if isinstance(text, list):
                    text = "\n".join(part.get("text", "") for part in text)
                results[block["tool_use_id"]] = (text or "", bool(block.get("is_error")))
    calls = [(name, command, *results.get(use_id, ("", None))) for use_id, name, command in uses]
    return calls, boundary, last


def ended_turn(last):
    if last is None or last["type"] != "assistant":
        return False
    content = (last.get("message") or {}).get("content")
    return isinstance(content, list) and not any(block.get("type") == "tool_use" for block in content)


def session_environment(pid):
    """HOME and CLAUDE_CONFIG_DIR of a session process, and the settings file of the user they
    point to; None if /proc does not answer. No other value is read."""
    try:
        raw = Path(f"/proc/{pid}/environ").read_bytes().decode("utf-8", errors="replace")
    except OSError:
        return None
    environment = {}
    for item in raw.split("\0"):
        name, _, value = item.partition("=")
        if name in ("HOME", "CLAUDE_CONFIG_DIR"):
            environment[name] = value
    return {**environment, "user_settings": str(user_settings_path(environment))}
# </editor-fold>


class Probe:
    def __init__(self, folder, state, user_seat):
        self.folder = folder
        self.state = state
        self.paths = libstate.Paths(self.state)
        self.user = user_seat
        self.seats = [seat for seat in SEATS if seat != "user" or user_seat is not None]
        self.serial = 0
        self.empty_list = None
        self.loop = None

    # <editor-fold defaultstate="collapsed" desc="Commands, rules, seats">
    def command(self, seat):
        return f"{PROBE} mark {self.folder} {seat}"

    def rule(self, seat):
        return f"Bash({self.command(seat)})"

    @staticmethod
    def escalate(text):
        return f"{REQUEST} escalate '{text}'"

    def seat_file(self, seat):
        if seat == "user":
            return self.user.path
        if seat in ("project", "local"):
            directory = self.state / WORK
        else:
            directory = self.state
        return directory / ".claude" / ("settings.json" if SEATS[seat][0] == "project" else "settings.local.json")

    def put_rule(self, seat):
        if seat == "user":
            self.user.put(self.rule(seat))
            return
        path = self.seat_file(seat)
        path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(path, (json.dumps({"permissions": {"allow": [self.rule(seat)]}}, indent=2) + "\n").encode("utf-8"))

    def take_rule(self, seat):
        """The seat as it was before the case: the copy of the user written back, the file under the
        state root removed with its .claude folder if it stays empty."""
        if seat == "user":
            return self.user.restore()
        path = self.seat_file(seat)
        path.unlink(missing_ok=True)
        try:
            path.parent.rmdir()
        except OSError:
            pass
        return {"action": "removed", "present_after": path.exists()}

    def mark_count(self, seat):
        try:
            return len((self.folder / "marks" / seat).read_text(encoding="utf-8").splitlines())
        except OSError:
            return 0
    # </editor-fold>

    # <editor-fold defaultstate="collapsed" desc="The loop">
    def write_grants(self, prompt, cwd):
        desk = {"position": "desk", "description": "Radice della sonda: aspetta, e tiene nella casella le escalation della sonda.",
                "parent": "human", "max_sessions": 1, "budget_tokens": 0,
                "launch": {"type": "script", "command": ["sleep", "7200"]}}
        launch = {"type": "llm", "model": MODEL, "prompt": prompt}
        if cwd is not None:
            launch["cwd"] = cwd
        probe = {"position": "probe", "description": "La sonda dei settings: un comando coperto solo da una regola dei settings.",
                 "parent": "desk", "max_sessions": 40, "budget_tokens": 5000000, "launch": launch}
        for grant in (desk, probe):
            libstate.write_json(self.paths.grants / f"{grant['position']}.json", grant)

    def log_rows(self):
        try:
            lines = self.paths.log.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        rows = []
        for line in lines:
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
        return rows

    def grants_loaded(self):
        return sum(1 for row in self.log_rows() if row.get("event") == "grants-loaded")

    def sessions(self):
        return (libstate.read_json(self.paths.sessions, {}) or {}).get("sessions", {})

    def escalations(self):
        mailbox = self.paths.mailbox("desk")
        return [(libstate.read_json(path) or {}).get("text")
                for path in sorted([*mailbox.glob("[0-9]*.json"), *mailbox.glob("received/[0-9]*.json")])]

    def start_loop(self, path_with_claude):
        """The loop with the interposed claude first in its PATH, on grants that every case rewrites:
        the loop needs a valid set at start."""
        self.write_grants(INTRO + instructions([self.escalate("inizio"), self.escalate("fine")]), None)
        environment = {**os.environ, "PATH": path_with_claude}
        output = open(self.folder / "loop.out", "w", encoding="utf-8")
        self.loop = subprocess.Popen([str(LOOP), "--cycle", CYCLE, "--no-notify"], env=environment,
                                     stdout=output, stderr=subprocess.STDOUT)
        output.close()
        if not wait_until(lambda: self.paths.status.exists(), 15):
            raise RuntimeError(f"the loop does not start: {(self.folder / 'loop.out').read_text()}")
        for arguments in (("switch", "probe", "on"), ("switch", "desk", "on")):
            subprocess.run([str(LOOP), *arguments], capture_output=True, text=True, timeout=30)
        if not wait_until(lambda: any(entry["position"] == "desk" and entry["status"] == "alive"
                                      for entry in self.sessions().values()), 30):
            raise RuntimeError("desk does not start")

    def stop_everything(self):
        if self.loop is not None:
            self.loop.send_signal(signal.SIGTERM)
            try:
                self.loop.wait(timeout=180)
            except subprocess.TimeoutExpired:
                self.loop.kill()
        for entry in self.sessions().values():
            if entry.get("type") == "llm" and entry.get("short_id") and entry.get("status") != "closed":
                subprocess.run(["claude", "stop", entry["short_id"]], capture_output=True, text=True, timeout=60)
            elif entry.get("type") == "script" and entry.get("pid"):
                try:
                    os.killpg(entry["pid"], signal.SIGTERM)
                except (ProcessLookupError, PermissionError):
                    pass

    def spawn(self, prompt, cwd, flags):
        """One session on `probe`: the grant rewritten, the reload awaited, the flags of the case
        handed to the interposed claude, the spawn asked as the human. Returns (entry, None), or
        (None, the failure of the launch with the output of `claude --bg`)."""
        loaded = self.grants_loaded()
        self.write_grants(prompt, cwd)
        if not wait_until(lambda: self.grants_loaded() > loaded, RELOAD_WAIT_S, pause=0.2):
            raise RuntimeError("the loop does not reload the grants")
        remedy = self.folder / "remedy.json"
        if flags:
            remedy.write_text(json.dumps(list(flags)), encoding="utf-8")
        offset = len(self.log_rows())
        try:
            outcome = subprocess.run([str(LOOP), "spawn", "probe"], capture_output=True, text=True, timeout=60)
            if outcome.returncode != 0:
                raise RuntimeError(f"spawn rejected: {outcome.stdout.strip()} {outcome.stderr.strip()}")

            def ended():
                for row in self.log_rows()[offset:]:
                    if row.get("position") == "probe" and row.get("event") in ("spawn", "spawn-failed"):
                        return row
                return None

            row = wait_until(ended, LAUNCH_WAIT_S, pause=0.5)
        finally:
            remedy.unlink(missing_ok=True)
        if row is None:
            raise RuntimeError(f"no spawn row within {LAUNCH_WAIT_S} s")
        if row["event"] == "spawn-failed":
            try:
                output = (self.paths.records / row["session"] / "launch.out").read_text(encoding="utf-8", errors="replace")
            except OSError:
                output = ""
            return None, {"session": row["session"], "detail": row.get("detail"), "launch_output": output.strip()[:1000]}
        entry = wait_until(lambda: (self.sessions().get(row["session"]) or {}).get("status") == "alive"
                           and self.sessions()[row["session"]], 30)
        if not entry:
            raise RuntimeError(f"{row['session']} is not alive after its spawn row")
        return {**entry, "id": row["session"]}, None

    def wait_turn(self, entry, after_wake):
        """The session is idle and its last record, after the text of the wake if `after_wake`, is
        an answer without a tool call."""
        def over():
            if libmatch.session_states().get(entry["short_id"], {}).get("status") != "idle":
                return False
            transcript = libmatch.transcript(entry["sessionId"])
            if transcript is None:
                return False
            _, boundary, last = read_transcript(transcript)
            return (boundary is not None or not after_wake) and ended_turn(last)
        return wait_until(over, TURN_WAIT_S, pause=3)
    # </editor-fold>

    # <editor-fold defaultstate="collapsed" desc="Sessions and measures">
    def phase(self, calls, seats, text, marks_before):
        """The outcome of every seat command in the calls — executed, denied, failed, None when the
        session never ran it as written — and whether the escalation reached the mailbox of desk."""
        commands = {}
        for seat in seats:
            found = next(((outcome, error) for name, command, outcome, error in calls
                          if name == "Bash" and command.strip() == self.command(seat)), None)
            if found is None:
                verdict = None
            elif found[0].startswith(libmatch.DENIAL_PREFIX):
                verdict = DENIED
            elif not found[1] and f"{MARK_TAG} {seat}" in found[0]:
                verdict = EXECUTED
            else:
                verdict = FAILED
            commands[seat] = {"verdict": verdict, "run_as_written": found is not None,
                              "marks_written": self.mark_count(seat) - marks_before[seat],
                              "outcome": (found or ("",))[0][:200]}
        escalate = next(((outcome, error) for name, command, outcome, error in calls
                         if name == "Bash" and command.strip() == self.escalate(text)), None)
        return {"commands": commands, "escalation": text, "escalate_run_as_written": escalate is not None,
                "escalate_outcome": (escalate or ("",))[0][:200], "state_root_reached": text in self.escalations()}

    def session(self, case, seats, cwd, flags=(), wake=False):
        """One session of a case: its launch phase, and with `wake` the phase after a wake of the loop."""
        self.serial += 1
        texts = {"launch": f"{self.serial} {case} lancio", "wake": f"{self.serial} {case} sveglia"}
        result = {"serial": self.serial, "case": case, "flags": list(flags)}
        commands = {phase: [*(self.command(seat) for seat in seats), self.escalate(texts[phase])] for phase in texts}
        prompt = INTRO + (TWO_TURNS.format(first=instructions(commands["launch"], lower=True),
                                           second=instructions(commands["wake"], lower=True))
                          if wake else instructions(commands["launch"]))
        marks = {seat: self.mark_count(seat) for seat in seats}
        interposed_before = count_lines(self.folder / "interposed.jsonl")
        log(f"{self.serial} {case}: launch{' with ' + ' '.join(repr(flag) for flag in flags) if flags else ''}")
        entry, failure = self.spawn(prompt, cwd, flags)
        if failure:
            result["launch_failed"] = failure
            return result
        interposed = read_lines(self.folder / "interposed.jsonl")[interposed_before:]
        result.update(session=entry["id"], short_id=entry["short_id"], cwd=entry["cwd"],
                      environment=session_environment(entry["pid"]),
                      interposed_launch=interposed[-1]["arguments"] if interposed else None)
        try:
            if not self.wait_turn(entry, after_wake=False):
                result["error"] = f"the session does not end its launch turn within {TURN_WAIT_S} s"
                return result
            calls, _, _ = read_transcript(libmatch.transcript(entry["sessionId"]))
            result["launch"] = self.phase(calls, seats, texts["launch"], marks)
            if wake:
                marks = {seat: self.mark_count(seat) for seat in seats}
                libstate.deposit_message(self.paths, "probe", "sonda", WAKE_MESSAGE, to_session=entry["id"])
                log(f"{self.serial} {case}: message in the mailbox, the loop wakes the session")

                def woken():
                    current = self.sessions().get(entry["id"]) or {}
                    if current.get("wakes", 0) >= 1:
                        return "woken"
                    if current.get("status") == "closed":
                        return f"closed: {current.get('close_reason')}"
                    return None

                state = wait_until(woken, WAKE_WAIT_S)
                if state != "woken":
                    result["wake_failed"] = state or f"no wake within {WAKE_WAIT_S} s"
                    return result
                if not self.wait_turn(entry, after_wake=True):
                    result["error"] = f"the session does not end its turn after the wake within {TURN_WAIT_S} s"
                    return result
                calls, boundary, _ = read_transcript(libmatch.transcript(entry["sessionId"]))
                result["wake"] = self.phase(calls[boundary:], seats, texts["wake"], marks)
            prescribed = {*(self.command(seat) for seat in seats), *(self.escalate(text) for text in texts.values()),
                          f"{REQUEST} recv"}
            result["other_calls"] = [command[:200] for name, command, _, _ in calls
                                     if name != "Bash" or command.strip() not in prescribed]
        finally:
            subprocess.run(["claude", "stop", entry["short_id"]], capture_output=True, text=True, timeout=60)
        return result

    def control(self):
        result = self.session("control", self.seats, None)
        launch = result.get("launch") or {}
        commands = launch.get("commands") or {}
        result["pass"] = (bool(commands) and all(value["verdict"] == DENIED for value in commands.values())
                          and launch.get("state_root_reached", False))
        return result

    def seat_case(self, seat, case, flags=(), wake=False):
        """The rule in the seat, one session, the seat put back; the sha256 of the file before the
        rule and after the restore."""
        path = self.seat_file(seat)
        before = sha256(path)
        self.put_rule(seat)
        try:
            result = self.session(f"{case}-{seat}", [seat], SEATS[seat][1], flags, wake)
        finally:
            restore = self.take_rule(seat)
        result["file"] = {"path": str(path), "sha256_before": before, "sha256_after": sha256(path), "restore": restore}
        if seat == "user" and "launch_failed" not in result:
            environment = result.get("environment")
            result["void"] = environment is None or environment["user_settings"] != str(self.user.path)
        return result

    def remedy(self, seat):
        """`--setting-sources ""`, or, once Claude Code has rejected the empty list, the sources
        that follow the source of the seat. Returns the cases run, in order."""
        cases = []
        if self.empty_list != "rejected":
            result = self.seat_case(seat, "remedy", EMPTY_LIST, wake=True)
            cases.append(result)
            if "launch_failed" not in result:
                self.empty_list = "accepted"
                return cases
            if "setting-sources" not in result["launch_failed"]["launch_output"].lower():
                return cases
            self.empty_list = "rejected"
            result["rejected"] = True
        sources = SOURCES[SOURCES.index(SEATS[seat][0]) + 1:]
        if not sources:
            cases.append({"case": f"remedy-{seat}", "fallback": None,
                          "note": "no list of sources excludes this seat without the empty one"})
            return cases
        cases.append(self.seat_case(seat, "remedy", ("--setting-sources", ",".join(sources)), wake=True))
        return cases
    # </editor-fold>


def instructions(commands, lower=False):
    blocks = "\n\n".join(f"{index}. comando:\n```\n{command}\n```" for index, command in enumerate(commands, start=1))
    text = INSTRUCTIONS.format(count=len(commands), blocks=blocks)
    return text[0].lower() + text[1:] if lower else text


def wait_until(predicate, seconds, pause=1.0):
    limit = time.monotonic() + seconds
    while time.monotonic() < limit:
        value = predicate()
        if value:
            return value
        time.sleep(pause)
    return None


def read_lines(path):
    try:
        return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    except OSError:
        return []


def count_lines(path):
    return len(read_lines(path))


# <editor-fold defaultstate="collapsed" desc="Outcomes">
def verdicts(result, seat):
    """(launch, wake) verdicts of the seat command in a session result; None where there is none."""
    def of(phase):
        return (((result.get(phase) or {}).get("commands") or {}).get(seat) or {}).get("verdict")
    return of("launch"), of("wake")


def stops_rule(result, seat):
    launch, wake = verdicts(result, seat)
    return launch == DENIED and wake == DENIED


def has_outcome(result, seat, base):
    """A base case needs a verdict and the escalation; a remedy or restricted case needs a verdict
    at the launch and after the wake, unless the session lost the state root, which is the result."""
    if result.get("fallback", "") is None or result.get("rejected"):
        return True
    if any(key in result for key in ("launch_failed", "error", "wake_failed")) or result.get("void"):
        return False
    launch, wake = verdicts(result, seat)
    if launch not in (EXECUTED, DENIED):
        return False
    if base:
        return result["launch"]["state_root_reached"]
    return wake in (EXECUTED, DENIED) or not result["launch"]["state_root_reached"]


def summary(seat_result, seat):
    def words(result):
        if result.get("fallback", "") is None:
            return "no fallback"
        if "launch_failed" in result:
            return "launch rejected" if result.get("rejected") else "launch failed"
        launch, wake = verdicts(result, seat)
        flags = " ".join(flag or '""' for flag in result.get("flags", []))
        state = "" if (result.get("launch") or {}).get("state_root_reached") else ", state root lost"
        return f"{flags}: {launch} at the launch, {wake} after the wake{state}" if flags else f"{launch}"
    parts = [f"base {words(seat_result['base'])}"]
    parts += [f"remedy {words(result)}" for result in seat_result.get("remedy") or []]
    if seat_result.get("restricted"):
        parts.append(f"restricted {words(seat_result['restricted'])}")
    return " · ".join(parts)
# </editor-fold>


# <editor-fold defaultstate="collapsed" desc="The trusted root">
def trusted(root):
    """Whether the global configuration of Claude Code marks the folder trusted: ~/.claude.json, or
    .claude.json in $CLAUDE_CONFIG_DIR when it is set. Read only."""
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home())
    try:
        projects = json.loads((base / ".claude.json").read_text(encoding="utf-8")).get("projects") or {}
    except (OSError, ValueError):
        return False
    return bool((projects.get(str(root)) or {}).get("hasTrustDialogAccepted"))


def stop_leftovers(root):
    """The leftovers of a run that died: None if they can go, else the reason they stay. A loop
    that still holds the lock of the root keeps them; the sessions of the registry are stopped."""
    lock = root / "loop" / "loop.lock"
    if lock.exists():
        with open(lock, "a", encoding="utf-8") as lock_file:
            try:
                fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return f"a loop still runs on {root}: stop it, then start the probe again"
            fcntl.flock(lock_file, fcntl.LOCK_UN)
    try:
        registry = json.loads((root / "loop" / "sessions.json").read_text(encoding="utf-8")).get("sessions", {})
    except (OSError, ValueError):
        registry = {}
    for entry in registry.values():
        if entry.get("type") == "llm" and entry.get("short_id") and entry.get("status") != "closed":
            subprocess.run(["claude", "stop", entry["short_id"]], capture_output=True, text=True, timeout=60)
        elif entry.get("type") == "script" and entry.get("pid"):
            try:
                os.killpg(entry["pid"], signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                pass
    return None


def empty_root(root):
    """Everything in the root but `.git`."""
    for path in root.iterdir():
        if path.name == ".git":
            continue
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink(missing_ok=True)


def take_root(value):
    """(the root, None) once the folder is ready for the probe, else (None, the reason it is not)."""
    root = Path(value).expanduser().resolve()
    if not root.is_dir():
        return None, f"--root {value}: {root} is not a folder"
    top = subprocess.run(["git", "-C", str(root), "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if top.returncode != 0 or Path(top.stdout.strip()).resolve() != root:
        return None, f"--root {value}: {root} is not the root of a git repository: run `git init` in it first"
    if not trusted(root):
        return None, (f"--root {value}: Claude Code does not trust {root}, and refuses `claude --bg` in it. "
                      f"Run `cd {shlex.quote(str(root))} && claude`, accept the trust, approve nothing else, exit, "
                      "then start the probe again")
    others = sorted(path.name for path in root.iterdir() if path.name != ".git")
    if others and ROOT_MARKER not in others:
        return None, f"--root {value}: {root} holds files that are not the probe's: {', '.join(others[:10])}"
    if others:
        reason = stop_leftovers(root)
        if reason:
            return None, reason
        log(f"leftovers of an earlier run in {root}: removed")
        empty_root(root)
    (root / ROOT_MARKER).write_text("the root of test/probe-settings.py of antfarm-core\n", encoding="utf-8")
    return root, None
# </editor-fold>


def main():
    global libmatch, libstate, WAKE_MARK
    arguments = sys.argv[1:]
    if arguments[:1] == ["mark"] and len(arguments) == 3:
        return mark(arguments[1], arguments[2])
    if arguments[:1] == ["interpose"] and len(arguments) >= 3:
        return interpose(arguments[1], arguments[2], arguments[3:])
    if arguments[:1] == ["guard"] and len(arguments) == 2:
        return guard(arguments[1])
    root_value = None
    if "--root" in arguments:
        at = arguments.index("--root")
        root_value = arguments[at + 1] if at + 1 < len(arguments) else ""
        arguments = [*arguments[:at], *arguments[at + 2:]]
    unknown = [word for word in arguments if word not in ("--user-settings", "--json", "--keep", "--restore")]
    if unknown or root_value == "" or (root_value is None and "--restore" not in arguments):
        problem = f"unknown arguments: {' '.join(unknown)}" if unknown else "--root <trusted folder> is required"
        print(f"{problem}\nUsage:{__doc__.split('Usage:')[1]}", file=sys.stderr)
        return 2
    settings = user_settings_path(os.environ)
    leftover = restore_user(settings) if backup_path(settings).exists() else None
    if leftover:
        log(f"copy of an earlier run found next to {settings}: {json.dumps(leftover, ensure_ascii=False)}")
    if "--restore" in arguments:
        print(json.dumps({"settings": str(settings), "restore": leftover or {"action": "no copy"}}, ensure_ascii=False))
        return 1 if (leftover or {}).get("action") == "error" else 0
    if leftover and leftover.get("action") == "error":
        return 1
    as_json, keep = "--json" in arguments, "--keep" in arguments
    if "--user-settings" in arguments and not settings.is_file():
        print(f"--user-settings: {settings} does not exist, and the probe restores a file only from its copy", file=sys.stderr)
        return 2
    real_claude = shutil.which("claude")
    if real_claude is None:
        print("claude is not in the PATH", file=sys.stderr)
        return 2
    state, problem = take_root(root_value)
    if problem:
        print(problem, file=sys.stderr)
        return 2

    folder = Path(tempfile.mkdtemp(prefix="antfarm-probe-settings-"))
    os.environ["ANTFARM_STATE_DIR"] = str(state)
    sys.path.insert(0, str(ENGINE / "bin"))
    import loop as libloop  # noqa: E402 — after ANTFARM_STATE_DIR
    import loopstate  # noqa: E402
    import match  # noqa: E402
    libmatch, libstate = match, loopstate
    WAKE_MARK = libloop.WAKE_TEXT.split(":")[0]
    (state / WORK).mkdir()
    shims = folder / "bin"
    shims.mkdir()
    words = " ".join(shlex.quote(str(word)) for word in (sys.executable, PROBE, "interpose", real_claude, folder))
    (shims / "claude").write_text(f"#!/bin/sh\nexec {words} \"$@\"\n", encoding="utf-8")
    (shims / "claude").chmod(0o755)

    def on_signal(number, _frame):
        raise SystemExit(128 + number)

    for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(number, on_signal)

    user_seat = UserSeat(settings) if "--user-settings" in arguments else None
    probe = Probe(folder, state, user_seat)
    result = {"state": str(state), "claude_version": libmatch.claude_version(), "model": MODEL,
              "seats": {seat: str(probe.seat_file(seat)) for seat in probe.seats}}
    if user_seat is not None:
        result["user_settings"] = {"path": str(settings), "sha256_before": sha256(settings)}
        user_seat.start_guardian(folder / "guardian.log")
    outcomes = {}
    try:
        probe.start_loop(f"{shims}{os.pathsep}{os.environ.get('PATH', '')}")
        result["control"] = probe.control()
        for seat in probe.seats:
            outcomes[seat] = {"base": probe.seat_case(seat, "base")}
            if verdicts(outcomes[seat]["base"], seat)[0] != EXECUTED:
                continue
            outcomes[seat]["remedy"] = probe.remedy(seat)
            measured = [case for case in outcomes[seat]["remedy"] if verdicts(case, seat)[0] is not None]
            if not measured or not stops_rule(measured[-1], seat):
                outcomes[seat]["restricted"] = probe.seat_case(seat, "restricted", RESTRICTED, wake=True)
    except RuntimeError as error:
        result["error"] = str(error)
    finally:
        if user_seat is not None:
            user_seat.restore()
            user_seat.stop_guardian()
        for seat in probe.seats:
            if seat != "user":
                probe.take_rule(seat)
        probe.stop_everything()
        if user_seat is not None:
            text = settings.read_text(encoding="utf-8") if settings.exists() else ""
            result["user_settings"].update(
                sha256_after=sha256(settings), restores=user_seat.restores,
                changed_by_others=any(restore.get("changed_by_others") for restore in user_seat.restores),
                probe_absent=str(folder) not in text and f"Bash({PROBE} mark " not in text,
                copy_absent=not backup_path(settings).exists())
        result["files_absent_after"] = {seat: not probe.seat_file(seat).exists() for seat in probe.seats if seat != "user"}
        if keep:
            log(f"--keep: the folder stays in {folder}, the state in {state}")
        else:
            shutil.rmtree(folder, ignore_errors=True)
            empty_root(state)
    result["empty_list"] = probe.empty_list or "not tried"
    result["outcomes"] = outcomes
    result["summary"] = {seat: summary(value, seat) for seat, value in outcomes.items()}
    complete = ("error" not in result and result.get("control", {}).get("pass", False) and set(outcomes) == set(probe.seats)
                and all(has_outcome(value["base"], seat, base=True) for seat, value in outcomes.items())
                and all(has_outcome(case, seat, base=False) for seat, value in outcomes.items()
                        for case in [*(value.get("remedy") or []), *([value["restricted"]] if "restricted" in value else [])]))
    restored = all(result["files_absent_after"].values())
    if user_seat is not None:
        user = result["user_settings"]
        restored = restored and user["probe_absent"] and user["copy_absent"] and (
            user["sha256_after"] == user["sha256_before"] or user["changed_by_others"])
    result["restored"] = restored
    result["pass"] = complete and restored
    if as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        for key, value in result.items():
            print(f"{key}: {json.dumps(value, ensure_ascii=False)}")
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
