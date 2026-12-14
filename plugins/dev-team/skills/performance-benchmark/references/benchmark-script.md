# Playwright Benchmark Script Template

## Full Collection Script

This script template collects all performance metrics for a single page. The `/benchmark` command generates and runs a version of this script for each target URL.

```javascript
const THROTTLE_PROFILES = {
  mobile: { cpu: 4, download: 1.5 * 1024 * 1024 / 8, upload: 750 * 1024 / 8, latency: 40 },
  '3g': { cpu: 4, download: 400 * 1024 / 8, upload: 400 * 1024 / 8, latency: 400 }
};

async function benchmark(url, options = {}) {
  const { chromium } = require('playwright'); // lazy: the helpers below need no browser
  const { runs = 3, device = 'desktop', throttle = false } = options; // throttle: false | true/'mobile' | '3g'
  const results = [];

  for (let i = 0; i < runs; i++) {
    const browser = await chromium.launch({
      args: ['--disable-gpu', '--disable-extensions', '--no-sandbox']
    });
    try { // always close the browser, even when the page misbehaves

      const context = await browser.newContext({
        viewport: device === 'mobile'
          ? { width: 375, height: 812 }
          : { width: 1280, height: 720 },
        userAgent: device === 'mobile'
          ? 'Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) Mobile'
          : undefined
      });

      const page = await context.newPage();

      // Throttle the page that is measured, not a throwaway page
      if (throttle) {
        const profile = THROTTLE_PROFILES[throttle === true ? 'mobile' : throttle];
        if (!profile) {
          throw new Error(`Unknown throttle profile '${throttle}'; use true, 'mobile' or '3g'`);
        }
        const cdp = await context.newCDPSession(page);
        await cdp.send('Network.enable');
        await cdp.send('Network.emulateNetworkConditions', {
          offline: false,
          downloadThroughput: profile.download,
          uploadThroughput: profile.upload,
          latency: profile.latency
        });
        await cdp.send('Emulation.setCPUThrottlingRate', { rate: profile.cpu });
      }

      // Inject Performance Observer before navigation
      await page.addInitScript(() => {
        window.__perfMetrics = {};
        new PerformanceObserver((list) => {
          for (const entry of list.getEntries()) {
            if (entry.entryType === 'largest-contentful-paint') {
              window.__perfMetrics.LCP = entry.startTime;
            }
            if (entry.entryType === 'paint' && entry.name === 'first-contentful-paint') {
              window.__perfMetrics.FCP = entry.startTime;
            }
            if (entry.entryType === 'layout-shift' && !entry.hadRecentInput) {
              window.__perfMetrics.CLS = (window.__perfMetrics.CLS || 0) + entry.value;
            }
          }
        }).observe({ type: 'largest-contentful-paint', buffered: true });

        new PerformanceObserver((list) => {
          for (const entry of list.getEntries()) {
            if (entry.name === 'first-contentful-paint') {
              window.__perfMetrics.FCP = entry.startTime;
            }
          }
        }).observe({ type: 'paint', buffered: true });

        new PerformanceObserver((list) => {
          for (const entry of list.getEntries()) {
            if (!entry.hadRecentInput) {
              window.__perfMetrics.CLS = (window.__perfMetrics.CLS || 0) + entry.value;
            }
          }
        }).observe({ type: 'layout-shift', buffered: true });
      });

      // INP: worst interaction latency (needs at least one interaction; null otherwise)
      await page.addInitScript(() => {
        new PerformanceObserver((list) => {
          for (const entry of list.getEntries()) {
            if (entry.interactionId) {
              window.__perfMetrics.INP = Math.max(window.__perfMetrics.INP || 0, entry.duration);
            }
          }
        }).observe({ type: 'event', durationThreshold: 16, buffered: true });
      });

      // Register guards before navigation so nothing during load, the INP key
      // press, or the collection that follows goes unseen. Page handlers can react
      // to a key press (navigate, open a dialog, even after a delay); if that
      // happens the run is flagged, not trusted.
      let interferedWith = null;
      let interacting = false;
      // Only a request that starts a NEW document counts. pushState, replaceState
      // and hash changes (an SPA closing a modal on Escape) make no request.
      page.on('request', (request) => {
        if (interacting && request.isNavigationRequest() && request.frame() === page.mainFrame()) {
          interferedWith = `navigated to ${request.url()}`;
        }
      });
      // Every dialog is recorded and dismissed (it would block the page
      // otherwise); one opened during the press also flags the run.
      const dialogs = [];
      page.on('dialog', (dialog) => {
        dialogs.push(`${dialog.type()}${interacting ? ' during the key press' : ''}`);
        if (interacting) interferedWith = `dialog: ${dialog.type()}`;
        dialog.dismiss().catch(() => {});
      });

      // Navigate and wait for network idle. Throttled loads are slow: 120 s, not 30 s.
      // A timeout fails this run (recorded, not thrown) so the other runs still finish.
      const profileName = throttle ? (throttle === true ? 'mobile' : throttle) : null;
      try {
        await page.goto(url, {
          waitUntil: 'networkidle',
          timeout: profileName ? 120000 : 30000
        });
      } catch (err) {
        if (err.name !== 'TimeoutError') throw err;
        results.push({
          failed: true,
          interfered: false,
          vitals: {},
          resources: {},
          warnings: [`navigation timed out under ${profileName || 'no'} throttle (${err.message})`]
        });
        continue; // the finally block still closes the browser
      }

      // Wait for metrics to stabilize
      await page.waitForTimeout(2000);

      // One keyboard interaction so INP has a sample: Escape on a focused body,
      // then (if no interaction entry arrived) Shift on the first focusable element.
      // Shift does not activate links or buttons. The guard stays open until after
      // collection, so a delayed navigation (setTimeout after the press) is still caught.
      const inpArrived = () =>
        page
          .waitForFunction(() => window.__perfMetrics.INP !== undefined, null, { timeout: 1500 })
          .then(() => true, () => false);
      interacting = true;
      try {
        const previousTabindex = await page.evaluate(() => {
          const previous = document.body.getAttribute('tabindex');
          document.body.tabIndex = -1;
          document.body.focus();
          return previous;
        });
        await page.keyboard.press('Escape');
        let gotInp = await inpArrived();
        if (!gotInp) {
          const focused = await page.evaluate(() => {
            const el = document.querySelector('a[href],button,input,select,textarea,[tabindex]:not(body)');
            if (!el) return false;
            el.focus();
            return true;
          });
          if (focused) {
            await page.keyboard.press('Shift');
            gotInp = await inpArrived();
          }
        }
        // Put the body back as the page had it, so collection sees the original DOM.
        await page.evaluate((previous) => {
          if (previous === null) document.body.removeAttribute('tabindex');
          else document.body.setAttribute('tabindex', previous);
        }, previousTabindex);
      } catch (err) {
        // A navigating key press destroys the execution context mid-interaction.
        interferedWith = interferedWith || `context destroyed during the INP key press: ${err.message}`;
      }

      // Let delayed handlers (a setTimeout navigation) fire while the guard is open.
      await page.waitForTimeout(1000).catch(() => {});

      // Collect all metrics
      let metrics;
      try {
        metrics = await page.evaluate(() => {
          const timing = performance.timing;
          const resources = performance.getEntriesByType('resource');

          const jsResources = resources.filter(r => r.name.endsWith('.js') || r.initiatorType === 'script');
          const cssResources = resources.filter(r => r.name.endsWith('.css') || r.initiatorType === 'link');
          const imgResources = resources.filter(r =>
            r.initiatorType === 'img' || /\.(png|jpg|jpeg|gif|svg|webp|avif)/.test(r.name)
          );

          return {
            vitals: {
              LCP: window.__perfMetrics.LCP || null,
              FCP: window.__perfMetrics.FCP || null,
              CLS: window.__perfMetrics.CLS || 0,
              INP: window.__perfMetrics.INP ?? null,
              TTFB: timing.responseStart - timing.navigationStart,
              domInteractive: timing.domInteractive - timing.navigationStart,
              loadComplete: timing.loadEventEnd - timing.navigationStart
            },
            resources: {
              totalTransferSize: resources.reduce((sum, r) => sum + (r.transferSize || 0), 0),
              jsSize: jsResources.reduce((sum, r) => sum + (r.transferSize || 0), 0),
              cssSize: cssResources.reduce((sum, r) => sum + (r.transferSize || 0), 0),
              imageSize: imgResources.reduce((sum, r) => sum + (r.transferSize || 0), 0),
              requestCount: resources.length,
              largestResource: resources.reduce((max, r) =>
                (r.transferSize || 0) > (max.size || 0)
                  ? { url: r.name, size: r.transferSize }
                  : max,
                { url: '', size: 0 }
              )
            }
          };
        });
      } catch (err) {
        interferedWith = interferedWith || `context destroyed before collection: ${err.message}`;
        metrics = {
          vitals: { LCP: null, FCP: null, CLS: null, INP: null, TTFB: null, domInteractive: null, loadComplete: null },
          resources: {}
        };
      }
      interacting = false;

      metrics.interfered = Boolean(interferedWith);
      metrics.warnings = [];
      if (interferedWith) {
        metrics.warnings.push(`page reacted to the INP key press (${interferedWith}); metrics are not trustworthy`);
      }
      for (const kind of dialogs) {
        metrics.warnings.push(`dialog opened (${kind}) and was dismissed; page behaviour may differ from a real visit`);
      }
      if (metrics.vitals.INP === null) {
        metrics.warnings.push('INP not collected: neither Escape on body nor Shift on the first focusable element produced an interaction entry above the 16 ms observer threshold (common on fast pages); INP is unknown, not good');
      }
      results.push(metrics);
    } finally {
      await browser.close();
    }
  }

  return results;
}

// Compute median across runs
function median(values) {
  values = values.filter((v) => v !== null && v !== undefined); // INP can be null
  if (values.length === 0) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

function p95(values) {
  values = values.filter((v) => v !== null && v !== undefined); // INP can be null
  if (values.length === 0) return null;
  const sorted = [...values].sort((a, b) => a - b);
  return sorted[Math.ceil(sorted.length * 0.95) - 1];
}

const VITALS = ['LCP', 'FCP', 'CLS', 'INP', 'TTFB', 'domInteractive', 'loadComplete'];
const RESOURCES = ['totalTransferSize', 'jsSize', 'cssSize', 'imageSize', 'requestCount'];

// Aggregate runs into per-metric stats. Runs flagged `interfered` (the page
// navigated or opened a dialog around the INP key press) are excluded from the
// medians but counted in `interferedRuns`, and every run's warnings are unioned
// into `warnings`. A metric no clean run measured is measured:false, never a number.
function summarize(runs) {
  const clean = runs.filter((r) => !r.interfered && !r.failed);
  const out = {
    runs: runs.length,
    failedRuns: runs.filter((r) => r.failed).length,
    interferedRuns: runs.filter((r) => r.interfered && !r.failed).length,
    warnings: [...new Set(runs.flatMap((r) => r.warnings || []))]
  };
  for (const name of [...VITALS, ...RESOURCES]) {
    const values = clean
      .map((r) => (VITALS.includes(name) ? r.vitals : r.resources || {})[name])
      .filter((v) => v !== null && v !== undefined);
    out[name] = { median: median(values), p95: p95(values), measured: values.length > 0 };
  }
  return out;
}

// Compare a summary to budget limits. An unmeasured metric cannot pass a budget:
// it is a violation (null <= limit is true in JS). When every run was interfered
// the status says so instead of "not measured". INP is the one exception when
// runs were clean: it needs an interaction entry above the observer's 16 ms floor,
// which fast pages never produce, so an unmeasured INP is a warning.
// The retired FID key is ignored with a warning; other unknown keys are listed in
// `unknown`, separate from unmeasured metrics.
function checkBudget(summary, limits) {
  const violations = [];
  const warnings = [...(summary.warnings || [])];
  const unknown = [];
  const allFailed = summary.runs > 0 && summary.failedRuns === summary.runs;
  const allInterfered =
    summary.runs > 0 && summary.interferedRuns + (summary.failedRuns || 0) === summary.runs;
  const unevaluated = [];
  for (const [name, limit] of Object.entries(limits)) {
    if (name === 'FID') {
      warnings.push('FID is retired (replaced by INP); budget key ignored');
      continue;
    }
    const stat = [...VITALS, ...RESOURCES].includes(name) ? summary[name] : undefined;
    if (!stat) {
      unknown.push(name);
    } else if (!stat.measured && allFailed) {
      violations.push({ metric: name, status: 'all runs failed (navigation timed out)', limit });
    } else if (!stat.measured && allInterfered) {
      violations.push({ metric: name, status: 'all runs interfered (page reacted to the key press)', limit });
    } else if (!stat.measured && name === 'INP') {
      unevaluated.push(name);
      warnings.push('INP not measured: no interaction entry above the 16 ms observer threshold (common on fast pages); INP budget not evaluated');
    } else if (!stat.measured) {
      violations.push({ metric: name, status: 'not measured', limit });
    } else if (stat.median > limit) {
      violations.push({ metric: name, status: 'over budget', limit, value: stat.median });
    }
  }
  return { status: violations.length ? 'fail' : 'pass', violations, warnings, unknown, unevaluated };
}

module.exports = { benchmark, median, p95, summarize, checkBudget };
```

