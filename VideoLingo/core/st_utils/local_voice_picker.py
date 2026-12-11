"""Choose and preview voices from the installed local VieNeu service."""

import requests
import streamlit as st

from core.utils.config_utils import load_key, load_key_or, update_key


def uses_local_vieneu():
    from core.utils.ask_gpt import is_local_endpoint

    return is_local_endpoint(load_key_or("openai_tts.base_url", "")) and str(
        load_key_or("openai_tts.model", "")
    ).startswith("vieneu")


@st.cache_data(ttl=300, show_spinner=False)
def available_voices(base_url):
    response = requests.get(f"{base_url}/voices", timeout=5)
    response.raise_for_status()
    voices = [voice for voice in response.json().get("data", []) if voice.get("id")]
    if not voices:
        raise ValueError("No local voices available")
    return voices


def render_voice_picker():
    base_url = load_key("openai_tts.base_url").rstrip("/")
    current = load_key("openai_tts.voice")
    try:
        voices = available_voices(base_url)
    except (requests.RequestException, ValueError):
        st.warning("Chưa kết nối được bộ giọng Việt trên máy.")
        if st.button("Tải lại danh sách giọng", key="reload_local_voices"):
            available_voices.clear()
            st.rerun()
        return

    by_id = {voice["id"]: voice for voice in voices}
    options = list(by_id)
    if current not in by_id:
        options.insert(0, current)

    def label(voice_id):
        voice = by_id.get(voice_id, {})
        name = voice.get("name", voice_id)
        description = voice.get("description", "")
        return f"{name} — {description}" if description else name

    st.caption(f"{len(voices)} giọng Việt · chạy trên máy")
    selected = st.selectbox(
        "Giọng đọc tiếng Việt", options, index=options.index(current),
        format_func=label, key="local_vieneu_voice",
    )
    if selected != current:
        update_key("openai_tts.voice", selected)

    text = st.text_area(
        "Câu nghe thử",
        value="Xin chào! Đây là bản nghe thử giọng đọc tiếng Việt. Bạn thấy giọng này có phù hợp với video của mình không?",
        max_chars=400, key="local_vieneu_preview_text",
    )
    if st.button("Nghe thử giọng", key="preview_local_voice", disabled=not text.strip()):
        try:
            with st.spinner("Đang tạo bản nghe thử…"):
                response = requests.post(
                    f"{base_url}/audio/speech",
                    json={"model": load_key("openai_tts.model"), "voice": selected,
                          "input": text.strip(), "response_format": "wav"},
                    timeout=(5, 180),
                )
                response.raise_for_status()
                if not response.content.startswith(b"RIFF"):
                    raise ValueError("The voice service did not return WAV audio")
                st.session_state["local_vieneu_preview"] = {
                    "voice": selected, "text": text, "audio": response.content,
                }
        except (requests.RequestException, ValueError):
            st.error("Chưa tạo được bản nghe thử. Hãy thử lại sau ít phút.")

    preview = st.session_state.get("local_vieneu_preview")
    if preview and preview["voice"] == selected and preview["text"] == text:
        st.caption(f"Bản nghe thử: {selected}")
        st.audio(preview["audio"], format="audio/wav")
