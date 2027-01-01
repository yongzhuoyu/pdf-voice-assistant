import { useEffect, useRef, useState } from "react";

/**
 * Records the microphone with MediaRecorder.
 *
 * start() asks for permission and records; stop() resolves with the recording
 * (a Blob, or null if there is none); cancel() throws the recording away.
 * level is the live loudness, 0 to 1.
 */
export function useRecorder() {
  const [recording, setRecording] = useState(false);
  const [level, setLevel] = useState(0);
  const [error, setError] = useState("");

  const sessionRef = useRef(0);              // number of the latest start() or cancel()
  const mediaRef = useRef(null);             // MediaRecorder
  const streamRef = useRef(null);            // the microphone's MediaStream
  const rafRef = useRef(null);               // requestAnimationFrame id
  const audioCtxRef = useRef(null);

  async function start() {
    const session = ++sessionRef.current;
    setError("");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (session !== sessionRef.current) {
        // The view closed, or start() was called again, while permission was pending.
        stopTracks(stream);
        return;
      }
      streamRef.current = stream;
      mediaRef.current = new MediaRecorder(stream);
      mediaRef.current.start();
      setRecording(true);
      meter(stream);
    } catch (err) {
      setError(
        err?.name === "NotAllowedError"
          ? "Microphone permission denied."
          : "Could not access the microphone."
      );
    }
  }

  function stop() {
    return new Promise((resolve) => {
      const recorder = mediaRef.current;
      if (!recorder || recorder.state === "inactive") {
        resolve(null);
        return;
      }
      const chunks = [];
      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) chunks.push(e.data);
      };
      recorder.onstop = () => {
        release();
        resolve(new Blob(chunks, { type: recorder.mimeType || "audio/webm" }));
      };
      recorder.stop();
      setRecording(false);
    });
  }

  function cancel() {
    sessionRef.current += 1;
    const recorder = mediaRef.current;
    if (recorder && recorder.state !== "inactive") recorder.stop();
    if (recorder) recorder.onstop = null;  // or a pending stop() would still deliver it
    release();
    setRecording(false);
  }

  function meter(stream) {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    audioCtxRef.current = ctx;
    const src = ctx.createMediaStreamSource(stream);
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 256;
    src.connect(analyser);
    const data = new Uint8Array(analyser.frequencyBinCount);
    const tick = () => {
      analyser.getByteTimeDomainData(data);
      // RMS amplitude around the 128 midpoint, scaled to ~0..1.
      let sum = 0;
      for (const v of data) sum += (v - 128) ** 2;
      const rms = Math.sqrt(sum / data.length) / 128;
      setLevel(Math.min(1, rms * 3));
      rafRef.current = requestAnimationFrame(tick);
    };
    tick();
  }

  function release() {
    cancelAnimationFrame(rafRef.current);
    setLevel(0);
    if (streamRef.current) stopTracks(streamRef.current);
    streamRef.current = null;
    mediaRef.current = null;
    audioCtxRef.current?.close().catch(() => {});
    audioCtxRef.current = null;
  }

  // Release the microphone if the view closes while recording.
  useEffect(() => cancel, []);

  return { recording, level, error, start, stop, cancel };
}

function stopTracks(stream) {
  stream.getTracks().forEach((track) => track.stop());
}
