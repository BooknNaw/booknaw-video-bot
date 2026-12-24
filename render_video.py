import os
import json
import asyncio
import subprocess
import urllib.request
import edge_tts

PAYLOAD_RAW = os.environ.get("VIDEO_PAYLOAD", "{}")
data = json.loads(PAYLOAD_RAW)
script_text = data.get("script", "Save money on your next flight with Book Now Deals! Visit booknawdeals.com today.")
spoken_script = script_text.replace("BooknNaw", "Book Now").replace("booknawdeals.com", "Book Now Deals dot com")
video_urls = data.get("video_urls", [])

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
    communicate = edge_tts.Communicate(spoken_script, "en-IN-NeerjaExpressiveNeural", rate="+4%")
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

def build_final_video(clips):
    norm_clips = []
    for i, c in enumerate(clips):
        out_norm = f"norm_{i}.mp4"
        subprocess.run([
            "ffmpeg", "-y", "-i", c, "-t", "7",
            "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,eq=brightness=-0.06:contrast=1.06,fps=30",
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

    subtitle_style = (
        "subtitles=subtitles.srt:force_style='"
        "FontName=DejaVu Sans,FontSize=10,Bold=1,PrimaryColour=&H0000FFFF,OutlineColour=&H00000000,"
        "BackColour=&H88000000,BorderStyle=3,Outline=1,Shadow=0,Alignment=2,MarginV=520'"
    )

    bottom_url_text = (
        f"drawtext=fontfile={font_path}:text='booknawdeals.com':fontcolor=white@0.92:fontsize=26:"
        "box=1:boxcolor=black@0.65:boxborderw=12:x=(w-text_w)/2:y=h-150"
    )

    if os.path.exists("logo.png"):
        filter_complex = (
            f"[1:v]scale=130:-1,format=rgba,colorchannelmixer=aa=0.90[wm];"
            f"[0:v][wm]overlay=45:65,{bottom_url_text},{subtitle_style}[outv]"
        )
        subprocess.run([
            "ffmpeg", "-y", "-i", "bg_combined.mp4", "-i", "logo.png", "-i", "voice.mp3",
            "-filter_complex", filter_complex,
            "-map", "[outv]", "-map", "2:a:0",
            "-c:v", "libx264", "-preset", "fast", "-crf", "22",
            "-c:a", "aac", "-b:a", "128k", "-shortest",
            "booknaw_short.mp4"
        ], check=True)
    else:
        vf_chain = f"{bottom_url_text},{subtitle_style}"
        subprocess.run([
            "ffmpeg", "-y", "-i", "bg_combined.mp4", "-i", "voice.mp3",
            "-vf", vf_chain,
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", "fast", "-crf", "22",
            "-c:a", "aac", "-b:a", "128k", "-shortest",
            "booknaw_short.mp4"
        ], check=True)

async def main():
    await generate_voiceover()
    clips = download_clips_from_payload()
    build_final_video(clips)
    print(f"Rendered Branded Logo HD Video with {len(clips)} real travel clips!")

if __name__ == "__main__":
    asyncio.run(main())
