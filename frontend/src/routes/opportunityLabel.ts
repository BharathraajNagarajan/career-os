export function opportunityLabel(opportunity: {
  title: string | null;
  company: { name: string } | null;
}): string {
  const parts = [opportunity.company?.name, opportunity.title].filter(
    (part): part is string => part !== undefined && part !== null && part.trim() !== "",
  );
  return parts.length > 0 ? parts.join(" · ") : "Untitled opportunity";
}
