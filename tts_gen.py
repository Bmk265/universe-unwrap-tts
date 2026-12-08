import asyncio
import os
import re
import sys
import tempfile
import edge_tts
from pydub import AudioSegment

VOICES = {
    "shruti": "te-IN-ShrutiNeural",
    "mohan": "te-IN-MohanNeural",
    "neerja": "en-IN-NeerjaNeural",
    "prabhat": "en-IN-PrabhatNeural",
    "swara": "hi-IN-SwaraNeural",
    "madhur": "hi-IN-MadhurNeural",
}

def pick_voice(title: str) -> str:
    t = (title or "").lower()
    for key, vid in VOICES.items():
        if key in t:
            return vid
    return "te-IN-ShrutiNeural"

def chunk_text(text: str, max_chars: int = 1800):
    paragraphs = [p.strip() for p in text.splitlines() if p.strip()]
    chunks, buf = [], ""
    for p in paragraphs:
        for s in re.split(r'(?<=[.!?।])\s+', p):
            if not s:
                continue
            if len(buf) + len(s) + 1 <= max_chars:
                buf = (buf + " " + s).strip()
            else:
                if buf:
                    chunks.append(buf)
                buf = s
        if buf:
            chunks.append(buf)
            buf = ""
    if buf:
        chunks.append(buf)
    return chunks

async def main():
    title = os.environ.get("ISSUE_TITLE", "shruti")
    text = os.environ.get("SCRIPT_TEXT", "").strip()
    out_file = os.environ.get("OUT_FILE", "audio/voiceover.mp3")
    if not text:
        print("No script text provided.")
        sys.exit(1)

    os.makedirs(os.path.dirname(out_file), exist_ok=True)
    voice = pick_voice(title)
    chunks = chunk_text(text)
    tmp_dir = tempfile.mkdtemp()
    combined = AudioSegment.empty()
    silence = AudioSegment.silent(duration=350)

    for idx, chunk in enumerate(chunks):
        part = os.path.join(tmp_dir, f"p_{idx:03d}.mp3")
        await edge_tts.Communicate(chunk, voice=voice).save(part)
        combined += AudioSegment.from_mp3(part)
        if idx < len(chunks) - 1:
            combined += silence

    combined.export(out_file, format="mp3", bitrate="192k")
    print(f"Generated {out_file} using {voice} ({len(chunks)} chunks, {len(combined)/1000:.1f}s)")

if __name__ == "__main__":
    asyncio.run(main())