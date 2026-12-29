"""Item 3: the width of the Switch labels while the canvas zooms. Writes one more spec in a scratch copy and runs it.

    python zoom_probe.py <scratch copy>/frontend

The probe reuses the helpers of switch.spec.ts (all text before its first test) and the workflow of the test with
fifteen cases. It samples each frame for 900 ms, from before the import. Then it reads the widths after the zoom,
in windows of other heights.
"""
import pathlib, subprocess, sys

front = pathlib.Path(sys.argv[1]).resolve()
spec = (front / "tests/browser/switch.spec.ts").read_text()
helpers = spec[: spec.index("\ntest(")]
start = spec.index("  const many = structuredClone(connected);")
many = spec[start : spec.index("  await importWorkflow(page, many);", start)]
probe = helpers + """
for (const height of [1000, 900, 800, 1400])
  test(`zoom probe ${height}`, async ({ page }) => {
    await page.setViewportSize({ width: 1440, height });
    await editor(page, [], []);
""" + many + """
    await page.evaluate(() => {
      const samples: number[][] = [];
      (window as unknown as { samples: number[][] }).samples = samples;
      const begin = performance.now();
      const frame = () => {
        const labels = Array.from(document.querySelectorAll<HTMLElement>('[data-id="route"] .switch-route .port-label')).slice(0, 15);
        if (labels.length === 15) samples.push([performance.now() - begin,
          new DOMMatrix(getComputedStyle(document.querySelector('.react-flow__viewport')!).transform).a,
          Math.min(...labels.map((l) => l.getBoundingClientRect().width)), Math.min(...labels.map((l) => l.offsetWidth)),
          Math.max(...labels.map((l) => l.offsetWidth)), Math.min(...labels.map((l) => l.scrollWidth))]);
        if (performance.now() - begin < 900) requestAnimationFrame(frame);
      };
      requestAnimationFrame(frame);
    });
    await importWorkflow(page, many);
    await page.waitForTimeout(1000);
    const samples = await page.evaluate(() => (window as unknown as { samples: number[][] }).samples);
    const card = await page.locator('[data-id="route"]').evaluate((e: HTMLElement) => e.offsetWidth);
    console.log(`window 1440 x ${height}: card ${card} px, ${samples.length} frames with labels`);
    console.log('  time ms   zoom   rectangle px   layout px (min-max)   text px');
    const shown = samples.filter((s, i) => i === 0 || i === samples.length - 1 || Math.abs(s[1] - samples[i - 1][1]) > 1e-6);
    const step = height === 1000 ? 1 : shown.length - 1;
    for (const [i, s] of shown.entries()) if (i % step === 0 || i === shown.length - 1)
      console.log(`  ${s[0].toFixed(0).padStart(7)}  ${s[1].toFixed(4)}  ${s[2].toFixed(1).padStart(9)}  ${`${s[3]}-${s[4]}`.padStart(16)}  ${String(s[5]).padStart(12)}`);
    const off = Math.max(...samples.map((s) => Math.abs(s[2] - s[1] * s[3])));
    console.log(`  largest difference between the rectangle and zoom x layout: ${off.toFixed(2)} px`);
  });
"""
path = front / "tests/browser/zoom_probe.spec.ts"
path.write_text(probe)
try:
    sys.exit(subprocess.run(["npx", "--no-install", "playwright", "test", "zoom_probe.spec.ts", "--reporter=list"], cwd=front).returncode)
finally:
    path.unlink()
