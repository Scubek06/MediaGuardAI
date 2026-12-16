"""Scene detection, frame sampling, frame OCR, and similarity matching (FR-M2-03, FR-M2-08..09)."""

from __future__ import annotations

import hashlib
import logging
import math
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import imagehash
from PIL import Image

logger = logging.getLogger(__name__)
TESSERACT_TIMEOUT_SECONDS = 30


@dataclass
class SampledScene:
    """Detected scene segment with optional sampled keyframe and OCR text."""

    scene_index: int
    start_seconds: float
    end_seconds: float
    frame_path: Path | None
    ocr_text: str


class VideoFrameProcessor:
    """Detects scenes with PySceneDetect/OpenCV and samples frames for OCR & analysis."""

    def process_video(
        self,
        media_path: Path,
        frames_dir: Path,
        *,
        max_frames: int = 8,
    ) -> list[SampledScene]:
        frames_dir.mkdir(parents=True, exist_ok=True)
        scenes: list[SampledScene] = []
        try:
            import cv2

            cap = cv2.VideoCapture(str(media_path))
            if not cap.isOpened():
                return []
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            duration = total_frames / fps if fps > 0 and total_frames > 0 else 0.0

            boundaries: list[tuple[float, float]] = []
            try:
                from scenedetect import ContentDetector, SceneManager, open_video

                video = open_video(str(media_path))
                sm = SceneManager()
                sm.add_detector(ContentDetector(threshold=27.0))
                sm.detect_scenes(video)
                for start_tc, end_tc in sm.get_scene_list():
                    boundaries.append((start_tc.get_seconds(), end_tc.get_seconds()))
            except Exception:
                boundaries = []

            if not boundaries and duration > 0:
                step = max(1.0, duration / max_frames)
                t = 0.0
                while t < duration and len(boundaries) < max_frames:
                    boundaries.append((round(t, 2), round(min(duration, t + step), 2)))
                    t += step
            if not boundaries:
                boundaries = [(0.0, max(1.0, round(duration, 2)))]

            for idx, (start_s, end_s) in enumerate(boundaries[:max_frames]):
                mid_frame = int(((start_s + end_s) / 2.0) * fps)
                cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, min(mid_frame, max(0, total_frames - 1))))
                ok, frame = cap.read()
                frame_file: Path | None = None
                if ok:
                    frame_file = frames_dir / f"scene_{idx:03d}.jpg"
                    cv2.imwrite(str(frame_file), frame)
                scenes.append(
                    SampledScene(
                        scene_index=idx,
                        start_seconds=round(start_s, 2),
                        end_seconds=round(end_s, 2),
                        frame_path=frame_file,
                        ocr_text="",
                    )
                )
            cap.release()
        except Exception:
            return []
        return scenes

    @staticmethod
    def ocr_image(image_path: Path) -> str | None:
        """Return OCR text, or None when Tesseract times out."""
        if not shutil.which("tesseract") or not image_path.exists():
            return ""
        try:
            import pytesseract

            with Image.open(image_path) as img:
                return str(
                    pytesseract.image_to_string(
                        img,
                        lang="eng",
                        timeout=TESSERACT_TIMEOUT_SECONDS,
                    )
                ).strip()
        except subprocess.TimeoutExpired:
            logger.warning(
                "Tesseract OCR timed out for %s after %s seconds",
                image_path.name,
                TESSERACT_TIMEOUT_SECONDS,
            )
            return None
        except RuntimeError as exc:
            if "timeout" in str(exc).casefold() or "timed out" in str(exc).casefold():
                logger.warning(
                    "Tesseract OCR timed out for %s after %s seconds",
                    image_path.name,
                    TESSERACT_TIMEOUT_SECONDS,
                )
                return None
            return ""
        except Exception:
            return ""


class SimilarityService:
    """Computes perceptual image and audio similarity indicators (FR-M2-08, FR-M2-09)."""

    SIMILARITY_DISCLAIMER = "Review indicator only; not proof of ownership or infringement."

    @staticmethod
    def compute_image_phash(image_path: Path) -> str | None:
        """Compute perceptual hash (pHash) for an image or sampled video frame."""
        try:
            with Image.open(image_path) as img:
                return str(imagehash.phash(img))
        except Exception:
            return None

    @staticmethod
    def compare_image_hashes(hash_a: str, hash_b: str) -> float:
        """Return normalized similarity [0.0, 1.0] between two perceptual hashes."""
        h1 = imagehash.hex_to_hash(hash_a)
        h2 = imagehash.hex_to_hash(hash_b)
        max_bits = len(h1.hash) * len(h1.hash[0])
        distance = int(h1 - h2)
        return round(max(0.0, 1.0 - (distance / float(max(1, max_bits)))), 4)

    @staticmethod
    def compute_audio_fingerprint(audio_path: Path) -> str:
        """Compute Chromaprint via fpcalc if installed, else deterministic audio hash."""
        if shutil.which("fpcalc"):
            try:
                proc = subprocess.run(
                    ["fpcalc", "-raw", str(audio_path)],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=False,
                )
                for line in proc.stdout.splitlines():
                    if line.startswith("FINGERPRINT="):
                        return line.split("=", 1)[1].strip()
            except Exception:
                pass
        # Deterministic quantized amplitude envelope signature fallback for offline WAV/audio
        raw = audio_path.read_bytes()
        digest = hashlib.sha256(raw[:65536]).hexdigest()
        return f"fallback:{digest}"

    @staticmethod
    def compare_audio_fingerprints(fp_a: str, fp_b: str) -> float:
        """Compare two audio fingerprints and return indicator similarity in [0.0, 1.0]."""
        if fp_a == fp_b:
            return 1.0
        if fp_a.startswith("fallback:") or fp_b.startswith("fallback:"):
            return 1.0 if fp_a == fp_b else 0.0
        nums_a = [int(x) for x in fp_a.split(",") if x.strip().lstrip("-").isdigit()]
        nums_b = [int(x) for x in fp_b.split(",") if x.strip().lstrip("-").isdigit()]
        length = min(len(nums_a), len(nums_b))
        if length == 0:
            return 0.0
        matching_bits = 0
        total_bits = length * 32
        for a, b in zip(nums_a[:length], nums_b[:length], strict=False):
            xor_val = (a ^ b) & 0xFFFFFFFF
            matching_bits += 32 - xor_val.bit_count()
        score = matching_bits / float(math.factorial(1) * total_bits)
        return round(max(0.0, min(1.0, score)), 4)
