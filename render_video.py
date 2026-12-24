import os
import json
import asyncio
import subprocess
import urllib.request
import urllib.parse
import edge_tts

PAYLOAD_RAW = os.environ.get("VIDEO_PAYLOAD", "{}")
PIXABAY_KEY = os.environ.get("PIXABAY_API_KEY", "")

data = json.loads(PAYLOAD_RAW)
title = data.get("title", "Smart Travel Tips 2027")
script_text = data.get("script", "Save money on your next flight with BooknNaw Deals! Visit booknawdeals.com today.")
keywords = data.get("keywords", ["airplane flying clouds", "airport terminal", "traveler suitcase"])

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
    communicate = edge_tts.Communicate(script_text, "en-IN-NeerjaExpressiveNeural", rate="+5%")
    srt_entries = []
    idx = 1
    with open("voice.mp3", "wb") as audio_file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_file.write(chunk["data"])
            elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                offset = chunk.get("offset", 0)
                duration = chunk.get("duration", 5000000)
                text = chunk.get("text", "").strip()
                if text:
                    start_str = fmt_srt_time(offset)
                    end_str = fmt_srt_time(offset + duration)
                    srt_entries.append(f"{idx}\n{start_str} --> {end_str}\n{text}\n")
                    idx += 1

    with open("subtitles.srt", "w", encoding="utf-8") as srt_file:
        srt_file.write("\n".join(srt_entries))

def download_pixabay_clips():
    clip_files = []
    for idx, kw in enumerate(keywords[:4]):
        q = urllib.parse.quote(kw)
        url = "https://pixabay." + "com/api/videos/?key=" + urllib.parse.quote(PIXABAY_KEY) + f"&q={q}&per_page=3&orientation=vertical"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                res_data = json.loads(resp.read().decode("utf-8"))
                hits = res_data.get("hits", [])
                if hits:
                    vid_url = hits[0]["videos"]["medium"]["url"]
                    fname = f"clip_{idx}.mp4"
                    urllib.request.urlretrieve(vid_url, fname)
                    clip_files.append(fname)
        except Exception as e:
            print(f"Clip download note ({kw}): {e}")
    return clip_files

def build_final_video(clips):
    if not clips:
        subprocess.run([
            "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=#0f172a:s=1080x1920:d=35",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "bg_combined.mp4"
        ], check=True)
    else:
        norm_clips = []
        for i, c in enumerate(clips):
            out_norm = f"norm_{i}.mp4"
            subprocess.run([
                "ffmpeg", "-y", "-i", c, "-t", "9",
                "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30",
                "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", out_norm
            ], check=True)
            norm_clips.append(out_norm)

        with open("concat.txt", "w") as f:
            for nc in norm_clips * 2:
                f.write(f"file '{nc}'\n")

        subprocess.run([
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "concat.txt",
            "-c", "copy", "bg_combined.mp4"
        ], check=True)

    has_subs = os.path.exists("subtitles.srt") and os.path.getsize("subtitles.srt") > 10

    if has_subs:
        subtitle_style = (
            "subtitles=subtitles.srt:force_style='"
            "FontName=DejaVu Sans,FontSize=20,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
            "BackColour=&H80000000,BorderStyle=3,Outline=2,Shadow=1,Alignment=2,MarginV=240'"
        )
        subprocess.run([
            "ffmpeg", "-y", "-i", "bg_combined.mp4", "-i", "voice.mp3",
            "-vf", subtitle_style,
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", "fast", "-crf", "23",
            "-c:a", "aac", "-b:a", "128k", "-shortest",
            "booknaw_short.mp4"
        ], check=True)
    else:
        subprocess.run([
            "ffmpeg", "-y", "-i", "bg_combined.mp4", "-i", "voice.mp3",
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", "fast", "-crf", "23",
            "-c:a", "aac", "-b:a", "128k", "-shortest",
            "booknaw_short.mp4"
        ], check=True)

async def main():
    await generate_voiceover()
    clips = download_pixabay_clips()
    build_final_video(clips)
    print("Full HD 1080x1920 No-Watermark Video Rendered: booknaw_short.mp4")

if __name__ == "__main__":
    asyncio.run(main())
