"""
╔══════════════════════════════════════════════════════════════════╗
║           TERMINALBRAIN — Day 10 (Buildcored Orcas)             ║
║   A terminal watchdog that catches errors and asks an AI to fix  ║
╚══════════════════════════════════════════════════════════════════╝

HOW TO RUN:
  python terminal_brain.py python -c "import nonexistent_module"
  python terminal_brain.py ls /nonexistent_directory
  python terminal_brain.py pip install nonexistent_package_xyz

PREREQUISITES (do these FIRST in your terminal):
  ollama serve          ← start the local LLM server in background
  ollama pull llama3.2  ← download a small fast model (~2GB)
"""

# ─────────────────────────────────────────────────────────────────
# SECTION 1: IMPORTS
# Think of imports like getting your tools out of a toolbox before
# you start building something.
# ─────────────────────────────────────────────────────────────────

import sys          # Gives us access to sys.argv (command-line arguments) and sys.exit()
import os           # Operating system utilities (file paths, env variables)
import platform     # Lets us detect whether we're on Mac, Windows, or Linux
import subprocess   # Lets Python START and TALK to other programs (like running "ls" or "python")
import threading    # Lets us do multiple things at the same time (parallel readers)
import queue        # A thread-safe "mailbox" — threads put messages in, main loop reads them
import time         # For sleep() and timing
import re           # Regular expressions — pattern matching for detecting errors in text
import argparse     # Parses command-line arguments cleanly (the stuff you type after the script name)

# ─────────────────────────────────────────────────────────────────
# SECTION 2: PLATFORM DETECTION
# Mac/Linux have "pty" (pseudo-terminal) which lets us run commands
# exactly like a real terminal would. Windows doesn't have pty, so
# we fall back to subprocess.PIPE. Since you're on Mac M4, pty works!
# ─────────────────────────────────────────────────────────────────

IS_WINDOWS = platform.system() == "Windows"  # True only on Windows

if not IS_WINDOWS:
    try:
        import pty     # Pseudo-terminal: makes the child process think it's in a real terminal
        import select  # Monitors multiple file descriptors for activity (like "is there data to read?")
        HAS_PTY = True
    except ImportError:
        HAS_PTY = False  # Shouldn't happen on Mac, but just in case
else:
    HAS_PTY = False      # Windows can't use pty

# ─────────────────────────────────────────────────────────────────
# SECTION 3: COLORS
# ANSI escape codes are special character sequences that terminals
# interpret as color/style instructions. Like HTML but for terminals.
# "\033[91m" = start red color, "\033[0m" = reset back to normal.
# ─────────────────────────────────────────────────────────────────

class Color:
    """Container for ANSI color codes. Just string constants."""
    RESET  = "\033[0m"   # Go back to default terminal color
    DIM    = "\033[2m"   # Dimmer/lighter text
    RED    = "\033[91m"  # Bright red — used for stderr (errors)
    GREEN  = "\033[92m"  # Bright green — used for success
    YELLOW = "\033[93m"  # Bright yellow — used for warnings
    BLUE   = "\033[94m"  # Bright blue
    CYAN   = "\033[96m"  # Cyan — used for AI brain suggestions
    WHITE  = "\033[97m"  # Bright white — used for normal stdout
    BOLD   = "\033[1m"   # Bold text 

def colorize(text, color):
    """
    Wrap text in a color code so it prints colored in the terminal.
    Example: colorize("hello", Color.RED) → "\033[91mhello\033[0m"
    """
    return f"{color}{text}{Color.RESET}"

# ─────────────────────────────────────────────────────────────────
# SECTION 4: OLLAMA CONFIG
# Ollama is a local LLM runner — it runs AI models on YOUR machine,
# no internet needed. We communicate with it via subprocess (just
# running "ollama run <model> <prompt>" in the terminal).
# ─────────────────────────────────────────────────────────────────

# The model we'll use. llama3.2 is small (~2GB) and fast.
# Other options: "qwen2.5:3b", "mistral", "phi3"
MODEL = "llama3.2" #faster module

