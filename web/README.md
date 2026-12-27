# Behind 6 web app

React, TypeScript and Vite client for the first Behind 6 demo.

```sh
cd web
npm install
npm test
npm run build
npm run dev
```

The production build writes `web/dist`. FastAPI serves that folder at `/` and the JSON API under `/api`. During `npm run dev`, Vite proxies `/api` to `http://127.0.0.1:8000`.

If the server is not running, the app opens the local sample and keeps edits in the browser. Import, detection, calibration through the server, and reel download need the API.
