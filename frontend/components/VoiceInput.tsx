"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ErrorLine, StatusLine } from "@/components/Message";
import { deleteMedia, transcribeMedia, uploadAudio } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { formatClock } from "@/lib/video";
import {
  MAX_VOICE_SECONDS,
  MIN_VOICE_SECONDS,
  VOICE_BITS_PER_SECOND,
  audioExtension,
  pickAudioMimeType,
} from "@/lib/voice";

type Phase = "idle" | "notice" | "recording" | "working";

/**
 * Speak instead of typing. The voice is recorded, sent to be turned into text, and the recording is
 * deleted straight after. The text only goes into the box: the citizen reads and fixes it.
 */
export function VoiceInput({ complaintId, onText }: { complaintId: string; onText: (text: string) => void }) {
  const { t, language, explain } = useI18n();
  const [phase, setPhase] = useState<Phase>("idle");
  const [agreed, setAgreed] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const streamRef = useRef<MediaStream | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const tickRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const secondsRef = useRef(0);

  const stopTimer = useCallback(() => {
    if (tickRef.current) clearInterval(tickRef.current);
    tickRef.current = null;
  }, []);

  const closeMicrophone = useCallback(() => {
    stopTimer();
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
  }, [stopTimer]);

  // Leaving the page must switch the microphone off.
  useEffect(() => {
    return () => {
      const recorder = recorderRef.current;
      if (recorder && recorder.state !== "inactive") {
        recorder.ondataavailable = null;
        recorder.onstop = null;
        recorder.stop();
      }
      closeMicrophone();
    };
  }, [closeMicrophone]);

  const supported =
    typeof window === "undefined" ||
    (window.isSecureContext && !!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== "undefined");

  async function convert(blob: Blob) {
    setPhase("working");
    let mediaId: string | null = null;
    try {
      const item = await uploadAudio(complaintId, blob, `voice.${audioExtension(blob.type)}`);
      mediaId = item.id;
    } catch (e) {
      setError(explain(e, { 409: "err.voiceLimit", 415: "err.voiceFailed", 422: "err.voiceFailed" }));
      setPhase("idle");
      return;
    }
    try {
      const result = await transcribeMedia(mediaId, language);
      onText(result.text);
      setMessage(t(result.truncated ? "voice.truncated" : "voice.done"));
    } catch (e) {
      setError(explain(e, { 422: "err.voiceEmpty", 502: "err.voiceFailed" }));
    } finally {
      // The recording is not needed any more. Best effort: a leftover file is not harmful.
      void deleteMedia(mediaId).catch(() => undefined);
      setPhase("idle");
    }
  }

  async function start() {
    setError(null);
    setMessage(null);
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (e) {
      const name = e instanceof DOMException ? e.name : "";
      setError(t(name === "NotAllowedError" || name === "SecurityError" ? "err.cameraDenied" : "err.cameraMissing"));
      return;
    }
    streamRef.current = stream;
    chunksRef.current = [];
    const mimeType = pickAudioMimeType((type) => MediaRecorder.isTypeSupported(type));
    let recorder: MediaRecorder;
    try {
      recorder = new MediaRecorder(stream, {
        ...(mimeType ? { mimeType } : {}),
        audioBitsPerSecond: VOICE_BITS_PER_SECOND,
      });
    } catch {
      closeMicrophone();
      setError(t("err.cameraMissing"));
      return;
    }
    recorder.ondataavailable = (event) => {
      if (event.data.size > 0) chunksRef.current.push(event.data);
    };
    recorder.onstop = () => {
      const type = recorder.mimeType || mimeType || "audio/webm";
      const blob = new Blob(chunksRef.current, { type });
      const seconds = secondsRef.current;
      closeMicrophone();
      if (seconds < MIN_VOICE_SECONDS) {
        setError(t("voice.tooShort"));
        setPhase("idle");
        return;
      }
      void convert(blob);
    };
    recorderRef.current = recorder;
    secondsRef.current = 0;
    setElapsed(0);
    recorder.start(1000);
    setPhase("recording");
    const began = Date.now();
    tickRef.current = setInterval(() => {
      const seconds = (Date.now() - began) / 1000;
      secondsRef.current = seconds;
      setElapsed(seconds);
      if (seconds >= MAX_VOICE_SECONDS) stop();
    }, 250);
  }

  function stop() {
    stopTimer();
    const recorder = recorderRef.current;
    if (recorder && recorder.state !== "inactive") recorder.stop();
  }

  function cancel() {
    const recorder = recorderRef.current;
    if (recorder && recorder.state !== "inactive") {
      recorder.ondataavailable = null;
      recorder.onstop = null;
      recorder.stop();
    }
    closeMicrophone();
    setPhase("idle");
  }

  // No microphone possible here (for example a page without https): typing still works, so say nothing.
  if (!supported) return null;

  return (
    <div>
      {phase === "idle" && (
        <button type="button" className="link" onClick={() => setPhase("notice")}>
          {t("voice.open")}
        </button>
      )}

      {phase === "notice" && (
        <>
          <p className="note">{t("voice.notice")}</p>
          <label className="choice">
            <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
            {t("video.consent")}
          </label>
          <div className="row">
            <button type="button" disabled={!agreed} onClick={() => void start()}>
              {t("voice.record")}
            </button>
            <button type="button" className="secondary" onClick={() => setPhase("idle")}>
              {t("voice.cancel")}
            </button>
          </div>
        </>
      )}

      {phase === "recording" && (
        <>
          <p role="timer" aria-live="off">
            {t("voice.recording", { time: formatClock(elapsed), left: formatClock(MAX_VOICE_SECONDS - elapsed) })}
          </p>
          <div className="row">
            <button type="button" onClick={stop}>
              {t("voice.stop")}
            </button>
            <button type="button" className="secondary" onClick={cancel}>
              {t("voice.cancel")}
            </button>
          </div>
        </>
      )}

      {phase === "working" && <p role="status">{t("voice.working")}</p>}

      <ErrorLine text={error} />
      <StatusLine text={message} />
    </div>
  );
}
