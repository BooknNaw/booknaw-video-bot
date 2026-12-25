import os
import re
import math
import json
import wave
import base64
import asyncio
import subprocess
import urllib.request
import textwrap
import edge_tts

PAYLOAD_RAW = os.environ.get("VIDEO_PAYLOAD", "{}")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
data = json.loads(PAYLOAD_RAW)
video_mode = data.get("mode", "story")
raw_title = data.get("title", "Smart Travel Deals 2027").split("#")[0].strip()
hook_headline = data.get("hook_headline", raw_title[:38]).upper()
script_text = data.get("script", "Compare flights and explore global travel deals at BooknNaw Deals.")

# Force clean pronunciation: always speak "Book Now Deals" clearly, never mangled URL spelling
spoken_script = re.sub(r"booknnawdeals\.com", "Book Now Deals", script_text, flags=re.IGNORECASE)
spoken_script = re.sub(r"booknawdeals\.com", "Book Now Deals", spoken_script, flags=re.IGNORECASE)
spoken_script = re.sub(r"booknnaw", "Book Now", spoken_script, flags=re.IGNORECASE)

video_urls = data.get("video_urls", [])
blog_url = data.get("blog_url", "https://booknawdeals.com")

def get_media_duration(media_path):
    try:
        res = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", media_path],
            capture_output=True, text=True, check=True
        )
        return float(res.stdout.strip())
    except Exception:
        return 0.0

def try_gemini_studio_voice():
    if not GEMINI_API_KEY:
        print("GEMINI_API_KEY empty in env.")
        return False
    endpoint = (
        "https://generativelanguage." + "googleapis.com"
        + "/v1beta/models/gemini-2.5-flash-preview-tts:generateContent?key="
        + GEMINI_API_KEY
    )
    prompt_text = (
        "Read this travel short script aloud in a lively, warm, enthusiastic female travel vlogger voice "
        "(like a Google Vids host), with crisp energy and natural pauses:\n\n" + spoken_script
    )
    payload = {
        "contents": [{"parts": [{"text": prompt_text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {
                        "voiceName": "Aoede"
                    }
                }
            }
        }
    }
    try:
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            res_json = json.loads(resp.read().decode("utf-8"))
            parts = res_json["candidates"][0]["content"]["parts"]
            for p in parts:
                if "inlineData" in p and p["inlineData"].get("data"):
                    raw_bytes = base64.b64decode(p["inlineData"]["data"])
                    # Gemini TTS returns 24kHz 16-bit mono PCM; wrap into proper WAV then convert to MP3
                    with wave.open("voice_gemini.wav", "wb") as wf:
                        wf.setnchannels(1)
                        wf.setsampwidth(2)
                        wf.setframerate(24000)
                        wf.writeframes(raw_bytes)
                    subprocess.run([
                        "ffmpeg", "-y", "-i", "voice_gemini.wav", "-ar", "44100", "-ac", "2", "-b:a", "128k", "voice.mp3"
                    ], check=True)
                    dur = get_media_duration("voice.mp3")
                    if dur > 5.0:
                        print(f"SUCCESS: Google AI Studio (Aoede) Studio Voice Generated! ({round(dur, 1)}s)")
                        return True
    except Exception as e:
        print(f"Gemini Studio TTS note: {e}")
    return False

async def generate_voiceover_and_cues():
    used_gemini_tts = try_gemini_studio_voice()
    cues = []

    if not used_gemini_tts:
        natural_text = spoken_script.replace(". ", "! ").replace(" — ", ", ")
        communicate = edge_tts.Communicate(
            natural_text,
            "en-US-EmmaMultilingualNeural",
            rate="+8%",
            pitch="+2Hz"
        )
        with open("voice.mp3", "wb") as audio_file:
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    audio_file.write(chunk["data"])
                elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                    offset_sec = chunk.get("offset", 0) / 10000000.0
                    dur_sec = chunk.get("duration", 5000000) / 10000000.0
                    text = chunk.get("text", "").replace("Book Now", "BooknNaw").strip()
                    if text:
                        words = text.split()
                        chunks_of_words = [" ".join(words[i:i+4]) for i in range(0, len(words), 4)]
                        sub_dur = max(0.35, dur_sec / max(1, len(chunks_of_words)))
                        for c_i, phrase in enumerate(chunks_of_words):
                            s_t = round(offset_sec + c_i * sub_dur, 2)
                            e_t = round(offset_sec + (c_i + 1) * sub_dur, 2)
                            cues.append((s_t, e_t, phrase.upper()))

    if len(cues) < 3:
        total_dur = get_media_duration("voice.mp3") or 36.0
        clean_words = re.sub(r"\s+", " ", script_text).strip().split()
        phrases = [" ".join(clean_words[i:i+4]) for i in range(0, len(clean_words), 4)]
        if phrases:
            step = total_dur / len(phrases)
            cues = []
            for idx, ph in enumerate(phrases):
                cues.append((round(idx * step, 2), round((idx + 1) * step, 2), ph.upper()))

    return cues

def download_clips_from_payload():
    clip_files = []
    for i, v_url in enumerate(video_urls[:5]):
        try:
            fname = f"clip_{i}.mp4"
            req = urllib.request.Request(
                v_url,
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                    "Referer": "https://pixabay.com"
                }
            )
            with urllib.request.urlopen(req, timeout=25) as resp, open(fname, "wb") as out_f:
                out_f.write(resp.read())
            if os.path.exists(fname) and os.path.getsize(fname) > 150000 and get_media_duration(fname) >= 4.0:
                clip_files.append(fname)
        except Exception as e:
            print(f"Download note {i}: {e}")
    return clip_files

