import os
import asyncio
import logging
from moviepy import ColorClip

# Import the core logic functions from dubber
from dubber import translate_segments, generate_all_tts, sync_audio_segments, merge_audio_and_video

logging.basicConfig(level=logging.INFO)

def mock_logger(msg, prog=None):
    print(f"[LOG] {msg} (Prog: {prog})")

def run_test():
    print("--- STARTING CORE LOGIC TEST ---")
    
    temp_dir = "test_temp_audio"
    os.makedirs(temp_dir, exist_ok=True)
    
    # 1. Create a mock video to use as input
    mock_video_path = "mock_video.mp4"
    if not os.path.exists(mock_video_path):
        clip = ColorClip(size=(640, 480), color=(255, 0, 0), duration=5.0)
        clip.with_fps(24).write_videofile(mock_video_path, codec="libx264")
    
    # 2. Mock Whisper output
    segments = [
        {"start": 0.0, "end": 2.0, "text": "Hello, welcome to this test."},
        {"start": 2.5, "end": 4.5, "text": "I hope the audio sync works correctly."}
    ]
    
    try:
        # 3. Test Translation
        print("\n--- Testing Translation ---")
        translated = translate_segments(segments, batch_size=2, log_callback=mock_logger)
        print("Translated:", translated)
        
        # 4. Test TTS
        print("\n--- Testing TTS ---")
        asyncio.run(generate_all_tts(translated, temp_dir, log_callback=mock_logger))
        
        # 5. Test Audio Sync
        print("\n--- Testing Audio Sync ---")
        sync_audio_segments(translated, temp_dir, log_callback=mock_logger)
        
        # 6. Test Merge
        print("\n--- Testing Merge ---")
        output_file = "test_output.mp4"
        merge_audio_and_video(mock_video_path, translated, output_file, log_callback=mock_logger)
        
        print("\n--- TEST SUCCESSFUL ---")
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"\n--- TEST FAILED: {e} ---")

if __name__ == "__main__":
    run_test()
