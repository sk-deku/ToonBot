import asyncio
import json
import os
import re

LANG_MAP = {
    "tam": "Tam", "ta": "Tam", "tamil": "Tam",
    "eng": "Eng", "en": "Eng", "english": "Eng",
    "hin": "Hin", "hi": "Hin", "hindi": "Hin",
    "jpn": "Jap", "ja": "Jap", "jap": "Jap", "japanese": "Jap",
    "mal": "Mal", "ml": "Mal", "malayalam": "Mal",
    "tel": "Tel", "te": "Tel", "telugu": "Tel",
    "kan": "Kan", "kn": "Kan", "kannada": "Kan",
    "kor": "Kor", "ko": "Kor", "korean": "Kor",
    "ben": "Ben", "bn": "Ben", "bengali": "Ben",
    "mar": "Mar", "mr": "Mar", "marathi": "Mar",
}

def parse_file_metadata(filename: str):
    """Extracts Season (if any), Episode Number, Quality, and Sorting Rank."""
    clean_name = filename or ""
    
    # 1. Extract Quality
    q_match = re.search(r'(360p|480p|720p|1080p|2160p|4k)', clean_name, re.IGNORECASE)
    quality = q_match.group(1).lower() if q_match else "Unknown"
    if quality == "4k":
        quality = "2160p"
        
    rank_map = {"480p": 1, "720p": 2, "1080p": 3}
    quality_rank = rank_map.get(quality, 4)

    # 2. Extract Season (if present in filename)
    s_match = re.search(r'(?:S|Season)\s*0*(\d+)', clean_name, re.IGNORECASE)
    season = int(s_match.group(1)) if s_match else None

    # 3. Extract Episode Number
    ep_num = None
    ep_patterns = [
        r'S\d+\s*[-_.]?\s*E0*(\d+)',          # S01E05, S01 - E05
        r'\d+x0*(\d+)',                       # 1x05
        r'(?:Episode|Ep|E)\s*[-_.]?\s*0*(\d+)' # Ep 05, E05
    ]
    for pat in ep_patterns:
        m = re.search(pat, clean_name, re.IGNORECASE)
        if m:
            ep_num = int(m.group(1))
            break

    # Fallback: standalone number that isn't resolution/codec/year
    if ep_num is None:
        nums = re.findall(r'(?:^|[\s\-_.\[])0*(\d{1,3})(?:$|[\s\-_.\]])', clean_name)
        ignored = {360, 480, 720, 1080, 2160, 264, 265, 10}
        for n in nums:
            val = int(n)
            if val not in ignored and not (1990 <= val <= 2035):
                ep_num = val
                break

    return season, ep_num, quality, quality_rank


def _detect_language_name(stream: dict) -> str:
    """Identifies clean language label from ffprobe stream tags."""
    tags = stream.get("tags", {})
    lang = tags.get("language", "").lower().strip()
    title = tags.get("title", "").lower().strip()

    if lang in LANG_MAP:
        return LANG_MAP[lang]

    for key, mapped in LANG_MAP.items():
        if len(key) >= 3 and re.search(rf'\b{key}\b', title):
            return mapped

    if lang and lang != "und":
        return lang[:3].capitalize()
    return "Und"


async def analyze_and_remux(input_path: str, output_dir: str, anime_name: str, season: int, episode: int, quality: str):
    """
    1. Runs ffprobe to inspect audio tracks.
    2. Finds Tamil track and puts it first + default.
    3. Builds audio tag (Tamil / Tam | Eng | Hin / Multi).
    4. Remuxes via ffmpeg (-c copy) to the final MKV filename.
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
    stdout, _ = await proc.communicate()

    audio_streams = []
    if proc.returncode == 0 and stdout:
        info = json.loads(stdout.decode("utf-8", errors="ignore"))
        audio_streams = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]

    # Map languages and locate Tamil stream
    detected_langs = []
    tamil_streams = []
    other_streams = []

    for s in audio_streams:
        lang_label = _detect_language_name(s)
        detected_langs.append(lang_label)
        if lang_label == "Tam":
            tamil_streams.append(s)
        else:
            other_streams.append(s)

    # Reorder so Tamil audio is first
    reordered_audio = tamil_streams + other_streams
    reordered_langs = (["Tam"] * len(tamil_streams)) + [
        _detect_language_name(s) for s in other_streams
    ]

    # Deduplicate language labels while preserving order (Tamil stays first)
    unique_langs = list(dict.fromkeys([l for l in reordered_langs if l != "Und"]))
    if not unique_langs and reordered_langs:
        unique_langs = ["Audio"]

    if len(unique_langs) == 1 and unique_langs[0] == "Tam":
        audio_tag = "Tamil"
    elif 1 <= len(unique_langs) <= 3:
        audio_tag = " | ".join(unique_langs)
    elif len(unique_langs) > 3:
        audio_tag = "Multi"
    else:
        audio_tag = "Unknown"

    # Build final filename: @AnimeFireTamil [S{season} - E{episode}] {anime name} 480p Multi.mkv
    safe_anime = re.sub(r'[\\/*?:"<>|]', '', anime_name).strip()
    season_str = f"{int(season):02d}"
    ep_str = f"{int(episode):02d}"
    q_str = quality if quality != "Unknown" else "HD"

    final_filename = f"@AnimeFireTamil [S{season_str} - E{ep_str}] {safe_anime} {q_str} {audio_tag}.mkv"
    output_path = os.path.join(output_dir, final_filename)

    # Remux with ffmpeg (-c copy = instant, lossless, low RAM)
    ffmpeg_cmd = ["ffmpeg", "-y", "-i", input_path]
    ffmpeg_cmd.extend(["-map", "0:v?"])

    for a_stream in reordered_audio:
        ffmpeg_cmd.extend(["-map", f"0:{a_stream['index']}"])

    ffmpeg_cmd.extend(["-map", "0:s?", "-map", "0:t?"])
    ffmpeg_cmd.extend(["-c", "copy"])

    # Set Tamil (index 0) as default, clear default flag on all other audio streams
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
    _, stderr = await remux_proc.communicate()

    if remux_proc.returncode != 0 or not os.path.exists(output_path):
        raise RuntimeError(f"FFmpeg failed: {stderr.decode('utf-8', errors='ignore')[-300:]}")

    return output_path, final_filename, audio_tag