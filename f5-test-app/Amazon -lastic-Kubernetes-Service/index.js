const http = require('node:http');

const port = Number(process.env.PORT || 8080);

const homePage = `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Hello, World!</title>
  <style>
    body { margin: 0; min-height: 100vh; display: grid; place-items: center; font-family: system-ui, sans-serif; color: #17212b; background: #f2f6f8; }
    main { padding: 3rem; text-align: center; }
    h1 { margin: 0; font-size: 3rem; }
    p { color: #52616b; }
  </style>
</head>
<body>
  <main>
    <h1>hello world this is a # Kubernetes Service</h1>
    <p>Your F5 onboarding test site is running.</p>
  </main>
</body>
</html>`;

const server = http.createServer((request, response) => {
  if (request.method !== 'GET' && request.method !== 'HEAD') {
    response.writeHead(405, { Allow: 'GET, HEAD' });
    response.end();
    return;
  }

  const path = request.url.split('?')[0];
  if (path === '/health') {
    response.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
    response.end(request.method === 'HEAD' ? undefined : JSON.stringify({ status: 'healthy' }));
    return;
  }

  if (path !== '/') {
    response.writeHead(404);
    response.end();
    return;
  }

  response.writeHead(200, {
    'Content-Type': 'text/html; charset=utf-8',
    'Cache-Control': 'no-store'
  });
  response.end(request.method === 'HEAD' ? undefined : homePage);
});

if (require.main === module) {
  server.listen(port, '0.0.0.0', () => {
    console.log(`Hello World site listening on port ${port}`);
  });
}

module.exports = server;