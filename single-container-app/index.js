const http = require('node:http');

const port = process.env.PORT || 8080;
const message = 'welcome to a azure single container app';

http
  .createServer((request, response) => {
    response.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    response.end(`<!doctype html><html><head><title>${message}</title></head><body><h1>${message}</h1></body></html>`);
  })
  .listen(port);
