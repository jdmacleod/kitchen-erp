// This runs in Node, and the app's tsconfig has no node types (nothing in src/
// should reach for them), so the one global it needs is declared here — the same
// approach vite.config.ts takes.
declare const process: { versions: { node: string } };

/** The oldest Node this suite can run on, as [major, minor]. */
const MINIMUM: readonly [number, number] = [22, 15];

/**
 * Refuse an old Node before the suite dies obscurely on it.
 *
 * jsdom pulls undici, which calls `zlib.createZstdDecompress` — added in Node
 * 22.15. Below that, loading the jsdom environment throws and every test file
 * fails with 136 errors before a single test runs, which reads as a broken
 * branch rather than a stale toolchain.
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
  const [major = 0, minor = 0] = process.versions.node.split(".").map(Number);
  if (major > MINIMUM[0] || (major === MINIMUM[0] && minor >= MINIMUM[1])) return;
  throw new Error(
    `Node ${process.versions.node} is too old for this suite: it needs ` +
      `${MINIMUM[0]}.${MINIMUM[1]} or newer (jsdom's undici uses ` +
      "zlib.createZstdDecompress). Run `nvm use` in the repository root, which " +
      "reads .nvmrc.",
  );
}
