import { useRef, useState } from "react";

/** Plays one spoken answer at a time through the <audio> element given audioRef. */
export function useAudioPlayer() {
  const [playing, setPlaying] = useState(false);
  const audioRef = useRef(null);

  function play(base64, mime = "audio/mpeg") {
    const audio = audioRef.current;
    if (!audio) return;
    const bytes = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
    if (audio.src) URL.revokeObjectURL(audio.src);
    audio.src = URL.createObjectURL(new Blob([bytes], { type: mime }));
    startPlayback(audio);
  }

  function replay() {
    const audio = audioRef.current;
    if (!audio?.src) return;
    audio.currentTime = 0;
    startPlayback(audio);
  }

  function stop() {
    const audio = audioRef.current;
    if (audio) {
      audio.pause();
      audio.currentTime = 0;
    }
    setPlaying(false);
  }

  function startPlayback(audio) {
    // The browser may block autoplay; the replay button is then the way to listen.
    audio.play().then(() => setPlaying(true)).catch(() => {});
  }

  return { audioRef, playing, play, replay, stop, onEnded: () => setPlaying(false) };
}
