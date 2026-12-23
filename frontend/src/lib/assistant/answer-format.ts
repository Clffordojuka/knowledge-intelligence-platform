export type AnswerBlock =
  | {
      kind: "paragraph" | "literal";
      text: string;
    }
  | {
      kind: "heading";
      level: number;
      text: string;
    }
  | {
      kind: "list";
      ordered: boolean;
      items: {
        marker: string;
        text: string;
      }[];
    };

export type AnswerSegment =
  | {
      kind: "text";
      text: string;
    }
  | {
      kind: "citation";
      text: string;
      citationId: string;
    };

/**
 * Recognize a conservative subset of answer formatting.
 * Unsupported or mixed formatting remains plain text.
 */
export function parseAnswerBlocks(
  answer: string,
): AnswerBlock[] {
  const normalized = answer.replace(/\r\n?/g, "\n");

  if (!normalized.trim()) {
    return [];
  }

  // Preserve fenced content literally rather than partially
  // interpreting code blocks as headings, lists or citations.
  if (/(?:^|\n)[ \t]{0,3}(?:`{3,}|~{3,})/.test(normalized)) {
    return [{
      kind: "literal",
      text: normalized,
    }];
  }

  return normalized
    .split(/\n(?:[ \t]*\n)+/)
    .filter((part) => part.trim())
    .map((part): AnswerBlock => {
      const text = part.replace(/^\n+|\n+$/g, "");
      const lines = text.split("\n");

      if (lines.length === 1) {
        const heading = /^(#{1,4})[ \t]+(.+)$/.exec(text);

        if (heading) {
          return {
            kind: "heading",
            level: heading[1].length,
            text: heading[2],
          };
        }
      }

      const items: {
        marker: string;
        text: string;
      }[] = [];

      let ordered: boolean | null = null;

      for (const line of lines) {
        const item =
          /^([-+*]|[1-9][0-9]{0,5}[.)])[ \t]+(\S.*)$/.exec(line);

        if (!item) {
          return {
            kind: "paragraph",
            text,
          };
        }

        const marker = item[1];
        const isOrdered = /^[0-9]/.test(marker);

        if (ordered !== null && ordered !== isOrdered) {
          return {
            kind: "paragraph",
            text,
          };
        }

        ordered = isOrdered;

        items.push({
          marker,
          text: item[2],
        });
      }

      return {
        kind: "list",
        ordered: ordered === true,
        items,
      };
    });
}

/**
 * Recognize only explicit citation markers whose IDs
 * exist in the validated response citation collection.
 */
export function parseCitationReferences(
  text: string,
  citationIds: readonly string[],
): AnswerSegment[] {
  const knownIds = new Set(citationIds);

  const segments: AnswerSegment[] = [];

  function appendText(value: string) {
    if (!value) {
      return;
    }

    const previous = segments[segments.length - 1];

    if (previous?.kind === "text") {
      previous.text += value;
    } else {
      segments.push({
        kind: "text",
        text: value,
      });
    }
  }

  const pattern =
    /\[(C[1-9][0-9]*(?:[ \t]*,[ \t]*C[1-9][0-9]*)*)\]|\((C[1-9][0-9]*(?:[ \t]*,[ \t]*C[1-9][0-9]*)*)\)/g;

  let cursor = 0;

  for (const match of text.matchAll(pattern)) {
    const index = match.index ?? 0;
    const marker = match[0];

    const references = Array.from(
      marker.matchAll(/C[1-9][0-9]*/g),
    );

    // A group containing any unknown ID remains literal.
    if (
      references.some(
        (reference) => !knownIds.has(reference[0]),
      )
    ) {
      continue;
    }

    appendText(text.slice(cursor, index));

    let markerCursor = 0;

    for (const reference of references) {
      const referenceIndex = reference.index ?? 0;
      const citationId = reference[0];

      appendText(
        marker.slice(markerCursor, referenceIndex),
      );

      segments.push({
        kind: "citation",
        text: citationId,
        citationId,
      });

      markerCursor =
        referenceIndex + citationId.length;
    }

    appendText(marker.slice(markerCursor));

    cursor = index + marker.length;
  }

  appendText(text.slice(cursor));

  return segments;
}
