import os
import sys
import time
import math
import asyncio
import logging
import shutil
import threading
import traceback
import concurrent.futures
from pathlib import Path

# pyrefly: ignore [missing-import]
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QProgressBar, QTextEdit, QFileDialog, QMessageBox, QFrame,
    QComboBox, QListWidget
)
# pyrefly: ignore [missing-import]
from PySide6.QtCore import QThread, Signal, Qt
# pyrefly: ignore [missing-import]
from PySide6.QtGui import QFont, QColor, QPalette

# pyrefly: ignore [missing-import]
import whisper
# pyrefly: ignore [missing-import]
from deep_translator import GoogleTranslator
# pyrefly: ignore [missing-import]
import edge_tts
from moviepy import VideoFileClip, AudioFileClip, CompositeAudioClip
from moviepy.audio.fx.MultiplyVolume import MultiplyVolume
import ffmpeg

try:
    from proglog import ProgressBarLogger
    class UIProgressLogger(ProgressBarLogger):
        def __init__(self, progress_cb):
            super().__init__()
            self.progress_cb = progress_cb
            
        def callback(self, **kw):
            pass
            
        def bars_callback(self, bar, attr, value, old_value=None):
            if bar == 't':
                total = self.bars[bar].get('total', 0)
                if total > 0:
                    self.progress_cb(value / total)
except ImportError:
    UIProgressLogger = None

def get_audio_duration(file_path):
    try:
        probe = ffmpeg.probe(file_path)
        format_info = probe.get('format', {})
        return float(format_info.get('duration', 0.0))
    except Exception as e:
        logging.error(f"FFprobe error getting duration for {file_path}: {e}")
        return 0.0

def transcribe_video(video_path, model_name='base', log_callback=None):
    try:
        import torch
        device = "mps" if torch.backends.mps.is_available() else "cpu"
        if log_callback: log_callback(f"Loading Whisper model '{model_name}' on {device.upper()}...", 0.05)
        model = whisper.load_model(model_name, device=device)
        
        if log_callback: log_callback("Starting transcription...", 0.1)
        # Suppress FP16 warning on CPU
        fp16_flag = True if device == "mps" else False
        result = model.transcribe(video_path, fp16=fp16_flag)
        segments = result.get('segments', [])
        
        if log_callback: log_callback(f"Transcription complete. Found {len(segments)} segments.", 0.2)
        return segments
    except Exception as e:
        if log_callback: log_callback(f"ERROR in transcribe_video:\n{traceback.format_exc()}")
        raise e

