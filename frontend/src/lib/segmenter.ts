import type { ImageSegmenter } from "@mediapipe/tasks-vision";
import wasmBinaryPath from "@mediapipe/tasks-vision/vision_wasm_internal.wasm?url";
import wasmLoaderPath from "@mediapipe/tasks-vision/vision_wasm_internal.js?url";

/**
 * In-browser person segmentation for the live camera background (MediaPipe Selfie
 * Segmenter, Apache-2.0). The model and WASM runtime are served by this app, so nothing
 * is fetched from third parties and no camera frame leaves the device.
 */
let pending: Promise<ImageSegmenter> | null = null;

export function loadSegmenter(): Promise<ImageSegmenter> {
  pending ??= (async () => {
    const { ImageSegmenter } = await import("@mediapipe/tasks-vision");
    const fileset = { wasmLoaderPath, wasmBinaryPath };
    const make = (delegate: "GPU" | "CPU") =>
      ImageSegmenter.createFromOptions(fileset, {
        baseOptions: { modelAssetPath: "/models/selfie_segmenter.tflite", delegate },
        runningMode: "VIDEO",
        outputConfidenceMasks: true,
        outputCategoryMask: false,
      });
    try {
      return await make("GPU");
    } catch {
      return await make("CPU");      // no WebGL2: slower, still real time on most phones
    }
  })();
  pending.catch(() => { pending = null; });
  return pending;
}