def find_logo_file():
    for fname in sorted(os.listdir(".")):
        if fname.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
            return fname
    return None

def generate_ambient_music(duration_sec):
    music_len = max(65, int(math.ceil(duration_sec + 5)))
    subprocess.run([
        "ffmpeg", "-y", "-f", "lavfi",
        "-i", f"aevalsrc=0.04*sin(2*PI*220*t)+0.03*sin(2*PI*277.18*t)+0.03*sin(2*PI*329.63*t)+0.02*sin(2*PI*440*t):d={music_len}",
        "-af", "lowpass=f=600,volume=0.32",
        "bg_music.mp3"
    ], check=True)

def escape_drawtext(txt):
    cleaned = re.sub(r"[.,!?;:\"']", "", txt)
    return (
        cleaned.replace("\\", "")
        .replace(":", " ")
        .replace("%", "%%")
        .strip()
    )

def build_final_video(clips, cues):
    raw_audio_dur = get_media_duration("voice.mp3") or 36.0
    target_total_dur = min(59.0, raw_audio_dur)
    main_content_end = max(14.0, target_total_dur - 1.5)

    norm_clips = []
    for i, c in enumerate(clips):
        out_norm = f"norm_{i}.mp4"
        subprocess.run([
            "ffmpeg", "-y", "-i", c, "-t", "4.2",
            "-vf", "scale=1160:2060:force_original_aspect_ratio=increase,crop=1160:2060,"
                   "zoompan=z='min(zoom+0.0014,1.14)':d=126:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1080x1920:fps=30,"
                   "eq=brightness=-0.08:contrast=1.12:saturation=1.16",
            "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", out_norm
        ], check=True)
        norm_clips.append(out_norm)

    if len(norm_clips) >= 3:
        subprocess.run([
            "ffmpeg", "-y", "-i", norm_clips[1], "-i", norm_clips[2],
            "-filter_complex",
            "[0:v]scale=1080:956:force_original_aspect_ratio=increase,crop=1080:956[top];"
            "[1:v]scale=1080:956:force_original_aspect_ratio=increase,crop=1080:956[bot];"
            "[top][bot]vstack=inputs=2,pad=1080:1920:0:4:color=white[vsplit]",
            "-map", "[vsplit]", "-t", "4.2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "split_scene.mp4"
        ], check=True)
        story_sequence = [norm_clips[0], "split_scene.mp4"] + norm_clips[2:]
    else:
        story_sequence = norm_clips

    needed_scenes = max(8, int(math.ceil((target_total_dur + 3.0) / 3.6)))

    if not story_sequence:
        subprocess.run([
            "ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c=#0b132b:s=1080x1920:d={int(target_total_dur + 3)}",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "bg_combined.mp4"
        ], check=True)
    elif len(story_sequence) == 1:
        with open("concat.txt", "w") as f:
            for _ in range(needed_scenes):
                f.write(f"file '{story_sequence[0]}'\n")
        subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "concat.txt", "-c", "copy", "bg_combined.mp4"], check=True)
    else:
        looped = (story_sequence * math.ceil(needed_scenes / len(story_sequence)))[:needed_scenes]
        inputs = []
        for lc in looped:
            inputs.extend(["-i", lc])
        filter_xfade = ""
        prev_label = "[0:v]"
        offset = 3.6
        for idx_x in range(1, len(looped)):
            out_label = f"[v{idx_x}]" if idx_x < len(looped) - 1 else "[vout_bg]"
            filter_xfade += f"{prev_label}[{idx_x}:v]xfade=transition=slideleft:duration=0.5:offset={round(offset, 2)}{out_label};"
            prev_label = out_label
            offset += 3.6
        subprocess.run(
            ["ffmpeg", "-y"] + inputs + ["-filter_complex", filter_xfade.rstrip(";"), "-map", "[vout_bg]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "bg_combined.mp4"],
            check=True
        )

    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    logo_file = find_logo_file()

    raw_words = hook_headline.split()
    clean_hook_words = []
    curr_len = 0
    for w in raw_words:
        if curr_len + len(w) + 1 <= 38:
            clean_hook_words.append(w)
            curr_len += len(w) + 1
        else:
            break
    safe_hook_str = escape_drawtext(" ".join(clean_hook_words) if clean_hook_words else hook_headline[:36])
    hook_lines = textwrap.wrap(safe_hook_str, width=22)[:2]
    hook_line_1 = hook_lines[0] if len(hook_lines) > 0 else "SMART TRAVEL DEALS"
    hook_line_2 = hook_lines[1] if len(hook_lines) > 1 else ""

    filters = []
    filters.append(
        f"drawbox=x=0:y=0:w=iw:h=370:color=black@0.30:t=fill:enable='lt(t,{main_content_end})'"
    )
    filters.append(
        f"drawtext=fontfile={font_path}:text='{hook_line_1}':fontcolor=white:fontsize=40:"
        f"borderw=3:bordercolor=black:shadowcolor=black:shadowx=3:shadowy=3:x=(w-text_w)/2:y=220:enable='lt(t,{main_content_end})'"
    )
    if hook_line_2:
        filters.append(
            f"drawtext=fontfile={font_path}:text='{hook_line_2}':fontcolor=yellow:fontsize=40:"
            f"borderw=3:bordercolor=black:shadowcolor=black:shadowx=3:shadowy=3:x=(w-text_w)/2:y=282:enable='lt(t,{main_content_end})'"
        )

    filters.append(
        f"drawtext=fontfile={font_path}:text='booknawdeals.com':fontcolor=white:fontsize=28:"
        f"borderw=2:bordercolor=black:shadowcolor=black:shadowx=2:shadowy=2:x=(w-text_w)/2:y=h-140:enable='lt(t,{main_content_end})'"
    )

    for (s_t, e_t, phrase) in cues[:150]:
        if s_t >= main_content_end:
            break
        safe_p = escape_drawtext(phrase)
        if not safe_p:
            continue
        clamped_end = min(e_t, main_content_end)
        txt_color = "yellow" if any(k in safe_p for k in ("VS", "VERSUS", "SAVE", "2027", "FIRST", "SECOND", "THIRD", "BOOKNNAW", "DEALS")) else "white"
        filters.append(
            f"drawtext=fontfile={font_path}:text='{safe_p}':fontcolor={txt_color}:fontsize=42:"
            f"borderw=3:bordercolor=black:shadowcolor=black:shadowx=3:shadowy=3:x=(w-text_w)/2:y=(h-text_h)/2+30:enable='between(t,{s_t},{clamped_end})'"
        )

    filters.append(
        f"drawbox=x=0:y=0:w=iw:h=ih:color=#0b132b@0.95:t=fill:enable='gte(t,{main_content_end})'"
    )
    filters.append(
        f"drawtext=fontfile={font_path}:text='BOOKNNAW DEALS':fontcolor=white:fontsize=54:"
        f"x=(w-text_w)/2:y=(h/2)-150:enable='gte(t,{main_content_end})'"
    )
    filters.append(
        f"drawtext=fontfile={font_path}:text='COMPARE FLIGHTS. EXPLORE TRAVEL DEALS.':fontcolor=yellow:fontsize=30:"
        f"x=(w-text_w)/2:y=(h/2)-45:enable='gte(t,{main_content_end})'"
    )
    filters.append(
        f"drawtext=fontfile={font_path}:text='FIND YOUR NEXT TRAVEL DEAL':fontcolor=cyan:fontsize=28:"
        f"x=(w-text_w)/2:y=(h/2)+35:enable='gte(t,{main_content_end})'"
    )
    filters.append(
        f"drawtext=fontfile={font_path}:text='booknawdeals.com':fontcolor=white:fontsize=42:"
        f"x=(w-text_w)/2:y=(h/2)+135:enable='gte(t,{main_content_end})'"
    )

    vf_all = ",".join(filters)

    if logo_file:
        subprocess.run([
            "ffmpeg", "-y", "-i", "bg_combined.mp4", "-i", logo_file,
            "-filter_complex", f"[1:v]scale=165:-1,format=rgba,colorkey=white:0.18:0.15[wm];[0:v][wm]overlay=45:60,{vf_all}[vout]",
            "-map", "[vout]", "-c:v", "libx264", "-preset", "fast", "-crf", "21", "branded_bg.mp4"
        ], check=True)
    else:
        subprocess.run([
            "ffmpeg", "-y", "-i", "bg_combined.mp4",
            "-vf", vf_all,
            "-c:v", "libx264", "-preset", "fast", "-crf", "21", "branded_bg.mp4"
        ], check=True)

    generate_ambient_music(target_total_dur)
    subprocess.run([
        "ffmpeg", "-y", "-i", "voice.mp3", "-i", "bg_music.mp3",
        "-filter_complex", "[0:a]volume=1.20[v];[1:a]volume=0.22[m];[v][m]amix=inputs=2:duration=first:dropout_transition=2[aout]",
        "-map", "[aout]", "-t", f"{target_total_dur}", "-c:a", "aac", "-b:a", "128k", "final_audio.m4a"
    ], check=True)

    subprocess.run([
        "ffmpeg", "-y", "-i", "branded_bg.mp4", "-i", "final_audio.m4a",
        "-map", "0:v:0", "-map", "1:a:0",
        "-t", f"{target_total_dur}",
        "-c:v", "copy", "-c:a", "copy",
        "booknaw_short.mp4"
    ], check=True)

    with open("post_details.txt", "w", encoding="utf-8") as pf:
        pf.write(f"TITLE:\n{data.get('title', raw_title)}\n\n")
        pf.write(f"DESCRIPTION / CAPTION:\n{script_text}\n\n")
        pf.write(f"Read the Complete Travel Guide & Compare Deals:\n{blog_url}\n\n")
        pf.write("Compare Flights & Explore Travel Deals Worldwide: https://booknawdeals.com")
        pf.write("#TravelDeals #CheapFlights #FlightHacks #SmartTravel #BooknNawDeals #Shorts\n")

async def main():
    cues = await generate_voiceover_and_cues()
    clips = download_clips_from_payload()
    build_final_video(clips, cues)
    print(f"Google AI Studio Voice + Split-Screen Video Ready! Duration={round(get_media_duration('booknaw_short.mp4'), 1)}s, Clips={len(clips)}")

if __name__ == "__main__":
    asyncio.run(main())
