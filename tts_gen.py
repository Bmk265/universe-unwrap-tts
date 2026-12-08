import asyncio
import os
import re
import subprocess
import sys
import tempfile
import edge_tts
from pydub import AudioSegment

VOICES = {
    # Telugu (Male & Female)
    "shruti": "te-IN-ShrutiNeural",
    "mohan": "te-IN-MohanNeural",
    # English - India, US, UK (Multiple Male & Female)
    "neerja": "en-IN-NeerjaNeural",
    "prabhat": "en-IN-PrabhatNeural",
    "aria": "en-US-AriaNeural",
    "jenny": "en-US-JennyNeural",
    "guy": "en-US-GuyNeural",
    "andrew": "en-US-AndrewNeural",
    "sonia": "en-GB-SoniaNeural",
    "ryan": "en-GB-RyanNeural",
    # Hindi (Male & Female)
    "swara": "hi-IN-SwaraNeural",
    "madhur": "hi-IN-MadhurNeural",
    # Tamil (Male & Female)
    "pallavi": "ta-IN-PallaviNeural",
    "valluvar": "ta-IN-ValluvarNeural",
    # Kannada (Male & Female)
    "sapna": "kn-IN-SapnaNeural",
    "gagan": "kn-IN-GaganNeural",
    # Malayalam (Male & Female)
    "sobhana": "ml-IN-SobhanaNeural",
    "midhun": "ml-IN-MidhunNeural",
}

ONES = ["", "ఒకటి", "రెండు", "మూడు", "నాలుగు", "అయిదు", "ఆరు", "ఏడు", "ఎనిమిది", "తొమ్మిది",
        "పది", "పదకొండు", "పన్నెండు", "పదమూడు", "పద్నాలుగు", "పదిహేను", "పదహారు", "పదిహేడు", "పద్దెనిమిది", "పందొమ్మిది"]
TENS = ["", "", "ఇరవై", "ముప్పై", "నలభై", "యాభై", "అరవై", "డెబ్బై", "ఎనభై", "తొంభై"]

