#!/bin/bash
echo "Installing pyinstaller if not present..."
pip install pyinstaller

echo "Building standalone application bundle..."
pyinstaller --name "AutoDubber" \
    --windowed \
    --noconfirm \
    --clean \
    --hidden-import "whisper" \
    --hidden-import "deep_translator" \
    --hidden-import "edge_tts" \
    --hidden-import "moviepy" \
    --hidden-import "ffmpeg" \
    dubber.py

echo "Build complete! Check the 'dist' folder for AutoDubber.app"
