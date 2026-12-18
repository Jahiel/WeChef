// Long side in px: handwriting stays legible, and six pages stay under the proxy's 11 MB cap.
const MAX_SIDE = 2000

/** A phone photo re-encoded as JPEG (HEIC included) at most MAX_SIDE px wide or high;
 *  the original file when the browser cannot decode it, so the server decides. */
export async function shrinkPhoto(file: File): Promise<Blob> {
  try {
    const bitmap = await createImageBitmap(file) // applies the EXIF orientation
    const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height))
    const canvas = document.createElement('canvas')
    canvas.width = Math.round(bitmap.width * scale)
    canvas.height = Math.round(bitmap.height * scale)
    canvas.getContext('2d')?.drawImage(bitmap, 0, 0, canvas.width, canvas.height)
    bitmap.close()
    const jpeg = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.85))
    return jpeg ?? file
  } catch {
    return file
  }
}
