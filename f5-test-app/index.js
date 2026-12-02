const http = require('node:http');

const appName = process.env.APP_NAME || 'local';
const appRole = process.env.APP_ROLE || 'backend';
const port = process.env.PORT || 3000;

const mainPage = `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>hello this is webapp page</title>
</head>
<body>
  <h1>hello this is webapp page</h1>
</body>
</html>`;

const server = http.createServer((request, response) => {
  if (request.method !== 'GET' && request.method !== 'HEAD') {
    response.writeHead(405, { Allow: 'GET, HEAD' });
    response.end();
    return;
  }

  const isMainPage = appRole === 'main' && request.url.split('?')[0] === '/';
  const body = isMainPage ? mainPage : JSON.stringify({
    app: appName,
    status: 'healthy',
    path: request.url,
    host: request.headers.host || null
  });
  response.writeHead(200, {
    'Content-Type': isMainPage ? 'text/html; charset=utf-8' : 'application/json',
    'Cache-Control': 'no-store'
  });
  response.end(request.method === 'HEAD' ? undefined : body);
});

if (require.main === module) {
  server.listen(port, () => {
    console.log(`${appName} listening on port ${port}`);
  });
}

module.exports = server;
