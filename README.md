# TerminalBrain — Day 10 (Buildcored Orcas)

A terminal watchdog that wraps any command, captures its errors live, and asks a local AI for a fix suggestion — all without interrupting the command's output.

## What It Does

You run a command through TerminalBrain. If the command produces an error, TerminalBrain catches it in real time, sends it to a local LLM (ollama), and displays a fix suggestion right in your terminal — in cyan, inline, without stopping anything.

## Hardware Concept: Interrupt-Driven Feedback Loop

Hardware watchdog timers monitor system state and fire a recovery handler when something fails. This project is the software equivalent:
- **The wrapper** = the watchdog (monitors the process)
- **stderr errors** = the interrupt signal
- **The LLM** = the recovery handler (suggests the fix)

## Tech Stack

- `subprocess` — launches and monitors child processes
- `threading` — reads stdout and stderr simultaneously to avoid deadlocks
- `queue` — thread-safe mailbox between reader threads and main loop
- `re` — regex pattern matching to detect real errors vs. noise
- `ollama` — local LLM runner (no internet required)

## Prerequisites

1. Install [ollama](https://ollama.com)
2. Start it: `ollama serve`
3. Pull the model: `ollama pull llama3.2`

## Setup

```bash
# Create and configure the virtual environment
bash setup.sh

# Activate venv (run this every time you open a new terminal)
source .venv/bin/activate
```

## Usage

```bash
python terminal_brain.py <any command>
```

### Examples

```bash
# Python import error
python terminal_brain.py python -c "import nonexistent_module"

# Missing file
python terminal_brain.py ls /nonexistent_directory

# Bad pip package
python terminal_brain.py pip install nonexistent_package_xyz_123

# Undefined variable
python terminal_brain.py python -c "print(undefined_var)"
```

## Output Colors

| Color | Meaning |
|-------|---------|
| White | Normal output (stdout) |
| Red | Error output (stderr) |
| Cyan | AI fix suggestion from LLM |
| Dim | Status / summary info |

## How It Works

1. Your command runs as a child process with stdout and stderr piped
2. Two threads read each stream simultaneously (prevents deadlock)
3. Both streams feed into a shared queue
4. Main loop prints lines in real time as they arrive
5. Each stderr line is checked against error patterns (regex)
6. Matching lines are buffered into an "error block"
7. After 0.5s of quiet, the block is sent to the local LLM
8. The LLM's fix suggestion is displayed inline in cyan
9. Fixes are cached — same error = instant answer next time

## Project Structure

```
day10/
├── terminal_brain.py   # Main script
├── setup.sh            # One-shot setup (venv + dependencies)
└── README.md           # This file
```

## Shipped Checklist

- [x] stderr is captured live (not after the command finishes)
- [x] Errors are fed to the LLM
- [x] LLM fix is displayed inline without crashing
- [x] Error caching (repeated errors skip the LLM call)
- [x] Screen recording — 60 seconds showing live run + one live edit