def check_ollama():
    """
    Make sure ollama is installed and our model is downloaded.
    Returns (True, "ok") if everything is fine,
    or (False, "error message") if something is wrong.
    """
    try:
        # Run "ollama list" to see what models are installed
        # capture_output=True means we grab the output instead of printing it
        result = subprocess.run(
            ["ollama", "list"],
            capture_output=True,
            text=True,
            timeout=5
        )

        if result.returncode != 0:
            # Non-zero return code = command failed
            return False, "ollama is not running. Start it with: ollama serve"

        # Check if our model is in the list (case-insensitive)
        if MODEL.split(":")[0] not in result.stdout.lower():
            return False, f"Model not found. Run: ollama pull {MODEL}"

        return True, "ok"

    except FileNotFoundError:
        # subprocess.run raises this when the command doesn't exist
        return False, "ollama is not installed. Get it from https://ollama.com"
    except subprocess.TimeoutExpired:
        return False, "ollama is taking too long to respond — is it running?"
    except Exception as e:
        return False, f"Unexpected error checking ollama: {e}"

# ─────────────────────────────────────────────────────────────────
# SECTION 5: ERROR DETECTION PATTERNS
# We don't want to bother the LLM with every single line of stderr.
# Some programs print harmless warnings to stderr. We only care
# about lines that look like REAL errors.
#
# We use regex (regular expressions) to match error-looking patterns.
# Think of regex as a very powerful "Ctrl+F" that can match patterns.
# ─────────────────────────────────────────────────────────────────

ERROR_PATTERNS = [
    # ── Python exceptions ──────────────────────────────────────
    r"Traceback \(most recent call last\)",  # Start of a Python stack trace
    r"ModuleNotFoundError",  # "import foo" but foo isn't installed
    r"ImportError",          # Failed to import something
    r"NameError",            # Used a variable that doesn't exist
    r"SyntaxError",          # Bad Python syntax
    r"TypeError",            # Wrong type (e.g. adding string + number)
    r"ValueError",           # Right type, wrong value
    r"KeyError",             # Dict key doesn't exist
    r"AttributeError",       # Object doesn't have that method/property
    r"FileNotFoundError",    # File doesn't exist
    r"ZeroDivisionError",    # Dividing by zero
    r"IndexError",           # List index out of range
    r"RuntimeError",         # General runtime problem
    r"OSError",              # OS-level error (file, process, etc.)
    r"PermissionError",      # Not allowed to do that operation
    r"ConnectionError",      # Network connection failed

    # ── Shell/Unix errors ──────────────────────────────────────
    r"command not found",        # Tried to run a program that doesn't exist
    r"No such file or directory", # File path doesn't exist
    r"Permission denied",        # Not allowed to read/write/execute
    r"cannot access",            # Can't reach a file or path
    r"not found",                # Generic "thing not found"

    # ── Build/compile errors ───────────────────────────────────
    r"error:.*\d+:\d+",          # Compiler errors (e.g. "error: line 5:3")
    r"undefined reference",      # Linker error in C/C++
    r"cannot find symbol",       # Java compile error

    # ── Generic severity keywords ──────────────────────────────
    r"\bERROR\b",    # Standalone word ERROR (capital letters)
    r"\bFAILED\b",   # Standalone word FAILED
    r"\bFATAL\b",    # Standalone word FATAL
    r"\bCRITICAL\b", # Standalone word CRITICAL

    # ── Pip/package errors ─────────────────────────────────────
    r"ERROR: Could not find",    # pip can't find a package
    r"No matching distribution", # pip can't find the version you want
]

# Compile all patterns into one big regex for speed.
# "|".join(...) means "match ANY of these patterns"
# re.IGNORECASE means case doesn't matter ("error" matches "Error", "ERROR", etc.)
ERROR_REGEX = re.compile("|".join(ERROR_PATTERNS), re.IGNORECASE)

# Lines that LOOK like errors but aren't — we skip these
# (prevents spamming the LLM with false positives)
NOISE_PATTERNS = [
    r"DeprecationWarning",    # Python deprecation warnings are usually harmless
    r"PendingDeprecation",    # Same
    r"ResourceWarning",       # Memory/file cleanup warnings — usually ignorable
    r"^\s*\^+\s*$",           # Python's "^" pointer lines in syntax errors (just arrows)
    r"warnings\.warn",        # Code that issues warnings programmatically
]

NOISE_REGEX = re.compile("|".join(NOISE_PATTERNS), re.IGNORECASE)

