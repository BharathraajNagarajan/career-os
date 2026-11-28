import indexHtml from "../index.html?raw";
import icon from "../public/favicon.svg?raw";

describe("favicon", () => {
  it("is a committed SVG referenced from the page", () => {
    expect(icon).toContain("<svg");
    expect(indexHtml).toContain('<link rel="icon" type="image/svg+xml" href="/favicon.svg" />');
  });
});
