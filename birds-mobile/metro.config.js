const { getDefaultConfig } = require('expo/metro-config');
const http = require('http');

const config = getDefaultConfig(__dirname);
const apiHost = process.env.API_PROXY_HOST || '127.0.0.1';
const apiPort = Number(process.env.API_PROXY_PORT || 8080);

config.server = config.server || {};
config.server.enhanceMiddleware = (middleware) => {
  return (req, res, next) => {
    if (req.url && req.url.startsWith('/api')) {
      const headers = { ...req.headers, host: `${apiHost}:${apiPort}` };
      delete headers['accept-encoding'];

      const proxyReq = http.request(
        { hostname: apiHost, port: apiPort, method: req.method, path: req.url, headers },
        (proxyRes) => {
          res.writeHead(proxyRes.statusCode || 500, proxyRes.headers);
          proxyRes.pipe(res);
        }
      );

      proxyReq.on('error', (error) => {
        res.writeHead(502, { 'content-type': 'text/plain; charset=utf-8' });
        res.end(`API proxy error: ${error.message}`);
      });

      req.pipe(proxyReq);
      return;
    }

    return middleware(req, res, next);
  };
};

module.exports = config;
