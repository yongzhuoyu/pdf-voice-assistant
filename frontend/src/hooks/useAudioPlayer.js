import { useEffect, useRef, useState } from "react";

/**
 * Plays audio clips one after another through the <audio> element given audioProps.
 *
 * enqueue(clip) adds a Blob and starts playing if nothing is; stop() silences this
 * clip and any still to come; replay() starts again from the first; clear()
 * forgets them all.
 */
export function useAudioPlayer() {
  const [playing, setPlaying] = useState(false);
  const [hasAudio, setHasAudio] = useState(false);
  const audioRef = useRef(null);
  const urlsRef = useRef([]);      // every clip since the last clear(), in order
  const nextRef = useRef(0);       // position in urlsRef of the clip to play next
  const busyRef = useRef(false);   // a clip has the <audio> element
  const mutedRef = useRef(false);  // stopped by the reader, until replay() or clear()

  function enqueue(clip) {
    urlsRef.current.push(URL.createObjectURL(clip));
    setHasAudio(true);
    if (!busyRef.current) playNext();
  }

  function playNext() {
    if (mutedRef.current) return;
    const audio = audioRef.current;
    const url = urlsRef.current[nextRef.current];
    busyRef.current = Boolean(audio && url);
    if (!busyRef.current) {
      setPlaying(false);
      return;
    }
    nextRef.current += 1;
    audio.src = url;
    // If the browser blocks autoplay the queue waits, and replay() starts it.
    audio.play().then(() => setPlaying(true)).catch(() => {});
  }

  function stop() {
    audioRef.current?.pause();
    busyRef.current = false;
    mutedRef.current = true;
    setPlaying(false);
  }

  function replay() {
    mutedRef.current = false;
    nextRef.current = 0;
    playNext();
  }

  function clear() {
    stop();
    urlsRef.current.forEach((url) => URL.revokeObjectURL(url));
    urlsRef.current = [];
    nextRef.current = 0;
    mutedRef.current = false;
    setHasAudio(false);
  }

  useEffect(() => clear, []);

  // A clip that can't be decoded is skipped rather than blocking the rest.
  const audioProps = { ref: audioRef, hidden: true, onEnded: playNext, onError: playNext };
  return { audioProps, playing, hasAudio, enqueue, stop, replay, clear };
}
