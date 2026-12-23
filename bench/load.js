// k6 closed-loop load: each VU requests the corpus in order from its own
// offset, with no think time, for DURATION.
// env: BASE (e.g. http://rt-a:3000), SUFFIX (".pbf" or ""), CORPUS (file),
//      VUS, DURATION, ENCODING ("gzip" or "identity")
import http from "k6/http";
import exec from "k6/execution";
import { check } from "k6";
import { Counter } from "k6/metrics";

const paths = open(__ENV.CORPUS).split("\n").filter((l) => l.length > 0);
const base = __ENV.BASE;
const suffix = __ENV.SUFFIX || "";
const headers = { "Accept-Encoding": __ENV.ENCODING || "gzip" };
const statuses = {
  s200: new Counter("status_200"),
  s204: new Counter("status_204"),
  s304: new Counter("status_304"),
  s404: new Counter("status_404"),
  other: new Counter("status_other"),
};

// ONCE=1: every corpus path is requested exactly once, shared by the VUs
// (a cold pass after the page cache is dropped).
const once = __ENV.ONCE === "1";
export const options = {
  discardResponseBodies: true,
  summaryTrendStats: ["avg", "min", "med", "p(90)", "p(95)", "p(99)", "max"],
  scenarios: {
    load: once
      ? {
          executor: "shared-iterations",
          vus: Number(__ENV.VUS || 1),
          iterations: paths.length,
          maxDuration: "10m",
        }
      : {
          executor: "constant-vus",
          vus: Number(__ENV.VUS || 1),
          duration: __ENV.DURATION || "20s",
        },
  },
};

const vus = Number(__ENV.VUS || 1);
let i = -1;
export default function () {
  let path;
  if (once) {
    path = paths[exec.scenario.iterationInTest];
  } else {
    if (i < 0) i = Math.floor(((__VU - 1) * paths.length) / vus);
    path = paths[i % paths.length];
    i++;
  }
  const url = `${base}/${path}${suffix}`;
  const res = http.get(url, { headers, responseType: "none" });
  const key = { 200: "s200", 204: "s204", 304: "s304", 404: "s404" }[res.status] || "other";
  statuses[key].add(1);
  check(res, { "no 5xx/transport error": (r) => r.status > 0 && r.status < 500 });
}

export function handleSummary(data) {
  return { stdout: JSON.stringify(data) };
}
