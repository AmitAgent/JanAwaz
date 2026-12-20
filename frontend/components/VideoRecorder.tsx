"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ErrorLine, StatusLine } from "@/components/Message";
import { type MediaItem, uploadVideo } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import {
  AUDIO_BITS_PER_SECOND,
  MAX_VIDEO_SECONDS,
  VIDEO_BITS_PER_SECOND,
  averageBrightness,
  formatClock,
  isTooDark,
  pickVideoMimeType,
  videoExtension,
} from "@/lib/video";

type Phase = "intro" | "ready" | "recording" | "review" | "uploading";
type Support = "ok" | "insecure" | "missing";

// The browser's face detector is experimental and not in every browser, so it is optional.
interface FaceDetectorLike {
  detect: (source: HTMLVideoElement) => Promise<unknown[]>;
}
type FaceDetectorCtor = new (options?: { fastMode?: boolean; maxDetectedFaces?: number }) => FaceDetectorLike;

function checkSupport(): Support {
  if (typeof window === "undefined") return "ok";
  if (!window.isSecureContext) return "insecure";
  if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") return "missing";
  return "ok";
}

/**
 * Live video recording. There is no file picker on purpose: the video must be recorded here.
 * A saved video cannot be deleted by the citizen, so the notice must be accepted first.
 */
