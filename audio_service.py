"""Local audio extraction & free speech-to-text recognition for user-uploaded media."""

from __future__ import annotations

import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

import imageio_ffmpeg
import speech_recognition as sr

from youtube_service import detect_yoga_video, format_timestamp

SPEECH_LANG_CODES = {
    "hi": "hi-IN",
    "hi-in": "hi-IN",
    "en": "en-IN",
    "en-in": "en-IN",
    "en-us": "en-US",
    "te": "te-IN",
    "te-in": "te-IN",
    "ta": "ta-IN",
    "ta-in": "ta-IN",
}


class AudioTranscriptionError(Exception):
    """Raised when uploaded audio/video speech recognition fails or finds no speech."""

    def __init__(self, message: str, status_code: int = 422, reason_code: str = "audio_error"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.reason_code = reason_code


def _convert_to_wav_16k_mono(input_path: Path, wav_path: Path) -> None:
    """Use bundled ffmpeg to extract 16 kHz mono PCM WAV audio from uploaded media."""
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        ffmpeg_exe,
        "-y",
        "-i",
        str(input_path),
        "-vn",
        "-acodec",
        "pcm_s16le",
        "-ar",
        "16000",
        "-ac",
        "1",
        str(wav_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if proc.returncode != 0 or not wav_path.exists() or wav_path.stat().st_size == 0:
        raise AudioTranscriptionError(
            "Could not extract an audio track from the uploaded file. Please ensure the file contains valid audio.",
            422,
            "no_audio_track",
        )


def _split_wav_chunks(wav_path: Path, chunk_dir: Path, chunk_seconds: int = 40, max_chunks: int = 18) -> list[tuple[float, Path]]:
    """Split a 16kHz mono WAV file into <= 40s chunks with exact start timestamps."""
    chunks: list[tuple[float, Path]] = []
    with wave.open(str(wav_path), "rb") as wf:
        sample_rate = wf.getframerate()
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        total_frames = wf.getnframes()
        frames_per_chunk = sample_rate * chunk_seconds

        if total_frames == 0:
            raise AudioTranscriptionError("The uploaded file's audio track is empty.", 422, "empty_audio")

        idx = 0
        while idx < max_chunks:
            frames = wf.readframes(frames_per_chunk)
            if not frames:
                break
            start_sec = float(idx * chunk_seconds)
            out_chunk = chunk_dir / f"chunk_{idx:03d}.wav"
            with wave.open(str(out_chunk), "wb") as out_wf:
                out_wf.setnchannels(n_channels)
                out_wf.setsampwidth(sampwidth)
                out_wf.setframerate(sample_rate)
                out_wf.writeframes(frames)
            chunks.append((start_sec, out_chunk))
            idx += 1
    return chunks


def transcribe_media_file_with_speech_recognition(
    *,
    file_path: Path,
    title: str,
    audio_language: str = "hi",
    video_url: str = "",
    video_id: str = "UPLOADED_MEDIA",
) -> dict[str, Any]:
    """Recognize real spoken Hindi, English, Telugu, or Tamil audio from an uploaded video/audio file."""
    lang_key = (audio_language or "hi").strip().lower()
    sr_lang = SPEECH_LANG_CODES.get(lang_key, "hi-IN")
    lang_display = {
        "hi-IN": "Hindi",
        "en-IN": "English",
        "en-US": "English",
        "te-IN": "Telugu",
        "ta-IN": "Tamil",
    }.get(sr_lang, "Hindi")

    recognizer = sr.Recognizer()
    segments: list[dict[str, Any]] = []
    network_errors = 0

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_root = Path(tmp_dir)
        wav_path = tmp_root / "extracted.wav"
        _convert_to_wav_16k_mono(file_path, wav_path)
        chunks = _split_wav_chunks(wav_path, tmp_root)

        for start_sec, chunk_path in chunks:
            with sr.AudioFile(str(chunk_path)) as source:
                audio_data = recognizer.record(source)
            try:
                recognized = recognizer.recognize_google(audio_data, language=sr_lang)
                cleaned = " ".join((recognized or "").split()).strip()
                if cleaned:
                    segments.append(
                        {
                            "start": round(start_sec, 2),
                            "duration": 40.0,
                            "timestamp": format_timestamp(start_sec),
                            "text": cleaned,
                        }
                    )
            except sr.UnknownValueError:
                # Silence or unintelligible segment: never guess missing words.
                continue
            except sr.RequestError:
                network_errors += 1
                continue

    if not segments:
        if network_errors > 0:
            raise AudioTranscriptionError(
                "Could not reach the free speech-to-text service (check your internet connection) or configure your Cloud API key in .env.",
                502,
                "speech_service_unavailable",
            )
        raise AudioTranscriptionError(
            f"No clear {lang_display} speech could be recognized in the uploaded audio. Try selecting the matching audio language or pasting the transcript manually.",
            422,
            "no_speech_recognized",
        )

    transcript_text = " ".join(s["text"] for s in segments)
    is_yoga = detect_yoga_video(title, "", transcript_text)
    max_end = max(s["start"] + s["duration"] for s in segments)

    return {
        "video_id": video_id or "UPLOADED_MEDIA",
        "video_url": video_url or f"upload://{file_path.name}",
        "content_category": "yoga_video" if is_yoga else "youtube_video",
        "title": title or file_path.name,
        "author_name": "User-Uploaded Media (Speech-to-Text)",
        "publisher": "Speech Recognition",
        "published_at": "",
        "description": "",
        "thumbnail_url": "",
        "transcript_language": f"{lang_display} (Speech-to-Text: {sr_lang})",
        "transcript_language_code": sr_lang.split("-")[0].lower(),
        "transcript_type": "speech_to_text",
        "source_kind": "uploaded_audio_stt",
        "segments": segments,
        "transcript_text": transcript_text,
        "word_count": len(transcript_text.split()),
        "duration_seconds": int(round(max_end)),
    }
