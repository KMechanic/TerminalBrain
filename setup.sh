#!/bin/bash
# TerminalBrain — One-shot setup for Mac M4
# Run this ONCE from the folder where you put terminal_brain.py
# Usage: bash setup.sh

set -e  # Exit immediately if any command fails

echo ""
echo "══════════════════════════════════════════"
echo "   TerminalBrain Setup — Mac M4"
echo "══════════════════════════════════════════"
echo ""

# ── Step 1: Create virtual environment ─────────────────────────
echo "→ Creating virtual environment (.venv)..."
python3 -m venv .venv

# ── Step 2: Activate it ─────────────────────────────────────────
echo "→ Activating .venv..."
source .venv/bin/activate

# ── Step 3: Upgrade pip (avoids annoying warnings) ──────────────
echo "→ Upgrading pip..."
pip install --upgrade pip --quiet

# ── Step 4: Install packages ─────────────────────────────────────
# mediapipe 0.10.33 as requested (not used by TerminalBrain itself,
# but it's part of the challenge environment)
echo "→ Installing mediapipe 0.10.33..."
pip install mediapipe==0.10.33 --quiet

# rich is a beautiful terminal formatting library (optional for this project)
echo "→ Installing rich..."
pip install rich --quiet

echo ""
echo "══════════════════════════════════════════"
echo "   ✓ Setup complete!"
echo "══════════════════════════════════════════"
echo ""
echo "NEXT STEPS:"
echo ""
echo "1. Start ollama (in a separate terminal tab):"
echo "   ollama serve"
echo ""
echo "2. Pull the AI model (one-time download ~2GB):"
echo "   ollama pull llama3.2"
echo ""
echo "3. Activate your venv (every time you open a new terminal):"
echo "   source .venv/bin/activate"
echo ""
echo "4. Run TerminalBrain:"
echo '   python terminal_brain.py python -c "import nonexistent_module"'
echo '   python terminal_brain.py ls /nonexistent_directory'
echo '   python terminal_brain.py pip install nonexistent_package_xyz_123'
echo ""