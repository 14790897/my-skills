# -*- coding: utf-8 -*-
"""Shared OCR engine factory for the redaction pipeline (ocr_dense / ocr_scan_par / ocr_pick).

Default (首选, 2026-12-28): rapidocr 3.10.1 + PP-OCRv6 small ONNX on CPU
(see 调研/OCR选型调研.md; validated on 50 bench frames + 401 post-redaction verify frames).
The package lives in an isolated venv (project dir, e.g. 调研/venv_ocr) so it cannot clash with the FunASR/torch
system environment:

    python -m venv 调研/venv_ocr
    调研/venv_ocr/Scripts/python.exe -m pip install rapidocr==3.10.1 onnxruntime==1.26.0

Run the scripts with that venv python to get PP-OCRv6 small. When `rapidocr` (3.x) is not
importable (e.g. plain system python), we fall back to legacy rapidocr_onnxruntime (PP-OCRv4).
Override with env OCR_ENGINE=v6small|legacy.
"""
import os
import sys

import numpy as np

ENGINE_ENV = "OCR_ENGINE"


def engine_name(preferred=None):
    want = (preferred or os.environ.get(ENGINE_ENV, "auto")).lower()
    if want in ("v6small", "rapidocr3", "rapidocr"):
        return "v6small"
    if want in ("legacy", "v4", "rapidocr_onnxruntime"):
        return "legacy"
    try:
        import rapidocr  # noqa: F401
        return "v6small"
    except Exception:
        return "legacy"


def make_engine(threads=2, preferred=None, strict=False):
    """Return (engine, name). name is 'v6small' or 'legacy'.

    Strict rule (2027-01-02 lesson): when caller explicitly requests v6small (OCR_ENGINE=v6small,
    preferred='v6small'/'strict-v6small', or strict=True), NEVER silently fall back to legacy PP-OCRv4
    (spawn workers running under system python did exactly that and produced v4 results unnoticed).
    Only OCR_ENGINE=auto (default when nothing requested) may fall back.
    """
    want_raw = (preferred or os.environ.get(ENGINE_ENV, "auto")).lower()
    explicit_v6 = strict or want_raw in ("v6small", "rapidocr3", "rapidocr", "strict-v6small")
    name = engine_name(preferred)
    if name == "v6small" or explicit_v6:
        try:
            from rapidocr import RapidOCR
            from rapidocr.utils.typings import LangDet, LangRec, ModelType, OCRVersion
        except Exception as e:
            if explicit_v6:
                raise RuntimeError(
                    "PP-OCRv6 small (rapidocr 3.x) is NOT importable in this Python (%s); "
                    "refusing legacy PP-OCRv4 fallback because v6small was explicitly requested. "
                    "Run with the OCR venv python." % sys.executable
                ) from e
        else:
            eng = RapidOCR(params={
                "Global.log_level": "warning",
                "Global.use_cls": False,
                "EngineConfig.onnxruntime.intra_op_num_threads": threads,
                "EngineConfig.onnxruntime.inter_op_num_threads": 1,
                "Det.ocr_version": OCRVersion.PPOCRV6, "Det.model_type": ModelType.SMALL, "Det.lang_type": LangDet.CH,
                "Rec.ocr_version": OCRVersion.PPOCRV6, "Rec.model_type": ModelType.SMALL, "Rec.lang_type": LangRec.CH,
            })
            return eng, "v6small"
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR(intra_op_num_threads=threads, inter_op_num_threads=1), "legacy"


def run(eng, name, img):
    """OCR one BGR image -> list of {"text", "score", "box": [8 floats in full-res coords]}."""
    if name == "v6small":
        res = eng(img)
        boxes = res.boxes if res.boxes is not None else []
        txts = res.txts or []
        scores = res.scores or []
        return [{"text": str(t), "score": float(s),
                 "box": [round(float(v), 1) for v in np.asarray(b, dtype=float).reshape(-1)]}
                for b, t, s in zip(boxes, txts, scores)]
    res, _ = eng(img)
    out = []
    for r in (res or []):
        pts = [round(float(v), 1) for v in np.asarray(r[0], dtype=float).reshape(-1)]
        out.append({"text": r[1], "score": float(r[2]), "box": pts})
    return out
