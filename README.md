# Behind 6

Behind 6 helps indoor volleyball teams review film from one camera behind the end line. The name comes from the view behind position six, the middle of the back row.

The video tool runs on your computer. It tracks the ball and suggests rally clips for you to review. You can try it without an API key or a graphics card.

## Try it on a set

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run these commands with the path to a local recording.

```sh
git clone https://github.com/joseph-kelly1/behind-6.git
cd behind-6/starter
uv run --isolated --python 3.13 --with-requirements requirements.txt python analyze.py "/path/to/set.mp4" first-set
```

Start with a short MP4 recorded at a constant frame rate. Open the numbered clips in `first-set/` and check for missed serves or points that run together. The folder also contains ball positions in `ball.csv` and clip times in `manifest.json`.

See the [video guide](starter/README.md) for tuning options, tests and known limits. Keep team footage and analysis output out of public commits.

## Explore the court

Open [the court demo](docs/court-demo.html) in a browser after cloning the repository. Switch between teams, filter by hitter and select a path to inspect a play. The demo uses fictional rallies.

The next milestone is to connect the court to real film. The goal is to click a line, watch the rally and correct who touched the ball or where it landed. Player identification and automatic scoring are still experimental goals. See the [implementation plan](docs/IMPLEMENTATION.md) for the roadmap and source repositories.

## License

Behind 6 uses the [MIT license](LICENSE). The [ball model](starter/fast.LICENSE), [Clip Maker](starter/clip_maker/LICENSE) and [Volleyball Analysis](starter/vball/LICENSE) retain their original MIT notices.
