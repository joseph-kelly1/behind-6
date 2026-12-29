# Release checklist

Use this list for each release. Run every command from the repository root on the commit that will be tagged. Write the commit, the date and each result in the release notes.

## 1. Check the tree

- Run `git status` and confirm that no files are changed or left over. Record the output of `git rev-parse HEAD`.
- Run every check part:

  ```sh
  CHECK_JOBS=4 scripts/check.sh
  ```

  Each line must say `ok`. A `FAILED` line means the release stops. The browser checks need the requirements in [e2e/README.md](../e2e/README.md#requirements).

## 2. Licenses and notices

- Confirm that the project license is at the root:

  ```sh
  test -f LICENSE && echo ok
  ```

- Confirm that each third-party notice is in the tree. These files must ship with the source and in the container image:

  ```sh
  for f in starter/fast.LICENSE starter/clip_maker/LICENSE starter/vball/LICENSE; do test -f "$f" && echo "ok $f"; done
  ```

- Read the License section of [README.md](../README.md#license). It must name each notice above.

## 3. Third-party inventory

- Compare the revisions, paths and changes in [docs/THIRD-PARTY.md](THIRD-PARTY.md) with the files in the tree. Each file listed there must exist. Each file in `starter/` that came from upstream must have an entry.
- Check the model checksum with the command in [Ball model](THIRD-PARTY.md#ball-model). The command must print `OK`.
- If a dependency or a binary was added or updated since the last release, add its source, license and notice to the inventory. Check the terms for sample footage and training data separately.
- Confirm that the film in the release is generated. The application makes its sample film from code at first use. A release must not include club footage or club data.

## 4. Sample opens offline

- Follow [Try a clean sample](INSTALL.md#try-a-clean-sample) on a computer with no network access. The header must say "server project". Set 1 must seek to 56 seconds from the last rally. The report must show a score of 7 to 2 for Set 1.
- Follow [Run offline](INSTALL.md#run-offline) with a new `BEHIND6_DATA` folder. The app must start and load without a package download.

## 5. Container

- Build the image with the tag used for the release:

  ```sh
  docker build -t behind6:local .
  ```

- Start it with Compose and wait for the health check to report `healthy`:

  ```sh
  docker compose up --build -d
  docker compose ps
  ```

- Open [http://127.0.0.1:8000](http://127.0.0.1:8000) and confirm that the sample loads. Run `docker compose exec behind6 id -u` and confirm that the output is not `0`.
- Stop the container with `docker compose down`. The data volume stays until you remove it.
- The image is CPU only. A GPU image needs its own Dockerfile and requirements. This release does not include one.

## 6. Scoring rubric

- Read [RUBRIC.md](RUBRIC.md). Its counting rules must match [scoring/match_stats.md](../scoring/match_stats.md) and the code.
- If the counting rules changed in this release, give the rubric a new version string in the code and in the release notes. Saved matches keep the version they were scored with.
- Confirm the rubric version that the release reports. The default is `club-1`.

## 7. Benchmark report

- Repeat the [sample film check](SAMPLE-CHECK.md#repeat-the-check) on the release commit and record the result. The pilot target is 98 percent, from [the pilot targets](IMPLEMENTATION.md#proposed-pilot-targets). The [benchmark](BENCHMARK.md) defines the measure.
- Put the result in the release notes. Show the unpadded and padded results. If a result is below the target, say so in the notes.

## 8. Upgrade and rollback

- Confirm that the release notes link to [Upgrade and roll back](INSTALL.md#upgrade-and-roll-back).
- Confirm that the upgrade steps include a backup of the data folder before the new version starts.
- Confirm that a project saved by the previous release still opens. Use a copy of a real or sample data folder for this check, not the original.

## 9. Officer handoff

- Confirm that [Handoff to the next officer](OFFICER.md#handoff-to-the-next-officer) matches the buttons and menu names in the release build.
- Link the handoff guide from the release notes.

## 10. Tag

- Tag the commit that passed each check above. Record the tag and the commit in the release notes.
