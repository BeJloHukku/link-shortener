import http from 'k6/http';

const path = __ENV.TEST_PATH;
const expectedStatus = Number(__ENV.EXPECTED_STATUS || 302);
const limitMs = Number(__ENV.LIMIT_MS || 300);

http.setResponseCallback(http.expectedStatuses(expectedStatus));

export const options = {
  scenarios: {
    requests: {
      executor: 'constant-arrival-rate',
      rate: Number(__ENV.RATE || 20),
      timeUnit: '1s',
      duration: __ENV.DURATION || '5m',
      preAllocatedVUs: 30,
      maxVUs: 100,
    },
  },
  thresholds: {
    http_req_duration: [`p(95)<=${limitMs}`],
    http_req_failed: ['rate==0'],
    dropped_iterations: ['count==0'],
  },
};

export default function () {
  http.get(`http://localhost:8000${path}`, {
    redirects: 0,
    cookies: __ENV.SESSION_ID ? { session_id: __ENV.SESSION_ID } : {},
  });
}