export function syntheticJd(tag: string): string {
  return [
    "Example Corp is hiring a Senior Widget Engineer for the Platform team.",
    `Job ID: EX-${tag}`,
    "Location: Springfield, IL, USA (hybrid)",
    "",
    "Minimum qualifications",
    "- 5+ years of experience building widgets",
    "- Proficiency in Python and SQL",
    "- Authorized to work in the United States",
    "",
    "Preferred qualifications",
    "- Experience with Kubernetes",
    "- Bachelor's degree in a related field",
    "",
    "Example Corp is an equal opportunity employer.",
    `Reference: ${tag}`,
  ].join("\n");
}

function escapePdfText(text: string): string {
  return text.replaceAll("\\", "\\\\").replaceAll("(", "\\(").replaceAll(")", "\\)");
}

export function syntheticPdf(lines: string[]): Buffer {
  const stream = `BT /F1 12 Tf 72 720 Td 14 TL ${lines
    .map((line) => `(${escapePdfText(line)}) Tj T*`)
    .join(" ")} ET`;
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [4 0 R] /Count 1 >>",
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 5 0 R /Resources << /Font << /F1 3 0 R >> >> >>",
    `<< /Length ${String(stream.length)} >>\nstream\n${stream}\nendstream`,
  ];
  let body = "%PDF-1.4\n";
  const offsets: number[] = [];
  objects.forEach((content, index) => {
    offsets.push(body.length);
    body += `${String(index + 1)} 0 obj\n${content}\nendobj\n`;
  });
  const xref = body.length;
  body += `xref\n0 ${String(objects.length + 1)}\n0000000000 65535 f \n`;
  for (const offset of offsets) {
    body += `${String(offset).padStart(10, "0")} 00000 n \n`;
  }
  body += `trailer\n<< /Size ${String(objects.length + 1)} /Root 1 0 R >>\nstartxref\n${String(xref)}\n%%EOF\n`;
  return Buffer.from(body, "latin1");
}