def translate_segments(segments, batch_size=10, log_callback=None):
    try:
        translator = GoogleTranslator(source='auto', target='vi')
        delimiter = " ||| "
        
        translated_segments = []
        total_batches = math.ceil(len(segments) / batch_size)
        
        for i in range(0, len(segments), batch_size):
            batch = segments[i:i+batch_size]
            texts = [seg['text'].strip() for seg in batch]
            combined_text = delimiter.join(texts)
            
            retries = 0
            max_retries = 5
            backoff = 2
            success = False
            batch_num = (i // batch_size) + 1
            
            prog = 0.2 + (0.3 * (batch_num / total_batches))
            
            while retries < max_retries and not success:
                try:
                    if log_callback: log_callback(f"Translating batch {batch_num}/{total_batches}...", prog)
                    translated_combined = translator.translate(combined_text)
                    
                    translated_combined = translated_combined.replace('| | |', '|||').replace(' | | ', '|||')
                    translated_texts = [t.strip() for t in translated_combined.split('|||')]
                    
                    if len(translated_texts) != len(texts):
                        if log_callback: log_callback(f"Delimiter mismatch. Falling back to individual translation...", prog)
                        translated_texts = []
                        for t in texts:
                            translated_texts.append(translator.translate(t))
                            time.sleep(1.0)
                    
                    for j, seg in enumerate(batch):
                        new_seg = seg.copy()
                        new_seg['translated_text'] = translated_texts[j]
                        translated_segments.append(new_seg)
                    
                    success = True
                    time.sleep(1.5)
                    
                except Exception as e:
                    retries += 1
                    if log_callback: log_callback(f"Translation failed (attempt {retries}/{max_retries}): {e}", prog)
                    if retries < max_retries:
                        time.sleep(backoff)
                        backoff *= 2
                    else:
                        if log_callback: log_callback("Max retries reached. Keeping original text.", prog)
                        for j, seg in enumerate(batch):
                            new_seg = seg.copy()
                            new_seg['translated_text'] = seg['text']
                            translated_segments.append(new_seg)
        
        if log_callback: log_callback("Translation complete.", 0.5)
        return translated_segments
    except Exception as e:
        if log_callback: log_callback(f"ERROR in translate_segments:\n{traceback.format_exc()}")
        raise e

async def generate_tts_for_segment(text, output_file, voice="vi-VN-NamMinhNeural"):
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(output_file)

async def generate_all_tts(segments, temp_dir, voice="vi-VN-NamMinhNeural", log_callback=None):
    if log_callback: log_callback(f"Starting TTS generation with voice '{voice}'...", 0.5)
    total = len(segments)
    
    semaphore = asyncio.Semaphore(5)
    
    async def process_segment(i, seg):
        text = seg.get('translated_text', '').strip()
        output_file = os.path.join(temp_dir, f"raw_tts_{i}.mp3")
        seg['raw_audio_path'] = output_file
        
        if not text:
            if log_callback: log_callback(f"Skipping empty text for segment {i}.")
            return

        retries = 0
        max_retries = 5
        backoff = 2
        success = False
        
        async with semaphore:
            while retries < max_retries and not success:
                try:
                    await generate_tts_for_segment(text, output_file, voice=voice)
                    success = True
                except Exception as e:
                    retries += 1
                    if log_callback: log_callback(f"TTS Error for segment {i} (attempt {retries}/{max_retries}): {e}")
                    if os.path.exists(output_file):
                        try: os.remove(output_file)
                        except: pass
                    
                    if retries < max_retries:
                        await asyncio.sleep(backoff)
                        backoff *= 2
                    else:
                        if log_callback: log_callback(f"Max TTS retries reached for segment {i}. Skipping.")

    tasks = [process_segment(i, seg) for i, seg in enumerate(segments)]
    
    completed = 0
    for task in asyncio.as_completed(tasks):
        await task
        completed += 1
        if completed % 10 == 0 or completed == total:
            prog = 0.5 + (0.2 * (completed / total))
            if log_callback: log_callback(f"Generated TTS for {completed}/{total} segments.", prog)

def sync_audio_segments(segments, temp_dir, log_callback=None):
    try:
        if log_callback: log_callback("Starting audio synchronization via FFmpeg...", 0.7)
        total = len(segments)
        
        def process_sync(i, seg):
            start = seg['start']
            end = seg['end']
            allowed_duration = end - start
            
            input_file = seg.get('raw_audio_path')
            if not input_file or not os.path.exists(input_file) or os.path.getsize(input_file) == 0:
                return
                
            output_file = os.path.join(temp_dir, f"sync_tts_{i}.mp3")
            seg['sync_audio_path'] = output_file
                
            actual_duration = get_audio_duration(input_file)
            
            if actual_duration > allowed_duration and allowed_duration > 0:
                speed_ratio = actual_duration / allowed_duration
                if speed_ratio > 100.0: speed_ratio = 100.0
                    
                try:
                    (
                        ffmpeg
                        .input(input_file)
                        .filter('atempo', speed_ratio)
                        .output(output_file, loglevel='error')
                        .overwrite_output()
                        .run()
                    )
                except ffmpeg.Error as e:
                    err_msg = e.stderr.decode() if e.stderr else str(e)
                    if log_callback: log_callback(f"FFmpeg error on segment {i}: {err_msg}")
                    shutil.copy(input_file, output_file)
            else:
                shutil.copy(input_file, output_file)
        
        completed = 0
        with concurrent.futures.ThreadPoolExecutor() as executor:
            futures = [executor.submit(process_sync, i, seg) for i, seg in enumerate(segments)]
            for future in concurrent.futures.as_completed(futures):
                future.result() # raise any exceptions
                completed += 1
                if completed % 10 == 0 or completed == total:
                    prog = 0.7 + (0.2 * (completed / total))
                    if log_callback: log_callback(f"Synchronized {completed}/{total} segments.", prog)
                
        if log_callback: log_callback("Audio synchronization complete.", 0.9)
    except Exception as e:
        if log_callback: log_callback(f"ERROR in sync_audio_segments:\n{traceback.format_exc()}")
        raise e

def merge_audio_and_video(video_path, segments, output_path, log_callback=None):
    try:
        if log_callback: log_callback("Starting video and audio composition...", 0.9)
        video = VideoFileClip(video_path)
        original_audio = video.audio
        
        if original_audio:
            original_audio = original_audio.with_effects([MultiplyVolume(0.03)])
            
        temp_dir = "temp_audio"
        os.makedirs(temp_dir, exist_ok=True)
        
        # Batch processing to prevent "Too many open files" limits
        batch_size = 40
        batched_audio_files = []
        
        for i in range(0, len(segments), batch_size):
            batch_segments = segments[i:i+batch_size]
            batch_clips = []
            
            for seg in batch_segments:
                sync_path = seg.get('sync_audio_path')
                if sync_path and os.path.exists(sync_path) and os.path.getsize(sync_path) > 0:
                    try:
                        clip = AudioFileClip(sync_path)
                        clip = clip.with_start(seg['start'])
                        batch_clips.append(clip)
                    except Exception as e:
                        if log_callback: log_callback(f"Warning: Failed to load audio clip {os.path.basename(sync_path)}: {e}")
            
            if batch_clips:
                batch_composite = CompositeAudioClip(batch_clips)
                batch_output = os.path.join(temp_dir, f"batch_audio_{i//batch_size}.m4a")
                if log_callback: log_callback(f"Writing audio batch {i//batch_size + 1}...", 0.91)
                batch_composite.write_audiofile(batch_output, codec="aac", logger=None)
                batched_audio_files.append(batch_output)
                
                # Free file handles explicitly
                for clip in batch_clips:
                    clip.close()
                batch_composite.close()
        
        final_audio_clips = []
        if original_audio:
            final_audio_clips.append(original_audio)
            
        for batched_file in batched_audio_files:
            try:
                clip = AudioFileClip(batched_file)
                final_audio_clips.append(clip)
            except Exception as e:
                if log_callback: log_callback(f"Warning: Failed to load batched clip {os.path.basename(batched_file)}: {e}")
                
        final_audio = CompositeAudioClip(final_audio_clips) if final_audio_clips else original_audio
        
        if final_audio:
            final_video = video.with_audio(final_audio)
        else:
            final_video = video
            
        if log_callback: log_callback(f"Writing final video to {os.path.basename(output_path)}...", 0.95)
        
        # Setup UI Progress Logger if available
        ui_logger = None
        if UIProgressLogger and log_callback:
            def moviepy_progress(prog):
                log_callback(None, 0.95 + (0.05 * prog))
            ui_logger = UIProgressLogger(moviepy_progress)
            
        final_video.write_videofile(
            output_path, 
            codec="h264_videotoolbox", 
            audio_codec="aac", 
            threads=os.cpu_count(),
            temp_audiofile=os.path.join(temp_dir, "temp_final_audio.m4a"), 
            remove_temp=True,
            logger=ui_logger
        )
        
        # Cleanup clips to avoid holding file descriptors
        for clip in final_audio_clips:
            if clip is not original_audio:
                clip.close()
        if original_audio:
            original_audio.close()
        if final_audio and final_audio is not original_audio:
            final_audio.close()
        final_video.close()
        video.close()
        
        if log_callback: log_callback("Video merging complete.", 1.0)
    except Exception as e:
        if log_callback: log_callback(f"ERROR in merge_audio_and_video:\n{traceback.format_exc()}")
        raise e


class DubbingWorker(QThread):
    progress_updated = Signal(float)
    log_updated = Signal(str)
    process_finished = Signal(bool, str)
    queue_progress_updated = Signal(str)
    warning_emitted = Signal(str)

    def __init__(self, video_paths, output_dir, model_name, tts_voice):
        super().__init__()
        self.video_paths = video_paths
        self.output_dir = output_dir
        self.model_name = model_name
        self.tts_voice = tts_voice

    def log_callback(self, msg, progress=None):
        self.log_updated.emit(msg)
        if progress is not None:
            self.progress_updated.emit(progress)

    def run(self):
        temp_dir = "temp_audio"
        total_videos = len(self.video_paths)
        
        for i, video_path in enumerate(self.video_paths):
            self.queue_progress_updated.emit(f"Processing Video {i+1} of {total_videos}...")
            self.log_callback(f"\n--- Processing Video {i+1} of {total_videos}: {os.path.basename(video_path)} ---")
            
            # Clean up temp_dir for each video
            if os.path.exists(temp_dir):
                try:
                    shutil.rmtree(temp_dir)
                except Exception as cleanup_err:
                    self.log_callback(f"Failed to clean up {temp_dir}: {cleanup_err}")
            os.makedirs(temp_dir, exist_ok=True)
            
            base_name, _ = os.path.splitext(os.path.basename(video_path))
            output_file = os.path.join(self.output_dir, f"{base_name}_vi.mp4")

            try:
                self.log_callback("Pipeline started...", 0.0)
                
                # 1. Transcribe
                segments = transcribe_video(video_path, model_name=self.model_name, log_callback=self.log_callback)
                if not segments:
                    self.log_callback(f"No speech found in the video {video_path}.")
                    continue
                    
                # 2. Translate
                translated = translate_segments(segments, batch_size=10, log_callback=self.log_callback)
                
                # 3. TTS using explicit Isolated Asyncio Loop for Thread Safety
                self.log_callback("Initializing isolated asyncio event loop for TTS...", 0.5)
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                try:
                    loop.run_until_complete(generate_all_tts(translated, temp_dir, voice=self.tts_voice, log_callback=self.log_callback))
                finally:
                    loop.close()
                
                # 4. Sync Audio
                sync_audio_segments(translated, temp_dir, log_callback=self.log_callback)
                
                # 5. Merge
                merge_audio_and_video(video_path, translated, output_file, log_callback=self.log_callback)
                
                msg = f"Dubbing process completed successfully for {os.path.basename(video_path)}!\nOutput saved to: {output_file}"
                self.log_callback(msg, 1.0)

            except Exception as e:
                err_trace = traceback.format_exc()
                self.log_callback(f"PIPELINE FATAL ERROR FOR {os.path.basename(video_path)}:\n{err_trace}")
                self.warning_emitted.emit(f"Error processing {os.path.basename(video_path)}: {str(e)}")
                # Continue to the next video

        self.log_callback("\nAll videos processed.")
        self.queue_progress_updated.emit(f"Finished processing {total_videos} videos.")
        if os.path.exists(temp_dir):
            try:
                shutil.rmtree(temp_dir)
            except Exception as cleanup_err:
                self.log_callback(f"Failed to clean up {temp_dir}: {cleanup_err}")
                
        self.process_finished.emit(True, "Batch processing completed!")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Auto Dubber")
        self.resize(800, 700)
        
        self.video_paths = []
        self.output_dir = None
        self.worker = None

        self.init_ui()
        self.apply_dark_theme()

    def init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(30, 30, 30, 30)
        main_layout.setSpacing(20)

        # Header
        title = QLabel("Auto Dubber")
        title_font = QFont()
        title_font.setPointSize(24)
        title_font.setBold(True)
        title.setFont(title_font)
        subtitle = QLabel("Translate and dub English videos into Vietnamese automatically.")
        subtitle.setStyleSheet("color: #9CA3AF; font-size: 14px;")
        
        main_layout.addWidget(title)
        main_layout.addWidget(subtitle)

        divider1 = QFrame()
        divider1.setFrameShape(QFrame.HLine)
        divider1.setFrameShadow(QFrame.Sunken)
        divider1.setStyleSheet("background-color: #374151;")
        main_layout.addWidget(divider1)

        # Input Video Selection
        video_layout = QHBoxLayout()
        self.btn_select_video = QPushButton("🎬 Select Input Videos")
        self.btn_select_video.setFixedSize(200, 40)
        self.btn_select_video.clicked.connect(self.select_video)
        
        video_layout.addWidget(self.btn_select_video)
        video_layout.addStretch()
        main_layout.addLayout(video_layout)

        self.list_videos = QListWidget()
        self.list_videos.setFixedHeight(80)
        self.list_videos.setStyleSheet("background-color: #374151; color: white; border-radius: 4px; padding: 5px;")
        main_layout.addWidget(self.list_videos)

        # Output Directory Selection
        dir_layout = QHBoxLayout()
        self.btn_select_dir = QPushButton("📁 Select Output Folder")
        self.btn_select_dir.setFixedSize(200, 40)
        self.btn_select_dir.clicked.connect(self.select_dir)
        
        self.lbl_dir = QLabel("No directory selected")
        self.lbl_dir.setStyleSheet("color: #9CA3AF;")
        
        dir_layout.addWidget(self.btn_select_dir)
        dir_layout.addWidget(self.lbl_dir)
        dir_layout.addStretch()
        main_layout.addLayout(dir_layout)

        divider2 = QFrame()
        divider2.setFrameShape(QFrame.HLine)
        divider2.setFrameShadow(QFrame.Sunken)
        divider2.setStyleSheet("background-color: #374151;")
        main_layout.addWidget(divider2)

        # Settings Selection
        settings_layout = QHBoxLayout()
        
        lbl_model = QLabel("Whisper Model:")
        lbl_model_font = QFont()
        lbl_model_font.setPointSize(12)
        lbl_model.setFont(lbl_model_font)
        self.combo_model = QComboBox()
        self.combo_model.addItems(["tiny", "base", "small", "medium"])
        self.combo_model.setCurrentText("base")
        self.combo_model.setFixedSize(150, 30)
        
        lbl_voice = QLabel("TTS Voice:")
        lbl_voice_font = QFont()
        lbl_voice_font.setPointSize(12)
        lbl_voice.setFont(lbl_voice_font)
        self.combo_voice = QComboBox()
        self.combo_voice.addItem("NamMinh (Male)", "vi-VN-NamMinhNeural")
        self.combo_voice.addItem("HoaiMy (Female)", "vi-VN-HoaiMyNeural")
        self.combo_voice.setFixedSize(200, 30)
        
        settings_layout.addWidget(lbl_model)
        settings_layout.addWidget(self.combo_model)
        settings_layout.addSpacing(20)
        settings_layout.addWidget(lbl_voice)
        settings_layout.addWidget(self.combo_voice)
        settings_layout.addStretch()
        main_layout.addLayout(settings_layout)

        divider3 = QFrame()
        divider3.setFrameShape(QFrame.HLine)
        divider3.setFrameShadow(QFrame.Sunken)
        divider3.setStyleSheet("background-color: #374151;")
        main_layout.addWidget(divider3)

        # Start Button
        self.btn_start = QPushButton("▶ Start Dubbing")
        self.btn_start.setFixedSize(200, 50)
        btn_font = QFont()
        btn_font.setPointSize(14)
        btn_font.setBold(True)
        self.btn_start.setFont(btn_font)
        self.btn_start.clicked.connect(self.start_dubbing)
        main_layout.addWidget(self.btn_start, alignment=Qt.AlignCenter)

        # Progress
        self.lbl_queue_progress = QLabel("")
        self.lbl_queue_progress.setStyleSheet("color: #9CA3AF; font-weight: bold; font-size: 14px;")
        self.lbl_queue_progress.hide()
        main_layout.addWidget(self.lbl_queue_progress)

        # Progress Bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFixedHeight(20)
        self.progress_bar.hide()
        main_layout.addWidget(self.progress_bar)

        # Logs
        log_label = QLabel("Process Logs:")
        log_font = QFont()
        log_font.setPointSize(12)
        log_font.setBold(True)
        log_label.setFont(log_font)
        main_layout.addWidget(log_label)

        self.log_text_edit = QTextEdit()
        self.log_text_edit.setReadOnly(True)
        self.log_text_edit.setFontFamily("monospace")
        self.log_text_edit.setStyleSheet("background-color: #111827; color: #E5E7EB; border: 1px solid #374151; border-radius: 8px; padding: 10px;")
        main_layout.addWidget(self.log_text_edit)

    def apply_dark_theme(self):
        self.setStyleSheet("""
            QMainWindow {
                background-color: #1F2937;
            }
            QLabel {
                color: #F3F4F6;
            }
            QPushButton {
                background-color: #3B82F6;
                color: white;
                border-radius: 6px;
                font-weight: bold;
                border: none;
            }
            QPushButton:hover {
                background-color: #2563EB;
            }
            QPushButton:disabled {
                background-color: #4B5563;
                color: #9CA3AF;
            }
            QComboBox {
                background-color: #374151;
                color: white;
                border-radius: 4px;
                padding: 5px;
            }
            QProgressBar {
                border: 1px solid #374151;
                border-radius: 10px;
                background-color: #111827;
                text-align: center;
                color: white;
            }
            QProgressBar::chunk {
                background-color: #3B82F6;
                border-radius: 10px;
            }
        """)

    def select_video(self):
        file_names, _ = QFileDialog.getOpenFileNames(
            self, "Select Input Videos", "", "Video Files (*.mp4 *.mkv *.mov)"
        )
        if file_names:
            self.video_paths = file_names
            self.list_videos.clear()
            for fn in file_names:
                self.list_videos.addItem(os.path.basename(fn))

    def select_dir(self):
        dir_name = QFileDialog.getExistingDirectory(self, "Select Output Folder")
        if dir_name:
            self.output_dir = dir_name
            self.lbl_dir.setText(f"Output Dir: {dir_name}")

    def append_log(self, msg):
        timestamp = time.strftime('%H:%M:%S')
        self.log_text_edit.append(f"[{timestamp}] {msg}")

    def update_progress(self, progress):
        self.progress_bar.setValue(int(progress * 100))

    def start_dubbing(self):
        if not self.video_paths or not self.output_dir:
            QMessageBox.warning(self, "Missing Configuration", "Please select at least one input video and an output directory!")
            return

        self.btn_start.setEnabled(False)
        self.btn_select_video.setEnabled(False)
        self.btn_select_dir.setEnabled(False)
        self.combo_model.setEnabled(False)
        self.combo_voice.setEnabled(False)
        self.lbl_queue_progress.show()
        self.progress_bar.show()
        self.progress_bar.setValue(0)
        self.log_text_edit.clear()

        selected_model = self.combo_model.currentText()
        selected_voice = self.combo_voice.currentData()

        # Start QThread
        self.worker = DubbingWorker(self.video_paths, self.output_dir, selected_model, selected_voice)
        self.worker.progress_updated.connect(self.update_progress)
        self.worker.queue_progress_updated.connect(self.update_queue_progress)
        self.worker.warning_emitted.connect(self.on_warning_emitted)
        self.worker.log_updated.connect(self.append_log)
        self.worker.process_finished.connect(self.on_process_finished)
        self.worker.start()

    def update_queue_progress(self, msg):
        self.lbl_queue_progress.setText(msg)

    def on_warning_emitted(self, msg):
        QMessageBox.warning(self, "Processing Warning", msg)

    def on_process_finished(self, success, message):
        self.btn_start.setEnabled(True)
        self.btn_select_video.setEnabled(True)
        self.btn_select_dir.setEnabled(True)
        self.combo_model.setEnabled(True)
        self.combo_voice.setEnabled(True)

        if success:
            QMessageBox.information(self, "Success", "Video completely dubbed!")
        else:
            QMessageBox.critical(self, "Error", message)

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            reply = QMessageBox.question(self, 'Quit', 
                                         'Dubbing is currently running. Are you sure you want to exit?',
                                         QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if reply == QMessageBox.Yes:
                self.worker.terminate()
                self.worker.wait()
                event.accept()
            else:
                event.ignore()
        else:
            event.accept()

if __name__ == "__main__":
    # Enable High DPI scaling (must be called before QApplication)
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
