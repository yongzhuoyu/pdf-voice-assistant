"""HTTP routes for speech to text and text to speech on their own."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response, UploadFile
from pydantic import BaseModel

from app import config, voice

router = APIRouter()


class Transcript(BaseModel):
    transcript: str


class SpeakRequest(BaseModel):
    text: str


def transcribe_upload(audio: UploadFile) -> str:
    """The words in an uploaded recording.

    Raises HTTPException if the recording is unusable, VoiceError if Deepgram fails.
    """
    audio_bytes = audio.file.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="empty audio upload")
    if len(audio_bytes) > config.MAX_AUDIO_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail="that recording is too long.")
    transcript = voice.transcribe(audio_bytes, content_type=audio.content_type or "audio/webm")
    if not transcript:
        raise HTTPException(status_code=422,
                            detail="could not transcribe audio; please try again")
    return transcript


@router.post("/transcribe")
def transcribe(audio: UploadFile) -> Transcript:
    return Transcript(transcript=transcribe_upload(audio))


@router.post("/speak", response_class=Response,
             responses={200: {"content": {voice.AUDIO_MIME: {}}}})
def speak(req: SpeakRequest) -> Response:
    if not req.text.strip():
        raise HTTPException(status_code=400, detail="text must not be empty")
    return Response(content=voice.synthesize(req.text), media_type=voice.AUDIO_MIME)
