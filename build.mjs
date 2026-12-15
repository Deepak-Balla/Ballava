// Build script: turns the source code in src/ into a ready-to-serve website in dist/.
// Run with:  npm run build      (or  npm run build -- --watch  while editing)
import { build, context } from 'esbuild';
import { cpSync, mkdirSync, readFileSync, writeFileSync, readdirSync, existsSync, rmSync } from 'node:fs';
import { join } from 'node:path';

const watch = process.argv.includes('--watch');
const out = 'dist';
const stamp = Date.now().toString(36);

rmSync(out, { recursive: true, force: true });
mkdirSync(out, { recursive: true });

// The words in Hindi, Telugu, Tamil and any other language added (shared with the server), served as dist/locales/<lang>.json.
// The app offers the languages that have a file here (kitchen/i18n.py LANGS does the same).
const WRITTEN = ['hi', 'te', 'ta', 'kn', 'ml', 'mr', 'bn', 'gu'];
const langs = WRITTEN.filter(code => existsSync(join('kitchen/locales', code + '.json')));
function copyLocales() {
  mkdirSync(join(out, 'locales'), { recursive: true });
  for (const f of readdirSync('kitchen/locales')) if (f.endsWith('.json')) cpSync(join('kitchen/locales', f), join(out, 'locales', f));
}

function copyPublic() {
  for (const f of readdirSync('public')) {
    const src = join('public', f), dst = join(out, f);
    if (/\.(html|js|webmanifest)$/.test(f)) writeFileSync(dst, readFileSync(src, 'utf8').replaceAll('__BUILD__', stamp));
    else cpSync(src, dst, { recursive: true });  // folders too: public/dishes/ holds the dish photos
  }
}

const options = {
  entryPoints: { app: 'src/main.jsx' },
  bundle: true,
  outdir: out,
  minify: !watch,
  sourcemap: watch,
  jsx: 'automatic',
  target: ['es2020', 'chrome90', 'safari15'],
  define: { 'process.env.NODE_ENV': watch ? '"development"' : '"production"', __BUILD__: JSON.stringify(stamp), __LANGS__: JSON.stringify(langs) },
  loader: { '.woff2': 'file' }, // the fonts, copied to dist/fonts/
  assetNames: 'fonts/[name]-[hash]',
  logLevel: 'info',
};

copyPublic();
copyLocales();
if (watch) {
  const ctx = await context(options);
  await ctx.watch();
  console.log('Watching for changes… (Ctrl+C to stop)');
} else {
  await build(options);
  if (!existsSync(join(out, 'icon-192.png'))) console.warn('Note: PNG icons missing; run `node scripts/make-icons.mjs` once.');
  console.log(`Built into ${out}/ (version ${stamp})`);
}
