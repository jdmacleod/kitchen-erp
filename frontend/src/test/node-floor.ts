// This runs in Node, and the app's tsconfig has no node types (nothing in src/
// should reach for them), so the one global it needs is declared here — the same
// approach vite.config.ts takes.
declare const process: { versions: { node: string } };

/**
 * The oldest Node this suite can run on, as [major, minor, patch].
 *
 * The strictest `engines.node` across both workspaces' lockfiles, so the single
 * .nvmrc serves them both: jsdom declares `^22.22.2 || ^24.15.0 || >=26.0.0` and
 * undici `>=22.19.0` in frontend/, and eslint `^22.13.0` in e2e/. The 22 line is
 * the one .nvmrc names, so 22.22.2 is the floor; raise this when a bump raises
 * the strictest of those.
 *
 * A floor, not jsdom's full range: `>=22.22.2` also admits the odd-numbered lines
 * jsdom excludes (23, 25). .nvmrc and CI both name 22, so nobody lands there by
 * accident, and mirroring three disjoint ranges here would cost more than it
 * catches.
 */
const MINIMUM: readonly [number, number, number] = [22, 22, 2];

/**
 * Refuse an old Node before the suite dies obscurely on it.
 *
 * jsdom pulls undici, which calls `zlib.createZstdDecompress`; below the floor,
 * loading the jsdom environment throws and every test file fails with 136 errors
 * before a single test runs, which reads as a broken branch rather than a stale
 * toolchain. The floor is the lockfile's own requirement rather than that one
 * function's arrival, so it stays true as the dependencies move.
 *
 * This is `globalSetup` rather than `setupFiles` because setup files run *after*
 * the environment is created: by then the crash has already happened and this
 * check would never be reached. `engines` in package.json says the same thing,
 * but pnpm treats it as advisory.
 *
 * A version comparison rather than a probe for the function itself, because
 * importing `node:zlib` here would mean pulling node types into the frontend for
 * one read.
 */
export default function setup(): void {
  const [major = 0, minor = 0, patch = 0] = process.versions.node.split(".").map(Number);
  const [needMajor, needMinor, needPatch] = MINIMUM;
  const enough =
    major > needMajor ||
    (major === needMajor && (minor > needMinor || (minor === needMinor && patch >= needPatch)));
  if (enough) return;
  throw new Error(
    `Node ${process.versions.node} is too old for this suite: it needs ` +
      `${needMajor}.${needMinor}.${needPatch} or newer, which is what the locked ` +
      "jsdom and undici ask for. Run `nvm install` in the repository root: it " +
      "reads .nvmrc and fetches the version if you do not have it, where `nvm " +
      "use` would only select one you already have.",
  );
}