def is_real_error(line):
    """
    Decide if a line of stderr is a genuine error worth sending to the LLM.

    Returns True if the line matches an error pattern AND is not noise.
    """
    if not line or not line.strip():
        return False  # Skip empty lines

    if NOISE_REGEX.search(line):
        return False  # Skip known noise lines

    return bool(ERROR_REGEX.search(line))  # True if any error pattern matches

# ─────────────────────────────────────────────────────────────────
# SECTION 6: ERROR CACHING
# If we see the same error repeatedly, we don't need to ask the LLM
# every time — that would be slow. We cache the first answer and
# reuse it. This is the "pattern caching" mentioned in the challenge.
#
# Hardware analogy: A watchdog timer doesn't reset the CPU every
# single clock cycle — it caches the "system is OK" state and only
# fires when the state actually changes.
# ─────────────────────────────────────────────────────────────────

# A dictionary: { error_signature → cached_fix_text }
_fix_cache = {}

def _make_cache_key(error_text):
    """
    Create a cache key from error text.
    We use the first 100 characters, stripped of whitespace.
    This means slightly different errors (e.g. different line numbers)
    might share a cache entry — that's usually fine.
    """
    return error_text.strip()[:100]

def get_cached_fix(error_text):
    """Look up a cached fix. Returns the cached string, or None if not cached."""
    return _fix_cache.get(_make_cache_key(error_text))

def store_fix(error_text, fix):
    """Save a fix to the cache for future identical errors."""
    _fix_cache[_make_cache_key(error_text)] = fix

# ─────────────────────────────────────────────────────────────────
# SECTION 7: LLM PROMPT BUILDING
# The prompt is the instruction we send to the AI. A good prompt
# = a useful, specific answer. A bad prompt = vague generic advice.
# ─────────────────────────────────────────────────────────────────

def build_llm_prompt(error_text):
    """
    Build a well-crafted prompt for the LLM.

    Rules for a good error-fix prompt:
    1. Tell it what role to play ("you are a terminal expert")
    2. Give it ONLY the relevant context (the error)
    3. Ask for ONE specific fix, not a list
    4. Ask for a runnable command if possible
    5. Tell it to be short — no essays
    """
    return f"""You are a terminal debugging expert. A command produced this error:

--- ERROR ---
{error_text}
--- END ---

Reply with:
1. ONE-LINE root cause (what went wrong)
2. EXACT FIX: the command or code change that solves it

Rules:
- Maximum 3 lines total
- If a shell command fixes it, show it exactly (e.g. "pip install requests")
- No greetings, no long explanations
- If it's a Python import error, suggest the pip install command
"""

# ─────────────────────────────────────────────────────────────────
# SECTION 8: CALLING THE LLM
# We ask ollama for a fix suggestion. This is a subprocess call —
# we run "ollama run <model> <prompt>" and capture the output.
# ─────────────────────────────────────────────────────────────────

def ask_llm(error_text):
    """
    Send an error to the local LLM and return its suggested fix.

    This is the "recovery handler" in our watchdog analogy.
    When an error "interrupt" fires, this handler runs.
    """
    prompt = build_llm_prompt(error_text)

    try:
        result = subprocess.run(
            ["ollama", "run", MODEL, prompt],
            capture_output=True,  # Capture stdout and stderr
            text=True,            # Return strings, not bytes
            timeout=45            # Give up after 45 seconds (LLM can be slow)
        )

        suggestion = result.stdout.strip()

        if not suggestion:
            return "[LLM returned empty response — try a smaller model]"

        return suggestion

    except subprocess.TimeoutExpired:
        return "[LLM timed out — try: ollama pull phi3 for a faster model]"
    except FileNotFoundError:
        return "[ollama not found — is it installed and in PATH?]"
    except Exception as e:
        return f"[LLM error: {e}]"

# ─────────────────────────────────────────────────────────────────
# SECTION 9: THREADED I/O READERS
# Here's the clever part. A process has two output streams:
#   stdout → normal output
#   stderr → error output
#
# If we try to read both from the same thread, we can DEADLOCK:
# - Thread is waiting to read stdout
# - But the process is blocked trying to write stderr
# - Nobody reads stderr → process is stuck → our thread waits forever
#
# Solution: one thread per stream. Each thread reads its stream
# and puts lines into a shared Queue. The main loop reads from
# the queue without blocking on any single stream.
#
# This is classic producer-consumer concurrency.
# ─────────────────────────────────────────────────────────────────

