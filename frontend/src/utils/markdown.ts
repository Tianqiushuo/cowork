export const stripFrontmatter = (content: string): string => {
  if (!content.startsWith('---')) return content;
  const match = content.match(/^---\n([\s\S]*?)\n---\n([\s\S]*)$/);
  return match ? match[2] : content;
};
