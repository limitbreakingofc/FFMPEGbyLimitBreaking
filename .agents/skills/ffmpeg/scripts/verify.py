#!/usr/bin/env python3
"""Post-render verification, faststart check, contact sheet, and VMAF/SSIM."""

from __future__ import annotations

import argparse
import json
import os
import re
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any

# Reuse compact media probe and formatter from sibling script
sys.path.insert(0, str(Path(__file__).resolve().parent))
from probe import format_compact_json, probe_media  # noqa: E402

MP4_EXTS = {".mp4", ".mov", ".m4a", ".m4v", ".3gp"}


def check_mp4_faststart(path: Path) -> bool | None:
    """Return True if moov atom precedes mdat atom (progressive playback)."""
    if path.suffix.lower() not in MP4_EXTS:
        return None
    try:
        file_size = path.stat().st_size
        offset = 0
        with path.open("rb") as f:
            while offset + 8 <= file_size:
                f.seek(offset)
                header = f.read(8)
                if len(header) < 8:
                    break
                size, atom_type = struct.unpack(">I4s", header)
                if size == 1:
                    ext = f.read(8)
                    if len(ext) < 8:
                        break
                    size = struct.unpack(">Q", ext)[0]
                elif size == 0:
                    size = file_size - offset
                if atom_type == b"moov":
                    return True
                if atom_type == b"mdat":
                    return False
                if size < 8:
                    break
                offset += size
    except OSError:
        return None
    return None


def check_decode_integrity(path: Path) -> dict[str, Any]:
    r = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-i", str(path), "-f", "null", "-"],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=300,
    )
    errs = [line.strip() for line in (r.stderr or "").splitlines() if line.strip()]
    return {"ok": r.returncode == 0 and not errs, "errors": errs[:10]}


def generate_contact_sheet(
    path: Path,
    sheet_path: Path,
    duration_s: float | None,
    tiles: str = "3x2",
    tile_width: int = 640,
) -> dict[str, Any]:
    m = re.match(r"^(\d+)x(\d+)$", tiles.lower())
    if not m:
        return {"ok": False, "error": f"invalid tiles format: {tiles}"}
    cols, rows = int(m.group(1)), int(m.group(2))
    total = cols * rows

    dur = duration_s or 1.0
    if dur <= 0.2:
        vf = f"scale={tile_width}:-2:flags=lanczos,tile={cols}x{rows}"
        cmd = [
            "ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error",
            "-i", str(path), "-frames:v", "1", "-vf", vf, str(sheet_path),
        ]
    else:
        # Sample evenly from 8% to 92% using fast input seeking per tile
        start = dur * 0.08
        end = dur * 0.92
        step = (end - start) / max(total - 1, 1)
        timestamps = [round(start + i * step, 3) for i in range(total)]

        cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error"]
        for ts in timestamps:
            cmd.extend(["-ss", str(ts), "-i", str(path)])

        filter_parts: list[str] = []
        concat_inputs: list[str] = []
        for i in range(total):
            filter_parts.append(
                f"[{i}:v]trim=end_frame=1,setpts=PTS-STARTPTS,"
                f"scale={tile_width}:-2:flags=lanczos,setsar=1:1[f{i}]"
            )
            concat_inputs.append(f"[f{i}]")
        filter_parts.append(
            f"{''.join(concat_inputs)}concat=n={total}:v=1:a=0,tile={cols}x{rows}:padding=4:margin=4[out]"
        )
        cmd.extend(
            [
                "-filter_complex",
                ";".join(filter_parts),
                "-map",
                "[out]",
                "-frames:v",
                "1",
                str(sheet_path),
            ]
        )

    r = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)
    if r.returncode != 0 or not sheet_path.exists():
        return {"ok": False, "error": (r.stderr or "sheet_generation_failed").strip()[:300]}
    return {"ok": True, "path": str(sheet_path), "tiles": tiles}


