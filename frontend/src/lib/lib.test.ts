import { describe, expect, it } from "vitest";
import { ago, bytes, delta, num, plural, rub, tokens } from "./format";
import { escapeHtml, highlight, renderMarkdown } from "./markdown";
import { createSseParser, type ChatEvent } from "./sse";

describe("format", () => {
  it("числа и рубли", () => {
    expect(num(1234567)).toBe("1 234 567");
    expect(num(2.5, 1)).toBe("2,5");
    expect(rub(0.0567)).toBe("0,057 ₽");
    expect(rub(12.5)).toBe("12,50 ₽");
    expect(rub(1520)).toBe("1 520 ₽");
  });
  it("токены и размер", () => {
    expect(tokens(950)).toBe("950");
    expect(tokens(48200)).toBe("48,2 тыс.");
    expect(tokens(300000)).toBe("300 тыс.");
    expect(tokens(2_300_000)).toBe("2,30 млн");
    expect(bytes(2048)).toBe("2 КБ");
    expect(bytes(3 * 1048576)).toBe("3,0 МБ");
  });
  it("дельта и склонения", () => {
    expect(delta(120, 100)).toBe(20);
    expect(delta(5, 0)).toBeNull();
    expect(plural(1, "диалог", "диалога", "диалогов")).toBe("диалог");
    expect(plural(3, "диалог", "диалога", "диалогов")).toBe("диалога");
    expect(plural(11, "диалог", "диалога", "диалогов")).toBe("диалогов");
    expect(plural(25, "диалог", "диалога", "диалогов")).toBe("диалогов");
  });
  it("относительное время", () => {
    const now = Date.parse("2026-12-01T12:00:00Z");
    expect(ago("2026-12-01T11:59:30Z", now)).toBe("только что");
    expect(ago("2026-12-01T11:00:00Z", now)).toBe("1 ч назад");
    expect(ago("2026-11-30T11:00:00Z", now)).toBe("вчера");
  });
});

describe("markdown", () => {
  it("жирный, списки и абзацы", () => {
    const html = renderMarkdown("Цена **640 ₽/м²**.\n\n- RAL 3005\n- RAL 6005\nИтого");
    expect(html).toBe("<p>Цена <strong>640 ₽/м²</strong>.</p><ul><li>RAL 3005</li><li>RAL 6005</li></ul><p>Итого</p>");
  });
  it("экранирует HTML", () => {
    expect(renderMarkdown("<img src=x onerror=alert(1)>")).toBe("<p>&lt;img src=x onerror=alert(1)&gt;</p>");
    expect(escapeHtml(`"&'`)).toBe("&quot;&amp;&#39;");
  });
  it("убирает ссылки вида [1] и заголовки", () => {
    expect(renderMarkdown("## Доставка\nЦена 9 000 ₽ [1]")).toBe("<p>Доставка<br>Цена 9 000 ₽ </p>");
  });
  it("подсвечивает формы слов", () => {
    const h = highlight("Доставка в Череповец: 9 000 ₽", "доставку череповец");
    expect(h).toContain('<mark class="hl">Доставка</mark>');
    expect(h).toContain('<mark class="hl">Череповец</mark>');
  });
});

describe("sse", () => {
  it("собирает события из кусков", () => {
    const got: ChatEvent[] = [];
    const p = createSseParser((e) => got.push(e));
    p.push('event: meta\ndata: {"type":"meta","conversation_id":"c1"}\n\nevent: delta\ndata: {"type":"del');
    expect(got).toHaveLength(1);
    p.push('ta","text":"Привет"}\n\n');
    p.push('data: {"type":"done","answered":true,"message_id":5,"mode":"local"}\r\n\r\n');
    expect(got.map((e) => e.type)).toEqual(["meta", "delta", "done"]);
    expect((got[1] as any).text).toBe("Привет");
  });
  it("пропускает мусор", () => {
    const got: ChatEvent[] = [];
    const p = createSseParser((e) => got.push(e));
    p.push(": ping\n\ndata: not json\n\ndata: {\"type\":\"delta\",\"text\":\"ok\"}\n\n");
    expect(got).toHaveLength(1);
  });
});
