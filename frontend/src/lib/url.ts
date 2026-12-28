/**
 * Validate dynamic external URLs before rendering anchor href attributes.
 * Strictly requires https:// and optionally restricts allowed hostnames.
 */
export function safeExternalUrl(
  raw: string | undefined | null,
  allowedHosts?: readonly string[]
): string | null {
  if (!raw || typeof raw !== "string") return null;
  try {
    const parsed = new URL(raw.trim());
    if (parsed.protocol !== "https:") return null;
    if (parsed.username || parsed.password) return null;
    if (allowedHosts && allowedHosts.length > 0) {
      const host = parsed.hostname.toLowerCase();
      if (!allowedHosts.some((h) => h.toLowerCase() === host)) return null;
    }
    return parsed.toString();
  } catch {
    return null;
  }
}
