#!/usr/bin/env python3
"""Compact media & FFmpeg environment/hardware probe for Antigravity.

Outputs minimal, high-signal JSON so the agent never wastes tokens parsing
raw ffprobe dumps or guessing GPU/encoder support.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

MIN_RECOMMENDED_MAJOR = 7
CACHE_PATH = Path(tempfile.gettempdir()) / "agy_ffmpeg_env_cache.json"
IMAGE_SUB_CODECS = {
    "hdmv_pgs_subtitle",
    "dvd_subtitle",
    "dvb_subtitle",
    "xsub",
}


def _run(cmd: list[str], timeout: int = 15) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        stdin=subprocess.DEVNULL,
    )


def _parse_frac(val: str | None) -> float | None:
    if not val or val in ("0/0", "N/A"):
        return None
    if "/" in val:
        num, den = val.split("/", 1)
        try:
            d = float(den)
            return round(float(num) / d, 3) if d != 0 else None
        except ValueError:
            return None
    try:
        return round(float(val), 3)
    except ValueError:
        return None


def _bit_depth(stream: dict[str, Any]) -> int | None:
    raw = stream.get("bits_per_raw_sample")
    if raw and str(raw).isdigit():
        return int(raw)
    pf = stream.get("pix_fmt", "")
    for depth in (16, 14, 12, 10):
        if f"{depth}le" in pf or f"{depth}be" in pf or f"p0{depth}" in pf:
            return depth
    if pf:
        return 8
    return None


def _has_alpha(pix_fmt: str) -> bool:
    if not pix_fmt:
        return False
    return bool(re.search(r"(^yuva|^rgba|^bgra|^argb|^abgr|^ya\d|^gbrap|rgba|bgra)", pix_fmt))


def _detect_rotation(stream: dict[str, Any]) -> int:
    tags = stream.get("tags") or {}
    if "rotate" in tags:
        try:
            return int(float(tags["rotate"])) % 360
        except ValueError:
            pass
    for sd in stream.get("side_data_list") or []:
        if "rotation" in sd:
            try:
                return int(float(sd["rotation"])) % 360
            except (ValueError, TypeError):
                pass
    return 0


def _detect_hdr(stream: dict[str, Any]) -> str | bool:
    side_data = stream.get("side_data_list") or []
    sd_types = {str(sd.get("side_data_type", "")).lower() for sd in side_data}
    if any("dovi" in t or "dolby vision" in t for t in sd_types):
        return "DoVi"
    if any("hdr10+" in t or "dynamic hdr" in t for t in sd_types):
        return "HDR10+"
    trc = (stream.get("color_transfer") or "").lower()
    if trc == "smpte2084":
        return "HDR10"
    if trc == "arib-std-b67":
        return "HLG"
    return False


def probe_media(path: str) -> dict[str, Any]:
    p = Path(path)
    if not p.exists():
        return {"file": path, "error": "file_not_found"}

    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return {"file": path, "error": "ffprobe_not_found"}

    res = _run(
        [
            ffprobe,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            "-show_chapters",
            str(p),
        ],
        timeout=30,
    )
    if res.returncode != 0:
        return {
            "file": path,
            "error": "ffprobe_failed",
            "detail": (res.stderr or "").strip()[:300],
        }

    data = json.loads(res.stdout)
    fmt = data.get("format") or {}
    duration = float(fmt["duration"]) if fmt.get("duration") else None
    size_bytes = int(fmt["size"]) if fmt.get("size") else p.stat().st_size
    bitrate_kbps = round(int(fmt["bit_rate"]) / 1000) if fmt.get("bit_rate") else None

    videos: list[dict[str, Any]] = []
    audios: list[dict[str, Any]] = []
    subs: list[dict[str, Any]] = []
    warnings: list[str] = []

    for s in data.get("streams") or []:
        ctype = s.get("codec_type")
        disp = s.get("disposition") or {}
        tags = s.get("tags") or {}

        if ctype == "video":
            if disp.get("attached_pic") == 1:
                videos.append(
                    {
                        "index": s.get("index"),
                        "codec": s.get("codec_name"),
                        "attached_pic": True,
                    }
                )
                continue

            r_fps = _parse_frac(s.get("r_frame_rate"))
            avg_fps = _parse_frac(s.get("avg_frame_rate"))
            vfr = False
            if r_fps and avg_fps and r_fps > 0 and avg_fps > 0:
                ratio = abs(r_fps - avg_fps) / max(r_fps, avg_fps)
                if ratio > 0.02 or r_fps > 240:
                    vfr = True

            pf = s.get("pix_fmt") or ""
            bd = _bit_depth(s)
            hdr = _detect_hdr(s)
            rot = _detect_rotation(s)
            field_order = (s.get("field_order") or "").lower()
            interlaced = field_order in {"tt", "bb", "tb", "bt"}

            v_entry: dict[str, Any] = {
                "index": s.get("index"),
                "codec": s.get("codec_name"),
                "profile": s.get("profile"),
                "width": s.get("width"),
                "height": s.get("height"),
                "sar": s.get("sample_aspect_ratio") or "1:1",
                "pix_fmt": pf,
                "bit_depth": bd,
                "r_fps": r_fps,
                "avg_fps": avg_fps,
                "vfr": vfr,
                "hdr": hdr,
            }
            if _has_alpha(pf):
                v_entry["alpha"] = True
            if rot:
                v_entry["rotation"] = rot
            if interlaced:
                v_entry["interlaced"] = field_order
            color = {
                k: v
                for k, v in (
                    ("primaries", s.get("color_primaries")),
                    ("transfer", s.get("color_transfer")),
                    ("space", s.get("color_space")),
                    ("range", s.get("color_range")),
                )
                if v
            }
            if color:
                v_entry["color"] = color
            if s.get("bit_rate"):
                v_entry["bitrate_kbps"] = round(int(s["bit_rate"]) / 1000)

            videos.append(v_entry)

            if hdr:
                warnings.append(
                    f"HDR ({hdr}) video: preserve 10-bit+metadata or tone-map before SDR yuv420p"
                )
            elif bd and bd >= 10:
                warnings.append("10-bit SDR source (not HDR): do not tone-map")
            if vfr:
                warnings.append("VFR suspected: avoid -c copy cuts; conform FPS on re-encode")
            if interlaced:
                warnings.append(f"Interlaced ({field_order}): deinterlace with bwdif/bwdif_cuda")
            if v_entry.get("alpha"):
                warnings.append("Alpha channel present: standard H.264/HEVC drops alpha")

        elif ctype == "audio":
            a_entry: dict[str, Any] = {
                "index": s.get("index"),
                "codec": s.get("codec_name"),
                "channels": s.get("channels"),
                "layout": s.get("channel_layout"),
                "sample_rate": int(s["sample_rate"]) if s.get("sample_rate") else None,
            }
            if s.get("bit_rate"):
                a_entry["bitrate_kbps"] = round(int(s["bit_rate"]) / 1000)
            if tags.get("language"):
                a_entry["lang"] = tags["language"]
            if tags.get("title"):
                a_entry["title"] = tags["title"]
            if disp.get("default") == 1:
                a_entry["default"] = True
            audios.append(a_entry)

        elif ctype == "subtitle":
            codec = s.get("codec_name") or ""
            sub_entry: dict[str, Any] = {
                "index": s.get("index"),
                "codec": codec,
                "image_based": codec in IMAGE_SUB_CODECS,
            }
            if tags.get("language"):
                sub_entry["lang"] = tags["language"]
            if tags.get("title"):
                sub_entry["title"] = tags["title"]
            if disp.get("default") == 1:
                sub_entry["default"] = True
            if disp.get("forced") == 1:
                sub_entry["forced"] = True
            subs.append(sub_entry)

    if len(audios) > 1 or len(subs) > 1:
        warnings.append("Multiple audio/subtitle tracks: use explicit -map (or -map 0)")
    if any(s["image_based"] for s in subs):
        warnings.append("Image-based subtitles cannot be muxed into MP4 as mov_text")

    out: dict[str, Any] = {
        "file": str(p),
        "size_mb": round(size_bytes / (1024 * 1024), 2),
        "container": fmt.get("format_name"),
        "duration_s": round(duration, 3) if duration is not None else None,
        "bitrate_kbps": bitrate_kbps,
        "video": videos,
        "audio": audios,
    }
    if subs:
        out["subtitles"] = subs
    chapters = data.get("chapters") or []
    if chapters:
        out["chapters"] = len(chapters)
    if warnings:
        out["warnings"] = warnings
    return out


def _test_ffmpeg_cmd(args: list[str], timeout: int = 8) -> bool:
    try:
        r = _run(["ffmpeg", "-hide_banner", "-v", "error", *args], timeout=timeout)
        return r.returncode == 0
    except Exception:
        return False


def _detect_pkg_update(check_remote: bool) -> dict[str, Any]:
    info: dict[str, Any] = {}
    if shutil.which("pacman"):
        info["pkg_manager"] = "pacman"
        info["upgrade_cmd"] = "sudo pacman -Syu ffmpeg"
        try:
            r = _run(["pacman", "-Qu", "ffmpeg"], timeout=5)
            if r.returncode == 0 and r.stdout.strip():
                info["update_available"] = True
                info["pending_version"] = r.stdout.strip()
        except Exception:
            pass
        if check_remote and not info.get("update_available") and shutil.which("checkupdates"):
            try:
                r = _run(["checkupdates"], timeout=15)
                for line in r.stdout.splitlines():
                    if line.startswith("ffmpeg "):
                        info["update_available"] = True
                        info["pending_version"] = line.strip()
                        break
            except Exception:
                pass
    elif shutil.which("apt-get"):
        info["pkg_manager"] = "apt"
        info["upgrade_cmd"] = "sudo apt update && sudo apt install --only-upgrade ffmpeg"
    elif shutil.which("dnf"):
        info["pkg_manager"] = "dnf"
        info["upgrade_cmd"] = "sudo dnf upgrade ffmpeg"
    elif shutil.which("brew"):
        info["pkg_manager"] = "brew"
        info["upgrade_cmd"] = "brew upgrade ffmpeg"
        if check_remote:
            try:
                r = _run(["brew", "outdated", "--quiet", "ffmpeg"], timeout=15)
                if r.returncode == 0 and r.stdout.strip():
                    info["update_available"] = True
                    info["pending_version"] = r.stdout.strip()
            except Exception:
                pass
    return info


def _parse_version(ver_line: str) -> tuple[str, int | None]:
    m = re.search(r"ffmpeg version\s+(\S+)", ver_line)
    ver_str = m.group(1) if m else "unknown"
    m_num = re.search(r"n?(\d+)\.(\d+)", ver_str)
    major = int(m_num.group(1)) if m_num else None
    return ver_str, major


def probe_env(use_cache: bool = True, check_update: bool = False) -> dict[str, Any]:
    ffmpeg_bin = shutil.which("ffmpeg")
    ffprobe_bin = shutil.which("ffprobe")
    if not ffmpeg_bin or not ffprobe_bin:
        pkg = _detect_pkg_update(False)
        return {
            "ok": False,
            "missing": [n for n, b in (("ffmpeg", ffmpeg_bin), ("ffprobe", ffprobe_bin)) if not b],
            **pkg,
        }

    st = os.stat(ffmpeg_bin)
    cache_key = f"{ffmpeg_bin}:{st.st_mtime_ns}:{st.st_size}:{datetime.date.today().isoformat()}"
    if use_cache and not check_update and CACHE_PATH.exists():
        try:
            cached = json.loads(CACHE_PATH.read_text())
            if cached.get("_cache_key") == cache_key:
                cached.pop("_cache_key", None)
                return cached
        except Exception:
            pass

    ver_out = _run([ffmpeg_bin, "-version"], timeout=5).stdout
    first_line = ver_out.splitlines()[0] if ver_out else ""
    ver_str, major = _parse_version(first_line)

    enc_out = _run([ffmpeg_bin, "-hide_banner", "-encoders"], timeout=5).stdout
    flt_out = _run([ffmpeg_bin, "-hide_banner", "-filters"], timeout=5).stdout

    def has_enc(name: str) -> bool:
        return bool(re.search(rf"^\s*[A-Z.]+\s+{re.escape(name)}\b", enc_out, re.M))

    def has_flt(name: str) -> bool:
        return bool(re.search(rf"^\s*[A-Z.]+\s+{re.escape(name)}\b", flt_out, re.M))

    sw_encoders = {
        k: has_enc(k)
        for k in ("libx264", "libx265", "libsvtav1", "libvpx-vp9", "prores_ks", "dnxhd", "libopus", "aac", "flac")
    }
    key_filters = {
        k: has_flt(k)
        for k in (
            "zscale",
            "tonemap",
            "libplacebo",
            "libvmaf",
            "ssim",
            "xpsnr",
            "loudnorm",
            "rubberband",
            "vidstabdetect",
            "subtitles",
            "bwdif",
            "scale_cuda",
            "bwdif_cuda",
            "overlay_cuda",
        )
    }
    has_soxr = "--enable-libsoxr" in ver_out

    # Runtime-verify GPU encoders/filters (short-circuit per vendor to avoid wasted spawns)
    hw_verified: dict[str, bool] = {}
    if has_enc("h264_nvenc"):
        nv_ok = _test_ffmpeg_cmd(
            ["-f", "lavfi", "-i", "testsrc2=s=256x256:d=0.05", "-c:v", "h264_nvenc", "-f", "null", "-"]
        )
        hw_verified["h264_nvenc"] = nv_ok
        if nv_ok:
            if has_enc("hevc_nvenc"):
                hw_verified["hevc_nvenc"] = _test_ffmpeg_cmd(
                    ["-f", "lavfi", "-i", "testsrc2=s=256x256:d=0.05", "-c:v", "hevc_nvenc", "-f", "null", "-"]
                )
                hw_verified["hevc_nvenc_10bit"] = _test_ffmpeg_cmd(
                    [
                        "-f", "lavfi", "-i", "testsrc2=s=256x256:d=0.05",
                        "-pix_fmt", "p010le", "-c:v", "hevc_nvenc", "-f", "null", "-",
                    ]
                )
            if has_enc("av1_nvenc"):
                hw_verified["av1_nvenc"] = _test_ffmpeg_cmd(
                    ["-f", "lavfi", "-i", "testsrc2=s=256x256:d=0.05", "-c:v", "av1_nvenc", "-f", "null", "-"]
                )
            if key_filters.get("scale_cuda"):
                hw_verified["scale_cuda"] = _test_ffmpeg_cmd(
                    [
                        "-init_hw_device", "cuda",
                        "-f", "lavfi", "-i", "testsrc2=s=256x256:d=0.05",
                        "-vf", "format=nv12,hwupload_cuda,scale_cuda=128:128,hwdownload,format=nv12",
                        "-f", "null", "-",
                    ],
                    timeout=30,
                )
    if platform.system() == "Darwin":
        for enc in ("h264_videotoolbox", "hevc_videotoolbox"):
            if has_enc(enc):
                hw_verified[enc] = _test_ffmpeg_cmd(
                    ["-f", "lavfi", "-i", "testsrc2=s=256x256:d=0.05", "-c:v", enc, "-f", "null", "-"]
                )
    elif not hw_verified.get("h264_nvenc"):
        if Path("/dev/dri/renderD128").exists():
            if has_enc("h264_vaapi"):
                va_ok = _test_ffmpeg_cmd(
                    [
                        "-vaapi_device", "/dev/dri/renderD128",
                        "-f", "lavfi", "-i", "testsrc2=s=256x256:d=0.05",
                        "-vf", "format=nv12,hwupload", "-c:v", "h264_vaapi", "-f", "null", "-",
                    ]
                )
                hw_verified["h264_vaapi"] = va_ok
                if va_ok:
                    for enc in ("hevc_vaapi", "av1_vaapi"):
                        if has_enc(enc):
                            hw_verified[enc] = _test_ffmpeg_cmd(
                                [
                                    "-vaapi_device", "/dev/dri/renderD128",
                                    "-f", "lavfi", "-i", "testsrc2=s=256x256:d=0.05",
                                    "-vf", "format=nv12,hwupload", "-c:v", enc, "-f", "null", "-",
                                ]
                            )
            if has_enc("h264_qsv"):
                qsv_ok = _test_ffmpeg_cmd(
                    [
                        "-init_hw_device", "qsv=hw", "-filter_hw_device", "hw",
                        "-f", "lavfi", "-i", "testsrc2=s=256x256:d=0.05",
                        "-c:v", "h264_qsv", "-f", "null", "-",
                    ]
                )
                hw_verified["h264_qsv"] = qsv_ok
                if qsv_ok and has_enc("hevc_qsv"):
                    hw_verified["hevc_qsv"] = _test_ffmpeg_cmd(
                        [
                            "-init_hw_device", "qsv=hw", "-filter_hw_device", "hw",
                            "-f", "lavfi", "-i", "testsrc2=s=256x256:d=0.05",
                            "-c:v", "hevc_qsv", "-f", "null", "-",
                        ]
                    )

    pkg_info = _detect_pkg_update(check_update)
    outdated = major is not None and major < MIN_RECOMMENDED_MAJOR

    env: dict[str, Any] = {
        "ok": True,
        "ffmpeg_version": ver_str,
        "outdated": outdated,
        "cpu_threads": os.cpu_count(),
        "hw_verified": hw_verified,
        "sw_encoders": [k for k, v in sw_encoders.items() if v],
        "key_filters": [k for k, v in key_filters.items() if v],
        "libsoxr": has_soxr,
        **pkg_info,
    }

    if outdated:
        env["update_warning"] = (
            f"FFmpeg {ver_str} is below recommended {MIN_RECOMMENDED_MAJOR}.0+; "
            f"upgrade via: {pkg_info.get('upgrade_cmd', 'your package manager')}"
        )

    try:
        CACHE_PATH.write_text(json.dumps({"_cache_key": cache_key, **env}))
    except Exception:
        pass
    return env


def format_compact_json(obj: Any) -> str:
    """Pretty JSON with flat string arrays collapsed onto single lines."""
    raw = json.dumps(obj, indent=2, ensure_ascii=False)
    return re.sub(
        r"\[\n\s+((?:\"(?:\\.|[^\"\\\n])*\"(?:,\n\s+)?)+)\n\s+\]",
        lambda m: "[" + re.sub(r",\n\s+", ", ", m.group(1)) + "]",
        raw,
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="Compact FFmpeg media & environment probe")
    ap.add_argument("files", nargs="*", help="Media file(s) to inspect")
    ap.add_argument("--env", action="store_true", help="Include runtime-verified FFmpeg/GPU env info")
    ap.add_argument("--check-update", action="store_true", help="Also check package manager for FFmpeg updates")
    ap.add_argument("--no-cache", action="store_true", help="Bypass cached --env probe")
    args = ap.parse_args()

    if not args.files and not args.env and not args.check_update:
        ap.print_help()
        return 2

    result: dict[str, Any] = {}
    if args.env or args.check_update:
        result["env"] = probe_env(use_cache=not args.no_cache, check_update=args.check_update)

    if len(args.files) == 1:
        result["media"] = probe_media(args.files[0])
    elif len(args.files) > 1:
        result["media"] = [probe_media(f) for f in args.files]

    print(format_compact_json(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
