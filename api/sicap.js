// SICAP relay for the Facebook poster. Runs on Vercel in Frankfurt, because
// SEAP often blocks GitHub's servers. Forwards one direct-purchase list query
// to e-licitatie.ro and returns the answer. Protected by RELAY_KEY.

const SICAP = "https://www.e-licitatie.ro/api-pub/DirectAcquisitionCommon/GetDirectAcquisitionList/";

export default async function handler(req, res) {
  if (req.method !== "POST") {
    return res.status(405).json({ error: "POST only" });
  }
  const key = (process.env.RELAY_KEY || "").trim();
  if (!key || String(req.headers["x-relay-key"] || "").trim() !== key) {
    return res.status(401).json({ error: "bad key" });
  }
  const body = typeof req.body === "string" ? JSON.parse(req.body) : req.body;
  if (!body || !Number.isInteger(body.contractingAuthorityId)) {
    return res.status(400).json({ error: "contractingAuthorityId required" });
  }
  try {
    const r = await fetch(SICAP, {
      method: "POST",
      headers: {
        "Content-Type": "application/json;charset=UTF-8",
        Accept: "application/json, text/plain, */*",
        Culture: "ro",
        Origin: "https://www.e-licitatie.ro",
        Referer: "https://www.e-licitatie.ro/pub/direct-acquisitions/list/1",
        "User-Agent":
          "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
      },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(50000),
    });
    const text = await r.text();
    res.status(r.status).setHeader("Content-Type", "application/json; charset=utf-8");
    return res.send(text);
  } catch (e) {
    return res.status(504).json({ error: `SICAP did not answer: ${e.message}` });
  }
}
