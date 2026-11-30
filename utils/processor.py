import asyncio
import json
import os
import re

LANG_MAP = {
    "tam": ("Tam", "Tamil"), "ta": ("Tam", "Tamil"), "tamil": ("Tam", "Tamil"),
    "eng": ("Eng", "English"), "en": ("Eng", "English"), "english": ("Eng", "English"),
    "hin": ("Hin", "Hindi"), "hi": ("Hin", "Hindi"), "hindi": ("Hin", "Hindi"),
    "jpn": ("Jap", "Japanese"), "ja": ("Jap", "Japanese"), "jap": ("Jap", "Japanese"), "japanese": ("Jap", "Japanese"),
    "mal": ("Mal", "Malayalam"), "ml": ("Mal", "Malayalam"), "malayalam": ("Mal", "Malayalam"),
    "tel": ("Tel", "Telugu"), "te": ("Tel", "Telugu"), "telugu": ("Tel", "Telugu"),
    "kan": ("Kan", "Kannada"), "kn": ("Kan", "Kannada"), "kannada": ("Kan", "Kannada"),
    "kor": ("Kor", "Korean"), "ko": ("Kor", "Korean"), "korean": ("Kor", "Korean"),
    "ben": ("Ben", "Bengali"), "bn": ("Ben", "Bengali"), "bengali": ("Ben", "Bengali"),
    "mar": ("Mar", "Marathi"), "mr": ("Mar", "Marathi"), "marathi": ("Mar", "Marathi"),
}

def parse_file_metadata(filename: str):
    """Extracts Season, Episode Number, and Quality (from filename or caption) for sorting & naming."""
    clean_name = filename or ""
    
    # 1. Extract Quality
    q_match = re.search(r'(360p|480p|720p|1080p|2160p|4k)', clean_name, re.IGNORECASE)
    quality = q_match.group(1).lower() if q_match else "Unknown"
    if quality == "4k":
        quality = "2160p"
        
    rank_map = {"360p": 0, "480p": 1, "720p": 2, "1080p": 3, "2160p": 4}
    quality_rank = rank_map.get(quality, 5)

    # 2. Extract Season
    s_match = re.search(r'(?:S|Season)\s*0*(\d+)', clean_name, re.IGNORECASE)
    season = int(s_match.group(1)) if s_match else None

    # 3. Extract Episode Number (Explicit patterns first)
    ep_num = None
    ep_patterns = [
        r'S\d+\s*[-_.]?\s*E0*(\d+)',           # S01E05, S01 - E05
        r'\d+x0*(\d+)',                        # 1x05
        r'(?:Episode|Ep|E)\s*[-_.]?\s*0*(\d+)' # Ep 05, E05
    ]
    for pat in ep_patterns:
        m = re.search(pat, clean_name, re.IGNORECASE)
        if m:
            ep_num = int(m.group(1))
            break

    # 4. Safe fallback: scrub Season/Audio/Codec/Quality numbers before matching standalone numbers
    if ep_num is None:
        scrubbed = re.sub(r'(?:S|Season)\s*0*\d+', ' ', clean_name, flags=re.IGNORECASE)
        scrubbed = re.sub(r'\b\d\.\d\b', ' ', scrubbed) # Ignore 2.0, 5.1, 7.1
        scrubbed = re.sub(r'\b\d{1,2}\s*-?\s*bits?\b', ' ', scrubbed, flags=re.IGNORECASE) # Ignore 8-bit, 10bit
        scrubbed = re.sub(r'\b[hx]\.?\s*26[45]\b', ' ', scrubbed, flags=re.IGNORECASE) # Ignore x264, H.265
        scrubbed = re.sub(r'\b(?:360p|480p|720p|1080p|2160p|4k)\b', ' ', scrubbed, flags=re.IGNORECASE)

        nums = re.findall(r'(?:^|[\s\-_.\[])0*(\d{1,3})(?:$|[\s\-_.\]])', scrubbed)
        for n in nums:
            val = int(n)
            if not (1990 <= val <= 2035):
                ep_num = val
                break

    return season, ep_num, quality, quality_rank


def _detect_video_quality(video_streams: list) -> str:
    """Determines exact quality (480p, 720p, 1080p, etc.) from ffprobe video dimensions."""
    # Ignore attached cover art images inside MKV files
    real_videos = [
        s for s in video_streams
        if s.get("disposition", {}).get("attached_pic", 0) == 0
    ]
    if not real_videos:
        return "Unknown"

    v = real_videos[0]
    w = int(v.get("width") or 0)
    h = int(v.get("height") or 0)

    # Handles 16:9, 4:3 (e.g., 1440x1080), and cropped ultrawide (e.g., 1920x800) accurately
    if w >= 3800 or h >= 2100:
        return "2160p"
    elif w >= 1900 or h >= 1000:
        return "1080p"
    elif w >= 1200 or h >= 700:
        return "720p"
    elif w >= 800 or h >= 450:
        return "480p"
    elif w >= 600 or h >= 340:
        return "360p"
    elif h > 0:
        return f"{h}p"
    return "Unknown"


def _detect_language(stream: dict):
    tags = stream.get("tags", {})
    lang = tags.get("language", "").lower().strip()
    title = tags.get("title", "").lower().strip()

    if lang in LANG_MAP:
        return LANG_MAP[lang]

    for key, mapped in LANG_MAP.items():
        if len(key) >= 3 and re.search(rf'\b{key}\b', title):
            return mapped

    if lang and lang != "und":
        cap = lang.capitalize()
        return (cap[:3], cap)
    return ("Und", "Unknown")