def stream_reader(stream, output_queue, stream_name):
    """
    Read lines from a stream (stdout or stderr) and put them in a queue.

    This runs in its own thread so it doesn't block the other stream.

    Args:
        stream:       the file-like stream to read (process.stdout or process.stderr)
        output_queue: the shared Queue where we put (stream_name, line) tuples
        stream_name:  "stdout" or "stderr" — so the main loop knows which stream it came from
    """
    try:
        # iter(callable, sentinel) calls stream.readline() until it returns ''
        # '' (empty string) means the stream is closed / process has ended
        for line in iter(stream.readline, ''):
            if not line:
                break  # Defensive check — shouldn't be needed but safe
            # Put the line in the queue as a tuple: ("stdout", "the line text\n")
            output_queue.put((stream_name, line))
    except Exception as e:
        # If reading crashes, report it as a special error message
        output_queue.put(("meta", f"[{stream_name} reader crashed: {e}]\n"))
    finally:
        # Always try to close the stream when done
        try:
            stream.close()
        except Exception:
            pass

# ─────────────────────────────────────────────────────────────────
# SECTION 10: ERROR BLOCK HANDLER
# Errors often span multiple lines (e.g. Python tracebacks).
# We collect all related lines into a "block", then send the
# whole block to the LLM at once so it has full context.
# ─────────────────────────────────────────────────────────────────

def handle_error_block(error_lines, stats):
    """
    Process a collected block of error lines.

    1. Check if we already have a cached fix
    2. If not, call the LLM
    3. Display the fix inline (right after the error output)
    4. Cache the fix for next time

    Args:
        error_lines: list of stderr lines that form one error block
        stats:       dict we use to count LLM calls and cache hits
    """
    # Join all the lines into one string for the LLM
    error_text = "".join(error_lines).strip()

    if not error_text:
        return  # Nothing to analyze

    # ── Check cache first ──────────────────────────────────────
    cached = get_cached_fix(error_text)
    if cached:
        stats["cache_hits"] += 1
        print()
        print(colorize("╔═ 🧠 Brain (cached fix) ════════════════", Color.CYAN))
        print(colorize(f"║  {cached}", Color.CYAN))
        print(colorize("╚════════════════════════════════════════", Color.CYAN))
        print()
        return

    # ── Ask LLM ───────────────────────────────────────────────
    stats["llm_calls"] += 1

    # Show a "thinking" indicator (overwritten by the answer)
    print()
    print(colorize("╔═ 🧠 Brain analyzing... ", Color.CYAN), end="", flush=True)

    fix = ask_llm(error_text)

    # Clear the "analyzing..." line and print the actual fix
    # \r moves cursor to start of line, spaces overwrite, \r again to reposition
    print("\r" + " " * 50 + "\r", end="")
    print(colorize("╔═ 🧠 Brain Fix Suggestion ══════════════", Color.CYAN))

    # Print each line of the fix indented
    for fix_line in fix.split("\n"):
        if fix_line.strip():
            print(colorize(f"║  {fix_line}", Color.CYAN))

    print(colorize("╚════════════════════════════════════════", Color.CYAN))
    print()

    # Cache it for next time
    store_fix(error_text, fix)

# ─────────────────────────────────────────────────────────────────
# SECTION 11: MAIN COMMAND WRAPPER
# This is the heart of the project. We:
# 1. Launch the user's command as a child process
# 2. Start two threads to read its stdout and stderr
# 3. In the main loop, print output in real-time
# 4. When we see errors, send them to the LLM
# 5. Display fix suggestions inline without stopping the command
# ─────────────────────────────────────────────────────────────────

