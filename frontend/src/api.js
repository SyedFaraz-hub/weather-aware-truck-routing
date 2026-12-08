export async function planTrip(payload, signal) {
  const res = await fetch("/api/plan/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
  let data = null;
  try {
    data = await res.json();
  } catch {
    // non-JSON error page (e.g. a gateway timeout)
  }
  if (!res.ok) {
    throw new Error(data?.error || `Request failed (HTTP ${res.status}). Please try again.`);
  }
  return data;
}
