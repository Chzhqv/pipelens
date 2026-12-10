"use strict";
// Stand-in for express: no socket is opened. listen() calls its callback, then sends one
// request to the first POST route (body {text: PIPELENS_OFFLINE_TICKET or the sample ticket}),
// prints the JSON answer and lets the process end.

function express() {
  const routes = [];
  const app = {
    use() { return app; },
    get(path, handler) { routes.push({ method: "GET", path, handler }); return app; },
    post(path, handler) { routes.push({ method: "POST", path, handler }); return app; },
    listen(port, callback) {
      if (callback) callback();
      const route = routes.find((r) => r.method === "POST");
      if (route) {
        const req = { method: "POST", path: route.path, body: { text: process.env.PIPELENS_OFFLINE_TICKET || "Where is my order 1234?" } };
        const res = {
          statusCode: 200,
          status(code) { res.statusCode = code; return res; },
          json(value) { console.log(JSON.stringify(value)); return res; },
          send(value) { console.log(String(value)); return res; },
        };
        Promise.resolve(route.handler(req, res)).catch((error) => { console.error(error); process.exitCode = 1; });
      }
      return { close() {} };
    },
  };
  return app;
}

express.json = () => (req, res, next) => next && next();
module.exports = express;
module.exports.default = express;