def measure_quality(
    distorted: Path,
    reference: Path,
    ref_probe: dict[str, Any],
    use_vmaf: bool,
    use_ssim: bool,
) -> dict[str, Any]:
    metrics: dict[str, Any] = {}
    ref_v = [v for v in ref_probe.get("video", []) if not v.get("attached_pic")]
    if not ref_v:
        return {"error": "reference_has_no_video"}
    rw, rh = ref_v[0]["width"], ref_v[0]["height"]
    vmaf_threads = min(os.cpu_count() or 4, 16)

    # Align distorted and reference by frame index in a shared timebase (immune to MKV/MP4 rounding)
    if use_vmaf and use_ssim:
        fg = (
            f"[0:v]scale={rw}:{rh}:flags=bicubic,settb=AVTB,setpts=N/FRAME_RATE/TB,split=2[d1][d2];"
            f"[1:v]settb=AVTB,setpts=N/FRAME_RATE/TB,split=2[r1][r2];"
            f"[d1][r1]libvmaf=n_threads={vmaf_threads}[vmaf_out];"
            f"[d2][r2]ssim[ssim_out]"
        )
        map_args = ["-map", "[vmaf_out]", "-map", "[ssim_out]"]
    elif use_vmaf:
        fg = (
            f"[0:v]scale={rw}:{rh}:flags=bicubic,settb=AVTB,setpts=N/FRAME_RATE/TB[dist];"
            f"[1:v]settb=AVTB,setpts=N/FRAME_RATE/TB[ref];"
            f"[dist][ref]libvmaf=n_threads={vmaf_threads}"
        )
        map_args = []
    else:
        fg = (
            f"[0:v]scale={rw}:{rh}:flags=bicubic,settb=AVTB,setpts=N/FRAME_RATE/TB[dist];"
            f"[1:v]settb=AVTB,setpts=N/FRAME_RATE/TB[ref];"
            f"[dist][ref]ssim"
        )
        map_args = []

    r = subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-nostdin",
            "-i", str(distorted), "-i", str(reference),
            "-filter_complex", fg, *map_args, "-f", "null", "-",
        ],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=600,
    )
    stderr = r.stderr or ""
    if use_vmaf:
        m = re.search(r"VMAF score:\s*([0-9.]+)", stderr)
        if m:
            metrics["vmaf"] = round(float(m.group(1)), 2)
        else:
            metrics["vmaf_error"] = stderr[-250:].strip()
    if use_ssim:
        m = re.search(r"All:([0-9.]+)", stderr)
        if m:
            metrics["ssim"] = round(float(m.group(1)), 5)
        else:
            metrics["ssim_error"] = stderr[-250:].strip()

    return metrics


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify FFmpeg output quality and integrity")
    ap.add_argument("output", help="Rendered output file to verify")
    ap.add_argument("--source", help="Original input file for delta comparison / quality metrics")
    ap.add_argument("--sheet", help="Generate a visual contact sheet PNG at this path")
    ap.add_argument("--tiles", default="3x2", help="Contact sheet grid (default: 3x2)")
    ap.add_argument("--check-decode", action="store_true", help="Full bitstream decode error scan")
    ap.add_argument("--vmaf", action="store_true", help="Measure VMAF score against --source")
    ap.add_argument("--ssim", action="store_true", help="Measure SSIM score against --source")
    args = ap.parse_args()

    out_path = Path(args.output)
    out_probe = probe_media(str(out_path))
    if "error" in out_probe:
        print(json.dumps({"ok": False, "output": out_probe}, indent=2))
        return 1

    issues: list[str] = []
    if out_path.stat().st_size == 0:
        issues.append("output_file_empty")

    faststart = check_mp4_faststart(out_path)
    if faststart is False:
        issues.append("mp4_missing_faststart_moov_after_mdat")

    report: dict[str, Any] = {
        "ok": True,
        "output": out_probe,
    }
    if faststart is not None:
        report["faststart"] = faststart

    src_probe: dict[str, Any] | None = None
    if args.source:
        src_probe = probe_media(args.source)
        if "error" not in src_probe:
            diff: dict[str, Any] = {}
            if src_probe.get("size_mb"):
                diff["size_ratio"] = round(out_probe["size_mb"] / src_probe["size_mb"], 3)
            if src_probe.get("duration_s") is not None and out_probe.get("duration_s") is not None:
                delta = round(out_probe["duration_s"] - src_probe["duration_s"], 3)
                diff["duration_delta_s"] = delta
            src_v = [v for v in src_probe.get("video", []) if not v.get("attached_pic")]
            out_v = [v for v in out_probe.get("video", []) if not v.get("attached_pic")]
            if src_v and out_v:
                if src_v[0].get("hdr") and not out_v[0].get("hdr"):
                    diff["hdr_changed"] = f"{src_v[0]['hdr']} -> SDR"
            if len(out_probe.get("audio", [])) < len(src_probe.get("audio", [])):
                diff["audio_tracks_reduced"] = (
                    f"{len(src_probe['audio'])} -> {len(out_probe['audio'])}"
                )
            report["vs_source"] = diff

    if args.check_decode:
        dec = check_decode_integrity(out_path)
        report["decode_check"] = dec
        if not dec["ok"]:
            issues.append("decode_errors_detected")

    if args.sheet:
        out_v = [v for v in out_probe.get("video", []) if not v.get("attached_pic")]
        if out_v:
            report["contact_sheet"] = generate_contact_sheet(
                out_path, Path(args.sheet), out_probe.get("duration_s"), args.tiles
            )
        else:
            report["contact_sheet"] = {"ok": False, "error": "no_video_stream"}

    if args.vmaf or args.ssim:
        if not args.source or not src_probe or "error" in src_probe:
            issues.append("metrics_require_source")
        else:
            report["quality_metrics"] = measure_quality(
                out_path, Path(args.source), src_probe, args.vmaf, args.ssim
            )

    if issues:
        report["issues"] = issues
        if "output_file_empty" in issues or "decode_errors_detected" in issues:
            report["ok"] = False

    print(format_compact_json(report))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
