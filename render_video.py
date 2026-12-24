import os
import json
import asyncio
import subprocess
import urllib.request
import textwrap
import edge_tts

PAYLOAD_RAW = os.environ.get("VIDEO_PAYLOAD", "{}")
data = json.loads(PAYLOAD_RAW)
raw_title = data.get("title", "Smart Travel Hacks 2027").split("#")[0].strip()
hook_headline = data.get("hook_headline", raw_title[:38]).upper()
script_text = data.get("script", "Save money on your next flight with Book Now Deals! Visit booknawdeals.com today.")
spoken_script = script_text.replace("BooknNaw", "Book Now").replace("booknawdeals.com", "Book Now Deals dot com")
video_urls = data.get("video_urls", [])
blog_url = data.get("blog_url", "https://booknawdeals.com")

def fmt_srt_time(ticks):
    ms = int(ticks / 10000)
    hours = ms // 3600000
    ms %= 3600000
    minutes = ms // 60000
    ms %= 60000
    seconds = ms // 1000
    millis = ms % 1000
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"

async def generate_voiceover():
    communicate = edge_tts.Communicate(spoken_script, "en-IN-NeerjaExpressiveNeural", rate="+5%")
    srt_entries = []
    idx = 1
    with open("voice.mp3", "wb") as audio_file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_file.write(chunk["data"])
            elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                offset = chunk.get("offset", 0)
                duration = chunk.get("duration", 5000000)
                text = chunk.get("text", "").replace("Book Now", "BooknNaw").strip()
                if text:
                    words = text.split()
                    chunks_of_words = [" ".join(words[i:i+4]) for i in range(0, len(words), 4)]
                    sub_dur = max(1, duration // max(1, len(chunks_of_words)))
                    for c_i, phrase in enumerate(chunks_of_words):
                        s_t = fmt_srt_time(offset + c_i * sub_dur)
                        e_t = fmt_srt_time(offset + (c_i + 1) * sub_dur)
                        srt_entries.append(f"{idx}\n{s_t} --> {e_t}\n{phrase.upper()}\n")
                        idx += 1

    with open("subtitles.srt", "w", encoding="utf-8") as srt_file:
        srt_file.write("\n".join(srt_entries))

def download_clips_from_payload():
    clip_files = []
    for i, v_url in enumerate(video_urls[:4]):
        try:
            fname = f"clip_{i}.mp4"
            req = urllib.request.Request(v_url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=25) as resp, open(fname, "wb") as out_f:
                out_f.write(resp.read())
            if os.path.exists(fname) and os.path.getsize(fname) > 40000:
                clip_files.append(fname)
        except Exception as e:
            print(f"Download note {i}: {e}")
    return clip_files

def find_logo_file():
    for fname in os.listdir("."):
        if fname.lower() in ("logo.png", "logo.jpg", "logo.jpeg", "logo.webp"):
            return fname
    return None

def generate_ambient_music():
    subprocess.run([
        "ffmpeg", "-y", "-f", "lavfi",
        "-i", "aevalsrc=0.04*sin(2*PI*220*t)+0.03*sin(2*PI*277.18*t)+0.03*sin(2*PI*329.63*t)+0.02*sin(2*PI*440*t):d=45",
        "-af", "lowpass=f=650,volume=0.35",
        "bg_music.mp3"
    ], check=True)

def escape_drawtext(txt):
    return txt.replace("\\", "\\\\").replace(":", "\\:").replace("'", "").replace('"', "")

def build_final_video(clips):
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
            for nc in norm_clips * 3:
                f.write(f"file '{nc}'\n")
        subprocess.run([
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "concat.txt",
            "-c", "copy", "bg_combined.mp4"
        ], check=True)

    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    logo_file = find_logo_file()

    wrapped_hook = "\n".join(textwrap.wrap(hook_headline, width=24)[:2])
    safe_hook = escape_drawtext(wrapped_hook)

    overlays_text = (
        f"drawtext=fontfile={font_path}:text='{safe_hook}':fontcolor=white:fontsize=38:"
        "box=1:boxcolor=#0d9488@0.90:boxborderw=18:x=(w-text_w)/2:y=210,"
        f"drawtext=fontfile={font_path}:text='booknawdeals.com':fontcolor=white@0.95:fontsize=26:"
        "box=1:boxcolor=black@0.72:boxborderw=12:x=(w-text_w)/2:y=h-140,"
        f"drawtext=fontfile={font_path}:text='LINK IN BIO & PINNED COMMENT':fontcolor=yellow:fontsize=28:"
        "box=1:boxcolor=black@0.80:boxborderw=12:x=(w-text_w)/2:y=h-230:enable='gte(t,22)'"
    )

    if logo_file:
        subprocess.run([
            "ffmpeg", "-y", "-i", "bg_combined.mp4", "-i", logo_file,
            "-filter_complex", f"[1:v]scale=145:-1[wm];[0:v][wm]overlay=45:65,{overlays_text}[v1]",
            "-map", "[v1]", "-c:v", "libx264", "-preset", "fast", "-crf", "20", "branded_bg.mp4"
        ], check=True)
    else:
        subprocess.run([
            "ffmpeg", "-y", "-i", "bg_combined.mp4",
            "-vf", overlays_text,
            "-c:v", "libx264", "-preset", "fast", "-crf", "20", "branded_bg.mp4"
        ], check=True)

    generate_ambient_music()
    subprocess.run([
        "ffmpeg", "-y", "-i", "voice.mp3", "-i", "bg_music.mp3",
        "-filter_complex", "[0:a]volume=1.15[v];[1:a]volume=0.22[m];[v][m]amix=inputs=2:duration=first:dropout_transition=2[aout]",
        "-map", "[aout]", "-c:a", "aac", "-b:a", "128k", "final_audio.m4a"
    ], check=True)

    subtitle_style = (
        "subtitles=subtitles.srt:force_style='"
        "FontName=DejaVu Sans,FontSize=11,Bold=1,PrimaryColour=&H0000FFFF,OutlineColour=&H00000000,"
        "BackColour=&H88000000,BorderStyle=3,Outline=1,Shadow=0,Alignment=2,MarginV=490'"
    )

    subprocess.run([
        "ffmpeg", "-y", "-i", "branded_bg.mp4", "-i", "final_audio.m4a",
        "-vf", subtitle_style,
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "fast", "-crf", "22",
        "-c:a", "copy", "-shortest",
        "booknaw_short.mp4"
    ], check=True)

    with open("post_details.txt", "w", encoding="utf-8") as pf:
        pf.write(f"TITLE:\n{data.get('title', raw_title)}\n\n")
        pf.write(f"DESCRIPTION / CAPTION:\n{script_text}\n\n")
        pf.write(f"Read the Complete Travel Guide & Compare Deals:\n{blog_url}\n\n")
        pf.write("Search Zero-Fee Flights & Hotels Worldwide: https://booknawdeals.com")
        pf.write("#TravelTips #CheapFlights #FlightHacks #SmartTravel #BooknNawDeals #Shorts\n")

async def main():
    await generate_voiceover()
    clips = download_clips_from_payload()
    build_final_video(clips)
    print(f"Pro Video + Website Post Details Ready! Logo={find_logo_file()}, Clips={len(clips)}")

if __name__ == "__main__":
    asyncio.run(main())