def run_with_brain(command):
    """
    The main wrapper function. Runs `command` as a subprocess,
    monitors its output, and provides AI fix suggestions for errors.

    Args:
        command: list of strings, e.g. ["python", "-c", "import foo"]
    """

    # ── Print a nice header ────────────────────────────────────
    print()
    print(colorize("┌─ TerminalBrain ─────────────────────────────────────┐", Color.CYAN))
    print(colorize(f"│  Command: {' '.join(command)}", Color.BOLD))
    print(colorize("│  stdout = white | stderr = red | AI fix = cyan       │", Color.DIM))
    print(colorize("└─────────────────────────────────────────────────────┘", Color.CYAN))
    print()

    # ── Launch the subprocess ──────────────────────────────────
    # subprocess.Popen starts a process without waiting for it to finish.
    # PIPE means "give me a Python file-object to read from".
    # text=True means we get strings, not raw bytes.
    # bufsize=1 means line-buffered (we get lines ASAP, not in big chunks).
    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,    # Capture stdout so we can read it
            stderr=subprocess.PIPE,    # Capture stderr so we can read it
            text=True,                 # Return str, not bytes
            bufsize=1,                 # Line buffered — delivers lines as they come
            universal_newlines=True,   # Normalize line endings (\r\n → \n on Windows)
        )
    except FileNotFoundError:
        # The command itself doesn't exist (e.g. "pythno" instead of "python")
        error_msg = f"command not found: {command[0]}"
        print(colorize(f"✗ {error_msg}", Color.RED))
        # Even this is an error worth analyzing!
        handle_error_block([error_msg + "\n"], {"llm_calls": 0, "cache_hits": 0})
        return
    except PermissionError:
        print(colorize(f"✗ Permission denied running: {command[0]}", Color.RED))
        return
    except Exception as e:
        print(colorize(f"✗ Failed to start process: {e}", Color.RED))
        return

    # ── Set up the shared queue and reader threads ─────────────
    # Queue is thread-safe — multiple threads can put/get without collisions
    output_queue = queue.Queue()

    # Thread 1: reads stdout → puts ("stdout", line) into queue
    t_stdout = threading.Thread(
        target=stream_reader,
        args=(process.stdout, output_queue, "stdout"),
        daemon=True  # daemon=True means this thread dies when main program exits
    )

    # Thread 2: reads stderr → puts ("stderr", line) into queue
    t_stderr = threading.Thread(
        target=stream_reader,
        args=(process.stderr, output_queue, "stderr"),
        daemon=True
    )

    t_stdout.start()  # Start reading stdout in background
    t_stderr.start()  # Start reading stderr in background

    # ── State tracking ─────────────────────────────────────────
    error_buffer = []     # Lines of the current error block being collected
    in_error_block = False  # Are we currently inside an error block?
    last_error_time = 0   # When did we last see an error line?
    ERROR_TIMEOUT = 0.5   # Seconds of quiet time before we "close" an error block

    stats = {
        "errors_detected": 0,  # How many error blocks we found
        "llm_calls": 0,        # How many times we called the LLM
        "cache_hits": 0,       # How many times we used cached answers
    }

    # ── Main output loop ───────────────────────────────────────
    # We keep looping until:
    # (a) the process has finished AND (b) the queue is empty
    while True:
        try:
            # Try to get a line from the queue.
            # timeout=0.1 means: wait up to 100ms for a line.
            # If nothing arrives in 100ms, raise queue.Empty.
            stream_name, line = output_queue.get(timeout=0.1)

        except queue.Empty:
            # Queue was empty for 100ms. Two things to handle:

            # 1. Check if an error block has "timed out"
            #    (no new error lines for ERROR_TIMEOUT seconds)
            if in_error_block and error_buffer:
                if time.time() - last_error_time > ERROR_TIMEOUT:
                    # Error block is complete — send to LLM
                    stats["errors_detected"] += 1
                    handle_error_block(error_buffer, stats)
                    error_buffer = []
                    in_error_block = False

            # 2. Check if the process has finished and nothing is left
            if process.poll() is not None and output_queue.empty():
                break  # Exit the loop — we're done!

            continue  # Otherwise, keep waiting

        # ── Process each line ──────────────────────────────────
        if stream_name == "stdout":
            # Normal output → print in white
            print(colorize(line.rstrip(), Color.WHITE))

            # If we were collecting an error block, stdout ending it means
            # the error block is done (command continued successfully)
            if in_error_block and error_buffer:
                stats["errors_detected"] += 1
                handle_error_block(error_buffer, stats)
                error_buffer = []
                in_error_block = False

        elif stream_name == "stderr":
            # Error output → print in red
            print(colorize(line.rstrip(), Color.RED))

            # Check if this line looks like a real error
            if is_real_error(line):
                in_error_block = True
                last_error_time = time.time()  # Reset the timeout timer

            # If we're in an error block, collect this line
            if in_error_block:
                error_buffer.append(line)

        elif stream_name == "meta":
            # Internal messages from our reader threads
            print(colorize(line.rstrip(), Color.YELLOW))

    # ── Wait for reader threads to finish ─────────────────────
    t_stdout.join(timeout=2)
    t_stderr.join(timeout=2)

    # ── Handle any remaining error buffer ─────────────────────
    if error_buffer:
        stats["errors_detected"] += 1
        handle_error_block(error_buffer, stats)

    # ── Print summary ──────────────────────────────────────────
    print()
    print(colorize("─" * 54, Color.DIM))

    exit_code = process.returncode
    if exit_code == 0:
        print(colorize(f"✓ Exited cleanly (code 0)", Color.GREEN))
    else:
        print(colorize(f"✗ Exited with code {exit_code}", Color.RED))

    print(colorize(f"  Errors detected : {stats['errors_detected']}", Color.DIM))
    print(colorize(f"  LLM calls made  : {stats['llm_calls']}", Color.DIM))
    print(colorize(f"  Cache hits      : {stats['cache_hits']}", Color.DIM))
    print()

