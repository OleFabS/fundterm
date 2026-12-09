import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Setup } from "./Setup";

describe("SEC setup", () => {
  it("explains the identity and renders an accessible form", () => {
    const html = renderToStaticMarkup(<Setup onSave={async () => {}} />);
    expect(html).toMatch(/<label[^>]*for="name"/);
    expect(html).toMatch(/<input[^>]*id="name"/);
    expect(html).toMatch(/<label[^>]*for="email"/);
    expect(html).toMatch(/<input[^>]*id="email"/);
    expect(html).toContain('type="email"');
    expect(html).toContain("sends them to the SEC as the User-Agent");
    expect(html).toContain("Save locally");
  });
});
