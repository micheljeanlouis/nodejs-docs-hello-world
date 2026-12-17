const { test, after } = require('node:test');
const assert = require('node:assert/strict');
const server = require('./app');

test('serves the Hello World page and health checks', async () => {
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const url = `http://127.0.0.1:${server.address().port}`;

  const response = await fetch(url);
  assert.equal(response.status, 200);
  assert.match(response.headers.get('content-type'), /text\/html/);
  assert.match(await response.text(), /Hello World from AWS Elastic Beanstalk!/);

  const head = await fetch(url, { method: 'HEAD' });
  assert.equal(head.status, 200);
  assert.equal(await head.text(), '');

  assert.equal((await fetch(`${url}/missing`)).status, 404);
  assert.equal((await fetch(url, { method: 'POST' })).status, 405);
});

after(() => server.close());