def num_to_te(n: int) -> str:
    if n == 0:
        return "సున్నా"
    if n < 20:
        return ONES[n]
    if n < 100:
        return (TENS[n // 10] + (" " + ONES[n % 10] if n % 10 else "")).strip()
    if n < 1000:
        h, rem = n // 100, n % 100
        prefix = "నూట" if (h == 1 and rem > 0) else ("వంద" if h == 1 else ONES[h] + (" వందల" if rem > 0 else " వందలు"))
        return (prefix + (" " + num_to_te(rem) if rem else "")).strip()
    if n < 100000:
        th, rem = n // 1000, n % 1000
        if th == 1:
            prefix = "వెయ్యి"
        elif th == 2:
            prefix = "రెండు వేల" if rem > 0 else "రెండు వేలు"
        else:
            prefix = num_to_te(th) + (" వేల" if rem > 0 else " వేలు")
        return (prefix + (" " + num_to_te(rem) if rem else "")).strip()
    return str(n)

def year_to_te(y: int) -> str:
    if 1900 <= y <= 1999:
        rem = y - 1900
        return "పందొమ్మిది వందలు" if rem == 0 else "పందొమ్మిది వందల " + num_to_te(rem)
    if 2000 <= y <= 2099:
        rem = y - 2000
        return "రెండు వేలు" if rem == 0 else "రెండు వేల " + num_to_te(rem)
    return num_to_te(y)

def normalize_telugu_numbers(text: str) -> str:
    text = text.replace("₹", " రూపాయలు ")
    text = re.sub(r'(?<!\d)(\d+)%', lambda m: f"{num_to_te(int(m.group(1)))} శాతం", text)
    text = re.sub(r'(?<!\d)(1[89]\d{2}|20\d{2})(?!\d)', lambda m: year_to_te(int(m.group(1))), text)
    text = re.sub(r'(?<!\d)(\d{1,5})(?!\d)', lambda m: num_to_te(int(m.group(1))), text)
    return re.sub(r'\s+', ' ', text).strip()

def parse_voice_and_base(title: str):
    t = (title or "").lower()
    voice = next((vid for k, vid in VOICES.items() if k in t), "te-IN-ShrutiNeural")
    # Default warm documentary pacing (-4% rate, -2Hz pitch)
    base_rate = -10 if ("slow" in t or "calm" in t) else (+8 if "fast" in t else -4)
    base_pitch = -5 if "deep" in t else (+4 if "bright" in t else -2)
    return voice, base_rate, base_pitch

def sentence_prosody(sentence: str, base_rate: int, base_pitch: int):
    s = sentence.strip()
    if s.endswith("?"):
        return f"{base_rate - 2:+d}%", f"{base_pitch + 3:+d}Hz", 520
    if s.endswith("!"):
        return f"{base_rate + 3:+d}%", f"{base_pitch + 2:+d}Hz", 420
    if "..." in s or "…" in s:
        return f"{base_rate - 4:+d}%", f"{base_pitch - 1:+d}Hz", 460
    return f"{base_rate:+d}%", f"{base_pitch:+d}Hz", 260

async def main():
    title = os.environ.get("ISSUE_TITLE", "shruti")
    raw_text = os.environ.get("SCRIPT_TEXT", "").strip()
    out_file = os.environ.get("OUT_FILE", "audio/voiceover.mp3")
    if not raw_text:
        print("No script text provided.")
        sys.exit(1)

    os.makedirs(os.path.dirname(out_file), exist_ok=True)
    voice, base_rate, base_pitch = parse_voice_and_base(title)
    is_telugu = voice.startswith("te-")

    paragraphs = [p.strip() for p in raw_text.splitlines() if p.strip()]
    tmp_dir = tempfile.mkdtemp()
    combined = AudioSegment.empty()

    seg_idx = 0
    for p_idx, p in enumerate(paragraphs):
        sentences = [s.strip() for s in re.split(r'(?<=[.!?।])\s+', p) if s.strip()]
        for s_idx, sent in enumerate(sentences):
            rate, pitch, pause_ms = sentence_prosody(sent, base_rate, base_pitch)
            spoken = normalize_telugu_numbers(sent) if is_telugu else sent
            part = os.path.join(tmp_dir, f"s_{seg_idx:04d}.mp3")
            await edge_tts.Communicate(spoken, voice=voice, rate=rate, pitch=pitch).save(part)
            combined += AudioSegment.from_mp3(part)
            is_last_in_para = (s_idx == len(sentences) - 1)
            if not (p_idx == len(paragraphs) - 1 and is_last_in_para):
                combined += AudioSegment.silent(duration=(520 if is_last_in_para else pause_ms))
            seg_idx += 1

    raw_mp3 = os.path.join(tmp_dir, "raw.mp3")
    combined.export(raw_mp3, format="mp3", bitrate="192k")

    # Broadcast studio vocal mastering chain (warmth + de-harsh + smooth compression + -16 LUFS)
    af_chain = (
        "highpass=f=75,"
        "equalizer=f=180:width_type=o:width=1.2:g=2.5,"
        "equalizer=f=3200:width_type=o:width=1.5:g=-1.5,"
        "acompressor=threshold=-18dB:ratio=2.5:attack=15:release=180,"
        "loudnorm=I=-16:TP=-1.5:LRA=9"
    )
    subprocess.run([
        "ffmpeg", "-y", "-i", raw_mp3, "-af", af_chain,
        "-c:a", "libmp3lame", "-b:a", "192k", out_file
    ], check=True)
    print(f"Mastered {out_file} ({voice}, {seg_idx} sentences, {len(combined)/1000:.1f}s)")

if __name__ == "__main__":
    asyncio.run(main())
