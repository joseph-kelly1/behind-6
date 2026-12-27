# Behind 6

Behind 6 helps indoor volleyball teams review film from one camera behind the end line. The name comes from the view behind position six, the middle of the back row.

The app runs on your computer. It stores the match in SQLite, serves film from local files and needs no account or network after the first dependency install.

## Start the local app

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and [Node 24](https://nodejs.org/). From the repository root:

```sh
uv sync --python 3.13
(cd web && npm ci && npm run build)
uv run --python 3.13 uvicorn server.main:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Build `web/dist` first. Without that folder the server can only return JSON. A clean install seeds a fictional Harbor versus Lakeside sample with two sets and ten tagged points. The first start writes one 60 second synthetic clip, so allow about a minute before the sample film is ready. Later starts reuse the encoded clip in `data/sample/`.

If you prefer a requirements file:

```sh
uv venv --python 3.13
uv pip install --python .venv/bin/python -r requirements.txt
(cd web && npm ci && npm run build)
.venv/bin/python -m uvicorn server.main:app --host 127.0.0.1 --port 8000
```

During UI work, the Vite dev server can proxy `/api` to port 8000:

```sh
(cd web && npm ci && npm run dev)
```

Match data lives in `data/` by default. To try the sample again, start the server with a new `BEHIND6_DATA` folder. Keep the original folder and backups private. See the [installation and upgrade guide](docs/INSTALL.md) for an isolated trial, offline startup and rollback.

## Checks

Scoring rules and the local API:

```sh
uv run --python 3.13 python -m pytest -q scoring server
```

Vision media helpers:

```sh
uv run --python 3.13 python -m pytest -q vision
```

Starter detector, segmenter and stats:

```sh
(cd starter && uv run --isolated --python 3.13 --with-requirements requirements.txt python -m pytest -q)
```

Web unit tests:

```sh
(cd web && npm ci && npm test)
```

## Try the video starter

The original detector still runs on its own:

```sh
cd starter
uv run --isolated --python 3.13 --with-requirements requirements.txt python analyze.py "/path/to/set.mp4" first-set
```

Start with a short MP4 recorded at a constant frame rate. Open the numbered clips in `first-set/` and check for missed serves or points that run together. See the [video guide](starter/README.md) for tuning options, tests and known limits.

## Explore the court

Open [the court demo](docs/court-demo.html) in a browser after cloning the repository. Switch between teams, filter by hitter and select a path to inspect a play. The demo uses fictional rallies.

See the [implementation plan](docs/IMPLEMENTATION.md) for the roadmap and source repositories. The shared first demo contract is in [server/contract.md](server/contract.md). Officers handing a match to the next person, exporting reports or working offline should follow the [officer guide](docs/OFFICER.md).

## License

Behind 6 uses the [MIT license](LICENSE). The [ball model](starter/fast.LICENSE), [Clip Maker](starter/clip_maker/LICENSE) and [Volleyball Analysis](starter/vball/LICENSE) retain their original MIT notices.
