# Behind 6 release checks for stages 4 to 6

The release checks use a temporary server and data directory. Club setup happens only on that server. The shared MVP server stays in local mode.

The suite uses the Tracking and Providers controls through the production UI. It uses real browser sign in for admin, coach and player sessions. Season fixtures use the production Season panel file picker for import, repeat import, export and restore.

## Run

From the repository root:

```sh
BEHIND6_RELEASE_E2E=1 bash e2e/run.sh release.spec.ts
```

The runner uses the temporary data directory and dedicated loopback port already provided by `e2e/run.sh`. It does not access real footage, paid providers or network services. Provider checks use the local simulated adapter.

## Coverage

1. Import both fictional season fixtures through the file picker, repeat the import, export the bundle and restore it through the file picker in a second club. Check that neither club's active project changes.
2. Confirm tracking switches start disabled. Use the fictional example control, enable the switches, and evaluate it. Check that the active project stays unchanged.
3. Confirm simulated provider tools start disabled. Save settings and a coach grant through the UI. Run the simulated check as the coach and verify its receipt. Check that the active project stays unchanged.
4. Check player API limits for tracking, season imports and exports, and provider settings and checks.
