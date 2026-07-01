import asyncio
import base64
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import numpy as np

try:
    import cv2
    _CV_AVAILABLE = True
except ImportError:
    _CV_AVAILABLE = False

SCANS_DIR = Path.home() / 'Documents' / 'CORVUS' / 'Scans'
MAX_SCAN_WIDTH = 1200
EDGE_LOW = 50
EDGE_HIGH = 150


@dataclass
class ScanResult:
    raw_image_b64: str
    warped_image_b64: Optional[str]
    extracted_text: str
    summary: str
    obsidian_path: str
    success: bool
    error: str = ''
    timestamp: float = field(default_factory=time.time)


class DocumentScanner:
    def __init__(self, vault_dir: Optional[Path] = None):
        self._vault_dir = vault_dir
        self._scans_dir = (vault_dir / 'Scans') if vault_dir else SCANS_DIR
        self._scans_dir.mkdir(parents=True, exist_ok=True)
        self._on_scan: Optional[Callable] = None
        self._vision_fn: Optional[Callable] = None  # async fn(b64, prompt) -> str

    @property
    def available(self) -> bool:
        return _CV_AVAILABLE

    def set_callbacks(self, on_scan: Callable):
        self._on_scan = on_scan

    def set_vision(self, fn: Callable):
        """Inject the vision model call (from router)."""
        self._vision_fn = fn

    async def scan_frame(self, bgr_frame: np.ndarray) -> ScanResult:
        """Detect & warp document in a single webcam frame, then OCR it."""
        if not _CV_AVAILABLE:
            return ScanResult(
                raw_image_b64='', warped_image_b64=None,
                extracted_text='', summary='',
                obsidian_path='', success=False,
                error='OpenCV not installed.',
            )

        # Encode raw frame
        _, raw_jpg = cv2.imencode('.jpg', bgr_frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        raw_b64 = base64.b64encode(raw_jpg.tobytes()).decode()

        warped, warped_b64 = self._detect_and_warp(bgr_frame)

        ocr_image = warped_b64 or raw_b64
        text = ''
        summary = ''

        if self._vision_fn:
            try:
                prompt = (
                    "This is a photo of a document. Extract ALL visible text exactly as written, "
                    "preserving line breaks and structure. Then write a one-sentence summary "
                    "starting with 'SUMMARY:'. Format:\nTEXT:\n<full text>\nSUMMARY:\n<summary>"
                )
                response = await self._vision_fn(ocr_image, prompt)
                if 'SUMMARY:' in response:
                    parts = response.split('SUMMARY:')
                    text = parts[0].replace('TEXT:', '').strip()
                    summary = parts[1].strip()
                else:
                    text = response.strip()
                    summary = text[:120] + '...' if len(text) > 120 else text
            except Exception as e:
                text = ''
                summary = f'OCR failed: {e}'

        obsidian_path = await self._save_to_obsidian(raw_b64, warped_b64, text, summary)

        result = ScanResult(
            raw_image_b64=raw_b64,
            warped_image_b64=warped_b64,
            extracted_text=text,
            summary=summary,
            obsidian_path=obsidian_path,
            success=True,
        )

        if self._on_scan:
            await self._on_scan(result)

        return result

    def _detect_and_warp(self, bgr: np.ndarray) -> tuple[Optional[np.ndarray], Optional[str]]:
        """Find the largest rectangular contour and perspective-warp it."""
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        edges = cv2.Canny(blurred, EDGE_LOW, EDGE_HIGH)

        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
        closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel, iterations=2)

        contours, _ = cv2.findContours(closed, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        contours = sorted(contours, key=cv2.contourArea, reverse=True)[:10]

        doc_contour = None
        for c in contours:
            peri = cv2.arcLength(c, True)
            approx = cv2.approxPolyDP(c, 0.02 * peri, True)
            if len(approx) == 4 and cv2.contourArea(approx) > 50000:
                doc_contour = approx
                break

        if doc_contour is None:
            return None, None

        pts = doc_contour.reshape(4, 2).astype(np.float32)
        pts = self._order_points(pts)

        (tl, tr, br, bl) = pts
        widthA = np.linalg.norm(br - bl)
        widthB = np.linalg.norm(tr - tl)
        maxWidth = int(max(widthA, widthB))

        heightA = np.linalg.norm(tr - br)
        heightB = np.linalg.norm(tl - bl)
        maxHeight = int(max(heightA, heightB))

        if maxWidth < 100 or maxHeight < 100:
            return None, None

        # Cap size
        scale = min(1.0, MAX_SCAN_WIDTH / maxWidth)
        maxWidth = int(maxWidth * scale)
        maxHeight = int(maxHeight * scale)

        dst = np.array([
            [0, 0], [maxWidth - 1, 0],
            [maxWidth - 1, maxHeight - 1], [0, maxHeight - 1],
        ], dtype=np.float32)

        M = cv2.getPerspectiveTransform(pts, dst)
        warped = cv2.warpPerspective(bgr, M, (maxWidth, maxHeight))

        # Enhance contrast
        warped_gray = cv2.cvtColor(warped, cv2.COLOR_BGR2GRAY)
        enhanced = cv2.adaptiveThreshold(
            warped_gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2
        )
        enhanced_bgr = cv2.cvtColor(enhanced, cv2.COLOR_GRAY2BGR)

        _, jpg = cv2.imencode('.jpg', enhanced_bgr, [cv2.IMWRITE_JPEG_QUALITY, 90])
        warped_b64 = base64.b64encode(jpg.tobytes()).decode()
        return enhanced_bgr, warped_b64

    @staticmethod
    def _order_points(pts: np.ndarray) -> np.ndarray:
        rect = np.zeros((4, 2), dtype=np.float32)
        s = pts.sum(axis=1)
        rect[0] = pts[np.argmin(s)]    # top-left
        rect[2] = pts[np.argmax(s)]    # bottom-right
        diff = np.diff(pts, axis=1)
        rect[1] = pts[np.argmin(diff)] # top-right
        rect[3] = pts[np.argmax(diff)] # bottom-left
        return rect

    async def _save_to_obsidian(
        self, raw_b64: str, warped_b64: Optional[str],
        text: str, summary: str
    ) -> str:
        ts = time.strftime('%Y-%m-%d_%H-%M-%S')
        note_path = self._scans_dir / f'Scan_{ts}.md'

        img_dir = self._scans_dir / 'images'
        img_dir.mkdir(exist_ok=True)

        raw_path = img_dir / f'scan_{ts}_raw.jpg'
        raw_bytes = base64.b64decode(raw_b64)
        raw_path.write_bytes(raw_bytes)

        warped_link = ''
        if warped_b64:
            w_path = img_dir / f'scan_{ts}_warped.jpg'
            w_path.write_bytes(base64.b64decode(warped_b64))
            warped_link = f'\n![[images/scan_{ts}_warped.jpg]]\n'

        content = (
            f"# Scan — {time.strftime('%Y-%m-%d %H:%M:%S')}\n\n"
            f"**Summary:** {summary}\n\n"
            f"## Extracted Text\n\n```\n{text}\n```\n\n"
            f"## Images\n\n"
            f"![[images/scan_{ts}_raw.jpg]]{warped_link}\n"
            f"---\n*Scanned by CORVUS*\n"
        )

        note_path.write_text(content, encoding='utf-8')
        return str(note_path)
