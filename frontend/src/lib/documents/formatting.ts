const dateFormatter = new Intl.DateTimeFormat("en-GB", {
  dateStyle: "medium",
  timeZone: "UTC",
});

const dateTimeFormatter = new Intl.DateTimeFormat("en-GB", {
  dateStyle: "medium",
  timeStyle: "short",
  timeZone: "UTC",
});

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`;
  }

  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }

  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function formatDocumentType(contentType: string): string {
  switch (contentType) {
    case "application/pdf":
      return "PDF";
    case "text/plain":
      return "TXT";
    default:
      return contentType;
  }
}

export function formatDocumentDate(value: string): string {
  return dateFormatter.format(new Date(value));
}

export function formatDocumentDateTime(value: string): string {
  return dateTimeFormatter.format(new Date(value));
}
