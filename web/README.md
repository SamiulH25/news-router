# News Router web

The v2 site: SvelteKit 3, no CSS framework. Design rules are in [`DESIGN.md`](../DESIGN.md), and
how it fits with the rest is in [`docs/SPEC.md`](../docs/SPEC.md).

```sh
npm install
npm run dev      # expects the API at http://127.0.0.1:8000, or set NEWSROUTER_API_URL
npm run check && npm test && npm run build
npm run shots -- http://localhost:5173    # pictures of every page in shots/
```

`npm run shots` uses `/usr/bin/chromium` (or `CHROMIUM`) without opening a window. It signs up,
adds a topic and outlets, and deletes the account again, so use a test site. It fails if a
page logs an error or is wider than the screen. Look at the pictures after any visual change.

To run everything with Docker, use `docker compose up --build` in the folder above, then open
http://localhost:3000.

`npm run readme-shots -- http://localhost:5173` remakes the pictures in the main README.
