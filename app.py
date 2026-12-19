import streamlit as st
import requests
import asyncio
import edge_tts
import os
import re
from moviepy.editor import VideoFileClip, AudioFileClip, concatenate_videoclips, CompositeVideoClip, TextClip
from groq import Groq

# --- PAGE CONFIG ---
st.set_page_config(page_title="Gilos AI - by GK.Goda", page_icon="🦚", layout="wide")

# --- CUSTOM CSS (Black Theme, Peacock BG, Water Ripple) ---
st.markdown("""
    <style>
    .stApp {
        background-image: url('https://images.unsplash.com/photo-1590691566903-692bf5ca9397?q=80&w=1920&auto=format&fit=crop');
        background-size: cover;
        background-position: center;
        background-attachment: fixed;
    }
    .stApp::before {
        content: "";
        position: fixed;
        top: 0; left: 0; right: 0; bottom: 0;
        background: rgba(0, 0, 0, 0.88);
        z-index: -1;
        animation: waterRipple 8s infinite ease-in-out;
    }
    @keyframes waterRipple {
        0% { transform: scale(1); opacity: 0.9; }
        50% { transform: scale(1.02); opacity: 0.85; }
        100% { transform: scale(1); opacity: 0.9; }
    }
    h1, h2, h3, p, span, label {
        color: #f0f0f0 !important;
        font-family: 'Segoe UI', sans-serif !important;
    }
    .stButton>button {
        background-color: #004d40 !important;
        color: #e0f2f1 !important;
        border: 1px solid #00796b !important;
        border-radius: 8px !important;
        font-weight: bold !important;
    }
    .stButton>button:hover {
        background-color: #00695c !important;
    }
    .stTextInput>div>div>input, .stTextArea>div>div>textarea {
        background-color: #121212 !important;
        color: #ffffff !important;
        border: 1px solid #333333 !important;
    }
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    </style>
""", unsafe_allow_html=True)

# --- SESSION STATE ---
if "messages" not in st.session_state:
    st.session_state.messages = []

# --- SIDEBAR ---
with st.sidebar:
    st.markdown("### 🦚 Gilos AI Settings")
    st.markdown("*Crafted by Ms. GK Gupta (#GK.Goda)*")
    st.divider()
    groq_key = st.text_input("Groq API Key", type="password")
    pixabay_key = st.text_input("Pixabay API Key", type="password")
    st.divider()
    st.markdown("#### Bot Info")
    st.markdown("**Name:** Gilos")
    st.markdown("**Creator:** Ms. GK Gupta")
    st.markdown("**Tag:** #GK.Goda")

# --- HELPER FUNCTIONS ---

def get_groq_client():
    if not groq_key:
        st.error("Please enter Groq API Key in sidebar!")
        st.stop()
    return Groq(api_key=groq_key)

def generate_script_and_keywords(topic, language):
    client = get_groq_client()
    lang_instruction = "in pure Hindi (Devanagari script)" if language == "Hindi" else "in English"
    
    prompt = f"""
    You are Gilos, an expert video scriptwriter. 
    Write a highly engaging, 2-minute long video script {lang_instruction} about: "{topic}".
    The script should have a strong hook, body, and conclusion.
    
    After the script, on a new line, provide exactly 5 comma-separated English keywords to search for vertical stock videos related to this topic.
    
    Format strictly:
    [SCRIPT START]
    ...script text...
    [SCRIPT END]
    [KEYWORDS] keyword1, keyword2, keyword3, keyword4, keyword5
    """
    
    # Multiple models try karega - agar ek fail ho toh dusra
models_to_try = [
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant", 
    "mixtral-8x7b-32768",
    "gemma2-9b-it"
]

response = None
for model_name in models_to_try:
    try:
        response = client.chat.completions.create(
            model=model_name,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.7
        )
        break  # Agar successful ho gaya toh loop se bahar
    except Exception as e:
        continue  # Agar fail ho toh next model try karo

if response is None:
    st.error("❌ Koi bhi model kaam nahi kar raha. Groq API key check karo.")
    st.stop()
    
    text = response.choices[0].message.content
    script_match = re.search(r'\[SCRIPT START\](.*?)\[SCRIPT END\]', text, re.DOTALL)
    keyword_match = re.search(r'\[KEYWORDS\](.*)', text)
    
    script = script_match.group(1).strip() if script_match else text
    keywords = [k.strip() for k in keyword_match.group(1).split(',')] if keyword_match else [topic]
    
    return script, keywords

async def generate_voice(text, output_file):
    voice = "hi-IN-SwaraNeural" 
    communicate = edge_tts.Communicate(text, voice)
    submaker = edge_tts.SubMaker()
    
    with open(output_file, "wb") as file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                file.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                submaker.create_sub((chunk["offset"], chunk["duration"]), chunk["text"])
                
    return submaker.generate_subs()

def parse_vtt(vtt_content):
    subtitles = []
    lines = vtt_content.split('\n')
    for line in lines:
        if '-->' in line:
            time_part, text_part = line.split(' --> ')
            start_time = float(time_part.split(':')[0])*3600 + float(time_part.split(':')[1])*60 + float(time_part.split(':')[2].split(',')[0])
            end_time_str = time_part.split(' --> ')[1]
            end_time = float(end_time_str.split(':')[0])*3600 + float(end_time_str.split(':')[1])*60 + float(end_time_str.split(':')[2].split(',')[0])
            text_idx = lines.index(line) + 1
            if text_idx < len(lines):
                text = lines[text_idx].strip()
                subtitles.append({'start': start_time, 'end': end_time, 'text': text})
    return subtitles

