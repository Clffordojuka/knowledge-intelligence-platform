/**
 * Describe citation page provenance without inventing
 * missing boundaries or displaying invalid page ranges.
 */
export function formatCitationPageReference(
  pageStart: number | null,
  pageEnd: number | null,
): string {
  const invalid = (page: number | null) =>
    page !== null &&
    (!Number.isSafeInteger(page) || page < 1);

  if (invalid(pageStart) || invalid(pageEnd)) {
    return "Invalid page metadata";
  }

  if (pageStart === null && pageEnd === null) {
    return "Not available";
  }

  if (pageStart === null) {
    return `End page ${pageEnd}`;
  }

  if (pageEnd === null) {
    return `Start page ${pageStart}`;
  }

  if (pageStart > pageEnd) {
    return "Invalid page metadata";
  }

  if (pageStart === pageEnd) {
    return `Page ${pageStart}`;
  }

  return `Pages ${pageStart}-${pageEnd}`;
}