## Usage in /benchmark Command

The command generates a runner script that:

1. Imports the template functions
2. Calls `benchmark(url, options)` for each target URL
3. Computes median/p95 across runs with `summarize(runs)`, and checks budgets with `checkBudget(summary, limits)` (an unmeasured metric fails the budget as `not measured`)
4. Compares against baseline (if exists)
5. Checks against budget (if exists)
6. Outputs structured JSON

## Flag to options mapping

The one place the `/benchmark` flags are defined. Both skills link here.

| Flag | `benchmark()` options | Effect |
|------|-----------------------|--------|
| (none) | `{ device: 'desktop', throttle: false }` | 1280x720 viewport, 1x CPU, no network throttle |
| `--mobile` | `{ device: 'mobile', throttle: 'mobile' }` | 375x812 viewport and an iPhone user agent, 4x CPU, 1.5 Mbps / 40 ms |
| `--3g` | `{ device: 'mobile', throttle: '3g' }` | mobile viewport and user agent, 4x CPU, 400 Kbps / 400 ms |

Throttling is applied to the measured page (see `THROTTLE_PROFILES`).

## Console Error Capture

The script also captures console errors during page load — a console error during benchmark indicates a broken page, not just a slow one:

```javascript
const consoleErrors = [];
page.on('console', msg => {
  if (msg.type() === 'error') consoleErrors.push(msg.text());
});
```

Console errors are included in the output as `"errors": [...]` for the report.