export function VideoRecorder({ complaintId, onUploaded }: { complaintId: string; onUploaded: (item: MediaItem) => void }) {
  const { t, explain } = useI18n();
  const [support, setSupport] = useState<Support>("ok");
  const [phase, setPhase] = useState<Phase>("intro");
  const [agreed, setAgreed] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [progress, setProgress] = useState(0);
  const [warning, setWarning] = useState<"dark" | "noFace" | null>(null);
  const [reviewUrl, setReviewUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const liveRef = useRef<HTMLVideoElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const startedAtRef = useRef<Date | null>(null);
  const blobRef = useRef<Blob | null>(null);
  const tickRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const checkRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => setSupport(checkSupport()), []);

  const stopTimers = useCallback(() => {
    if (tickRef.current) clearInterval(tickRef.current);
    if (checkRef.current) clearInterval(checkRef.current);
    tickRef.current = null;
    checkRef.current = null;
  }, []);

  const closeCamera = useCallback(() => {
    stopTimers();
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    setWarning(null);
  }, [stopTimers]);

  const clearReview = useCallback(() => {
    setReviewUrl((url) => {
      if (url) URL.revokeObjectURL(url);
      return null;
    });
    blobRef.current = null;
  }, []);

  // Leaving the page must switch the camera off and stop any upload.
  useEffect(() => {
    return () => {
      abortRef.current?.abort();
      const recorder = recorderRef.current;
      if (recorder && recorder.state !== "inactive") {
        recorder.ondataavailable = null;
        recorder.onstop = null;
        recorder.stop();
      }
      stopTimers();
      streamRef.current?.getTracks().forEach((track) => track.stop());
    };
  }, [stopTimers]);

  // Show the live picture whenever the camera is open and the video element exists.
  useEffect(() => {
    if ((phase === "ready" || phase === "recording") && liveRef.current && streamRef.current) {
      liveRef.current.srcObject = streamRef.current;
      void liveRef.current.play().catch(() => undefined);
    }
  }, [phase]);

  // Once a second: is the picture too dark, and (where the browser can) is a face visible?
  const startChecks = useCallback(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 32;
    canvas.height = 24;
    const context = canvas.getContext("2d", { willReadFrequently: true });
    const Detector = (window as unknown as { FaceDetector?: FaceDetectorCtor }).FaceDetector;
    let detector: FaceDetectorLike | null = null;
    try {
      detector = Detector ? new Detector({ fastMode: true, maxDetectedFaces: 1 }) : null;
    } catch {
      detector = null;
    }
    checkRef.current = setInterval(() => {
      const video = liveRef.current;
      if (!video || video.readyState < 2 || !context) return;
      context.drawImage(video, 0, 0, canvas.width, canvas.height);
      const { data } = context.getImageData(0, 0, canvas.width, canvas.height);
      if (isTooDark(averageBrightness(data))) {
        setWarning("dark");
        return;
      }
      if (!detector) {
        setWarning(null);
        return;
      }
      detector
        .detect(video)
        .then((faces) => setWarning(faces.length === 0 ? "noFace" : null))
        .catch(() => setWarning(null)); // a broken detector must never block recording
    }, 1000);
  }, []);

  async function openCamera() {
    setError(null);
    setMessage(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "user", width: { ideal: 640 }, height: { ideal: 480 } },
        audio: true,
      });
      streamRef.current = stream;
      setPhase("ready");
      startChecks();
    } catch (e) {
      const name = e instanceof DOMException ? e.name : "";
      setError(t(name === "NotAllowedError" || name === "SecurityError" ? "err.cameraDenied" : "err.cameraMissing"));
    }
  }

  function cancel() {
    closeCamera();
    clearReview();
    setPhase("intro");
  }

  /** Throw away the unsent recording and open the camera again. The notice was already accepted. */
  function recordAgain() {
    clearReview();
    setError(null);
    setMessage(null);
    void openCamera();
  }

  function finishRecording(autoStopped: boolean) {
    stopTimers();
    const recorder = recorderRef.current;
    if (recorder && recorder.state !== "inactive") recorder.stop();
    if (autoStopped) setMessage(t("video.autoStopped"));
  }

  function startRecording() {
    const stream = streamRef.current;
    if (!stream) return;
    setError(null);
    setMessage(null);
    chunksRef.current = [];
    const mimeType = pickVideoMimeType((type) => MediaRecorder.isTypeSupported(type));
    let recorder: MediaRecorder;
    try {
      recorder = new MediaRecorder(stream, {
        ...(mimeType ? { mimeType } : {}),
        videoBitsPerSecond: VIDEO_BITS_PER_SECOND,
        audioBitsPerSecond: AUDIO_BITS_PER_SECOND,
      });
    } catch {
      setError(t("err.cameraMissing"));
      return;
    }
    recorder.ondataavailable = (event) => {
      if (event.data.size > 0) chunksRef.current.push(event.data);
    };
    recorder.onstop = () => {
      const type = recorder.mimeType || mimeType || "video/webm";
      const blob = new Blob(chunksRef.current, { type });
      blobRef.current = blob;
      closeCamera();
      setReviewUrl(URL.createObjectURL(blob));
      setPhase("review");
    };
    recorderRef.current = recorder;
    startedAtRef.current = new Date();
    setElapsed(0);
    recorder.start(1000);
    setPhase("recording");
    const began = Date.now();
    tickRef.current = setInterval(() => {
      const seconds = (Date.now() - began) / 1000;
      setElapsed(seconds);
      if (seconds >= MAX_VIDEO_SECONDS) finishRecording(true);
    }, 250);
  }

  async function upload() {
    const blob = blobRef.current;
    const startedAt = startedAtRef.current;
    if (!blob || !startedAt) return;
    setError(null);
    setMessage(null);
    setProgress(0);
    setPhase("uploading");
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const item = await uploadVideo(
        complaintId,
        blob,
        `recording.${videoExtension(blob.type)}`,
        startedAt,
        setProgress,
        controller.signal,
      );
      clearReview();
      setAgreed(false);
      setPhase("intro");
      setMessage(t("video.uploaded"));
      onUploaded(item);
    } catch (e) {
      if (e instanceof DOMException && e.name === "AbortError") return;
      // Keep the recording so the citizen can try again without recording a second time.
      setPhase("review");
      setError(explain(e, { 409: "err.videoRefused", 413: "err.videoTooBig", 415: "err.videoType", 422: "err.videoInvalid" }));
    } finally {
      abortRef.current = null;
    }
  }

  if (support === "insecure" || support === "missing") {
    return <ErrorLine text={t(support === "insecure" ? "err.cameraInsecure" : "err.cameraMissing")} />;
  }

  const minutes = MAX_VIDEO_SECONDS / 60;

  return (
    <div>
      {phase === "intro" && (
        <>
          <p className="muted">{t("video.intro", { min: minutes })}</p>
          <p className="muted">{t("video.script")}</p>
          <p className="note">{t("video.notice")}</p>
          <label className="choice">
            <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
            {t("video.consent")}
          </label>
          <button type="button" disabled={!agreed} onClick={() => void openCamera()}>
            {t("video.open")}
          </button>
        </>
      )}

      {(phase === "ready" || phase === "recording") && (
        <>
          <div className="camera">
            <video ref={liveRef} muted playsInline aria-label={t("video.guide")} />
            <div className="face-frame" aria-hidden="true" />
          </div>
          <p className="muted">{t("video.guide")}</p>
          {warning && <p className="note" role="status">{t(warning === "dark" ? "video.dark" : "video.noFace")}</p>}
          {phase === "recording" && (
            <p role="timer" aria-live="off">
              {t("video.recording", {
                time: formatClock(elapsed),
                left: formatClock(MAX_VIDEO_SECONDS - elapsed),
              })}
            </p>
          )}
          <div className="row">
            {phase === "ready" ? (
              <>
                <button type="button" onClick={startRecording}>{t("video.record")}</button>
                <button type="button" className="secondary" onClick={cancel}>{t("video.cancel")}</button>
              </>
            ) : (
              <button type="button" onClick={() => finishRecording(false)}>{t("video.stop")}</button>
            )}
          </div>
        </>
      )}

      {(phase === "review" || phase === "uploading") && reviewUrl && (
        <>
          <p className="muted">{t("video.reviewHelp")}</p>
          <video className="review" src={reviewUrl} controls playsInline />
          {phase === "uploading" ? (
            <>
              <progress max={1} value={progress} aria-label={t("video.uploading", { percent: Math.round(progress * 100) })} />
              <p role="status">{t("video.uploading", { percent: Math.round(progress * 100) })}</p>
            </>
          ) : (
            <div className="row">
              <button type="button" onClick={() => void upload()}>
                {t(error ? "video.retry" : "video.use")}
              </button>
              <button type="button" className="secondary" onClick={recordAgain}>{t("video.again")}</button>
            </div>
          )}
        </>
      )}

      <ErrorLine text={error} />
      <StatusLine text={message} />
    </div>
  );
}