def _is_english_sub(stream: dict) -> bool:
    tags = stream.get("tags", {})
    lang = tags.get("language", "").lower().strip()
    title = tags.get("title", "").lower().strip()

    if lang in ("eng", "en", "english"):
        return True
    if re.search(r'\b(eng|english)\b', title):
        return True
    return False


async def analyze_and_remux(input_path: str, output_dir: str, anime_name: str, season: int, episode: int, fallback_quality: str = "Unknown"):
    """
    1. Runs ffprobe to inspect video resolution, audio tracks, and subtitle tracks.
    2. Extracts true quality from video metadata.
    3. Moves Tamil audio to first & default.
    4. Keeps ONLY English subtitles (removes all others).
    5. Returns (output_path, final_filename, full_audios_str, sub_str, quality).
    """
    probe_cmd = [
        "ffprobe", "-v", "quiet",
        "-print_format", "json",
        "-show_streams", input_path
    ]
    proc = await asyncio.create_subprocess_exec(
        *probe_cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE
    )

    try:
        stdout, _ = await proc.communicate()
    except asyncio.CancelledError:
        proc.kill()
        await proc.wait()
        raise

    streams = []
    if proc.returncode == 0 and stdout:
        info = json.loads(stdout.decode("utf-8", errors="ignore"))
        streams = info.get("streams", [])

    video_streams = [s for s in streams if s.get("codec_type") == "video"]
    audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
    sub_streams = [s for s in streams if s.get("codec_type") == "subtitle"]

    # 1. Use filename/caption quality if found; otherwise detect via ffprobe
    if fallback_quality and fallback_quality != "Unknown":
        quality = fallback_quality
    else:
        detected_quality = _detect_video_quality(video_streams)
        quality = detected_quality if detected_quality != "Unknown" else "Unknown"

    # 2. Process Audio Tracks (Tamil First)
    tamil_streams = []
    other_streams = []

    for s in audio_streams:
        short_l, _ = _detect_language(s)
        if short_l == "Tam":
            tamil_streams.append(s)
        else:
            other_streams.append(s)

    reordered_audio = tamil_streams + other_streams

    short_langs = []
    full_langs = []
    for s in reordered_audio:
        short_l, full_l = _detect_language(s)
        if short_l != "Und":
            short_langs.append(short_l)
            full_langs.append(full_l)

    unique_short = list(dict.fromkeys(short_langs))
    unique_full = list(dict.fromkeys(full_langs))

    if not unique_short and reordered_audio:
        unique_short = ["Audio"]
        unique_full = ["Unknown"]

    if len(unique_short) == 1 and unique_short[0] == "Tam":
        audio_tag = "Tamil"
    elif 1 <= len(unique_short) <= 3:
        audio_tag = " | ".join(unique_short)
    elif len(unique_short) > 3:
        audio_tag = "Multi"
    else:
        audio_tag = "Unknown"

    full_audios_str = ", ".join(unique_full) if unique_full else "None"

    # 3. Filter Subtitles (Keep ONLY English)
    eng_sub_streams = [s for s in sub_streams if _is_english_sub(s)]
    has_esub = len(eng_sub_streams) > 0
    sub_str = "Eng" if has_esub else "None"
    esub_tag = " ESub" if has_esub else ""

    # 4. Build Final Filename using ffprobe-detected quality
    safe_anime = re.sub(r'[\\/*?:"<>|]', '', anime_name).strip()
    season_str = f"{int(season):02d}"
    ep_str = f"{int(episode):02d}"
    q_str = quality if quality != "Unknown" else "HD"

    final_filename = f"@AnimeFireTamil [S{season_str} - E{ep_str}] {safe_anime} {q_str} {audio_tag}{esub_tag}.mkv"
    output_path = os.path.join(output_dir, final_filename)

    # 5. Remux with ffmpeg (-c copy)
    ffmpeg_cmd = ["ffmpeg", "-y", "-i", input_path]
    ffmpeg_cmd.extend(["-map", "0:v?"])

    for a_stream in reordered_audio:
        ffmpeg_cmd.extend(["-map", f"0:{a_stream['index']}"])

    for s_stream in eng_sub_streams:
        ffmpeg_cmd.extend(["-map", f"0:{s_stream['index']}"])

    ffmpeg_cmd.extend(["-map", "0:t?"])
    ffmpeg_cmd.extend(["-c", "copy"])

    if tamil_streams:
        ffmpeg_cmd.extend(["-disposition:a:0", "default"])
        for i in range(1, len(reordered_audio)):
            ffmpeg_cmd.extend([f"-disposition:a:{i}", "0"])

    ffmpeg_cmd.append(output_path)

    remux_proc = await asyncio.create_subprocess_exec(
        *ffmpeg_cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE
    )

    try:
        _, stderr = await remux_proc.communicate()
    except asyncio.CancelledError:
        remux_proc.kill()
        await remux_proc.wait()
        raise

    if remux_proc.returncode != 0 or not os.path.exists(output_path):
        raise RuntimeError(f"FFmpeg failed: {stderr.decode('utf-8', errors='ignore')[-300:]}")

    return output_path, final_filename, full_audios_str, sub_str, quality