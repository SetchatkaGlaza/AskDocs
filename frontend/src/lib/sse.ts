/** Разбор потока Server-Sent Events из fetch (EventSource не умеет POST). Общий для виджета и админки. */
export type ChatEvent =
  | { type: "meta"; conversation_id: string }
  | { type: "delta"; text: string }
  | { type: "replace"; text: string }
  | { type: "sources"; items: Source[] }
  | { type: "action"; action: "show_form" | "lead_created"; reason?: string; lead_id?: number }
  | { type: "done"; answered: boolean; message_id: number; mode: string }
  | { type: "error"; message: string };

export type Source = { source: string; doc: string; kind: string; page?: number | null; section?: string; document_id?: number };

/** Накопительный парсер: кормим кусками текста, получаем готовые события. */
export function createSseParser(onEvent: (e: ChatEvent) => void) {
  let buf = "";
  return {
    push(chunk: string) {
      buf += chunk.replace(/\r\n/g, "\n");
      let i: number;
      while ((i = buf.indexOf("\n\n")) >= 0) {
        const block = buf.slice(0, i);
        buf = buf.slice(i + 2);
        const data = block.split("\n").filter((l) => l.startsWith("data:")).map((l) => l.slice(5).trimStart()).join("\n");
        if (!data) continue;
        try {
          onEvent(JSON.parse(data));
        } catch {
          /* битый кусок пропускаем */
        }
      }
    },
    rest: () => buf,
  };
}

export async function readSse(resp: Response, onEvent: (e: ChatEvent) => void): Promise<void> {
  const parser = createSseParser(onEvent);
  if (!resp.body) {
    parser.push(await resp.text());
    return;
  }
  const reader = resp.body.getReader();
  const dec = new TextDecoder();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    parser.push(dec.decode(value, { stream: true }));
  }
  parser.push(dec.decode() + "\n\n");
}
