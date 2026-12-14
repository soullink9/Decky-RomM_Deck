// Types for modules Decky's Rollup preset provides at build time.

/** plugin.json, filled in by @decky/rollup (the plugin's name, as Decky knows it). */
declare module "@decky/manifest" {
  const manifest: { name: string; author: string; flags: string[]; api_version: number; publish: any };
  export default manifest;
}