def download_videos_pixabay(keywords, api_key, num_clips=6):
    if not api_key:
        st.error("Please enter Pixabay API Key in sidebar!")
        st.stop()
        
    video_files = []
    
    for keyword in keywords[:num_clips]:
        url = f"https://pixabay.com/api/videos/?key={api_key}&q={keyword}&per_page=3"
        try:
            response = requests.get(url)
            if response.status_code == 200:
                data = response.json()
                if data['hits']:
                    video_url = data['hits'][0]['videos']['small']['url'] 
                    vid_path = f"temp_vid_{keyword.replace(' ', '_')}.mp4"
                    vid_data = requests.get(video_url).content
                    with open(vid_path, 'wb') as f:
                        f.write(vid_data)
                    video_files.append(vid_path)
                    st.info(f"✅ Downloaded clip for: {keyword}")
        except Exception as e:
            st.warning(f"Could not download for {keyword}: {e}")
            continue
            
    return video_files

def compile_video(audio_path, video_paths, subtitles, output_path):
    audio = AudioFileClip(audio_path)
    total_duration = audio.duration
    
    clips = []
    clip_duration = total_duration / len(video_paths) if video_paths else 5
    
    for v_path in video_paths:
        try:
            clip = VideoFileClip(v_path)
            clip = clip.subclip(0, min(clip_duration + 1, clip.duration))
            clip = clip.resize(height=1280)
            clip = clip.crop(x_center=clip.w/2, width=720, height=1280)
            clips.append(clip)
        except Exception as e:
            continue
            
    if not clips:
        st.error("No valid video clips found to compile.")
        return

    final_video = concatenate_videoclips(clips, method="compose")
    
    if final_video.duration > total_duration:
        final_video = final_video.subclip(0, total_duration)
    elif final_video.duration < total_duration:
        last_clip = clips[-1].loop(duration=total_duration - final_video.duration)
        final_video = concatenate_videoclips([final_video, last_clip])

    txt_clips = []
    for sub in subtitles:
        if sub['end'] <= total_duration:
            txt = TextClip(sub['text'], fontsize=45, color='white', font='Arial-Bold', stroke_color='black', stroke_width=2)
            txt = txt.set_position(('center', 0.85), relative=True).set_start(sub['start']).set_end(sub['end'])
            txt_clips.append(txt)
            
    if txt_clips:
        final_video = CompositeVideoClip([final_video] + txt_clips)

    final_video = final_video.set_audio(audio)
    final_video.write_videofile(output_path, fps=24, codec='libx264', audio_codec='aac', temp_audiofile='temp-audio.m4a', remove_temp=True, threads=2)
    
    for clip in clips: clip.close()
    final_video.close()
    audio.close()

# --- MAIN UI ---

st.markdown("# 🦚 Gilos AI Video Generator")
st.markdown("*By Ms. GK Gupta (#GK.Goda) | Smart, Free, and Automated.*")

tab1, tab2 = st.tabs(["🎬 Generate Video", "💬 Chat with Gilos"])

with tab1:
    st.markdown("### Create a 2-Minute Engaging Video")
    topic = st.text_input("Enter your Video Topic (e.g., 'History of Taj Mahal' or 'AI in 2026')")
    lang = st.selectbox("Select Language", ["Hindi", "English"])
    
    if st.button("🚀 Generate Video"):
        if not topic:
            st.warning("Please enter a topic!")
        else:
            with st.spinner("Gilos is thinking and writing the script..."):
                script, keywords = generate_script_and_keywords(topic, lang)
                st.text_area("Generated Script", script, height=200)
                
            with st.spinner("Generating realistic voiceover..."):
                vtt_data = asyncio.run(generate_voice(script, "voiceover.mp3"))
                subtitles = parse_vtt(vtt_data)
                
            with st.spinner("Downloading HD vertical stock visuals..."):
                video_files = download_videos_pixabay(keywords, pixabay_key, num_clips=6)
                if not video_files:
                    st.error("Could not find videos. Try different keywords.")
                else:
                    st.success(f"Downloaded {len(video_files)} video clips!")
                    
            with st.spinner("Compiling video, adding subtitles (This may take 2-3 mins)..."):
                output_file = "final_gilos_video.mp4"
                compile_video("voiceover.mp3", video_files, subtitles, output_file)
                
            st.success("Video is ready! 🎉")
            st.video(output_file)
            
            with open(output_file, "rb") as file:
                st.download_button(
                    label="📥 Download MP4 for YouTube",
                    data=file,
                    file_name=f"Gilos_{topic.replace(' ', '_')}.mp4",
                    mime="video/mp4"
                )

with tab2:
    st.markdown("### Chat with Gilos")
    st.markdown("*Ask me anything! I am powered by Groq LLM.*")
    
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            
    if prompt := st.chat_input("What's on your mind?"):
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)
            
        with st.chat_message("assistant"):
            client = get_groq_client()
            models_to_try = [
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
    "mixtral-8x7b-32768",
    "gemma2-9b-it"
]

response = None
for model_name in models_to_try:
    try:
        response = client.chat.completions.create(
            model=model_name,
            messages=[
                {"role": "system", "content": "You are Gilos, a helpful and smart AI assistant created by Ms. GK Gupta (also known as #GK.Goda). Keep your answers concise, friendly, and helpful."},
                *st.session_state.messages
            ],
            temperature=0.7
        )
        break
    except Exception as e:
        continue

if response is None:
    st.error("❌ Chat response nahi mil raha. Groq API key check karo.")
    reply = "Sorry, main abhi respond nahi kar pa raha."
else:
    reply = response.choices[0].message.content
            reply = response.choices[0].message.content
            st.markdown(reply)
            st.session_state.messages.append({"role": "assistant", "content": reply})
