import os
import re
import json
import asyncio
import subprocess
import urllib.request
import textwrap
import edge_tts

PAYLOAD_RAW = os.environ.get("VIDEO_PAYLOAD", "{}")
data = json.loads(PAYLOAD_RAW)
raw_title = data.get("title", "Smart Travel Deals 2027").split("#")[0].strip()
hook_headline = data.get("hook_headline", raw_title[:42]).upper()
script_text = data.get("script", "Compare flights and explore global travel deals at booknawdeals.com!")
spoken_script = re.sub(r"booknnaw", "Book Now", script_text, flags=re.IGNORECASE)
spoken_script = re.sub(r"booknawdeals\.com", "Book Now Deals dot com", spoken_script, flags=re.IGNORECASE)
video_urls = data.get("video_urls", [])
blog_url = data.get("blog_url", "https://booknawdeals.com")

def get_audio_duration(audio_path):
    try:
        res = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", audio_path],
            capture_output=True, text=True, check=True
        )
        return float(res.stdout.strip())
    except Exception:
        return 28.0

async def generate_voiceover_and_cues():
    natural_text = (
        spoken_script
        .replace(". ", "... ")
        .replace("! ", "! ... ")
        .replace("Rule one:", "Rule one — ")
        .replace("Rule two:", "Rule two — ")
        .replace("Finally,", "And finally — ")
    )
    communicate = edge_tts.Communicate(
        natural_text,
        "en-US-AvaMultilingualNeural",
        rate="+5%",
        pitch="+0Hz"
    )
    cues = []
    with open("voice.mp3", "wb") as audio_file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_file.write(chunk["data"])
            elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                offset_sec = chunk.get("offset", 0) / 10000000.0
                dur_sec = chunk.get("duration", 5000000) / 10000000.0
                text = (
                    chunk.get("text", "")
                    .replace("Book Now", "BooknNaw")
                    .replace("...", ".")
                    .replace("—", "")
                    .strip()
                )
                if text:
                    words = text.split()
                    chunks_of_words = [" ".join(words[i:i+4]) for i in range(0, len(words), 4)]
                    sub_dur = max(0.45, dur_sec / max(1, len(chunks_of_words)))
                    for c_i, phrase in enumerate(chunks_of_words):
                        s_t = round(offset_sec + c_i * sub_dur, 2)
                        e_t = round(offset_sec + (c_i + 1) * sub_dur, 2)
                        cues.append((s_t, e_t, phrase.upper()))

    if len(cues) < 3:
        total_dur = get_audio_duration("voice.mp3")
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
    for i, v_url in enumerate(video_urls[:4]):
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
            if os.path.exists(fname) and os.path.getsize(fname) > 40000:
                clip_files.append(fname)
        except Exception as e:
            print(f"Download note {i}: {e}")
    return clip_files

def find_logo_file():
    for fname in sorted(os.listdir(".")):
        if fname.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
            return fname
    return None

def generate_ambient_music():
    subprocess.run([
        "ffmpeg", "-y", "-f", "lavfi",
        "-i", "aevalsrc=0.04*sin(2*PI*220*t)+0.03*sin(2*PI*277.18*t)+0.03*sin(2*PI*329.63*t)+0.02*sin(2*PI*440*t):d=45",
        "-af", "lowpass=f=600,volume=0.30",
        "bg_music.mp3"
    ], check=True)

def escape_drawtext(txt):
    return (
        txt.replace("\\", "")
        .replace(":", " ")
        .replace("'", "")
        .replace('"', "")
        .replace("%", "%%")
        .strip()
    )

