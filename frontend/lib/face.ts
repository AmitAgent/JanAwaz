/** Face detection that runs in the browser. No picture leaves the device. */
export interface FaceDetectorLike {
  detect: (source: HTMLVideoElement) => Promise<unknown[]>;
}

/** Loads the library and its small model (public/models) only when the camera is opened. */
export async function loadFaceDetector(): Promise<FaceDetectorLike> {
  const faceapi = await import("@vladmandic/face-api");
  await faceapi.nets.tinyFaceDetector.loadFromUri("/models");
  const options = new faceapi.TinyFaceDetectorOptions({ inputSize: 224, scoreThreshold: 0.5 });
  return { detect: async (source) => faceapi.detectAllFaces(source, options) };
}
