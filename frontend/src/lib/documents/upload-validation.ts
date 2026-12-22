export const MAX_DOCUMENT_UPLOAD_BYTES = 10 * 1024 * 1024;

export const DOCUMENT_UPLOAD_ACCEPT = ".pdf,.txt";

const supportedExtensions = new Set([".pdf", ".txt"]);

export function validateDocumentUpload(
  file: Pick<File, "name" | "size">,
): string | null {
  if (!file.name.trim()) {
    return "Select a file with a valid filename.";
  }

  const extensionIndex = file.name.lastIndexOf(".");

  const extension =
    extensionIndex > 0
      ? file.name.slice(extensionIndex).toLowerCase()
      : "";

  if (!supportedExtensions.has(extension)) {
    return "Only PDF and TXT files are supported.";
  }

  if (file.size === 0) {
    return "Empty files are not allowed.";
  }

  if (file.size > MAX_DOCUMENT_UPLOAD_BYTES) {
    return "The file exceeds the maximum upload size of 10 MiB.";
  }

  return null;
}