def build_final_video(clips, cues):
    total_audio_dur = get_audio_duration("voice.mp3")
    main_content_end = max(18.0, total_audio_dur - 3.2)

    norm_clips = []
    for i, c in enumerate(clips):
        out_norm = f"norm_{i}.mp4"
        subprocess.run([
            "ffmpeg", "-y", "-i", c, "-t", "6.5",
            "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,eq=brightness=-0.10:contrast=1.10,fps=30",
            "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", out_norm
        ], check=True)
        norm_clips.append(out_norm)

    if not norm_clips:
        subprocess.run([
            "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=#0f172a:s=1080x1920:d=40",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "bg_combined.mp4"
        ], check=True)
    else:
        with open("concat.txt", "w") as f:
            for nc in norm_clips * 2:
                f.write(f"file '{nc}'\n")
        subprocess.run([
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "concat.txt",
            "-c", "copy", "bg_combined.mp4"
        ], check=True)

    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    logo_file = find_logo_file()

    raw_words = hook_headline.split()
    clean_hook_words = []
    curr_len = 0
    for w in raw_words:
        if curr_len + len(w) + 1 <= 40:
            clean_hook_words.append(w)
            curr_len += len(w) + 1
        else:
            break
    safe_hook_str = escape_drawtext(" ".join(clean_hook_words) if clean_hook_words else hook_headline[:38])
    hook_lines = textwrap.wrap(safe_hook_str, width=22)[:2]
    hook_line_1 = hook_lines[0] if len(hook_lines) > 0 else "SMART TRAVEL TIPS"
    hook_line_2 = hook_lines[1] if len(hook_lines) > 1 else ""

    filters = []
    # Main scene hook & captions (hidden during final 3.2s brand end-card)
    filters.append(
        f"drawtext=fontfile={font_path}:text='{hook_line_1}':fontcolor=white:fontsize=40:"
        f"borderw=3:bordercolor=black:shadowcolor=black:shadowx=3:shadowy=3:x=(w-text_w)/2:y=235:enable='lt(t,{main_content_end})'"
    )
    if hook_line_2:
        filters.append(
            f"drawtext=fontfile={font_path}:text='{hook_line_2}':fontcolor=yellow:fontsize=40:"
            f"borderw=3:bordercolor=black:shadowcolor=black:shadowx=3:shadowy=3:x=(w-text_w)/2:y=295:enable='lt(t,{main_content_end})'"
        )

    filters.append(
        f"drawtext=fontfile={font_path}:text='www.booknawdeals.com':fontcolor=white:fontsize=28:"
        f"borderw=2:bordercolor=black:shadowcolor=black:shadowx=2:shadowy=2:x=(w-text_w)/2:y=h-140:enable='lt(t,{main_content_end})'"
    )

    # White + Yellow alternating emphasis subtitles in center
    for idx_c, (s_t, e_t, phrase) in enumerate(cues[:90]):
        if s_t >= main_content_end:
            break
        safe_p = escape_drawtext(phrase)
        if not safe_p:
            continue
        clamped_end = min(e_t, main_content_end)
        txt_color = "yellow" if any(k in safe_p for k in ("RULE", "SAVE", "FIRST", "SECOND", "FINALLY", "BOOKNNAW", "2027")) else "white"
        filters.append(
            f"drawtext=fontfile={font_path}:text='{safe_p}':fontcolor={txt_color}:fontsize=40:"
            f"borderw=3:bordercolor=black:shadowcolor=black:shadowx=3:shadowy=3:x=(w-text_w)/2:y=(h-text_h)/2+30:enable='between(t,{s_t},{clamped_end})'"
        )

    # Final 3.2s Official BooknNaw Deals Brand End-Screen
    filters.append(
        f"drawbox=x=0:y=0:w=iw:h=ih:color=#0b132b@0.94:t=fill:enable='gte(t,{main_content_end})'"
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
        f"drawtext=fontfile={font_path}:text='www.booknawdeals.com':fontcolor=white:fontsize=42:"
        f"x=(w-text_w)/2:y=(h/2)+135:enable='gte(t,{main_content_end})'"
    )

    vf_all = ",".join(filters)

    if logo_file:
        # Remove white background from logo via colorkey & scale slightly larger (165px)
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

    generate_ambient_music()
    subprocess.run([
        "ffmpeg", "-y", "-i", "voice.mp3", "-i", "bg_music.mp3",
        "-filter_complex", "[0:a]volume=1.20[v];[1:a]volume=0.20[m];[v][m]amix=inputs=2:duration=first:dropout_transition=2[aout]",
        "-map", "[aout]", "-c:a", "aac", "-b:a", "128k", "final_audio.m4a"
    ], check=True)

    subprocess.run([
        "ffmpeg", "-y", "-i", "branded_bg.mp4", "-i", "final_audio.m4a",
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "copy", "-shortest",
        "booknaw_short.mp4"
    ], check=True)

    with open("post_details.txt", "w", encoding="utf-8") as pf:
        pf.write(f"TITLE:\n{data.get('title', raw_title)}\n\n")
        pf.write(f"DESCRIPTION / CAPTION:\n{script_text}\n\n")
        pf.write(f"Read the Complete Travel Guide & Compare Deals:\n{blog_url}\n\n")
        pf.write("Compare Flights & Explore Travel Deals Worldwide: https://booknawdeals.com")
        pf.write("#TravelTips #CheapFlights #FlightHacks #SmartTravel #BooknNawDeals #Shorts\n")

async def main():
    cues = await generate_voiceover_and_cues()
    clips = download_clips_from_payload()
    build_final_video(clips, cues)
    print(f"Trustworthy Branded Video Ready! Logo={find_logo_file()}, Cues={len(cues)}, Clips={len(clips)}")

if __name__ == "__main__":
    asyncio.run(main())
