"""Groq API integration. Only use fictional chart data and synthetic demo audio."""
import os
import httpx

BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_MODEL = "openai/gpt-oss-20b"
DEFAULT_STT = "whisper-large-v3-turbo"

def configured():
    return bool(os.getenv("GROQ_API_KEY", "").strip())

def auth_headers():
    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key:
        raise ValueError("Configure GROQ_API_KEY in your local .env file.")
    return {"Authorization": f"Bearer {key}"}

def groq_model():
    return os.getenv("GROQ_MODEL", DEFAULT_MODEL)

def transcribe(data:bytes,suffix:str):
    mime={".webm":"audio/webm",".ogg":"audio/ogg",".wav":"audio/wav",".m4a":"audio/mp4",".mp3":"audio/mpeg"}
    with httpx.Client(timeout=httpx.Timeout(45,connect=5)) as client:
        response=client.post(BASE_URL+"/audio/transcriptions",headers=auth_headers(),
            data={"model":os.getenv("GROQ_STT_MODEL",DEFAULT_STT),"language":"en","response_format":"json"},
            files={"file":("demo"+suffix,data,mime[suffix])})
        response.raise_for_status()
        return response.json()["text"].strip()

def tool_chat(messages, tools):
    """Real Groq native function calling; the caller owns the execution loop."""
    with httpx.Client(timeout=httpx.Timeout(30,connect=5)) as client:
        result=client.post(BASE_URL+"/chat/completions",headers=auth_headers(),json={
            "model":groq_model(),"messages":messages,"tools":tools,"tool_choice":"auto",
            "reasoning_effort":"low","temperature":0,"max_completion_tokens":1024,
        })
        result.raise_for_status()
        msg=result.json()["choices"][0]["message"]
        # Never record or return provider reasoning fields.
        out={"role":"assistant","content":msg.get("content") or ""}
        if msg.get("tool_calls"):out["tool_calls"]=msg["tool_calls"]
        return out
