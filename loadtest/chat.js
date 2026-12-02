// k6 load test for the API. Run against dev/staging with MOCK providers enabled (see README) so the test
// measures SYNQRA, not model vendors, and costs nothing in model fees.
//
//   k6 run -e API=https://api.staging.synqra.ai -e VUS=50 -e DURATION=10m loadtest/chat.js
import http from "k6/http";
import { check, sleep } from "k6";
import { Trend } from "k6/metrics";

const API = __ENV.API || "http://localhost:8000";
const firstToken = new Trend("chat_stream_ms", true);

export const options = {
  scenarios: {
    chat: {
      executor: "ramping-vus",
      startVUs: 0,
      stages: [
        { duration: "2m", target: Number(__ENV.VUS || 20) },
        { duration: __ENV.DURATION || "5m", target: Number(__ENV.VUS || 20) },
        { duration: "1m", target: 0 },
      ],
    },
  },
  thresholds: {
    http_req_failed: ["rate<0.01"],                 // < 1% errors
    "http_req_duration{name:list}": ["p(95)<500"],   // reads stay fast
    chat_stream_ms: ["p(95)<8000"],                 // full mock stream incl. routing + metering
  },
};

export function setup() {
  // One account per VU slot, created up front (sign-up is rate limited per IP in production; use a test allowlist).
  const users = [];
  for (let i = 0; i < Number(__ENV.VUS || 20); i++) {
    const email = `load-${Date.now()}-${i}@loadtest.synqra.invalid`;
    const r = http.post(`${API}/v1/auth/signup`, JSON.stringify({ email, password: "load-test-pass-1", display_name: `Load ${i}` }),
      { headers: { "Content-Type": "application/json" } });
    check(r, { "signup 201": (x) => x.status === 201 });
    users.push(r.json("access_token"));
  }
  return { users };
}

export default function (data) {
  const token = data.users[(__VU - 1) % data.users.length];
  const headers = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" };

  const res = http.post(`${API}/v1/chat/completions`, JSON.stringify({ message: "Summarise the benefits of unified AI platforms in two lines." }),
    { headers, tags: { name: "chat" }, timeout: "60s" });
  check(res, { "chat 200": (r) => r.status === 200, "stream finished": (r) => r.body.includes("event: done") });
  firstToken.add(res.timings.duration);

  const list = http.get(`${API}/v1/conversations`, { headers, tags: { name: "list" } });
  check(list, { "list 200": (r) => r.status === 200 });
  sleep(1 + Math.random() * 2);
}