# ─────────────────────────────────────────────────────────────────
# SECTION 12: ENTRY POINT
# This is where Python starts running the script.
# argparse handles parsing what the user typed on the command line.
# ─────────────────────────────────────────────────────────────────

def main():
    """Parse arguments and kick off the wrapper."""

    parser = argparse.ArgumentParser(
        description="TerminalBrain — wrap any command and get AI fix suggestions for its errors",
        epilog="""
Examples:
  python terminal_brain.py python -c "import nonexistent_module"
  python terminal_brain.py ls /nonexistent_directory
  python terminal_brain.py pip install nonexistent_package_xyz_123
        """
    )

    parser.add_argument(
        "command",
        nargs="+",  # "+" means one or more arguments
        help="The command to wrap and monitor (e.g. 'python script.py')"
    )

    args = parser.parse_args()

    # ── Check ollama before doing anything ────────────────────
    print(colorize("Checking ollama...", Color.DIM), end=" ", flush=True)
    ok, msg = check_ollama()

    if not ok:
        print()
        print(colorize(f"✗ {msg}", Color.RED))
        print()
        print("Fix steps:")
        print("  1. Install ollama: https://ollama.com")
        print("  2. Start it:       ollama serve")
        print(f"  3. Get the model:  ollama pull {MODEL}")
        sys.exit(1)

    print(colorize("✓", Color.GREEN))
    print(colorize(f"  Model    : {MODEL}", Color.DIM))
    print(colorize(f"  Platform : {platform.system()} ({platform.machine()})", Color.DIM))
    print(colorize(f"  pty mode : {HAS_PTY}", Color.DIM))

    # ── Run the wrapped command ────────────────────────────────
    try:
        run_with_brain(args.command)
    except KeyboardInterrupt:
        # User pressed Ctrl+C — exit gracefully
        print()
        print(colorize("\n✗ Interrupted by user (Ctrl+C)", Color.YELLOW))
        sys.exit(0)


# ─────────────────────────────────────────────────────────────────
# "if __name__ == '__main__'" means:
# "Only run main() if this file is being run directly,
#  NOT if it's being imported by another Python file."
# ─────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    # Show help if no arguments given
    if len(sys.argv) < 2:
        print()
        print(colorize("TerminalBrain", Color.BOLD + Color.CYAN))
        print("Wrap any terminal command and get AI fix suggestions for errors.")
        print()
        print("Usage:")
        print("  python terminal_brain.py <command> [args...]")
        print()
        print("Examples:")
        print(colorize('  python terminal_brain.py python -c "import nonexistent_module"', Color.WHITE))
        print(colorize('  python terminal_brain.py ls /nonexistent_directory', Color.WHITE))
        print(colorize('  python terminal_brain.py pip install nonexistent_package_xyz', Color.WHITE))
        print()
        sys.exit(0)

    main()