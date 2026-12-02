const assert = require('node:assert/strict');
const http = require('node:http');
const { after, before, test } = require('node:test');

process.env.APP_NAME = 'app-1';
process.env.APP_ROLE = 'main';
const server = require('./index');

before(async () => {
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
});

after(async () => {
  await new Promise((resolve, reject) => server.close((error) => error ? reject(error) : resolve()));
});

function request(path, method = 'GET') {
  return new Promise((resolve, reject) => {
    const req = http.request({
      host: '127.0.0.1',
      port: server.address().port,
      path,
      method,
      headers: { Host: 'backend.example' }
    }, (response) => {
      let body = '';
      response.on('data', (chunk) => { body += chunk; });
      response.on('end', () => resolve({ response, body }));
    });
    req.on('error', reject);
    req.end();
  });
}

test('identifies the backend for health and routing requests', async () => {
  for (const path of ['/health', '/example?x=1']) {
    const { response, body } = await request(path);
    assert.equal(response.statusCode, 200);
    assert.equal(response.headers['cache-control'], 'no-store');
    assert.deepEqual(JSON.parse(body), {
      app: 'app-1',
      status: 'healthy',
      path,
      host: 'backend.example'
    });
  }
});

test('supports HEAD and rejects unsupported methods', async () => {
  const head = await request('/health', 'HEAD');
  assert.equal(head.response.statusCode, 200);
  assert.equal(head.body, '');
  const post = await request('/', 'POST');
  assert.equal(post.response.statusCode, 405);
  assert.equal(post.response.headers.allow, 'GET, HEAD');
});

test('serves only the requested text on the main page', async () => {
  const { response, body } = await request('/');
  assert.match(response.headers['content-type'], /^text\/html/);
  assert.match(body, /<h1>hello this is webapp page<\/h1>/);
  assert.doesNotMatch(body, /highcharts|titiler|\/files\/|<script>/);
});
