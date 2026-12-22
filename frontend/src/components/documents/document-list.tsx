import { ChevronRight, FileText } from "lucide-react";

import { DocumentStatusBadge } from "@/components/documents/document-status-badge";
import type { DocumentResponse } from "@/lib/api/contracts/documents";
import {
  formatDocumentDate,
  formatDocumentType,
  formatFileSize,
} from "@/lib/documents/formatting";

type DocumentListProps = {
  documents: DocumentResponse[];
  onSelectDocument: (
    documentId: string,
    trigger: HTMLButtonElement,
  ) => void;
};

function DocumentIdentity({
  document,
  onSelectDocument,
}: {
  document: DocumentResponse;
  onSelectDocument: DocumentListProps["onSelectDocument"];
}) {
  return (
    <div className="flex w-full min-w-0 max-w-full items-start gap-3">
      <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-muted">
        <FileText
          aria-hidden="true"
          className="size-5 text-muted-foreground"
        />
      </div>

      <div className="min-w-0 flex-1 space-y-1">
        <button
          type="button"
          aria-haspopup="dialog"
          aria-label={`View details for ${document.filename}`}
          className="group flex w-full min-w-0 max-w-full cursor-pointer items-start gap-1.5 rounded-sm text-left text-sm font-medium whitespace-normal hover:underline focus-visible:outline-2 focus-visible:outline-ring focus-visible:outline-offset-4"
          onClick={(event) =>
            onSelectDocument(document.id, event.currentTarget)
          }
        >
          <span className="block min-w-0 flex-1 whitespace-normal [overflow-wrap:anywhere]">
            {document.filename}
          </span>

          <ChevronRight
            aria-hidden="true"
            className="mt-0.5 size-4 shrink-0 text-muted-foreground"
          />
        </button>
        <p className="whitespace-normal text-xs text-muted-foreground [overflow-wrap:anywhere]">
          {formatDocumentType(document.content_type)}
          {" · "}
          {formatFileSize(document.file_size_bytes)}
        </p>
      </div>
    </div>
  );
}

export function DocumentList({
  documents,
  onSelectDocument,
}: DocumentListProps) {
  return (
    <>
      <div className="hidden overflow-x-auto xl:block">
        <table className="w-full min-w-[720px] table-fixed text-left text-sm">
          <caption className="sr-only">
            Knowledge source documents
          </caption>

          <thead className="border-y bg-muted/40 text-xs text-muted-foreground">
            <tr>
              <th scope="col" className="w-[36%] px-5 py-3 font-medium">
                Document
              </th>
              <th scope="col" className="w-[17%] px-3 py-3 font-medium">
                Processing
              </th>
              <th scope="col" className="w-[16%] px-3 py-3 font-medium">
                Indexing
              </th>
              <th scope="col" className="w-[11%] px-3 py-3 font-medium">
                Chunks
              </th>
              <th scope="col" className="w-[20%] px-3 py-3 font-medium">
                Uploaded (UTC)
              </th>
            </tr>
          </thead>

          <tbody className="divide-y">
            {documents.map((document) => (
              <tr
                key={document.id}
                className="transition-colors hover:bg-muted/30"
              >
                <td className="overflow-hidden px-5 py-4 align-middle">
                  <DocumentIdentity document={document} onSelectDocument={onSelectDocument} />
                </td>

                <td className="px-3 py-4 align-middle">
                  <DocumentStatusBadge
                    status={document.status}
                    kind="processing"
                  />
                </td>

                <td className="px-3 py-4 align-middle">
                  <DocumentStatusBadge
                    status={document.indexing_status}
                    kind="indexing"
                  />
                </td>

                <td className="px-3 py-4 align-middle tabular-nums">
                  {document.chunk_count}
                </td>

                <td className="px-3 py-4 align-middle text-muted-foreground">
                  <time dateTime={document.created_at}>
                    {formatDocumentDate(document.created_at)}
                  </time>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <ul
        aria-label="Knowledge source documents"
        className="divide-y border-t xl:hidden"
      >
        {documents.map((document) => (
          <li
            key={document.id}
            className="space-y-4 p-4 sm:p-5"
          >
            <DocumentIdentity document={document} onSelectDocument={onSelectDocument} />

            <dl className="grid grid-cols-2 gap-x-4 gap-y-3">
              <div className="space-y-1">
                <dt className="text-xs text-muted-foreground">
                  Processing
                </dt>
                <dd>
                  <DocumentStatusBadge
                    status={document.status}
                    kind="processing"
                  />
                </dd>
              </div>

              <div className="space-y-1">
                <dt className="text-xs text-muted-foreground">
                  Indexing
                </dt>
                <dd>
                  <DocumentStatusBadge
                    status={document.indexing_status}
                    kind="indexing"
                  />
                </dd>
              </div>

              <div className="space-y-1">
                <dt className="text-xs text-muted-foreground">
                  Chunks
                </dt>
                <dd className="text-sm tabular-nums">
                  {document.chunk_count}
                </dd>
              </div>

              <div className="space-y-1">
                <dt className="text-xs text-muted-foreground">
                  Uploaded (UTC)
                </dt>
                <dd className="text-sm">
                  <time dateTime={document.created_at}>
                    {formatDocumentDate(document.created_at)}
                  </time>
                </dd>
              </div>
            </dl>
          </li>
        ))}
      </ul>
    </>
  );
}
